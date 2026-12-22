"""Plan and execute finite, single-instrument software sequences."""

from __future__ import annotations

import json
import math
import re
import time
from collections.abc import Callable, Mapping
from contextlib import contextmanager, nullcontext
from dataclasses import asdict, dataclass
from decimal import Decimal
from threading import TIMEOUT_MAX, Event

from . import visa
from .dual_channel import DUAL_CHANNEL_COMMANDS, DUAL_CHANNEL_WRITE_COMMANDS, is_dual_action, run_dual_channel, uses_other_channel_modulation
from .action_arguments import (
    MODULATION_FIELDS,
    canonicalize_voltage_arguments,
    configuration_options,
    validate_action_arguments,
)
from .arbitrary import (
    _name,
    _open_regular,
    _require_sample_rate_uncoupled,
    _sequence,
    run_arbitrary,
)
from .errors import (
    OperationInterrupted,
    SoftwareSequenceCancelled,
    SoftwareSequenceInterrupted,
    StatusQueryError,
    VisaCleanupError,
    WaveformParameterError,
    WaveformVerificationError,
    WavegenError,
)
from .identity import InstrumentIdentity, SUPPORT_POLICY_MODE_PRODUCT, SUPPORT_POLICY_MODE_VALIDATION

SOFTWARE_SEQUENCE_ACTION = "run-software-sequence"
_AMPLITUDE_UPDATE = "update-sine-amplitude"
_FREQUENCY_LIST_ONCE = "run-sine-list-sweep-once"

_WAVEFORM_OPERATIONS = {
    f"configure-{waveform}": (
        getattr(visa, "dry_run_" + waveform.replace("-", "_")),
        getattr(visa, "configure_" + waveform.replace("-", "_")),
    )
    for waveform in (
        "sine",
        "square",
        "ramp",
        "triangle",
        "pulse",
        "dc",
        "noise",
        "prbs",
        "sine-sweep",
        "square-sweep",
        "ramp-sweep",
        "triangle-sweep",
        "sine-list-sweep",
        "square-list-sweep",
        "ramp-list-sweep",
        "triangle-list-sweep",
    )
}
_CONFIGURE_ACTIONS = frozenset(_WAVEFORM_OPERATIONS) | {"configure-output"}
_CREATE_ACTIONS = {"upload-arbitrary", "configure-arbitrary-sequence"}
_PLAYBACK_ACTIONS = {"configure-arbitrary", "configure-arbitrary-sequence"}
_ARBITRARY_ACTIONS = _CREATE_ACTIONS | _PLAYBACK_ACTIONS | {"list-arbitrary-memory"}
_CHANNEL_WRITE_ACTIONS = _CONFIGURE_ACTIONS | _CREATE_ACTIONS | _PLAYBACK_ACTIONS | {
    "output", _AMPLITUDE_UPDATE, _FREQUENCY_LIST_ONCE,
}
_ACTIONS = _CHANNEL_WRITE_ACTIONS | DUAL_CHANNEL_COMMANDS | {
    "list-arbitrary-memory",
    "trigger",
    "wait",
    "status",
    "read-errors",
    "readback-advanced",
}
SOFTWARE_SEQUENCE_ACTIONS = _ACTIONS - {_AMPLITUDE_UPDATE, _FREQUENCY_LIST_ONCE}

_READ_OPERATIONS = {
    "status": visa.query_status,
    "read-errors": visa.read_error_queue,
    "readback-advanced": visa.query_advanced_mode,
}
_STATIC_READBACK_FUNCTIONS = {
    "configure-sine": "SIN",
    "configure-square": "SQU",
    "configure-triangle": "TRI",
}
_MAX_RESULTS = 200
_TEXT_FIELDS = {
    "am_type",
    "mode",
    "name",
    "path",
    "pattern",
    "polarity",
    "shape",
    "spacing",
    "trigger_source",
    "trigger_slope",
    "source",
    "state",
    "waveform",
}
_BOOL_FIELDS = {
    "enabled",
    "verify_readback",
    "load_builtin",
    "voltage_limits_enabled",
    "autorange_enabled",
}


@dataclass(frozen=True)
class WorkflowProgress:
    """An observation of a workflow checkpoint, not its terminal outcome."""

    phase: str
    checkpoint: str
    current_loop: int | None
    current_step: int | None
    current_action: str | None
    completed_step_executions: int
    execution_units: int
    completed_loops: int


