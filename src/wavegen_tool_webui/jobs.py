"""Single foreground slot and bounded browser job snapshots."""

from __future__ import annotations

import asyncio
import math
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from threading import Event, Lock
from pathlib import Path
from uuid import uuid4

from wavegen_tool_core.capabilities import capabilities_for_model_id
from wavegen_tool_core.arbitrary import ARBITRARY_COMMANDS
from wavegen_tool_core.errors import ProductLiveFeatureError, WavegenError
from wavegen_tool_webui.arbitrary_files import FileInputError, InputFiles
from wavegen_tool_webui.device import (
    Action,
    Context,
    Device,
    JobArguments,
    Outcome,
    OutputSettings,
    Selection,
    capture_output_observations,
    public_error,
    selected_channel,
)

from wavegen_tool_webui.settings import (
    WAVEFORM_ACTIONS, SettingsArguments, action_variant, joint_action, other_channel_source,
)

from wavegen_tool_webui.workflows import STOPPABLE_WORKFLOWS, WorkflowArguments

TERMINAL = frozenset({"finished", "failed", "cancelled"})
EVENT_NAMES = {"queued": "accepted", "running": "started"}
IDENTITY_ERRORS = frozenset({"unsupported_instrument", "malformed_idn", "idn_query_error"})


class Rejected(Exception):
    def __init__(self, code: str, status: int = 409, *, reason: str | None = None, details: dict | None = None):
        self.code = code
        self.status = status
        self.reason = reason
        self.details = details
        super().__init__(code)


@dataclass
class Job:
    action: Action
    context: Context
    arguments: JobArguments
    sequence: int = 0
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    completed_at: str | None = None
    job_id: str = field(default_factory=lambda: uuid4().hex)
    status: str = "queued"
    revision: int = 1
    updated: asyncio.Event = field(default_factory=asyncio.Event)
    stop: Event = field(default_factory=Event)
    result: dict | None = None
    error: dict | None = None
    live_generation: int | None = None
    progress: dict | None = None

    @property
    def cancellable(self) -> bool:
        return self.status == "queued" or (
            self.status == "running" and self.action in {"read-status", "read-settings"} | STOPPABLE_WORKFLOWS
        )

    def snapshot(self) -> dict:
        selection = self.context.selection
        model_id = (self.context.detected_model if selection.mode == "live"
                    else selection.planning_model)
        if self.action == "scan":
            model_id = None
        elif self.action == "identify":
            model_id = (self.result or {}).get("model_id")
        variant = (action_variant(self.action, self.arguments.values)
                   if isinstance(self.arguments, SettingsArguments) else None)
        affected_channels = (
            [1, 2] if isinstance(self.arguments, SettingsArguments)
            and other_channel_source(self.arguments.values) else None
        )
        if joint_action(self.action, self.arguments):
            caps = capabilities_for_model_id(model_id) if model_id else None
            if caps is not None:
                affected_channels = list(range(1, caps.channel_count + 1))
        if isinstance(self.arguments, WorkflowArguments):
            affected_channels = list(self.arguments.affected_channels)
        return {
            **({"progress": self.progress} if self.progress is not None else {}),
            **({"variant": variant} if variant is not None else {}),
            **({"affected_channels": affected_channels} if affected_channels else {}),
            "job_id": self.job_id,
            "sequence": self.sequence,
            "created_at": self.created_at,
            "completed_at": self.completed_at,
            "model_id": model_id,
            "channel": selected_channel(self.arguments),
            "action": self.action,
            "mode": self.context.selection.mode,
            "context_revision": self.context.revision,
            "status": self.status,
            "revision": self.revision,
            "cancellable": self.cancellable,
        }

    def publish(self, status: str) -> None:
        self.status = status
        if status in TERMINAL:
            self.completed_at = datetime.now(timezone.utc).isoformat()
        self.revision += 1
        previous = self.updated
        self.updated = asyncio.Event()
        previous.set()


