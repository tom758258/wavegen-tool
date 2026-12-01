"""Single foreground slot and bounded browser job snapshots."""

from __future__ import annotations

import asyncio
import math
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from threading import Event
from uuid import uuid4

from wavegen_tool_core.capabilities import capabilities_for_model_id
from wavegen_tool_core.errors import WavegenError
from wavegen_tool_webui.device import (
    Action,
    Context,
    Device,
    JobArguments,
    Outcome,
    OutputSettings,
    Selection,
    public_error,
    selected_channel,
)

TERMINAL = frozenset({"finished", "failed", "cancelled"})
EVENT_NAMES = {"queued": "accepted", "running": "started"}
IDENTITY_ERRORS = frozenset({"unsupported_instrument", "malformed_idn", "idn_query_error"})


class Rejected(Exception):
    def __init__(self, code: str, status: int = 409):
        self.code = code
        self.status = status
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

    @property
    def cancellable(self) -> bool:
        return self.status == "queued" or (
            self.status == "running" and self.action == "read-status"
        )

    def snapshot(self) -> dict:
        selection = self.context.selection
        model_id = (self.context.detected_model if selection.mode == "live"
                    else selection.planning_model)
        if self.action == "scan":
            model_id = None
        elif self.action == "identify":
            model_id = (self.result or {}).get("model_id")
        return {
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

    def __init__(self, device: Device):
        self.device = device
        self.context = Context()
        self.readback: dict = {}
        # Last known carrier per channel for comparison, not a readback source.
        self._observed_carriers: dict[str, str] = {}
        self.recent: dict[str, Job] = {}
        self.active: Job | None = None
        self.task: asyncio.Task | None = None
        self.closing = False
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
        if selection.mode == "dry-run" and action not in {"configure-sine", "dual-channel-status"}:
            raise Rejected("readback_unavailable", 400)
        if selection.mode == "live" and action != "scan":
            if not selection.resource:
                raise Rejected("live_resource_required", 400)
            requires_write = action in {"configure-sine", "trigger"} or (
                action == "output" and arguments.enabled
            )
            if requires_write and not context.authorized:
                raise Rejected("live_write_not_authorized", 403)
            if action != "identify" and not context.detected_model:
                raise Rejected("identify_required", 409)
            if action == "dual-channel-status":
                raise Rejected("operation_not_admitted", 400)
        if action == "output" and isinstance(arguments, OutputSettings):
            if arguments.enabled and not arguments.confirm_output:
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
        if job.stop.is_set():
            outcome = Outcome(cancelled=True)
        else:
            job.publish("running")
            try:
                outcome = await asyncio.to_thread(
                    self.device.execute, job.action, job.context, job.arguments, job.stop
                )
            except WavegenError as exc:
                outcome = Outcome(error=public_error(
                    exc, channel=selected_channel(job.arguments),
                ))
            except Exception:
                outcome = Outcome(error={"code": "internal_error"})

        self.update_readback(job, outcome)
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

    def update_readback(self, job: Job, outcome: Outcome) -> None:
        readback = outcome.readback or {}
        # Queued cancellation (or a read stopped before its first source)
        # has neither executed a write nor observed a new instrument state.
        if outcome.cancelled and not readback and outcome.error is None:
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

        def stale(source: str) -> None:
            previous = self.readback.get(source)
            if previous and "data" in previous:
                self.readback[source] = {**previous, "state": "stale"}

        def observe_carrier(channel: str, data: dict) -> tuple[bool, bool]:
            # A stale Basic snapshot may predate a newer topology observation.
            # Compare with the last observed carrier, regardless of source.
            previous = self._observed_carriers.get(channel)
            current = data.get("function")
            if current is None:
                return False, False
            if current in {"SIN", "SINE", "SINUSOID"}:
                current = "SIN"
            self._observed_carriers[channel] = current
            return previous is not None, previous is not None and previous != current

        def contradicts(basic: dict, topology: dict) -> bool:
            if any(
                basic.get(field) is not None and topology.get(field) is not None
                and basic[field] != topology[field]
                for field in (
                    "function", "output_state", "frequency_hz", "offset_v", "load",
                    "amplitude_unit",
                )
            ):
                return True
            amplitude = basic.get("amplitude")
            amplitude_vpp = topology.get("amplitude_vpp")
            return (
                basic.get("amplitude_unit") == topology.get("amplitude_unit") == "VPP"
                and amplitude is not None and amplitude_vpp is not None
                and not math.isclose(amplitude, amplitude_vpp, abs_tol=1e-12)
            )

        channel = selected_channel(job.arguments)
        if channel is not None and job.context.selection.mode != "dry-run":
            if job.action in {"configure-sine", "output"}:
                stale("topology")
                if outcome.error:
                    stale(f"{channel}:basic")
                    if job.action == "configure-sine":
                        stale(f"{channel}:advanced")
                if (
                    job.action == "configure-sine"
                    and (outcome.result or {}).get("executed") is True
                    and readback.get(f"{channel}:basic", {}).get("state") != "available"
                ):
                    # A successful Sine write precedes its Advanced refresh.
                    # Use applied carrier evidence only for comparisons when
                    # Basic could not be read; never synthesize a Basic result.
                    self._observed_carriers[str(channel)] = "SIN"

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
                topology = self.readback.get("topology", {}).get("data", {})
                topology_channel = topology.get("channel_status", {}).get(prefix, {})
                if contradicts(data, topology_channel) or (
                    previous.get("state") == "available" and previous["data"] != data
                ):
                    stale("topology")
            elif previous.get("data", {}).get("advanced_mode") != data.get("advanced_mode"):
                stale(f"{prefix}:basic")
                stale("topology")

        for source, entry in readback.items():
            entry = {**entry, "context_revision": self.context.revision}
            if entry["state"] == "available":
                entry["last_success_revision"] = self.context.revision
            previous = self.readback.get(source, {})
            if entry["state"] == "error" and "data" in previous:
                entry = {**previous, **entry, "state": "stale"}
            self.readback[source] = entry

        # Topology is a later observation of the shared channel fields. It
        # can contradict even a Basic/Advanced source obtained in this batch.
        # Repeated agreement with the latest carrier cannot re-invalidate an
        # Advanced read merely because an older Basic snapshot remains stale.
        topology = readback.get("topology", {})
        if topology.get("state") == "available":
            for channel, data in topology["data"]["channel_status"].items():
                basic = f"{channel}:basic"
                previous = self.readback.get(basic, {}).get("data", {})
                _, changed = observe_carrier(channel, data)
                if contradicts(previous, data):
                    stale(basic)
                if changed:
                    stale(f"{channel}:advanced")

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
            if job.status != "finished" and not (
                job.result.get("executed") is True or job.action == "identify"
            ):
                continue
            if job.action == "read-status" and job.result.get("ok") is not True:
                continue
            channel = selected_channel(job.arguments)
            key = f"{job.action}:{channel}" if channel is not None else job.action
            latest.setdefault(key, job.job_id)
        return latest

    def begin_shutdown(self) -> None:
        self.closing = True
        if self.active and self.active.cancellable:
            self.cancel(self.active)

    async def close(self) -> None:
        self.begin_shutdown()
        if self.task:
            await asyncio.shield(self.task)