class SoftwareSequenceError(WavegenError):
    """A sequence failure with bounded step and cleanup details."""

    def __init__(self, cause: WavegenError, details: dict[str, object]) -> None:
        super().__init__(str(cause)[:512], backend=cause.backend, transport=cause.transport)
        self.code = cause.code
        self.cause = cause
        self.cleanup_errors = tuple(message[:256] for message in cause.cleanup_errors)
        self.details = details
        # Private to the caller. The public channels list also includes read-only steps.
        self.preflight_channels: frozenset[int] = frozenset()


@dataclass(frozen=True)
class _Step:
    action: str
    arguments: dict[str, object]

    @property
    def enables_output(self) -> bool:
        return self.action == _FREQUENCY_LIST_ONCE or (
            self.action == "output" and self.arguments["enabled"] is True
        )


@dataclass(frozen=True)
class SoftwareSequence:
    """A validated software sequence definition."""

    loop_count: int
    steps: tuple[_Step, ...]

    @property
    def writes(self) -> bool:
        return any(step.action in _CHANNEL_WRITE_ACTIONS | DUAL_CHANNEL_WRITE_COMMANDS | {"trigger"} for step in self.steps)

    @property
    def enables_output(self) -> bool:
        return any(step.enables_output for step in self.steps)

    @property
    def has_joint_writes(self) -> bool:
        return any(
            step.action != "dual-channel-status" and (
                is_dual_action(step.action, step.arguments) or uses_other_channel_modulation(step.arguments)
            )
            for step in self.steps
        )

    @property
    def controlled_channels(self) -> set[int]:
        return {
            step.arguments["channel"] for step in self.steps
            if step.action in _CHANNEL_WRITE_ACTIONS and not is_dual_action(step.action, step.arguments)
        }

    def guarded_channels(self, channels: set[int]) -> set[int]:
        """Initial OFF checks can cover more than the individually controlled channels."""
        if self.has_joint_writes or any(step.action == "trigger" for step in self.steps):
            return channels
        return self.controlled_channels


def _unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate JSON fields.")
    return fields


def _reject_constant(value: str) -> None:
    raise ValueError("JSON numbers must be finite.")


def _normalize_decimals(value: object, key: str = "") -> object:
    if isinstance(value, dict):
        return {name: _normalize_decimals(item, name) for name, item in value.items()}
    if isinstance(value, list):
        return [_normalize_decimals(item) for item in value]
    if isinstance(value, Decimal) and key not in {"trigger_delay_s", "start_phase_deg", "seconds"}:
        return float(value)
    return value


def parse_software_sequence_json(text: str) -> object:
    """Parse a JSON document or envelope, retaining exact stepped decimals."""
    return _normalize_decimals(
        json.loads(
            text,
            parse_float=Decimal,
            parse_constant=_reject_constant,
            object_pairs_hook=_unique_fields,
        )
    )


def read_software_sequence_file(path: str) -> object:
    """Read a sequence from a local regular UTF-8 JSON file."""
    try:
        with open(path, "r", encoding="utf-8-sig", opener=_open_regular) as stream:
            return parse_software_sequence_json(stream.read())
    except (OSError, TypeError, ValueError, RecursionError, ArithmeticError) as exc:
        raise WaveformParameterError(
            "Could not read a valid UTF-8 software sequence JSON file."
        ) from exc


def _validate_json_types(arguments: Mapping[str, object]) -> None:
    for key, value in arguments.items():
        if key in MODULATION_FIELDS | {"burst"}:
            if isinstance(value, Mapping):
                _validate_json_types(value)
        elif key in _TEXT_FIELDS:
            if not isinstance(value, str):
                raise WaveformParameterError(f"{key} must be a string.")
        elif key in _BOOL_FIELDS | {"document"}:
            # The shared argument validator checks these fields.
            continue
        elif key == "arguments" and isinstance(value, Mapping):
            _validate_json_types(value)
        elif key == "channel" and value == "all":
            # The action validator accepts this only for group output.
            continue
        elif key in {"channel", "reference_channel", "max_reads", "count"}:
            if type(value) is not int:
                raise WaveformParameterError(f"{key} must be an integer.")
        elif key == "load" and isinstance(value, str):
            continue
        else:
            numbers = value if key == "frequencies_hz" else (value,)
            for number in numbers:
                if type(number) not in (int, float, Decimal):
                    raise WaveformParameterError(f"{key} must contain JSON numbers.")
                visa._normalize_finite_number(number, key, waveform="Software sequence")


