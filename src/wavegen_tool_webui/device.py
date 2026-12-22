"""Translate foreground WebUI requests to public Core operations."""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
import re
from threading import Event
from typing import Callable, Literal

from wavegen_tool_core import (
    CANONICAL_MODEL_ID,
    Simulated33521BState,
    configure_sine,
    dry_run_sine,
    identify_instrument,
    list_resources,
    query_advanced_mode,
    query_waveform_settings,
    query_output_settings,
    query_sync_settings,
    set_sync_output,
    query_status,
    read_error_queue,
    run_dual_channel,
    run_arbitrary,
    send_bus_trigger,
    set_output,
)
from wavegen_tool_core.action_arguments import settings_capability_metadata
from wavegen_tool_core.arbitrary import ARBITRARY_COMMANDS
from wavegen_tool_core.backends import (
    normalize_backend, product_live_model_backend_supported, validate_backend_transport,
)
from wavegen_tool_core.capabilities import capabilities_for_model_id
from wavegen_tool_core.dual_channel import is_dual_action, uses_other_channel_modulation
from wavegen_tool_core.errors import (
    ProductLiveFeatureError, SoftwareSequenceCancelled, StatusQueryError,
    UnsupportedConnectionScopeError, WaveformParameterError, WaveformVerificationError, WavegenError,
)
from wavegen_tool_core.software_sequence import (
    SOFTWARE_SEQUENCE_ACTIONS, SoftwareSequenceError, WorkflowProgress, run_software_sequence,
)
from wavegen_tool_core.basic_workflows import run_basic_workflow
from wavegen_tool_core.identity import (
    InstrumentIdentity,
    model_info_for_model_id,
    product_live_model_supported,
    registered_model_ids,
)
from wavegen_tool_core.simulator import SimulatedResourceManagerFactory
from wavegen_tool_core.transport import TCPIP_TRANSPORT, USB_TRANSPORT
from wavegen_tool_core.visa import observe_main_outputs

from wavegen_tool_webui.settings import (
    SETTINGS_ACTIONS, WAVEFORM_ACTIONS, SettingsArguments, configure, joint_action,
    other_channel_source,
)

from wavegen_tool_webui.workflows import WorkflowArguments, safe_workflow_result

Mode = Literal["live", "simulate", "dry-run"]
Backend = Literal["system", "@py"]
Action = Literal[
    "scan", "identify", "system-information-snapshot", "read-status", "configure-sine", "status",
    "readback-advanced", "output", "trigger", "read-errors", "dual-channel-status",
    "configure-square", "configure-ramp", "configure-triangle", "configure-pulse",
    "configure-dc", "configure-noise", "configure-prbs",
    "configure-sine-sweep", "configure-square-sweep", "configure-ramp-sweep",
    "configure-triangle-sweep", "configure-sine-list-sweep", "configure-square-list-sweep",
    "configure-ramp-list-sweep", "configure-triangle-list-sweep",
    "configure-output", "configure-sync", "sync-output",
    "readback-waveform", "readback-output", "readback-sync", "read-settings",
    "phase-sync", "configure-frequency-coupling", "update-coupled-frequency",
    "configure-voltage-coupling", "update-coupled-voltage", "configure-tracking",
    "configure-tracked-waveform", "configure-combine",
    "upload-arbitrary", "configure-arbitrary", "list-arbitrary-memory",
    "clear-arbitrary-memory", "configure-arbitrary-sequence",
    "apply-quick-output-preset", "run-timed-output", "run-output-cycle",
    "run-amplitude-ramp", "run-frequency-step", "run-waveform-sequence", "run-software-sequence",
]


@dataclass(frozen=True)
class Selection:
    mode: Mode = "live"
    resource: str = ""
    backend: Backend = "system"
    expected_model: str | None = None
    planning_model: str = CANONICAL_MODEL_ID


@dataclass(frozen=True)
class Context:
    selection: Selection = Selection()
    revision: int = 0
    detected_model: str | None = None
    authorized: bool = False
    needs_reauthorization: bool = False

    def select(self, selection: Selection) -> Context:
        # Disabled controls cannot create a new authorization context.
        previous = self.selection
        if selection.mode == "live":
            selection = replace(selection, planning_model=previous.planning_model)
        else:
            selection = replace(
                selection, resource=previous.resource, backend=previous.backend,
                expected_model=previous.expected_model,
            )
        if selection == previous:
            return self
        backend_changed = selection.backend != self.selection.backend
        locked = self.needs_reauthorization or backend_changed
        return Context(
            selection=selection,
            revision=self.revision + 1,
            authorized=selection.mode == "live" and bool(selection.resource) and not locked,
            needs_reauthorization=locked,
        )

    def identify(self, model: str | None) -> Context:
        if model == self.detected_model:
            return self
        return replace(
            self,
            revision=self.revision + 1,
            detected_model=model,
            authorized=bool(model) and not self.needs_reauthorization,
        )


@dataclass(frozen=True)
class SineSettings:
    frequency_hz: float
    amplitude_vpp: float
    offset_v: float = 0
    phase_deg: float = 0
    load: float | Literal["high-z"] = 50
    channel: int = 1


@dataclass(frozen=True)
class ChannelSettings:
    channel: int


@dataclass(frozen=True)
class OutputSettings(ChannelSettings):
    enabled: bool
    confirm_output: bool = False


@dataclass(frozen=True)
class ErrorSettings:
    max_reads: int = 20


JobArguments = SineSettings | ChannelSettings | OutputSettings | ErrorSettings | SettingsArguments | WorkflowArguments | None


def selected_channel(arguments: JobArguments) -> int | None:
    return arguments.channel if isinstance(arguments, (SineSettings, ChannelSettings, SettingsArguments, WorkflowArguments)) else None


@dataclass
class Outcome:
    result: dict | None = None
    error: dict | None = None
    readback: dict | None = None
    detected_model: str | None = None
    cancelled: bool = False
    scan_resources: list[dict] | None = None
    preflight_rejected: bool = False
    # None retains conservative invalidation for an unclassified failure.
    workflow_invalidations: set[str] | None = None
    # Private workflow classification; None retains the ordinary Core error
    # handling. Public cleanup_failed still describes every cleanup failure.
    session_cleanup_unconfirmed: bool | None = None
    # Actual Core workflow targets and cleanup verification, independently of
    # bounded/redacted summaries and of the later refresh. Never publish these.
    workflow_output_observations: tuple[tuple[str | None, str | None, int | None, str | None], ...] = field(
        default=(), repr=False,
    )
    # Private per-operation evidence. Never place this in result/readback.
    output_observations: tuple[tuple[str | None, str | None, int | None, str | None], ...] = field(
        default=(), repr=False,
    )