class Jobs:
    """State changes stay on the ASGI loop. Core operations run off the loop."""

    def __init__(self, device: Device, files: InputFiles):
        self.device = device
        self.files = files
        self.context = Context()
        self.readback: dict = {}
        # Last known carrier per channel for comparison, not a readback source.
        self._observed_carriers: dict[str, str] = {}
        self.recent: dict[str, Job] = {}
        self.active: Job | None = None
        self.task: asyncio.Task | None = None
        self.closing = False
        # Private, session-local safety evidence. Never publish resource names
        # or use this ledger to authorize a hardware operation.
        self._unconfirmed_live_outputs: dict[tuple[str, str, str | None, str | None], set[int]] = {}
        # A prior Core cleanup failure has no reusable session handle.
        # Do not discharge it using a later job's unrelated success or OFF.
        self.core_cleanup_failed = False
        self.sequence = 0
        self.live_generation = 0
        self.scan_job_id: str | None = None
        self.scan_resources: list[dict] | None = None

    @property
    def availability(self) -> str:
        if self.closing or (self.active and self.active.status == "cancel_requested"):
            return "stopping"
        return "busy" if self.active else "ready"

    def check_available(self, revision: int) -> None:
        status = self.availability
        if status != "ready":
            raise Rejected(status)
        if revision != self.context.revision:
            raise Rejected("stale_context")

    def clear_scan(self) -> None:
        self.scan_job_id = None
        self.scan_resources = None

    def select(self, selection: Selection, revision: int) -> None:
        self.check_available(revision)
        chosen = self.context.select(selection)
        if chosen != self.context:
            self.live_generation += 1
            self.context = chosen
            self.readback = {}
            self._observed_carriers.clear()
            self.clear_scan()

    def authorize(self, authorized: bool, revision: int) -> None:
        self.check_available(revision)
        current = self.context
        if current.selection.mode != "live" or not current.selection.resource:
            raise Rejected("live_resource_required", 400)
        self.context = replace(
            current,
            authorized=authorized,
            needs_reauthorization=not authorized and current.needs_reauthorization,
            revision=current.revision + 1,
        )
        self.clear_scan()

    def submit(self, action: Action, revision: int, arguments: JobArguments) -> Job:
        self.check_available(revision)
        context = self.context
        selection = context.selection
        if action in {"scan", "identify"} and selection.mode != "live":
            raise Rejected("live_mode_required", 400)
        joint = joint_action(action, arguments)
        arbitrary = action in ARBITRARY_COMMANDS
        # Live capability admission follows the detected model, never the
        # retained planning model. Before Identify the live block below
        # rejects with identify_required instead of guessing capabilities.
        effective_model = (
            context.detected_model if selection.mode == "live" else selection.planning_model
        )
        if joint:
            caps = capabilities_for_model_id(effective_model) if effective_model else None
            if effective_model and (
                caps is None or (action != "phase-sync" and caps.channel_count != 2)
            ):
                raise Rejected("unsupported_channel", 400)
            if action == "output" and arguments.values.get("enabled") is True:
                if arguments.values.get("confirm_output") is not True:
                    raise Rejected("output_confirmation_required", 400)
        if arbitrary and effective_model:
            caps = capabilities_for_model_id(effective_model)
            if caps is None or caps.max_arbitrary_sample_rate_hz is None:
                raise Rejected("operation_not_admitted", 400)
        if selection.mode == "dry-run" and not joint and not arbitrary and not isinstance(arguments, WorkflowArguments) and action not in (
            WAVEFORM_ACTIONS | {"configure-output", "configure-sync", "dual-channel-status"}
        ):
            raise Rejected("readback_unavailable", 400)
        if selection.mode == "live" and action != "scan":
            if not selection.resource:
                raise Rejected("live_resource_required", 400)
            sync_on = action == "sync-output" and arguments.values["state"] == "on"
            output_on = action == "output" and (
                arguments.enabled if isinstance(arguments, OutputSettings)
                else isinstance(arguments, SettingsArguments)
                and arguments.values.get("enabled") is True
            )
            # Joint configuration and Arbitrary writes need the same Live
            # Write Authorization as other writes. Safe-off group output,
            # catalog/status/readback reads stay authorization-free.
            joint_write = joint and not (action == "output" and not output_on)
            arbitrary_write = arbitrary and action != "list-arbitrary-memory"
            requires_write = (
                action in WAVEFORM_ACTIONS | {"configure-output", "configure-sync", "trigger"}
                or output_on or sync_on or joint_write or arbitrary_write
                or (isinstance(arguments, WorkflowArguments) and arguments.writes)
            )
            if requires_write and not context.authorized:
                raise Rejected("live_write_not_authorized", 403)
            if action != "identify" and not context.detected_model:
                raise Rejected("identify_required", 409)
        if isinstance(arguments, WorkflowArguments) and arguments.enables_output and not arguments.confirm_output:
            raise Rejected("output_confirmation_required", 400)
        if action == "output" and isinstance(arguments, OutputSettings):
            if arguments.enabled and not arguments.confirm_output:
                raise Rejected("output_confirmation_required", 400)

        if action == "sync-output" and arguments.values["state"] == "on":
            if arguments.values.get("confirm_output") is not True:
                raise Rejected("output_confirmation_required", 400)

        # Preserve the existing Sine admission; Core validates its channel.
        # The new selected-channel and topology actions require valid channels.
        model = context.detected_model if selection.mode == "live" else selection.planning_model
        channel = selected_channel(arguments)
        if action != "configure-sine" and (channel is not None or action == "dual-channel-status"):
            caps = capabilities_for_model_id(model) if model else None
            if caps is None or (
                channel is not None and not 1 <= channel <= caps.channel_count
            ) or (action == "dual-channel-status" and caps.channel_count != 2):
                raise Rejected("unsupported_channel", 400)

        if action == "configure-sync":
            caps = capabilities_for_model_id(model)
            if caps is None or arguments.values["source_channel"] > caps.channel_count:
                raise Rejected("unsupported_channel", 400)

        self.sequence += 1
        job = Job(
            action, context, arguments, sequence=self.sequence,
            live_generation=self.live_generation if selection.mode == "live" else None,
        )
        if action == "scan":
            self.clear_scan()
            self.scan_job_id = job.job_id
        self.recent[job.job_id] = job
        if len(self.recent) > 32:
            del self.recent[next(iter(self.recent))]
        self.active = job
        self.task = asyncio.create_task(self.run(job))
        return job

    def get(self, job_id: str) -> Job:
        job = self.recent.get(job_id)
        if job is None:
            raise Rejected("job_not_found", 404)
        return job

    def cancel(self, job: Job) -> None:
        if not job.cancellable:
            raise Rejected("job_not_cancellable")
        job.stop.set()
        job.publish("cancel_requested")

    async def run(self, job: Job) -> None:
        cancelled_before_execution = job.stop.is_set()
        if cancelled_before_execution:
            outcome = Outcome(cancelled=True)
        else:
            job.publish("running")
            try:
                if isinstance(job.arguments, WorkflowArguments):
                    outcome = await self.run_workflow(job)
                else:
                    outcome = await asyncio.to_thread(
                        capture_output_observations, self.device.execute,
                        job.action, job.context, job.arguments, job.stop
                    )
            except WavegenError as exc:
                outcome = Outcome(
                    error=public_error(exc, channel=selected_channel(job.arguments)),
                    preflight_rejected=isinstance(exc, ProductLiveFeatureError),
                )
            except Exception:
                outcome = Outcome(error={"code": "internal_error"})
                if job.context.selection.mode != "dry-run":
                    # An unexpected failure cannot establish successful cleanup.
                    self.core_cleanup_failed = True

        session_cleanup_unconfirmed = outcome.session_cleanup_unconfirmed
        if session_cleanup_unconfirmed is None:
            session_cleanup_unconfirmed = bool((outcome.error or {}).get("cleanup_failed"))
        if session_cleanup_unconfirmed or any(
            (entry.get("error") or {}).get("cleanup_failed")
            for entry in (outcome.readback or {}).values()
        ):
            self.core_cleanup_failed = True

        paths = (job.arguments.file_paths if isinstance(job.arguments, WorkflowArguments)
                 else (Path(job.arguments.values["path"]),) if job.action == "upload-arbitrary" else ())
        for path in paths:
            try:
                self.files.cleanup_path(path)
            except FileInputError:
                outcome.error = {**(outcome.error or {"code": "file_cleanup_error"}),
                                 "cleanup_failed": True}
        # A host-file cleanup error cannot imply an unstarted job touched Core.
        if not cancelled_before_execution:
            self.update_readback(job, outcome)
            self._remember_output_risk(job, outcome)
        if self.context.revision != job.context.revision:
            self.clear_scan()
        if job.job_id == self.scan_job_id and not outcome.error:
            self.scan_resources = outcome.scan_resources
        job.result, job.error = outcome.result, outcome.error
        if outcome.cancelled and not outcome.error:
            job.publish("cancelled")
        elif outcome.error:
            job.publish("failed")
        else:
            job.publish("finished")
        self.active = None

    async def run_workflow(self, job: Job) -> Outcome:
        loop = asyncio.get_running_loop()
        lock = Lock()
        latest = None
        pending = False

        def flush():
            nonlocal latest, pending
            with lock:
                progress, latest, pending = latest, None, False
            if progress is not None and job.status not in TERMINAL:
                job.progress = asdict(progress)
                job.publish(job.status)

        def observe(progress):
            nonlocal latest, pending
            with lock:
                latest = progress
                if pending:
                    return
                pending = True
            loop.call_soon_threadsafe(flush)

        try:
            return await asyncio.to_thread(
                capture_output_observations, self.device.execute_workflow, job.action, job.context,
                job.arguments, job.stop, observe,
            )
        finally:
            flush()

    def update_readback(self, job: Job, outcome: Outcome) -> None:
        readback = outcome.readback or {}
        # Offline plans and static planning/policy rejections do not observe
        # instrument settings. Actual preflight failures may invalidate cached
        # output evidence even when no step executed.
        if outcome.preflight_rejected:
            return
        # Queued cancellation (or a read stopped before its first source)
        # has neither executed a write nor observed a new instrument state.
        if outcome.cancelled and not readback and outcome.error is None and not isinstance(job.arguments, WorkflowArguments):
            return
        if job.context.selection.mode == "live":
            errors = [outcome.error or {}, *(entry.get("error", {}) for entry in readback.values())]
            lost_identity = any(error.get("code") in IDENTITY_ERRORS for error in errors)
            if lost_identity:
                self.live_generation += 1
                self.context = self.context.identify(None)
                self.readback = {}
                self._observed_carriers.clear()
                return
            if job.action == "identify" and not outcome.cancelled:
                # A model match does not prove the same physical instrument.
                # Start a new private result generation even on same-model Identify.
                self.live_generation += 1
                job.live_generation = self.live_generation
                self.context = self.context.identify(outcome.detected_model)
                self.readback = {}
                self._observed_carriers.clear()

        previous_output_evidence = {
            key.split(":")[0] for key in self.readback if key.endswith(":output-evidence")
        }

        def stale(source: str) -> None:
            if source.endswith(":basic"):
                self.readback.pop(source.replace(":basic", ":output-evidence"), None)
            previous = self.readback.get(source)
            if previous and "data" in previous:
                self.readback[source] = {**previous, "state": "stale"}

        def canonical_function(value):
            return {
                "SINE": "SIN", "SINUSOID": "SIN", "SQUARE": "SQU",
                "TRIANGLE": "TRI", "PULSE": "PULS", "NOISE": "NOIS",
            }.get(value, value)

        def observe_carrier(channel: str, data: dict) -> tuple[bool, bool]:
            # A stale Basic snapshot may predate a newer topology observation.
            # Compare with the last observed carrier, regardless of source.
            previous = self._observed_carriers.get(channel)
            current = data.get("function")
            if current is None:
                return False, False
            current = canonical_function(current)
            self._observed_carriers[channel] = current
            return previous is not None, previous is not None and previous != current

        def comparable(fields: dict) -> dict:
            # Compare Core result representations, not instrument replies.
            values = dict(fields)
            if "function" in values:
                values["function"] = canonical_function(values["function"])
            if "polarity" in values:
                values["polarity"] = {
                    "NORM": "normal", "NORMAL": "normal",
                    "INV": "inverted", "INVERTED": "inverted",
                }.get(values["polarity"], values["polarity"])
            if values.get("amplitude_unit") == "VPP" and "amplitude_vpp" not in values:
                values["amplitude_vpp"] = values.get("amplitude")
            return values

        def contradicts(left: dict, right: dict) -> bool:
            left, right = comparable(left), comparable(right)
            for key in ("function", "output_state", "frequency_hz", "offset_v", "load",
                        "amplitude_unit", "phase_deg", "autorange_enabled", "polarity",
                        "amplitude_vpp", "bandwidth_hz", "bit_rate_bps"):
                a, b = left.get(key), right.get(key)
                if a is None or b is None:
                    continue
                if key in {"amplitude_vpp", "phase_deg"}:
                    if not math.isclose(a, b, abs_tol=1e-12):
                        return True
                elif a != b:
                    return True
            return (
                left.get("amplitude_unit") == right.get("amplitude_unit")
                and left.get("amplitude") is not None and right.get("amplitude") is not None
                and not math.isclose(left["amplitude"], right["amplitude"], abs_tol=1e-12)
            )

        def cached_fields(source: str, channel: str) -> dict:
            entry = self.readback.get(source, {})
            if entry.get("state") != "available":
                return {}
            data = entry["data"]
            if source == "topology":
                return data["channel_status"].get(channel, {})
            if source.endswith(":basic"):
                return data
            fields = dict(data["settings"])
            if source.endswith(":waveform"):
                fields["function"] = data["function"]
            return fields

        def invalidate_conflicts(channel: str, source: str, fields: dict) -> None:
            for other in (f"{channel}:basic", f"{channel}:waveform",
                          f"{channel}:output", "topology"):
                if other != source and contradicts(fields, cached_fields(other, channel)):
                    stale(other)

        channel = selected_channel(job.arguments)
        if job.context.selection.mode != "dry-run":
            if isinstance(job.arguments, WorkflowArguments) and outcome.workflow_invalidations is not None:
                for source in outcome.workflow_invalidations:
                    stale(source)
            elif isinstance(job.arguments, WorkflowArguments) and job.arguments.writes:
                # Actual preflight failures and unclassified errors have no
                # execution scope; keep the conservative existing invalidation.
                stale("topology")
                for affected in job.arguments.affected_channels:
                    self._observed_carriers.pop(str(affected), None)
                    for kind in ("basic", "waveform", "advanced", "output"):
                        stale(f"{affected}:{kind}")
                    if any((step.action in {"upload-arbitrary", "configure-arbitrary-sequence"}
                            or (step.action == "configure-arbitrary" and step.arguments.get("load_builtin")))
                           and step.arguments.get("channel") == affected for step in job.arguments.sequence.steps):
                        stale(f"{affected}:catalog")
                if any(step.action == "configure-tracking" for step in job.arguments.sequence.steps):
                    stale("sync")
            elif job.action in ARBITRARY_COMMANDS:
                if job.action in {"upload-arbitrary", "clear-arbitrary-memory", "configure-arbitrary-sequence"} or (
                    job.action == "configure-arbitrary" and job.arguments.values.get("load_builtin")
                ):
                    stale(f"{channel}:catalog")
                if job.action in {"configure-arbitrary", "configure-arbitrary-sequence",
                                  "clear-arbitrary-memory"}:
                    stale("topology")
                    for kind in ("basic", "waveform", "advanced", "output"):
                        stale(f"{channel}:{kind}")
            elif joint_action(job.action, job.arguments):
                if job.action == "phase-sync":
                    # Success verifies phase preservation. Unknown failures
                    # may have reached the write or output cleanup.
                    if outcome.error:
                        stale("topology")
                        model = (
                            job.context.detected_model
                            if job.context.selection.mode == "live"
                            else job.context.selection.planning_model
                        )
                        caps = capabilities_for_model_id(model) if model else None
                        for affected in range(1, (caps.channel_count if caps else 2) + 1):
                            for kind in ("basic", "waveform", "advanced", "output"):
                                stale(f"{affected}:{kind}")
                else:
                    stale("topology")
                    for affected in (1, 2):
                        kinds = ("basic", "output", "waveform") if job.action == "output" else (
                            "basic", "waveform", "advanced", "output",
                        )
                        for kind in kinds:
                            stale(f"{affected}:{kind}")
                    if job.action == "configure-tracking":
                        stale("sync")
            elif job.action in WAVEFORM_ACTIONS and channel is not None:
                for kind in ("basic", "waveform", "advanced", "output"):
                    if f"{channel}:{kind}" not in readback:
                        stale(f"{channel}:{kind}")
                stale("topology")
                if ((outcome.result or {}).get("executed") is True
                        and readback.get(f"{channel}:basic", {}).get("state") != "available"):
                    # Applied carrier is a comparison anchor, not a synthesized readback.
                    carrier = job.action.removeprefix("configure-").split("-")[0]
                    self._observed_carriers[str(channel)] = {
                        "sine": "SIN", "square": "SQU", "ramp": "RAMP", "triangle": "TRI",
                        "pulse": "PULS", "dc": "DC", "noise": "NOIS", "prbs": "PRBS",
                    }[carrier]
                if isinstance(job.arguments, SettingsArguments) and other_channel_source(job.arguments.values):
                    for kind in ("basic", "waveform", "advanced", "output"):
                        stale(f"{3 - channel}:{kind}")
            elif job.action == "configure-output":
                for kind in ("basic", "output", "waveform"):
                    if f"{channel}:{kind}" not in readback:
                        stale(f"{channel}:{kind}")
                stale("topology")
            elif job.action == "output":
                self.readback.pop(f"{channel}:output-evidence", None)
                stale("topology")
                if outcome.error:
                    stale(f"{channel}:basic")
                stale(f"{channel}:output")
                stale(f"{channel}:waveform")
            elif job.action in {"configure-sync", "sync-output"} and "sync" not in readback:
                stale("sync")

        # Basic and Advanced precede topology in an aggregate read. Invalidate
        # old companion evidence before installing the batch's fresh entries.
        for source, incoming in readback.items():
            prefix, _, kind = source.partition(":")
            if kind not in {"basic", "advanced"} or incoming["state"] != "available":
                continue
            previous = self.readback.get(source, {})
            data = incoming["data"]
            if kind == "basic":
                known, changed = observe_carrier(prefix, data)
                if not known or changed:
                    stale(f"{prefix}:advanced")
                    stale(f"{prefix}:waveform")
                invalidate_conflicts(prefix, source, data)
            elif previous.get("data", {}).get("advanced_mode") != data.get("advanced_mode"):
                stale(f"{prefix}:basic")
                if previous.get("data"):
                    stale(f"{prefix}:waveform")
                stale("topology")

        # Install full settings in observation order. A later source must not
        # be invalidated by an earlier source in the same refresh batch.
        output_observations = {}
        for source, entry in readback.items():
            if source.endswith(":basic"):
                self.readback.pop(source.replace(":basic", ":output-evidence"), None)
            entry = {**entry, "context_revision": self.context.revision}
            if entry["state"] == "available":
                entry["last_success_revision"] = self.context.revision
            previous = self.readback.get(source, {})
            if entry["state"] == "error" and "data" in previous:
                entry = {**previous, **entry, "state": "stale"}
            self.readback[source] = entry

            prefix, _, kind = source.partition(":")
            if kind not in {"waveform", "output"} or entry["state"] != "available":
                continue
            observed = entry["data"]
            fields = dict(observed["settings"])
            if fields.get("output_state") in ("on", "off"):
                output_observations[prefix] = (fields["output_state"], kind, entry["last_success_at"])
            if kind == "waveform":
                fields["function"] = observed["function"]
                _, changed = observe_carrier(prefix, fields)
                if changed:
                    stale(f"{prefix}:advanced")

            invalidate_conflicts(prefix, source, fields)

        # Topology is a later observation of the shared channel fields. It
        # can contradict even a Basic/Advanced source obtained in this batch.
        # Repeated agreement with the latest carrier cannot re-invalidate an
        # Advanced read merely because an older Basic snapshot remains stale.
        topology = readback.get("topology", {})
        if topology.get("state") == "available":
            for channel, data in topology["data"]["channel_status"].items():
                _, changed = observe_carrier(channel, data)
                invalidate_conflicts(channel, "topology", data)
                if changed:
                    stale(f"{channel}:advanced")
                    stale(f"{channel}:waveform")

        # Cleanup confirms only the main output state, not waveform settings.
        # Newer successful observations win; a failed refresh in this job
        # does not erase an explicit per-channel OFF confirmation.
        cleanup = (outcome.result or {}).get("cleanup") or {}
        confirmed = {str(ch) for ch in cleanup.get("confirmed_off_channels", ())} if (
            isinstance(job.arguments, WorkflowArguments) and job.context.selection.mode != "dry-run"
        ) else set()
        for affected in confirmed | previous_output_evidence:
            key = f"{affected}:output-evidence"
            basic = self.readback.get(f"{affected}:basic", {})
            if basic.get("state") == "available" and basic.get("data", {}).get("output_state") in ("on", "off"):
                self.readback.pop(key, None)
                continue
            observed = (topology.get("data", {}).get("channel_status", {}).get(affected, {})
                        if topology.get("state") == "available" else {})
            state = observed.get("output_state")
            if state in ("on", "off"):
                evidence_source = "topology"
                stamp = topology["last_success_at"]
            elif affected in output_observations and (
                affected not in confirmed or output_observations[affected][0] != "off"
            ):
                state, evidence_source, stamp = output_observations[affected]
            elif affected in confirmed:
                state = "off"
                evidence_source = "workflow_cleanup"
                stamp = datetime.now(timezone.utc).isoformat()
            else:
                # Derived evidence shares its source's validity. Retain the
                # stale record so a later successful read can refresh it, but
                # keep an independent cleanup confirmation when an unrelated
                # source fails. New observations above always take precedence.
                evidence_source = self.readback.get(key, {}).get("data", {}).get("source")
                origin = ("topology" if evidence_source == "topology"
                          else f"{affected}:{evidence_source}" if evidence_source in {"waveform", "output"}
                          else None)
                if origin and self.readback.get(origin, {}).get("state") != "available":
                    stale(key)
                continue
            self.readback[key] = {
                "state": "available", "data": {"output_state": state, "source": evidence_source},
                "last_success_at": stamp, "attempted_at": stamp,
                "context_revision": self.context.revision,
                "last_success_revision": self.context.revision,
            }

    def latest_results(self) -> dict[str, str]:
        """Retained results for the selection and current Live identification generation."""
        def context_key(context: Context) -> tuple:
            selection = context.selection
            if selection.mode == "live":
                return (
                    selection.mode, selection.backend, selection.resource,
                    selection.expected_model,
                )
            return (selection.mode, selection.planning_model)

        latest = {}
        for job in reversed(self.recent.values()):
            if context_key(job.context) != context_key(self.context) or job.result is None:
                continue
            if job.action == "scan":
                continue
            if self.context.selection.mode == "live" and (
                self.context.detected_model is None or job.live_generation != self.live_generation
            ):
                continue
            model = (
                job.result.get("model_id") if job.action == "identify"
                else job.context.detected_model
            )
            if model != self.context.detected_model:
                continue
            # An operation can succeed before a subsequent refresh/cleanup fails.
            if isinstance(job.arguments, WorkflowArguments) and job.result.get("status") not in {
                "planned", "completed",
            }:
                continue
            if job.status != "finished" and not (
                job.result.get("executed") is True or job.action == "identify"
            ):
                continue
            if job.action in {"read-status", "read-settings"} and job.result.get("ok") is not True:
                continue
            channel = selected_channel(job.arguments)
            key = f"{job.action}:{channel}" if channel is not None else job.action
            variant = action_variant(job.action, job.arguments.values) if isinstance(job.arguments, SettingsArguments) else None
            if variant:
                key += ":" + variant
            latest.setdefault(key, job.job_id)
        return latest

    def _channel_confirmed_off(self, channel: int) -> bool:
        entries = (
            self.readback.get(f"{channel}:basic", {}),
            self.readback.get(f"{channel}:output-evidence", {}),
        )
        states = {
            entry.get("data", {}).get("output_state")
            for entry in entries if entry.get("state") == "available"
        }
        return states == {"off"}

    def _outputs_confirmed_off(self, model: str | None) -> bool:
        caps = capabilities_for_model_id(model) if model else None
        return caps is not None and all(
            self._channel_confirmed_off(channel) for channel in range(1, caps.channel_count + 1)
        )

    def _remember_output_risk(self, job: Job, outcome: Outcome) -> None:
        selection = job.context.selection
        if selection.mode != "live" or not selection.resource or job.action == "scan":
            return
        if outcome.preflight_rejected and not (
            outcome.workflow_output_observations or outcome.output_observations
        ):
            return
        if (outcome.cancelled and not outcome.readback and outcome.error is None
                and not isinstance(job.arguments, WorkflowArguments)):
            return
        scope = (selection.backend, selection.resource)
        if (isinstance(job.arguments, WorkflowArguments) and job.arguments.writes
                and not outcome.preflight_rejected):
            # A refresh or a prior selection is not execution identity.
            # If an affected channel has no actual Core target evidence, keep
            # its risk unresolved even when the later readback reports OFF.
            if outcome.workflow_invalidations is not None:
                channels = {ch for ch in job.arguments.affected_channels
                            if f"{ch}:basic" in outcome.workflow_invalidations}
                if outcome.result is not None and outcome.result.get("cleanup") is None:
                    # Conservative preflight invalidation can include a read-only
                    # peer that was never an output target.
                    channels.intersection_update(job.arguments.guarded_channels)
                    # An identified session can fail to close before Core has
                    # even planned the channels. This blocks shutdown, but no
                    # unidentified device was targeted by an output operation.
                    if ((outcome.error or {}).get("code") == "visa_cleanup_error"
                            and "channels" not in outcome.result
                            and any(model and serial and state == "seen"
                                    for model, serial, _, state in outcome.workflow_output_observations)):
                        channels.clear()
            elif outcome.result is None:
                channels = set(job.arguments.affected_channels)
            else:
                channels = set()
            identified = {ch for model, serial, ch, _ in outcome.workflow_output_observations
                          if model and serial}
            if channels - identified:
                self._unconfirmed_live_outputs[(*scope, job.context.detected_model, None)] = {0}

        # Use only evidence attributed to an actual identity/channel. The
        # public readback combines several independent sessions and cannot
        # identify which device failed or which device confirmed OFF.
        for model, serial, channel, state in (*outcome.workflow_output_observations, *outcome.output_observations):
            caps = capabilities_for_model_id(model) if model else None
            if caps is None or not serial:
                key = (*scope, model or job.context.detected_model, None)
                self._unconfirmed_live_outputs.setdefault(key, set()).add(channel or 0)
                continue
            key = (*scope, model, serial)
            all_channels = set(range(1, caps.channel_count + 1))
            risks = self._unconfirmed_live_outputs.setdefault(key, all_channels.copy())
            if channel is None:
                if state != "seen":
                    risks.update(all_channels)
            elif channel in all_channels:
                if state == "off":
                    risks.discard(channel)
                else:
                    risks.add(channel)
        # Entries with no unresolved channels retain only local evidence for
        # subsequent selected-channel reads; they do not produce a warning.

    def shutdown_warnings(self) -> list[str]:
        selection = self.context.selection
        warnings = []
        if any(self._unconfirmed_live_outputs.values()) or (
            selection.mode == "live" and selection.resource
            and not self._outputs_confirmed_off(self.context.detected_model)
        ):
            warnings.append("live_output_unconfirmed")
        if selection.mode == "simulate" and not self._outputs_confirmed_off(selection.planning_model):
            warnings.append("simulated_output_unconfirmed")
        return warnings

    def begin_shutdown(self) -> None:
        self.closing = True
        if self.active and self.active.cancellable:
            self.cancel(self.active)

    async def close(self) -> None:
        self.begin_shutdown()
        if self.task:
            await asyncio.shield(self.task)