def _step_failure(
    details: dict[str, object], action: object, index: int, loop: int, cause: WavegenError
) -> SoftwareSequenceError:
    # Keep command identifiers without reflecting arbitrary input such as local paths.
    action_name = (
        action if isinstance(action, str) and re.fullmatch(r"[a-z][a-z0-9-]{0,63}", action) else None
    )
    return SoftwareSequenceError(
        cause,
        dict(
            details,
            failed_step={
                "loop": loop,
                "step": index,
                "action": action_name,
                "error": _error_summary(cause),
                **(_step_summary(cause.error_queue_result, preview=False) if cause.error_queue_result else {}),
            },
        ),
    )


def _error_summary(cause: WavegenError) -> dict[str, object]:
    result = {"code": cause.code, "message": str(cause)[:512]}
    if cause.cleanup_errors:
        result["cleanup_errors"] = [message[:256] for message in cause.cleanup_errors]
    return result


def validate_software_sequence(
    document: object, *, require_absolute_path: bool = False, product_live: bool = False,
    _workflow_action: str | None = None,
) -> SoftwareSequence:
    """Validate the document and static safety constraints without device or file I/O.

    ``product_live`` is retained for call compatibility; the opened steps
    are no longer rejected in Product Live. Model capability and detected
    identity checks still apply when planning or executing.
    """
    if not isinstance(document, Mapping) or document.keys() - {"version", "loop_count", "steps"}:
        raise WaveformParameterError(
            "Software sequence must be an object with version, steps and optional loop_count."
        )
    if type(document.get("version")) is not int or document["version"] != 1:
        raise WaveformParameterError("Software sequence version must be the integer 1.")
    loop_count = document.get("loop_count", 1)
    if type(loop_count) is not int or not 1 <= loop_count <= 10_000:
        raise WaveformParameterError(
            "Software sequence loop_count must be an integer from 1 to 10000."
        )
    steps = document.get("steps")
    if not isinstance(steps, list) or not 1 <= len(steps) <= 250:
        raise WaveformParameterError("Software sequence must contain 1 to 250 steps.")
    if len(steps) * loop_count > 1_000_000:
        raise WaveformParameterError("Software sequence exceeds 1000000 total step executions.")

    details = _sequence_counts(len(steps), loop_count)
    normalized = []
    created_names = set()
    for index, entry in enumerate(steps, 1):
        action = entry.get("action") if isinstance(entry, Mapping) else None
        try:
            if not isinstance(entry, Mapping) or entry.keys() - {"action", "arguments"}:
                raise WaveformParameterError(
                    f"Software sequence step {index} has invalid or unknown fields."
                )
            if not isinstance(action, str) or action not in _ACTIONS:
                raise WaveformParameterError(
                    f"Software sequence step {index} has an unsupported action."
                )
            raw_arguments = entry.get("arguments", {})
            if not isinstance(raw_arguments, Mapping):
                raise WaveformParameterError(
                    f"Software sequence step {index} arguments must be an object."
                )
            arguments = dict(raw_arguments)
            if action == _AMPLITUDE_UPDATE:
                if _workflow_action != "run-amplitude-ramp":
                    raise WaveformParameterError("Amplitude updates require Amplitude Ramp.")
                _validate_json_types(arguments)
            elif action == "wait":
                if arguments.keys() != {"seconds"}:
                    raise WaveformParameterError("wait requires only the seconds argument.")
                _validate_json_types(arguments)
                if not 0 <= arguments["seconds"] <= TIMEOUT_MAX:
                    raise WaveformParameterError(
                        "wait seconds must be non-negative and within the host timer range."
                    )
                arguments["seconds"] = float(arguments["seconds"])
            else:
                if "confirm_output" in arguments:
                    raise WaveformParameterError(
                        "Output confirmation is an outer request argument."
                    )
                configure_action = action
                if action == _FREQUENCY_LIST_ONCE:
                    if _workflow_action != "run-frequency-step":
                        raise WaveformParameterError("A single-pass List Sweep requires Frequency Step.")
                    configure_action = "configure-sine-list-sweep"
                validate_action_arguments(
                    configure_action, arguments, require_absolute_path=require_absolute_path
                )
                _validate_json_types(arguments)
                canonicalize_voltage_arguments(configure_action, arguments)
                if action in _CREATE_ACTIONS:
                    if loop_count != 1:
                        raise WaveformParameterError("Arbitrary creation requires loop_count=1.")
                    if action == "upload-arbitrary":
                        name = _name(arguments["name"])
                    else:
                        native = arguments["document"]
                        playback, _ = _sequence(native)
                        _validate_json_types(
                            {
                                key: value
                                for key, value in native.items()
                                if key not in {"steps", "version"}
                            }
                        )
                        name = playback.name
                    item = (arguments["channel"], name.casefold())
                    if item in created_names:
                        raise WaveformParameterError(
                            "Software sequence creates the same Arbitrary name twice on one channel."
                        )
                    created_names.add(item)
        except WavegenError as exc:
            raise _step_failure(details, action, index, 1, exc) from exc
        normalized.append(_Step(action, arguments))
    return SoftwareSequence(loop_count, tuple(normalized))