_output_observations: ContextVar[list[tuple[str | None, str | None, int | None, str | None]] | None] = (
    ContextVar("output_observations", default=None)
)


def capture_output_observations(operation, *args) -> Outcome:
    """Collect existing Core identity evidence inside one foreground worker."""
    observations: list[tuple[str | None, str | None, int | None, str | None]] = []
    action, context, arguments, *_ = args

    def observe(identity: InstrumentIdentity, channel: int, state: str | None) -> None:
        observations.append((identity.canonical_model_id, identity.serial, channel, state))

    token = _output_observations.set(observations)
    try:
        try:
            # Core scopes step observations to the workflow's bounded collector.
            # This outer collector resumes for the subsequent readback refresh.
            if context.selection.mode == "live":
                with observe_main_outputs(observe):
                    outcome = operation(*args)
            else:
                outcome = operation(*args)
        except WavegenError as exc:
            channel = selected_channel(arguments)
            preflight = isinstance(exc, ProductLiveFeatureError)
            if not preflight:
                # Direct failures may still carry the actual Core identity.
                # Preserve it before public_error removes private fields.
                # A joint waveform guard observes each actual output. A generic
                # failure on the requested channel would overwrite its verified
                # OFF when only the peer failed.
                related = action in {"output", "configure-output", "status"} or (
                    action in WAVEFORM_ACTIONS and not observations
                )
                record_output_failure(exc, channel=channel if related else None,
                                      output_related=related or action == "identify")
            outcome = Outcome(error=public_error(exc, channel=channel),
                              preflight_rejected=preflight)
        outcome.output_observations = tuple(observations)
        return outcome
    finally:
        _output_observations.reset(token)


def record_output_observation(result, *, readback: bool = False, identify: bool = False) -> None:
    observations = _output_observations.get()
    identity = getattr(result, "identity", None)
    model = getattr(identity, "canonical_model_id", None)
    serial = getattr(identity, "serial", None)
    state = getattr(result, "output_state", None)
    channel = getattr(result, "channel", None)
    if observations is None or not model or not serial:
        return
    if identify:
        observations.append((model, serial, None, None))
    elif type(channel) is int and state in {"on", "off", "unknown"}:
        # A write identifies the actual device it reached, but only fresh
        # readback can discharge that device's previously unresolved risk.
        observations.append((model, serial, channel, state if readback or state != "off" else None))
    else:
        observations.append((model, serial, None, "seen"))


def record_output_failure(exc: WavegenError, *, channel: int | None,
                          output_related: bool) -> None:
    observations = _output_observations.get()
    if observations is None:
        return
    identity = exc.identity
    if identity is not None:
        observations.append((identity.canonical_model_id, identity.serial,
                             channel if output_related else None,
                             None if output_related else "seen"))
    elif not isinstance(exc, (ProductLiveFeatureError, WaveformParameterError)) and (
        output_related or exc.code in {"unsupported_instrument", "malformed_idn", "idn_query_error"}
    ):
        observations.append((None, None, channel, None))


def models() -> list[dict]:
    # Offline presentation metadata: reuse Core admission, without opening VISA.
    connections = {}
    for name in ("system", "@py"):
        transports = []
        for transport in (USB_TRANSPORT, TCPIP_TRANSPORT):
            try:
                validate_backend_transport(normalize_backend(name), transport)
            except UnsupportedConnectionScopeError:
                continue
            transports.append(transport)
        connections[name] = transports

    def product_live_connections(model_id: str) -> dict[str, list[str]]:
        # Core owns model/backend admission (e.g. 33512B over @py is
        # contributor-validation only); transport scope comes from
        # validate_backend_transport above.
        return {
            name: (
                list(transports)
                if product_live_model_backend_supported(model_id, name) else []
            )
            for name, transports in connections.items()
        }

    return [
        {
            **asdict(model_info_for_model_id(model_id)),
            "capabilities": asdict(capabilities_for_model_id(model_id)),
            "settings_metadata": settings_capability_metadata(model_id),
            "software_sequence_actions": sorted(SOFTWARE_SEQUENCE_ACTIONS),
            "product_live": product_live_model_supported(model_id),
            "product_live_connections": product_live_connections(model_id),
        }
        for model_id in registered_model_ids()
    ]


_INDEPENDENT_REASONS = {
    "independent_frequency", "independent_voltage", "independent_tracking",
    "independent_combine", "independent_modulation",
}
_PUBLIC_GUARD_REASONS = _INDEPENDENT_REASONS | {"joint_outputs_off", "workflow_output_off"}


def public_error_reason(exc: WavegenError) -> str | None:
    """Project known Core rejection reasons without publishing exception text.

    This is diagnostic presentation only. Unknown or changed messages retain
    the original structured error code; no validation decision is made here.
    """
    if (isinstance(exc, WaveformVerificationError)
            and exc.internal_reason in _PUBLIC_GUARD_REASONS):
        return exc.internal_reason
    if exc.code in {"visa_write_error", "interrupted"} and exc.internal_reason == "output_limits_unconfirmed":
        return exc.internal_reason
    if isinstance(exc, WaveformParameterError) and exc.internal_reason in {"output_limits_pair", "output_load_limits"}:
        return exc.internal_reason
    if exc.code == "unsupported_instrument" and re.fullmatch(
        r"(?:(?:Dual channel operations|Arbitrary operations) are|"
        r"(?:Amplitude Ramp|Other channel modulation|Trigger Delay|Nonzero Burst start phase|"
        r"Non-sine modulation shapes|External trigger for ordinary sweeps) is)"
        r" outside Product Live feature scope\.",
        str(exc),
    ):
        return "product_live_feature"
    if exc.code not in {"waveform_parameter_error", "waveform_verification_error"}:
        return None
    name = r"[A-Za-z][A-Za-z0-9_]{0,11}"
    reasons = (
        (r"Arbitrary CSV exceeds the 16 MSa input limit\.", "csv_count"),
        (r"Arbitrary CSV requires at least 8 samples\.", "csv_count"),
        (r"Selected output must be OFF for this Arbitrary operation\.", "arbitrary_output_off"),
        (r"Arbitrary upload requires \d+ allocated points but only \d+ are available\.",
         "arbitrary_capacity"),
        (r"Arbitrary sample rate coupling must be confirmed off before configuring playback\.",
         "arbitrary_rate_coupling"),
        (r"Arbitrary CSV row \d+ is too long\.", "csv_row_length"),
        (r"Arbitrary CSV row \d+ must contain one finite number\.", "csv_number"),
        (r"Arbitrary CSV row \d+ must be within \[-1, 1\]\.", "csv_range"),
        (r"Could not read a valid UTF-8 arbitrary CSV file\.", "csv_format"),
        (r"Arbitrary name " + name + r" already exists\. Explicitly clear volatile memory before reusing it\.",
         "arbitrary_duplicate"),
        (r"Arbitrary name " + name + r" conflicts with a catalog entry of unconfirmed built-in origin\.",
         "arbitrary_origin"),
        (r"Arbitrary memory contains ambiguous matches for " + name + r"\.", "arbitrary_ambiguous"),
        (r"The named Arbitrary waveform is missing from the selected channel\.", "arbitrary_missing"),
        (r"Sequence waveform " + name + r" is missing from the selected channel\.", "arbitrary_missing"),
        (r"Sequence waveform " + name + r" has too few samples\.", "arbitrary_short_segment"),
        (r"All affected main outputs must be confirmed OFF\.", "joint_outputs_off"),
        (r"Channel \d+ output must be confirmed OFF\.", "workflow_output_off"),
        (r"Unsupported channel\.", "workflow_channel"),
        (r"(?:This operation|Other channel modulation) requires a two-channel model\.", "workflow_two_channel"),
        (r"Keysight [A-Za-z0-9-]+ does not support standard Arbitrary operations\.", "arbitrary_unsupported"),
        (r"Arbitrary sample rate exceeds [A-Za-z0-9-]+'s \d+(?:\.\d+)?(?:e[+-]?\d+)? Sa/s limit\.",
         "arbitrary_sample_rate_limit"),
        (r"Sine frequency must be between 0\.000001 Hz and \d+(?:\.\d+)?(?:e[+-]?\d+)? Hz\.",
         "sine_frequency_range"),
        (r"(?:Square|Pulse) frequency must be between 0\.000001 Hz and \d+(?:\.\d+)?(?:e[+-]?\d+)? Hz\.",
         "carrier_frequency_range"),
        (r"Noise bandwidth must be between 0\.001 Hz and \d+(?:\.\d+)?(?:e[+-]?\d+)? Hz\.",
         "noise_bandwidth_range"),
        (r"(?:Sine|Square) sweep (?:start|stop) frequency must be between 0\.000001 Hz and \d+(?:\.\d+)?(?:e[+-]?\d+)? Hz\.",
         "sweep_frequency_range"),
        (r"(?:Sine|Square) List Sweep frequencies must be between 0\.000001 Hz and \d+(?:\.\d+)?(?:e[+-]?\d+)? Hz\.",
         "list_frequency_range"),
        (r"(?:Ramp|Triangle)(?: sweep (?:start|stop))? frequency must be between 0\.000001 Hz and 200000 Hz\.",
         "ramp_triangle_frequency_range"),
        (r"(?:Ramp|Triangle) List Sweep frequencies must be between 0\.000001 Hz and 200000 Hz\.",
         "ramp_triangle_frequency_range"),
        (r"(?:AM|FM|PM|PWM|Sum) modulation frequency must be between 0\.000001 Hz and \d+(?:\.\d+)?(?:e[+-]?\d+)? Hz\.",
         "modulation_frequency_range"),
        (r"FSK hop frequency must be between 0\.000001 Hz and \d+(?:\.\d+)?(?:e[+-]?\d+)? Hz\.",
         "fsk_hop_frequency_range"),
        (r"FM deviation must be at least 0\.000001 Hz and no more than the minimum of "
         r"15000000 Hz, the carrier frequency, and the selected function maximum plus "
         r"100000 Hz minus the carrier frequency\.", "fm_deviation_range"),
        (r"Amplitude Ramp total dwell may not exceed 600 seconds\.", "workflow_ramp_dwell"),
        (r"The stepped range may contain at most 124 points\.", "workflow_ramp_points"),
        (r"The stepped range may contain at most 128 points\.", "workflow_frequency_points"),
        (r"Software sequence loop_count must be an integer from 1 to 10000\.", "workflow_loops"),
        (r"Software sequence exceeds 1000000 total step executions\.", "workflow_units"),
        (r"Arbitrary creation requires loop_count=1\.", "workflow_creation_loop"),
        (r"Software sequence creates the same Arbitrary name twice on one channel\.", "workflow_duplicate_name"),
        (r"Software sequence must contain 1 to 250 steps\.", "workflow_steps"),
        (r"Software sequence step \d+ has an unsupported action\.", "workflow_step_action"),
        (r"Missing required argument field\(s\) for [a-z-]+: .+\.", "workflow_step_arguments"),
        (r"waveforms must be a list of 1 to 62 timed waveforms\.", "workflow_waveforms"),
        (r"Each entry requires waveform and duration_s\.", "workflow_waveform_entry"),
        (r"duration_s must be (?:positive|a finite number)\.", "workflow_duration"),
        (r"wait seconds must be non-negative and within the host timer range\.", "workflow_wait"),
        (r"The step is too small to represent distinct points\.", "workflow_step_size"),
        (r"Disable tracking or existing frequency coupling first\.", "frequency_coupling_conflict"),
        (r"Frequency coupling must be active without tracking\.", "frequency_coupling_required"),
        (r"Voltage coupling must be active without tracking\.", "voltage_coupling_required"),
        (r"Disable tracking first\.", "tracking_conflict"),
        (r"Explicitly disable conflicting coupling and combine first\.", "topology_conflict"),
        (r"Tracking and another combine receiver must be OFF\.", "combine_conflict"),
        (r"Tracking must be active without conflicting coupling\.", "tracking_required"),
        (r"Tracking cannot (?:copy|use) other-channel modulation\.", "tracking_modulation_conflict"),
        (r"Sync output must be OFF before changing its source by tracking\.", "tracking_sync_off"),
        (r"Tracking requires only the default built-in waveform in volatile memory\.", "tracking_memory"),
        (r"Tracking Arbitrary is outside the supported scope\.", "tracking_memory"),
        (r"Inconsistent or conflicting dual channel topology\.", "topology_unknown"),
        (r"Conflicting other-channel modulation routes\.", "topology_unknown"),
        (r"Independent channel operation rejected: frequency coupling is active\.", "independent_frequency"),
        (r"Independent channel operation rejected: voltage coupling is active\.", "independent_voltage"),
        (r"Independent channel operation rejected: channel tracking is active\.", "independent_tracking"),
        (r"Independent channel operation rejected: combine is active or unknown\.", "independent_combine"),
        (r"Independent channel operation rejected: (?:other-channel modulation is active|unknown modulation source)\.",
         "independent_modulation"),
        (r"Frequency coupling updates require CW frequency mode\.", "coupled_frequency_cw"),
        (r"Frequency exceeds Channel [12] limits\.", "coupled_frequency_limit"),
        (r"Voltage exceeds Channel [12] (?:output rating|programmed limits)\.", "joint_voltage_limit"),
        (r"DC cannot be combined\.", "combine_dc"),
        (r"Coupled amplitude update requires two non-DC waveforms\.", "coupled_voltage_dc"),
        (r"Mixed DC/non-DC voltage coupling cannot verify equal amplitudes\.", "coupled_voltage_dc"),
    )
    return next((reason for pattern, reason in reasons if re.fullmatch(pattern, str(exc))), None)