def _sequence_counts(step_count: int, loop_count: int) -> dict[str, object]:
    return {
        "action": SOFTWARE_SEQUENCE_ACTION,
        "step_count": step_count,
        "loop_count": loop_count,
        "execution_units": step_count * loop_count,
        "completed_loops": 0,
        "completed_step_executions": 0,
        "cleanup": None,
    }


def _waveform_arguments(step: _Step, *, readback: bool = False) -> dict[str, object]:
    args = step.arguments
    if step.action == "configure-output":
        config = visa.OutputConfig(
            **{key: value for key, value in args.items() if key != "channel"}
        )
        return {"config": config, "channel": args["channel"]}
    values = {
        key: value
        for key, value in args.items()
        if key not in MODULATION_FIELDS | {"burst", "verify_readback"}
    }
    values.update(configuration_options(step.action, args, readback=readback))
    return values


def _plan_step(step: _Step, model: str, *, product_live: bool = False) -> dict[str, object]:
    # product_live is retained for call compatibility; planning still
    # enforces the planning model's capability limits.
    action = step.action
    if is_dual_action(action, step.arguments):
        return run_dual_channel(action, step.arguments, model=model)
    if action == _FREQUENCY_LIST_ONCE:
        return visa._plan_sine_list_sweep_once(model, step.arguments)
    if action == _AMPLITUDE_UPDATE:
        sine = visa.dry_run_sine(model, **step.arguments)
        return {
            "channel": sine.channel,
            "amplitude_vpp": sine.amplitude_vpp,
            "commands": [f"SOURce{sine.channel}:VOLTage {visa._format_scpi_number(sine.amplitude_vpp)}"],
        }
    if action in _ARBITRARY_ACTIONS:
        return run_arbitrary(action, step.arguments, model=model)
    if action in _CONFIGURE_ACTIONS:
        operation = (
            visa.dry_run_output if action == "configure-output" else _WAVEFORM_OPERATIONS[action][0]
        )
        result = operation(model, **_waveform_arguments(step))
        if step.arguments.get("verify_readback"):
            visa._advanced_mode_readback_fields(result.commands, channel=step.arguments["channel"])
        return asdict(result)
    return dict(step.arguments)


def _check_cancellation(cancel_event: Event | None) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise SoftwareSequenceCancelled("Sequence cancellation requested.")


def _wait(seconds: float, cancel_event: Event | None) -> None:
    if cancel_event is None:
        time.sleep(seconds)
    elif cancel_event.wait(seconds):
        _check_cancellation(cancel_event)


def _verify_static_sequence_step(
    resource: str, backend: str | None, function: str, configured, options: dict,
) -> None:
    observed = visa.query_status(resource, backend, channel=configured.channel, **options)
    expected = {
        "function": function, "output_state": "off", "amplitude_unit": "VPP",
        "load": configured.load, "frequency_hz": configured.frequency_hz,
        "amplitude": configured.amplitude_vpp, "offset_v": configured.offset_v,
    }
    for field, wanted in expected.items():
        actual = getattr(observed, field)
        if field == "function":
            actual = visa._BASIC_READBACK_FUNCTIONS.get(actual)
        matches = actual == wanted if isinstance(wanted, str) else (
            actual is not None and math.isclose(actual, wanted, rel_tol=1e-4, abs_tol=1e-12)
        )
        if not matches:
            raise WaveformVerificationError(
                f"Waveform setting readback mismatch for CH{configured.channel} {field}.",
                backend=observed.backend, transport=observed.transport,
                identity=observed.identity, output_state=observed.output_state,
            )