def public_error(
    exc: WavegenError, *, channel: int | None = None, stage: str = "operation"
) -> dict:
    # Preserve only safe structured evidence, not raw exception or identity text.
    reason = public_error_reason(exc) if stage == "operation" else None
    return {
        "code": exc.code,
        **({"reason": reason} if reason else {}),
        "cleanup_failed": bool(exc.cleanup_errors) or exc.code == "visa_cleanup_error",
        "stage": stage,
        "channel": channel,
        "output_state": exc.output_state if exc.output_state in ("on", "off", "unknown") else None,
    }


def _before_workflow_execution(exc: SoftwareSequenceError) -> bool:
    # Session teardown failures are independent of step execution and output cleanup.
    details = exc.details
    counts = (details.get("completed_step_executions"), details.get("completed_loops"))
    return (
        "cleanup" in details and details["cleanup"] is None
        and exc.cause.output_state is None and not details.get("executed") and not details.get("results")
        and all(type(count) is int and count == 0 for count in counts)
    )


def _initial_off_failure_channel(
    exc: SoftwareSequenceError, action: Action, arguments: WorkflowArguments,
) -> int | None:
    """Check the Core guard scope separately from the summary including read-only steps."""
    cause = exc.cause
    channel = cause.affected_channel
    guarded = getattr(exc, "preflight_channels", None)
    summary = exc.details.get("channels")
    if (cause.preflight_action != action or exc.details.get("action") != action
            or type(channel) is not int
            or type(guarded) is not frozenset or any(type(ch) is not int for ch in guarded)
            or channel not in guarded
            or type(summary) is not list or any(type(ch) is not int for ch in summary)
            or not guarded.issubset(summary) or not set(summary).issubset(arguments.affected_channels)
            or guarded != arguments.guarded_channels):
        return None
    if (isinstance(cause, WaveformVerificationError)
            and cause.internal_reason == "workflow_output_off"):
        return channel
    if isinstance(cause, StatusQueryError) and cause.internal_reason == "workflow_output_query":
        return channel
    return None


def workflow_session_cleanup_unconfirmed(exc: SoftwareSequenceError) -> bool:
    """Distinguish Core's output-cleanup aggregate from session cleanup."""
    errors = (exc.details.get("cleanup") or {}).get("errors", ())
    # Core attaches session/manager cleanup failures to the primary error
    # or to an individual cleanup error. Unknown cleanup codes fail closed.
    if exc.cleanup_errors or any(
        entry.get("cleanup_errors") or entry.get("code") not in {
            "status_query_error", "waveform_verification_error", "visa_write_error",
        }
        for entry in errors
    ):
        return True
    # Core uses visa_cleanup_error as an aggregate when only the final
    # output cleanup failed. A failed execution step or preflight with
    # that code is not the aggregate and must remain unconfirmed.
    return exc.cause.code == "visa_cleanup_error" and (
        not errors or "failed_step" in exc.details
    )


def public_result(value) -> dict:
    fields = value if isinstance(value, dict) else asdict(value)
    return {key: field for key, field in fields.items() if key not in {"resource", "identity"}}


def read_source(query, *, channel: int | None = None, output_related: bool = False,
                workflow_refresh: bool = False) -> dict:
    stamp = datetime.now(timezone.utc).isoformat()
    observations = _output_observations.get() if workflow_refresh else None
    before = len(observations) if observations is not None else 0
    try:
        result = query()
        record_output_observation(result, readback=True)
        data = public_result(result)
    except WavegenError as exc:
        # A later field failure does not contradict this session's actual
        # output read. Keep the fallback when no such evidence was obtained.
        if observations is None or len(observations) == before:
            record_output_failure(exc, channel=channel, output_related=output_related)
        return {
            "state": "error",
            "error": public_error(exc, channel=channel, stage="readback"),
            "attempted_at": stamp,
        }
    return {
        "state": "available",
        "data": data,
        "last_success_at": datetime.now(timezone.utc).isoformat(),
        "attempted_at": stamp,
    }


def read_status(
    connection: dict, model: str, stop: Event | None = None, *,
    topology: bool = False, channel: int | None = None, basic_only: bool = False,
) -> tuple[dict, bool]:
    capabilities = capabilities_for_model_id(model)
    sources = {}
    channels = (channel,) if channel is not None else range(1, capabilities.channel_count + 1)
    queries = (("basic", query_status),) if basic_only else (
        ("basic", query_status), ("advanced", query_advanced_mode),
    )
    for selected in channels:
        for name, query in queries:
            if stop is not None and stop.is_set():
                return sources, True
            sources[f"{selected}:{name}"] = read_source(
                lambda: query(channel=selected, **connection), channel=selected,
                output_related=name == "basic",
            )
    if topology and capabilities.channel_count == 2:
        if stop is not None and stop.is_set():
            return sources, True
        sources["topology"] = read_source(
            lambda: run_dual_channel("dual-channel-status", {}, **connection),
        )
    return sources, False


def refresh_details(sources: dict, *, cancelled: bool = False) -> dict:
    return {
        "complete": not cancelled and bool(sources),
        "ok": not cancelled and bool(sources) and all(
            entry["state"] == "available" for entry in sources.values()
        ),
        "sources": sources,
    }


def readback_cleanup_error(sources: dict) -> dict | None:
    return next(
        (entry["error"] for entry in sources.values() if entry.get("error", {}).get("cleanup_failed")),
        None,
    )