def _execute_step(
    step: _Step, resource: str, backend: str | None, options: dict,
    cancel_event: Event | None, cleanup_channels: set[int],
) -> object:
    action = step.action
    args = step.arguments
    if is_dual_action(action, args):
        return run_dual_channel(action, args, resource=resource, backend=backend, **options)
    if action == "wait":
        _wait(args["seconds"], cancel_event)
        return args
    if action == _FREQUENCY_LIST_ONCE:
        return visa._run_sine_list_sweep_once(
            resource, backend, args, wait=lambda seconds: _wait(seconds, cancel_event),
            check_cancel=lambda: _check_cancellation(cancel_event), **options
        )
    if action == _AMPLITUDE_UPDATE:
        return visa.update_sine_amplitude(
            resource, args["amplitude_vpp"], backend, channel=args["channel"], **options
        )
    if action in _ARBITRARY_ACTIONS:
        return run_arbitrary(action, args, resource=resource, backend=backend, **options)
    if action == "trigger":
        return visa.send_bus_trigger(resource, backend, **options)
    if action == "output":
        return visa.set_output(
            resource,
            "on" if step.enables_output else "off",
            backend,
            channel=args["channel"],
            **options,
        )
    if action in _READ_OPERATIONS:
        return _READ_OPERATIONS[action](resource, backend, **args, **options)
    operation = (
        visa.configure_output if action == "configure-output" else _WAVEFORM_OPERATIONS[action][1]
    )
    waveform_arguments = _waveform_arguments(step, readback=True)
    if action == "configure-square":
        waveform_arguments["verify_waveform_readback"] = True
    function = _STATIC_READBACK_FUNCTIONS.get(action)
    try:
        configured = operation(resource, backend=backend, **waveform_arguments, **options)
        if function is not None:
            # Verify the configuration before a later step overwrites or uses it.
            _verify_static_sequence_step(resource, backend, function, configured, options)
    except (Exception, KeyboardInterrupt):
        if action in _WAVEFORM_OPERATIONS:
            # A configuration failure can leave output ON, even before an ON step.
            cleanup_channels.add(args["channel"])
        raise
    return configured


def _step_summary(result: object, *, preview: bool) -> dict[str, object]:
    if isinstance(result, visa.ErrorQueueResult):
        return {
            "error_codes": [entry.code for entry in result.errors],
            "read_count": result.read_count,
            "empty_confirmed": result.empty_confirmed,
            "limit_reached": result.limit_reached,
        }
    values = result if isinstance(result, dict) else asdict(result)
    omitted = {"resource", "backend", "transport", "identity", "model", "canonical_model_id"}
    if not preview:
        omitted.add("commands")
    return {key: value for key, value in values.items() if key not in omitted}


def _check_output_off(
    session: visa.VisaSession, channel: int, *, preflight_action: str | None = None,
) -> None:
    try:
        response = session.query(f"OUTPut{channel}?")
    except Exception as exc:
        raise StatusQueryError(
            f"Could not read Channel {channel} output state.",
            internal_reason="workflow_output_query",
            affected_channel=channel,
            preflight_action=preflight_action,
        ) from exc
    if visa._parse_status_output(response) != "off":
        raise WaveformVerificationError(
            f"Channel {channel} output must be confirmed OFF.",
            internal_reason="workflow_output_off",
            affected_channel=channel,
            preflight_action=preflight_action,
        )


# Opt-in in-process evidence only. A channel with None state is unresolved;
# "on"/"off" are existing observations, and "seen" with no channel records
# identity without claiming that any output was read. Missing identity is
# unresolved, never attributed to a later refresh on another device.
WorkflowOutputObserver = Callable[[InstrumentIdentity | None, int | None, str | None], None]


def _notify_output_observer(observer: WorkflowOutputObserver | None,
                            identity: InstrumentIdentity | None, channel: int | None,
                            state: str | None) -> None:
    if observer is not None:
        try:
            observer(identity, channel, state)
        except Exception:
            # Observation is not a control or cancellation authority.
            pass


@contextmanager
def _observe_output_targets(observer: WorkflowOutputObserver | None, channels):
    def observe(identity):
        for channel in channels:
            _notify_output_observer(observer, identity, channel, None)

    # A read-only step can observe outputs without targeting any writes.
    # Keep both step and cleanup reads in execution order, before UI refresh.
    with (
        visa._observe_runtime_identity(observe if observer is not None and channels else None),
        visa.observe_main_outputs(observer) if observer is not None else nullcontext(),
    ):
        yield


@contextmanager
def _observe_status_output(observer: WorkflowOutputObserver, channel: int):
    # Admission can fail with a known identity before the output query.
    # Preserve this step's reading if a later field or session close fails.
    observed = False

    def record(identity, selected, state):
        nonlocal observed
        observed = True
        observer(identity, selected, state)

    try:
        with _observe_output_targets(record, ()):
            yield
    except WavegenError as exc:
        if not observed:
            _notify_output_observer(observer, exc.identity, channel, None)
        raise


def _cleanup(
    resource: str, backend: str | None, options: dict, channels: set[int], *, group: bool = False,
    output_observer: WorkflowOutputObserver | None = None,
) -> tuple[dict, bool]:
    cleanup = {"attempted_channels": sorted(channels), "confirmed_off_channels": [], "errors": []}
    interrupted = False
    if group and channels:
        try:
            with _observe_output_targets(output_observer, channels):
                run_dual_channel("output", {"channel": "all", "enabled": False},
                                 resource=resource, backend=backend, **options)
        except (Exception, KeyboardInterrupt) as exc:
            interrupted = isinstance(exc, KeyboardInterrupt)
            cause = exc if isinstance(exc, WavegenError) else VisaCleanupError(
                "Group OFF did not complete."
            ).attach_cleanup_errors(getattr(exc, "cleanup_errors", ()))
            for channel in cleanup["attempted_channels"]:
                cleanup["errors"].append({"channel": channel, **_error_summary(cause)})
    for channel in cleanup["attempted_channels"]:
        try:
            if not group:
                with _observe_output_targets(output_observer, (channel,)):
                    visa.set_output(resource, "off", backend, channel=channel, **options)
        except (Exception, KeyboardInterrupt) as exc:
            interrupted = interrupted or isinstance(exc, KeyboardInterrupt)
            cause = (
                exc
                if isinstance(exc, WavegenError)
                else VisaCleanupError("Output OFF did not complete.").attach_cleanup_errors(
                    getattr(exc, "cleanup_errors", ())
                )
            )
            cleanup["errors"].append({"channel": channel, **_error_summary(cause)})
        # A failed OFF write leaves the state uncertain. Keep its error
        # even if this separate read confirms the channel is now off.
        try:
            with _observe_output_targets(output_observer, (channel,)):
                context, _ = visa._run_on_supported_instrument(
                    resource,
                    backend,
                    lambda session, _: _check_output_off(session, channel),
                    **options,
                )
        except (Exception, KeyboardInterrupt) as exc:
            interrupted = interrupted or isinstance(exc, KeyboardInterrupt)
            cause = (
                exc
                if isinstance(exc, WavegenError)
                else VisaCleanupError("Output OFF could not be confirmed.").attach_cleanup_errors(
                    getattr(exc, "cleanup_errors", ())
                )
            )
            cleanup["errors"].append({"channel": channel, **_error_summary(cause)})
        else:
            cleanup["confirmed_off_channels"].append(channel)
            _notify_output_observer(output_observer, context.identity, channel, "off")
    return cleanup, interrupted