class Device:
    """Own simulator factories for the lifetime of this host."""

    def __init__(self, live_factory=None):
        self.live_factory = live_factory
        self.simulators: dict[str, SimulatedResourceManagerFactory] = {}
        # Compact upload provenance lives as long as the simulator segment.
        # Successful distinct uploads consume finite simulator memory; Clear
        # releases the scope. Independently bound expensive preview arrays.
        self.segment_provenance: dict[tuple[str, int, str], dict] = {}
        self.segment_previews: dict[tuple[str, int, str], dict] = {}

    def connection(self, context: Context) -> dict:
        selection = context.selection
        if selection.mode == "live":
            return {
                "resource": selection.resource,
                "backend": selection.backend,
                "expected_model_id": context.detected_model or selection.expected_model,
                "resource_manager_factory": self.live_factory,
            }
        model = selection.planning_model
        if model not in self.simulators:
            self.simulators[model] = SimulatedResourceManagerFactory(
                Simulated33521BState(model_id=model)
            )
        factory = self.simulators[model]
        return {
            "resource": factory.resource_name,
            "expected_model_id": model,
            "resource_manager_factory": factory,
        }

    def execute(
        self, action: Action, context: Context, arguments: JobArguments, stop: Event
    ) -> Outcome:
        selection = context.selection
        if action == "scan":
            result = list_resources(
                selection.backend, live_only=True, resource_manager_factory=self.live_factory
            )
            return Outcome(
                result={"resource_count": len(result.resources)},
                scan_resources=[asdict(entry) for entry in result.resources],
            )

        if action == "identify":
            connection = self.connection(context)
            connection["expected_model_id"] = selection.expected_model
            result = identify_instrument(**connection)
            record_output_observation(result, identify=True)
            model = result.identity.canonical_model_id
            connection["expected_model_id"] = model
            readback, _ = read_status(connection, model, topology=True)
            return Outcome(
                result={"model_id": model, "refresh": refresh_details(readback)},
                readback=readback,
                detected_model=model,
                error=readback_cleanup_error(readback),
            )

        if action in ARBITRARY_COMMANDS:
            return self.execute_arbitrary(action, context, arguments)

        if joint_action(action, arguments):
            return self.execute_joint(action, context, arguments.values)

        if isinstance(arguments, SettingsArguments) and action in SETTINGS_ACTIONS:
            return self.execute_settings(action, context, arguments.values, stop)

        if selection.mode == "dry-run":
            if action == "configure-sine":
                planned = dry_run_sine(selection.planning_model, **asdict(arguments))
            elif action == "dual-channel-status":
                planned = run_dual_channel(action, {}, model=selection.planning_model)
            else:
                raise ValueError("Action has no dry-run planner")
            return Outcome(result=public_result(planned))

        connection = self.connection(context)
        model = connection["expected_model_id"]
        if action == "system-information-snapshot":
            # Observe identity without starting a new identification generation
            # or refreshing unrelated channel settings.
            result = identify_instrument(**connection)
            record_output_observation(result)
            model = result.identity.canonical_model_id
            caps = capabilities_for_model_id(model)
            return Outcome(result={
                "model_id": model,
                "channel_count": caps.channel_count,
                **({"transport": result.transport} if selection.mode == "live" else {}),
            })

        if action == "read-status":
            readback, cancelled = read_status(connection, model, stop, topology=True)
            result = refresh_details(readback, cancelled=cancelled)
            errors = [entry["error"] for entry in readback.values() if entry["state"] == "error"]
            cleanup_error = readback_cleanup_error(readback)
            failed = errors and len(errors) == len(readback)
            return Outcome(
                result=result,
                error=cleanup_error or ({"code": "readback_failed"} if failed else None),
                readback=readback,
                cancelled=cancelled,
            )

        if action in {"status", "readback-advanced", "dual-channel-status"}:
            if action == "dual-channel-status":
                key = "topology"
                entry = read_source(lambda: run_dual_channel(action, {}, **connection))
            else:
                channel = arguments.channel
                name, query = (
                    ("basic", query_status) if action == "status"
                    else ("advanced", query_advanced_mode)
                )
                key = f"{channel}:{name}"
                entry = read_source(lambda: query(channel=channel, **connection), channel=channel,
                                    output_related=name == "basic")
            return Outcome(
                result=entry.get("data"),
                error=entry.get("error"),
                readback={key: entry},
            )

        if action == "read-errors":
            result = read_error_queue(**connection, max_reads=arguments.max_reads)
            record_output_observation(result)
            # Instrument-provided text may contain private command or identity data.
            # Keep diagnostic codes and bounded drain evidence in generic job results.
            data = public_result(result)
            data["errors"] = [{"code": entry.code} for entry in result.errors]
            data["has_errors"] = bool(result.errors)
            return Outcome(result=data)

        if action == "trigger":
            triggered = send_bus_trigger(**connection)
            record_output_observation(triggered)
            return Outcome(result={**public_result(triggered), "executed": True})

        if action == "output":
            configured = set_output(
                **connection, channel=arguments.channel,
                state="on" if arguments.enabled else "off",
            )
        elif action == "configure-sine":
            configured = configure_sine(**connection, **asdict(arguments))
        else:
            raise ValueError("Unsupported action")
        record_output_observation(configured)
        readback, _ = read_status(
            connection, model, channel=arguments.channel, basic_only=action == "output",
        )
        if action == "configure-sine":
            readback[f"{arguments.channel}:waveform"] = read_source(
                lambda: query_waveform_settings(channel=arguments.channel, **connection),
                channel=arguments.channel,
            )
        return Outcome(
            result={
                **public_result(configured),
                "executed": True,
                "refresh": refresh_details(readback),
            },
            readback=readback,
            error=readback_cleanup_error(readback),
        )

    def execute_workflow(
        self, action: Action, context: Context, arguments: WorkflowArguments, stop: Event,
        progress: Callable[[WorkflowProgress], None],
    ) -> Outcome:
        selection = context.selection
        options = ({"model": selection.planning_model} if selection.mode == "dry-run"
                   else self.connection(context))
        private = (selection.resource, *(str(path) for path in arguments.file_paths))
        error = None
        cancelled = False
        read_failure = None
        initial_off_channel = None
        session_cleanup_unconfirmed = None
        # Coalesce the latest evidence per actual identity and channel. Do not
        # grow this with the number of loop iterations or expose it to clients.
        workflow_outputs: dict[tuple[str | None, str | None, int | None], str | None] = {}

        def observe_output(identity: InstrumentIdentity | None, channel: int | None,
                           state: str | None) -> None:
            key = (identity.canonical_model_id, identity.serial, channel) if identity else (None, None, channel)
            workflow_outputs[key] = state

        output_observer = observe_output if selection.mode == "live" else None
        # Collect only verified upload completions, independently of the
        # public result detail cap. Creation steps can execute only once.
        completed_uploads: set[int] = set()
        started_step: int | None = None
        past_preflight = False
        planning_rejected = False

        def observe(checkpoint: WorkflowProgress) -> None:
            nonlocal started_step, past_preflight
            if ((checkpoint.phase, checkpoint.checkpoint) != ("preflight", "started")
                    or checkpoint.completed_step_executions or checkpoint.completed_loops):
                past_preflight = True
            if checkpoint.phase == "execution" and checkpoint.checkpoint == "started":
                started_step = checkpoint.current_step
            if (selection.mode == "simulate" and checkpoint.phase == "execution"
                    and checkpoint.checkpoint == "completed"
                    and checkpoint.current_action == "upload-arbitrary"
                    and checkpoint.current_step is not None):
                completed_uploads.add(checkpoint.current_step)
            progress(checkpoint)

        try:
            if action == "run-software-sequence":
                result = run_software_sequence(
                    arguments.values["document"], **options, cancel_event=stop,
                    progress_callback=observe, output_observer=output_observer,
                )
            else:
                result = run_basic_workflow(
                    action, arguments.values, **options, cancel_event=stop,
                    progress_callback=observe, output_observer=output_observer,
                )
        except SoftwareSequenceError as exc:
            result = dict(exc.details)
            cleanup = result.get("cleanup") or {}
            cleanup_failed = bool(cleanup.get("errors") or exc.cleanup_errors)
            session_cleanup_unconfirmed = workflow_session_cleanup_unconfirmed(exc)
            cancelled = isinstance(exc.cause, SoftwareSequenceCancelled) and not cleanup_failed
            result.update(status="cancelled" if cancelled else "failed",
                          executed=result.get("cleanup") is not None)
            if not cancelled:
                error = public_error(exc.cause, channel=arguments.channel)
                error["cleanup_failed"] = error["cleanup_failed"] or cleanup_failed
            if not isinstance(exc.cause, SoftwareSequenceCancelled):
                read_failure = exc.cause
                if not past_preflight and _before_workflow_execution(exc):
                    if "failed_step" in exc.details:
                        guarded = getattr(exc, "preflight_channels", None)
                        planning_rejected = (
                            type(guarded) is frozenset and not guarded
                            and exc.cause.preflight_action is None
                            and isinstance(exc.details["failed_step"], dict)
                        )
                    elif arguments.writes:
                        initial_off_channel = _initial_off_failure_channel(exc, action, arguments)
        if selection.mode == "simulate":
            staged = {str(item.path): item for item in arguments.staged}
            for index in sorted(completed_uploads):
                step = arguments.sequence.steps[index - 1]
                item = staged.get(step.arguments["path"])
                if item:
                    segment = (selection.planning_model, item.channel, step.arguments["name"])
                    self.segment_provenance[segment] = {
                        field: item.inspection[field] for field in ("source_id", "sample_count")
                    }
                    self.segment_previews[segment] = item.inspection
                    if len(self.segment_previews) > 16:
                        del self.segment_previews[next(iter(self.segment_previews))]
        result = safe_workflow_result(result, private)
        if arguments.channel is not None:
            result["channel"] = arguments.channel
        # Core attaches failed_step to offline step-planning failures, before
        # the instrument preflight. Those do not invalidate a verified identity.
        # A failed actual preflight may contradict cached OFF evidence, even
        # though no step executed. Invalidate affected observations without
        # issuing any additional queries or writes on that rejection path.
        if selection.mode == "dry-run" or result.get("cleanup") is None:
            unchanged = selection.mode == "dry-run" or cancelled or planning_rejected
            invalidations = None
            if not unchanged and read_failure is not None:
                if initial_off_channel in arguments.affected_channels:
                    invalidations = {"topology", *(f"{initial_off_channel}:{kind}" for kind in
                                                   ("basic", "waveform", "output"))}
                elif arguments.writes:
                    # Unknown preflight failures still invalidate potentially
                    # affected settings conservatively, but no memory creation
                    # or playback step has run. Keep untouched catalogs.
                    invalidations = {"topology", *(f"{channel}:{kind}"
                                                   for channel in arguments.affected_channels
                                                   for kind in ("basic", "advanced", "waveform", "output"))}
                    if any(step.action == "configure-tracking" for step in arguments.sequence.steps):
                        invalidations.add("sync")
            return Outcome(result=result, error=error, cancelled=cancelled,
                           preflight_rejected=unchanged, workflow_invalidations=invalidations,
                           session_cleanup_unconfirmed=session_cleanup_unconfirmed,
                           workflow_output_observations=tuple((*key, state) for key, state in workflow_outputs.items()))
        sources = {}
        invalidations: set[str] = set()
        if not (error and error["code"] in {
            "unsupported_instrument", "malformed_idn", "idn_query_error",
        }):
            connection = options
            model = connection["expected_model_id"]
            simulate = selection.mode == "simulate"
            all_channels = range(1, capabilities_for_model_id(model).channel_count + 1)
            refresh: set[str] = set()
            read_kinds = {
                "status": "basic", "readback-advanced": "advanced",
                "readback-waveform": "waveform", "readback-output": "output",
                "readback-sync": "sync",
                "list-arbitrary-memory": "catalog", "dual-channel-status": "topology",
            }

            def source_key(kind, channel):
                return kind if channel is None else f"{channel}:{kind}"

            def affect(channel, *, stale, read):
                invalidations.update(source_key(kind, channel) for kind in stale)
                refresh.update(source_key(kind, channel) for kind in read)

            def output_effect(channel):
                affect(channel, stale=("basic", "waveform", "output"), read=("basic",))
                invalidations.add("topology")

            def write_effect(step, *, failed=False):
                op, values = step.action, step.arguments
                channel = values.get("channel")
                if op == "output":
                    for selected in all_channels if channel == "all" else (channel,):
                        output_effect(selected)
                        if channel == "all":
                            refresh.add(source_key("output", selected))
                    if channel == "all":
                        refresh.add("topology")
                elif op == "upload-arbitrary":
                    affect(channel, stale=("catalog",), read=("catalog",))
                elif op in {"configure-arbitrary", "configure-arbitrary-sequence"}:
                    affect(channel, stale=("basic", "advanced", "waveform", "output"),
                           read=("basic", "advanced", "output"))
                    invalidations.add("topology")
                    if op == "configure-arbitrary-sequence" or values.get("load_builtin"):
                        affect(channel, stale=("catalog",), read=("catalog",))
                elif op == "clear-arbitrary-memory":
                    affect(channel, stale=("basic", "waveform", "advanced", "output", "catalog"),
                           read=("basic", "advanced", "output", "catalog"))
                    invalidations.add("topology")
                elif op in {"configure-sync", "sync-output"}:
                    invalidations.add("sync")
                    refresh.add("sync")
                elif op == "configure-output":
                    affect(channel, stale=("basic", "waveform", "output"),
                           read=("basic", "waveform", "output"))
                    invalidations.add("topology")
                elif op in WAVEFORM_ACTIONS or op in {"update-sine-amplitude", "run-sine-list-sweep-once"}:
                    channels = all_channels if uses_other_channel_modulation(values) else (channel,)
                    for selected in channels:
                        affect(selected, stale=("basic", "advanced", "waveform", "output"),
                               read=("basic", "advanced", "waveform"))
                    invalidations.add("topology")
                elif is_dual_action(op, values) and op != "dual-channel-status":
                    # Joint configuration affects both channels. Phase Sync
                    # verifies preservation on success; failure is uncertain.
                    if op == "phase-sync" and not failed:
                        return
                    for selected in all_channels:
                        affect(selected, stale=("basic", "advanced", "waveform", "output"),
                               read=("basic", "advanced", "waveform", "output"))
                    invalidations.add("topology")
                    refresh.add("topology")
                    if op == "configure-tracking":
                        invalidations.add("sync")
                        refresh.add("sync")

            # A completed prefix (at most one loop) covers every distinct
            # executed step, even beyond the public 200-result detail cap.
            # A failed in-flight write can have changed state; cancellation
            # before an unexecuted step cannot. Native List may cancel inside
            # its own dwell, after configuring the waveform.
            steps = arguments.sequence.steps
            completed = result["completed_step_executions"]
            for step in steps[:completed]:
                if step.action in read_kinds:
                    refresh.add(source_key(read_kinds[step.action], step.arguments.get("channel")))
                else:
                    write_effect(step)
            failed_source = None
            index = result.get("failed_step", {}).get("step")
            if type(index) is int and 1 <= index <= len(steps):
                step = steps[index - 1]
                if read_failure is not None:
                    kind = read_kinds.get(step.action)
                    if kind is not None:
                        channel = step.arguments.get("channel")
                        key = source_key(kind, channel)
                        failed_source = (key, {
                            "state": "error",
                            "error": public_error(read_failure, channel=channel, stage="readback"),
                            "attempted_at": datetime.now(timezone.utc).isoformat(),
                        })
                    else:
                        write_effect(step, failed=True)
                elif step.action == "run-sine-list-sweep-once" and started_step == index:
                    write_effect(step, failed=True)
            # Core owns actual OFF cleanup, including attempts after failed
            # writes or cancellation. Only its attempted channels affect output.
            for channel in result["cleanup"]["attempted_channels"]:
                output_effect(channel)
            if failed_source is not None:
                refresh.discard(failed_source[0])

            for channel in all_channels:
                for kind, query in (
                    ("basic", query_status), ("advanced", query_advanced_mode),
                    ("waveform", query_waveform_settings), ("output", query_output_settings),
                    ("catalog", lambda **kwargs: self.arbitrary_catalog(
                        connection, model, kwargs["channel"], provenance=simulate)),
                ):
                    key = source_key(kind, channel)
                    if key in refresh:
                        # Joint and Arbitrary configurations may leave an Arb
                        # carrier that has no static waveform settings readback.
                        if kind == "waveform" and sources.get(source_key("basic", channel), {}).get(
                            "data", {}
                        ).get("function") in {"ARB", "ARBITRARY"}:
                            continue
                        sources[key] = read_source(lambda: query(channel=channel, **connection),
                                                   channel=channel, output_related=kind == "basic",
                                                   workflow_refresh=True)
            if "topology" in refresh:
                sources["topology"] = read_source(lambda: run_dual_channel("dual-channel-status", {}, **connection))
            if "sync" in refresh:
                sources["sync"] = read_source(lambda: query_sync_settings(**connection))
            if failed_source is not None:
                key, entry = failed_source
                sources[key] = entry
        if sources:
            result["refresh"] = refresh_details(sources)
        return Outcome(result=result, error=error or readback_cleanup_error(sources),
                       readback=sources, cancelled=cancelled, workflow_invalidations=invalidations,
                       session_cleanup_unconfirmed=session_cleanup_unconfirmed,
                       workflow_output_observations=tuple((*key, state) for key, state in workflow_outputs.items()))

    def execute_joint(self, action: Action, context: Context, values: dict) -> Outcome:
        selection = context.selection
        if selection.mode == "dry-run":
            return Outcome(result=public_result(run_dual_channel(
                action, values, model=selection.planning_model,
            )))
        connection = self.connection(context)
        # Live readback scope follows the detected model; the Core result
        # identity below is authoritative when no model was detected yet.
        model = connection.get("expected_model_id") or selection.planning_model
        try:
            raw_result = run_dual_channel(action, values, **connection)
            identity = raw_result.get("identity") or {}
            if identity.get("canonical_model_id"):
                model = identity["canonical_model_id"]
                connection["expected_model_id"] = model
            result = public_result(raw_result)
        except WavegenError as exc:
            if (isinstance(exc, WaveformParameterError) and exc.output_state is None
                    and not exc.cleanup_errors):
                return Outcome(error=public_error(exc), preflight_rejected=True)
            if action == "phase-sync" and (
                isinstance(exc, WaveformVerificationError)
                and exc.preflight_action == action and exc.internal_reason == "joint_outputs_off"
                and exc.affected_channel is None
                and exc.output_state is None and not exc.cleanup_errors
            ):
                # Core rejected before writing; a post-write failure carries
                # OFF or cleanup evidence from the joint configuration guard.
                return Outcome(error=public_error(exc), preflight_rejected=True)
            if action != "output":
                raise
            sources, _ = read_status(connection, model, topology=True, basic_only=True)
            # Preserve the observations with this failed operation as well as
            # in the mutable current cache. Never infer a peer's OFF state.
            return Outcome(
                error={**public_error(exc), "refresh": refresh_details(sources)},
                readback=sources,
            )
        if action == "phase-sync":
            return Outcome(result=result)
        sources, _ = read_status(connection, model, topology=True)
        for channel in (1, 2):
            sources[f"{channel}:output"] = read_source(
                lambda: query_output_settings(channel=channel, **connection), channel=channel,
            )
            if action != "output":
                basic = sources.get(f"{channel}:basic", {}).get("data", {})
                if basic.get("function") in {
                    "SIN", "SINUSOID", "SINE", "SQU", "SQUARE", "RAMP", "TRI",
                    "TRIANGLE", "PULS", "PULSE", "DC", "NOIS", "NOISE", "PRBS",
                }:
                    sources[f"{channel}:waveform"] = read_source(
                        lambda: query_waveform_settings(channel=channel, **connection),
                        channel=channel,
                    )
        if action == "configure-tracking":
            sources["sync"] = read_source(lambda: query_sync_settings(**connection))
        return Outcome(
            result={**result, "refresh": refresh_details(sources)},
            readback=sources, error=readback_cleanup_error(sources),
        )

    def arbitrary_catalog(
        self, connection: dict, model: str, channel: int, *, provenance: bool = False,
    ) -> dict:
        scope = (model, channel)
        data = public_result(run_arbitrary("list-arbitrary-memory", {
            "channel": channel,
        }, **connection))
        names = data["names"]
        # Core verifies uploads by name and point count. Only this host
        # owns the simulator; Clear (including uncertain Clear) discards
        # that provenance. A truncated list cannot disprove an upload.
        # A complete list can, so remove absent records in that case.
        # Live catalogs never attach or prune simulator provenance: a real
        # instrument's memory is not evidence about simulator segments.
        truncated = data["catalog_truncated"]
        if provenance:
            for segment in tuple(self.segment_provenance):
                if segment[:2] == scope and not truncated and segment[2] not in names:
                    del self.segment_provenance[segment]
                    self.segment_previews.pop(segment, None)
        data["known_segments"] = {
            segment[2]: {**evidence, **self.segment_previews.get(segment, {})}
            for segment, evidence in self.segment_provenance.items()
            if provenance and segment[:2] == scope and (truncated or segment[2] in names)
        }
        return data

    def execute_arbitrary(self, action: Action, context: Context,
                          arguments: SettingsArguments) -> Outcome:
        selection = context.selection
        values = arguments.values
        channel = arguments.channel
        model = selection.planning_model
        if selection.mode == "dry-run":
            return Outcome(result=public_result(run_arbitrary(action, values, model=model)))
        simulate = selection.mode == "simulate"
        connection = self.connection(context)
        if not simulate:
            # Detected model is authoritative for Live; planning model is
            # only a pre-Identify fallback for readback scoping and is
            # replaced by the Core result identity after the operation.
            model = connection.get("expected_model_id") or model
        scope = (model, channel)
        def forget_segments():
            if not simulate:
                return
            for key in tuple(self.segment_provenance):
                if key[:2] == scope:
                    del self.segment_provenance[key]
                    self.segment_previews.pop(key, None)

        def catalog():
            return self.arbitrary_catalog(connection, model, channel, provenance=simulate)

        key = f"{channel}:catalog"
        if action == "list-arbitrary-memory":
            entry = read_source(catalog, channel=channel)
            return Outcome(result=entry.get("data"), error=entry.get("error"),
                           readback={key: entry})
        try:
            result = public_result(run_arbitrary(action, values, **connection))
        except WavegenError as exc:
            preflight = exc.output_state is None and not exc.cleanup_errors
            if action == "clear-arbitrary-memory":
                # Even a parameter error can surface after the destructive write.
                preflight = (
                    preflight and exc.preflight_action == action
                    and type(exc.affected_channel) is int and exc.affected_channel == channel
                    and (isinstance(exc, WaveformParameterError) or (
                        isinstance(exc, WaveformVerificationError) and exc.internal_reason in _INDEPENDENT_REASONS
                    ))
                )
                if not preflight:
                    forget_segments()
            else:
                preflight = preflight and isinstance(exc, WaveformParameterError)
            return Outcome(error=public_error(exc, channel=channel), preflight_rejected=preflight)
        if result.get("canonical_model_id"):
            model = result["canonical_model_id"]
            connection["expected_model_id"] = model
            scope = (model, channel)
        if action == "clear-arbitrary-memory":
            forget_segments()
        if simulate and action == "upload-arbitrary" and arguments.inspection is not None:
            segment = (*scope, result["name"])
            self.segment_provenance[segment] = {
                field: arguments.inspection[field] for field in ("source_id", "sample_count")
            }
            self.segment_previews[segment] = arguments.inspection
            if len(self.segment_previews) > 16:
                del self.segment_previews[next(iter(self.segment_previews))]
        sources = {}
        if action in {"upload-arbitrary", "clear-arbitrary-memory", "configure-arbitrary-sequence"} or (
            action == "configure-arbitrary" and values.get("load_builtin")
        ):
            sources[key] = read_source(catalog, channel=channel)
        if action != "upload-arbitrary":
            status, _ = read_status(connection, model, channel=channel)
            sources.update(status)
            sources[f"{channel}:output"] = read_source(
                lambda: query_output_settings(channel=channel, **connection), channel=channel,
            )
        return Outcome(result={**result, "refresh": refresh_details(sources)},
                       readback=sources, error=readback_cleanup_error(sources))

    def execute_settings(self, action: Action, context: Context, values: dict, stop: Event) -> Outcome:
        selection = context.selection
        if selection.mode == "dry-run":
            result = configure(action, values, model=selection.planning_model)
            return Outcome(result={**public_result(result), "executed": False})
        connection = self.connection(context)
        channel = values.get("channel")
        sources = {}

        def read(name, query, selected=channel):
            key = f"{selected}:{name}" if selected is not None else name
            args = {"channel": selected} if selected is not None else {}
            sources[key] = read_source(
                lambda: query(**connection, **args), channel=selected,
                output_related=name == "basic",
            )

        if action in {"readback-waveform", "readback-output", "readback-sync"}:
            name, query = {
                "readback-waveform": ("waveform", query_waveform_settings),
                "readback-output": ("output", query_output_settings),
                "readback-sync": ("sync", query_sync_settings),
            }[action]
            read(name, query)
            entry = next(iter(sources.values()))
            return Outcome(result=entry.get("data"), error=entry.get("error"), readback=sources)
        if action == "read-settings":
            for name, query in (
                ("basic", query_status), ("advanced", query_advanced_mode),
                ("waveform", query_waveform_settings),
            ):
                if stop.is_set():
                    break
                read(name, query)
            cancelled = stop.is_set() and len(sources) < 3
            result = refresh_details(sources, cancelled=cancelled)
            return Outcome(
                result=result, readback=sources, cancelled=cancelled,
                error=readback_cleanup_error(sources) or (
                    {"code": "readback_failed"} if sources and all(
                        entry["state"] == "error" for entry in sources.values()
                    ) else None
                ),
            )
        if action == "sync-output":
            result = set_sync_output(**connection, state=values["state"])
        else:
            result = configure(action, values, connection=connection)
        record_output_observation(result)
        if action in WAVEFORM_ACTIONS:
            read("basic", query_status)
            read("advanced", query_advanced_mode)
            read("waveform", query_waveform_settings)
            if other_channel_source(values):
                read("basic", query_status, 3 - channel)
                read("advanced", query_advanced_mode, 3 - channel)
                read("waveform", query_waveform_settings, 3 - channel)
        elif action == "configure-output":
            read("basic", query_status)
            read("output", query_output_settings)
            read("waveform", query_waveform_settings)
        else:
            read("sync", query_sync_settings, None)
        return Outcome(
            result={**public_result(result), "executed": True,
                    **({"refresh": refresh_details(sources)} if sources else {})},
            readback=sources, error=readback_cleanup_error(sources),
        )