def run_software_sequence(
    document: object,
    *,
    model: str | None = None,
    resource: str | None = None,
    backend: str | None = None,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    resource_manager_factory: visa.ResourceManagerFactory | None = None,
    cancel_event: Event | None = None,
    progress_callback: Callable[[WorkflowProgress], None] | None = None,
    output_observer: WorkflowOutputObserver | None = None,
    _workflow_action: str | None = None,
    _product_live_plan: bool = False,
) -> dict[str, object]:
    """Plan or execute; optionally observe synchronous execution checkpoints.

    A callback must be fast, nonblocking and must not perform instrument I/O
    or reenter Core. Ordinary observer exceptions are isolated. The result or
    exception, not an observation, establishes the terminal outcome.
    The optional output observer receives actual operation identities,
    output-related observations and independent OFF evidence, with no extra
    instrument I/O. Unresolved observations have no confirmed output state.
    Identity evidence is private to the caller; never serialize it into
    progress, result, or error summaries. Planning emits no output evidence.
    """
    if (model is None) == (resource is None):
        raise WaveformParameterError(
            "Software sequences require either a planning model or a VISA resource."
        )
    if (
        support_policy_mode == SUPPORT_POLICY_MODE_VALIDATION
        and resource is not None
        and expected_model_id is None
    ):
        raise WaveformParameterError(
            "Software sequence live validation requires an exact expected model."
        )
    sequence = validate_software_sequence(
        document, _workflow_action=_workflow_action
    )
    options = dict(
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
        resource_manager_factory=resource_manager_factory,
    )
    counts = _sequence_counts(len(sequence.steps), sequence.loop_count)
    if _workflow_action is not None:
        counts["action"] = _workflow_action

    def report(
        counters: dict, phase: str, checkpoint: str,
        loop: int | None = None, index: int | None = None, action: str | None = None,
    ) -> None:
        if progress_callback is None or resource is None:
            return
        event = WorkflowProgress(
            phase, checkpoint, loop, index, action,
            counters["completed_step_executions"], counters["execution_units"],
            counters["completed_loops"],
        )
        try:
            progress_callback(event)
        except Exception:
            # An observer is not an execution or cancellation authority.
            pass

    report(counts, "preflight", "started")
    try:
        _check_cancellation(cancel_event)
    except SoftwareSequenceCancelled as exc:
        raise SoftwareSequenceError(exc, counts) from exc
    if resource is not None:
        try:
            identity = visa.identify_instrument(resource, backend, **options).identity
        except WavegenError as exc:
            _notify_output_observer(output_observer, exc.identity, None,
                                    "seen" if exc.identity else None)
            raise SoftwareSequenceError(exc, counts) from exc
        _notify_output_observer(output_observer, identity, None, "seen")
        model = options["expected_model_id"] = identity.canonical_model_id
    model_info, capabilities = visa._require_hardware_free_model(model, "software sequence")
    all_channels = set(range(1, capabilities.channel_count + 1))
    dual_writes = sequence.has_joint_writes
    channels = {step.arguments["channel"] for step in sequence.steps
                if type(step.arguments.get("channel")) is int}
    if dual_writes or any(step.action == "dual-channel-status" for step in sequence.steps):
        channels |= all_channels
    controlled_channels = sequence.controlled_channels
    guarded_channels = sequence.guarded_channels(all_channels)
    details = {
        **counts,
        "model": model_info.canonical_model,
        "canonical_model_id": model,
        "channels": sorted(channels | guarded_channels),
        "total_wait_seconds": sum(
            step.arguments["seconds"] for step in sequence.steps if step.action == "wait"
        ) * sequence.loop_count,
    }
    plans = []
    for index, step in enumerate(sequence.steps, 1):
        try:
            _check_cancellation(cancel_event)
            if "channel" in step.arguments and not is_dual_action(step.action, step.arguments):
                visa._validate_channel(
                    step.arguments["channel"], capabilities, model_info.canonical_model
                )
            plan = _plan_step(step, model)
            if step.action == _FREQUENCY_LIST_ONCE:
                details["total_wait_seconds"] += plan["seconds"] * sequence.loop_count
        except WavegenError as exc:
            raise _step_failure(details, step.action, index, 1, exc) from exc
        if resource is None:
            plans.append(
                {"step": index, "action": step.action, **_step_summary(plan, preview=True)}
            )
    if resource is None:
        return dict(details, status="planned", executed=False, steps=plans, cleanup=None)

    if guarded_channels:
        confirmed_off: set[int] = set()

        def preflight(session: visa.VisaSession, context: visa.IdentificationResult) -> None:
            if controlled_channels and not dual_writes:
                # OFF-only sequences retain the pre-existing coupling/tracking
                # guard, without the new dependency restriction on other writes.
                check_dependencies = any(
                    step.action in _CHANNEL_WRITE_ACTIONS and not (
                        step.action == "output" and not step.arguments["enabled"]
                    ) for step in sequence.steps
                )
                visa._check_independent_channel_guard(
                    session, capabilities, context, check_cross_dependencies=check_dependencies,
                )
            if capabilities.channel_count > 1 and any(
                step.action in _PLAYBACK_ACTIONS for step in sequence.steps
            ):
                _require_sample_rate_uncoupled(session)
            for channel in sorted(guarded_channels):
                _check_output_off(
                    session, channel, preflight_action=_workflow_action or SOFTWARE_SEQUENCE_ACTION,
                )
                confirmed_off.add(channel)
                _notify_output_observer(output_observer, context.identity, channel, "off")

        try:
            _check_cancellation(cancel_event)
            visa._run_on_supported_instrument(resource, backend, preflight, **options)
        except WavegenError as exc:
            if exc.identity is not None:
                # This single preflight session has made no writes. A later
                # failed check cannot invalidate an earlier channel's OFF.
                for channel in guarded_channels - confirmed_off:
                    on = exc.internal_reason == "workflow_output_off" and exc.affected_channel == channel
                    _notify_output_observer(output_observer, exc.identity, channel, "on" if on else None)
            error = SoftwareSequenceError(exc, details)
            error.preflight_channels = frozenset(guarded_channels)
            raise error from exc

    report(details, "preflight", "completed")
    attempted = set(controlled_channels) if _workflow_action is not None else set()
    dual_write_attempted = False
    results = []
    failure = None
    loop, index, step = 1, 1, sequence.steps[0]
    try:
        for loop in range(1, sequence.loop_count + 1):
            for index, step in enumerate(sequence.steps, 1):
                _check_cancellation(cancel_event)
                report(details, "execution", "started", loop, index, step.action)
                if progress_callback is not None:
                    _check_cancellation(cancel_event)
                if (is_dual_action(step.action, step.arguments) and step.action != "dual-channel-status"
                        or uses_other_channel_modulation(step.arguments)):
                    dual_write_attempted = True
                if step.enables_output:
                    if step.arguments["channel"] == "all":
                        attempted.update(all_channels)
                    else:
                        attempted.add(step.arguments["channel"])
                if output_observer is None:
                    result = _execute_step(step, resource, backend, options, cancel_event, attempted)
                elif step.action == "status":
                    with _observe_status_output(output_observer, step.arguments["channel"]):
                        result = _execute_step(step, resource, backend, options, cancel_event, attempted)
                else:
                    targets = (
                        all_channels if (
                            is_dual_action(step.action, step.arguments)
                            and step.action != "dual-channel-status"
                            or uses_other_channel_modulation(step.arguments)
                        ) else (step.arguments["channel"],)
                        if step.action in _CHANNEL_WRITE_ACTIONS else ()
                    )
                    try:
                        with _observe_output_targets(output_observer, targets):
                            result = _execute_step(step, resource, backend, options, cancel_event, attempted)
                    except WavegenError as exc:
                        if step.action in {"read-errors", "readback-advanced", "trigger"}:
                            _notify_output_observer(output_observer, exc.identity, None,
                                                    "seen" if exc.identity else None)
                        elif targets and exc.identity is None and not isinstance(
                            exc, (SoftwareSequenceCancelled, WaveformParameterError)
                        ):
                            for channel in targets:
                                _notify_output_observer(output_observer, None, channel, None)
                        raise
                    if step.action in {"read-errors", "readback-advanced", "trigger"}:
                        _notify_output_observer(output_observer, result.identity, None, "seen")
                if len(results) < _MAX_RESULTS:
                    results.append(
                        {
                            "loop": loop,
                            "step": index,
                            "action": step.action,
                            **_step_summary(result, preview=False),
                        }
                    )
                details["completed_step_executions"] += 1
                if index == len(sequence.steps):
                    details["completed_loops"] += 1
                report(details, "execution", "completed", loop, index, step.action)
    except (Exception, KeyboardInterrupt) as exc:
        if isinstance(exc, KeyboardInterrupt):
            cause = SoftwareSequenceInterrupted("Software sequence interrupted.").attach_cleanup_errors(
                getattr(exc, "cleanup_errors", ())
            )
            cause.error_queue_result = getattr(exc, "error_queue_result", None)
        elif isinstance(exc, WavegenError):
            cause = exc
        else:
            cause = WavegenError("Unexpected software sequence step failure.")
        failure = (step.action, index, loop, cause)
    finally:
        # Preflight confirmed both outputs OFF. A failed joint write can still
        # leave an unexpected output state even without an explicit ON step.
        if failure is not None and dual_write_attempted:
            attempted.update(all_channels)
        group = dual_writes and capabilities.channel_count == 2 and bool(attempted)
        observer_interrupted = False
        try:
            report(details, "cleanup", "started")
        except KeyboardInterrupt:
            observer_interrupted = True
        finally:
            cleanup, cleanup_interrupted = _cleanup(
                resource, backend, options, all_channels if group else attempted, group=group,
                output_observer=output_observer,
            )
            details["cleanup"] = cleanup
        try:
            report(details, "cleanup", "completed")
        except KeyboardInterrupt:
            observer_interrupted = True
        cleanup_interrupted = cleanup_interrupted or observer_interrupted
    details["results"] = results
    step_error = _step_failure(details, *failure) if failure is not None else None
    if cleanup_interrupted and (
        step_error is None or not isinstance(step_error.cause, OperationInterrupted)
    ):
        message = "Software sequence interrupted during output cleanup."
        if step_error is None:
            raise SoftwareSequenceError(SoftwareSequenceInterrupted(message), details)
        cause = SoftwareSequenceInterrupted(
            f"{message} {step_error}", backend=step_error.backend, transport=step_error.transport,
            internal_reason=step_error.cause.internal_reason,
        ).attach_cleanup_errors(step_error.cleanup_errors)
        raise SoftwareSequenceError(cause, step_error.details) from step_error
    if step_error is not None:
        raise step_error
    if cleanup["errors"]:
        raise SoftwareSequenceError(
            VisaCleanupError("Software sequence output cleanup failed."), details
        )
    return dict(details, status="completed", executed=True)


def plan_software_sequence(document: object, model: str, *, product_live: bool = False) -> dict[str, object]:
    """Plan without instrument access.

    ``product_live`` is retained for call compatibility; the opened steps
    are admitted in Product Live within the planning model's capabilities.
    """
    return run_software_sequence(document, model=model, _product_live_plan=product_live)
