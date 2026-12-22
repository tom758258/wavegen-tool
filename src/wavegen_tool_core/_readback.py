"""Status parsing, settings queries and configuration readback comparisons."""

from __future__ import annotations

from collections.abc import Callable
import csv
from decimal import Context, Decimal, InvalidOperation
from fractions import Fraction
from io import StringIO
from itertools import pairwise
import math
import re
from typing import TYPE_CHECKING

from wavegen_tool_core import _limits as limits
from wavegen_tool_core._limits import (
    AM_MAX_READBACK_DEPTH_PERCENT,
    BURST_MAX_COUNT,
    BURST_MAX_PERIOD_S,
    BURST_MIN_COUNT,
    BURST_MIN_PERIOD_S,
    ERROR_QUEUE_MAX_READS_MAX,
    ERROR_QUEUE_MAX_READS_MIN,
    FREQUENCY_LIST_MAX_DWELL_S,
    FREQUENCY_LIST_MAX_POINTS,
    FREQUENCY_LIST_MIN_DWELL_S,
    FREQUENCY_LIST_MIN_FREQUENCY_HZ,
    PULSE_TIMING_ABS_TOLERANCE_S,
    PULSE_TIMING_REL_TOLERANCE,
    SINE_SWEEP_HOLD_RETURN_MAX_TIME_S,
    SINE_SWEEP_MIN_TIME_S,
    TRIGGER_DELAY_MAX_S,
    TRIGGER_MAX_TIMER_S,
    TRIGGER_MIN_TIMER_S,
)
from wavegen_tool_core._modulation import (
    _minimum_burst_period,
    _modulation_max_frequency,
    _validate_bpsk_phase_shift,
    _validate_fm_deviation,
    _validate_pm_deviation,
    _validate_pm_frequency,
    _validate_pwm_deviation,
)
from wavegen_tool_core._modulation_shapes import MODULATION_SHAPE_SCPI
from wavegen_tool_core._results import IdentificationResult, SystemErrorEntry
from wavegen_tool_core._sweep import _maximum_sweep_time
from wavegen_tool_core._validation import (
    _capabilities_for_identity,
    _channelize_commands,
    _command_fraction,
    _format_scpi_number,
    _normalize_output_load,
    _validate_channel,
    _validate_vpp_levels,
)
from wavegen_tool_core._waveforms import (
    _validate_prbs_timing,
    _validate_pulse_timing,
    _validate_square_duty,
)
from wavegen_tool_core.errors import (
    ErrorQueueQueryError,
    StatusQueryError,
    WaveformParameterError,
    WaveformVerificationError,
)

if TYPE_CHECKING:
    from wavegen_tool_core.capabilities import WavegenCapabilities
    from wavegen_tool_core.visa import VisaSession


def _normalize_error_queue_max_reads(value: object) -> int:
    """Return a validated 1..100 SYSTem:ERRor? read cap."""

    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("max_reads must be an integer between 1 and 100.")
    if not ERROR_QUEUE_MAX_READS_MIN <= value <= ERROR_QUEUE_MAX_READS_MAX:
        raise ValueError("max_reads must be an integer between 1 and 100.")
    return int(value)


def _parse_error_queue_entry(raw_response: str) -> SystemErrorEntry:
    """Parse one SYSTem:ERRor? response into code and message."""

    if not isinstance(raw_response, str) or not raw_response.strip():
        raise ErrorQueueQueryError(
            "SYSTem:ERRor? returned an empty response."
        )

    try:
        rows = list(csv.reader(StringIO(raw_response), strict=True))
    except csv.Error as exc:
        raise ErrorQueueQueryError(
            "Malformed SYSTem:ERRor? response: invalid CSV."
        ) from exc
    if len(rows) != 1 or len(rows[0]) != 2:
        raise ErrorQueueQueryError(
            "Malformed SYSTem:ERRor? response: expected code and message."
        )

    code_field, message = rows[0]
    code_field = code_field.strip()
    sign = code_field[:1]
    digits = code_field[1:] if sign in {"+", "-"} else code_field
    if not digits or not digits.isascii() or not digits.isdecimal():
        raise ErrorQueueQueryError(
            "Malformed SYSTem:ERRor? response: missing numeric code."
        )
    try:
        code = int(code_field)
    except ValueError as exc:
        raise ErrorQueueQueryError(
            "Malformed SYSTem:ERRor? response: non-integer code."
        ) from exc
    return SystemErrorEntry(
        code=code,
        message=message,
        raw_response=raw_response,
    )


def _parse_status_text(response: object, field: str) -> str:
    if not isinstance(response, str) or not response.strip():
        raise StatusQueryError(f"Malformed status response for {field}.")
    return response.strip()


def _parse_status_output(response: object) -> str:
    value = _parse_status_text(response, "output state")
    try:
        return {"0": "off", "1": "on"}[value]
    except KeyError as exc:
        raise StatusQueryError(
            "Malformed status response for output state."
        ) from exc


def _read_main_output_state(session: VisaSession, channel: int) -> str:
    return _parse_status_output(session.query(f"OUTPut{channel}?"))


def _parse_status_function(response: object) -> str:
    return _parse_status_text(response, "function").upper()


_SCPI_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?")
_SCPI_INFINITY = Decimal("9.9e37")


def _parse_scpi_decimal(response: object, *, allow_infinity: bool = False) -> Decimal:
    """Keep discrete values exact and reject Python-only syntax and SCPI special replies."""
    if not isinstance(response, str) or not _SCPI_NUMBER.fullmatch(response.strip()):
        raise ValueError("Invalid SCPI number.")
    try:
        value = Decimal(response.strip(), context=Context(traps=[InvalidOperation]))
    except InvalidOperation as exc:
        raise ValueError("Invalid SCPI number.") from exc
    if not value.is_finite():
        raise ValueError("Non-finite SCPI number.")
    if allow_infinity and value == _SCPI_INFINITY:
        return value
    number = float(value)
    if not math.isfinite(number) or abs(number) >= float(_SCPI_INFINITY) or (value and number == 0):
        raise ValueError("SCPI number is out of range.")
    return value


def _parse_status_decimal(
    response: object, field: str, *, allow_infinity: bool = False,
    minimum: float | None = None, maximum: float | None = None,
) -> Decimal:
    try:
        value = _parse_scpi_decimal(response, allow_infinity=allow_infinity)
    except ValueError as exc:
        raise StatusQueryError(f"Malformed status response for {field}.") from exc
    if (
        minimum is not None and value < Decimal(str(minimum))
        or maximum is not None and value > Decimal(str(maximum))
    ):
        raise StatusQueryError(f"Invalid number for {field}.")
    return value


def _parse_status_number(
    response: object, field: str, *,
    minimum: float | None = None, maximum: float | None = None,
) -> float:
    return float(_parse_status_decimal(response, field, minimum=minimum, maximum=maximum))


def _parse_status_unit(response: object) -> str:
    unit = _parse_status_text(response, "amplitude unit").upper()
    if unit not in {"VPP", "VRMS", "DBM"}:
        raise StatusQueryError("Malformed status response for amplitude unit.")
    return unit


def _parse_status_load(response: object) -> str:
    load = _parse_status_decimal(response, "output-load setting", allow_infinity=True)
    if load == _SCPI_INFINITY:
        return "high-z"
    try:
        return _normalize_output_load(float(load))
    except WaveformParameterError as exc:
        raise StatusQueryError("Malformed status response for output-load setting.") from exc


def _parse_pulse_timing(response: object) -> Fraction:
    value = Fraction(_parse_scpi_decimal(response))
    if value <= 0:
        raise ValueError("response must be a positive number")
    return value


def _parse_pulse_verification_number(response: object) -> Fraction:
    return _parse_pulse_timing(response)


def _parse_phase_verification_number(response: object) -> Fraction:
    return Fraction(_parse_scpi_decimal(response))


def _query_pulse_verification(
    session: VisaSession,
    command: str,
    field: str,
    parser: Callable[[object], object],
    *,
    output_state: str | None = None,
) -> object:
    try:
        response = session.query(command)
    except Exception as exc:
        raise WaveformVerificationError(
            f"Pulse verification query {command} failed or timed out.",
            output_state=output_state,
        ) from exc
    try:
        return parser(response)
    except Exception as exc:
        raise WaveformVerificationError(
            f"Malformed Pulse verification response for {field}.",
            output_state=output_state,
        ) from exc


def _pulse_values_match(
    expected: Fraction, observed: float | Fraction, rel_tolerance: float, abs_tolerance: float,
) -> bool:
    # Compare transmitted and reported decimals without rounding either side
    # of the inclusive 100 ps and 1 microhertz boundaries to binary floats.
    if not isinstance(observed, Fraction):
        observed = Fraction(str(observed))
    tolerance = max(
        _command_fraction(abs_tolerance),
        _command_fraction(rel_tolerance) * max(abs(expected), abs(observed)),
    )
    return abs(expected - observed) <= tolerance


def _validate_pulse_edge_maximum(
    requested: float,
    maximum: float | Fraction,
    label: str,
    context: IdentificationResult,
) -> None:
    expected = _command_fraction(requested)
    if expected <= maximum or _pulse_values_match(
        expected, maximum, PULSE_TIMING_REL_TOLERANCE, PULSE_TIMING_ABS_TOLERANCE_S,
    ):
        return
    raise WaveformVerificationError(
        f"Requested {label} edge time "
        f"{_format_scpi_number(requested)} s exceeds instrument maximum "
        f"{_format_scpi_number(float(maximum))} s.",
        backend=context.backend,
        transport=context.transport,
        identity=context.identity,
    )


def _verify_pulse_readback(
    field: str,
    requested: float | Fraction,
    actual: float | Fraction,
    *,
    rel_tolerance: float,
    abs_tolerance: float,
    context: IdentificationResult,
) -> None:
    expected = requested if isinstance(requested, Fraction) else _command_fraction(requested)
    if _pulse_values_match(expected, actual, rel_tolerance, abs_tolerance):
        return
    raise WaveformVerificationError(
        f"Pulse readback mismatch for {field}: requested "
        f"{_format_scpi_number(float(requested))}, actual {_format_scpi_number(float(actual))}.",
        backend=context.backend,
        transport=context.transport,
        identity=context.identity,
        output_state="off",
    )


def _readback_query(session: VisaSession, command: str) -> str:
    try:
        response = session.query(command)
    except Exception as exc:
        raise StatusQueryError(f"Settings query {command} failed or timed out.") from exc
    return _parse_status_text(response, command)


def _readback_choice(session: VisaSession, command: str, choices: dict[str, str]) -> str:
    value = _readback_query(session, command).upper()
    try:
        return choices[value]
    except KeyError as exc:
        raise StatusQueryError(f"Settings query {command} returned an unknown value.") from exc


def _readback_number(
    session: VisaSession, command: str, *,
    minimum: float | None = None, maximum: float | None = None,
) -> float:
    return _parse_status_number(
        _readback_query(session, command), command, minimum=minimum, maximum=maximum,
    )


def _readback_phase(session: VisaSession, command: str) -> tuple[float, str]:
    unit = _readback_choice(session, "UNIT:ANGLe?", {
        "DEG": "DEG", "DEGREE": "DEG", "RAD": "RAD", "RADIAN": "RAD",
    })
    return _phase_degrees(_readback_query(session, command), command, unit), unit


def _phase_degrees(response: str, command: str, unit: str) -> float:
    if unit.startswith("DEG"):
        return _parse_status_number(response, command, minimum=-limits.PHASE_MAX_ABS_DEG,
                                    maximum=limits.PHASE_MAX_ABS_DEG)
    phase = math.degrees(_parse_status_number(response, command))
    if not math.isfinite(phase) or abs(phase) > limits.PHASE_MAX_ABS_DEG + 1e-9:
        raise StatusQueryError(f"Settings query {command} returned an invalid phase.")
    # Allow harmless conversion rounding only for radians at the endpoints.
    return max(-limits.PHASE_MAX_ABS_DEG, min(limits.PHASE_MAX_ABS_DEG, phase))


_ADVANCED_MODULATION_PREFIXES = (
    "AM",
    "FM",
    "PM",
    "FSKey",
    "BPSK",
    "PWM",
    "SUM",
    "BURSt",
)


def _advanced_mode_readback_fields(
    commands: tuple[str, ...], *, channel: int = 1
) -> dict[str, str]:
    """Select the active mode and the carrier fields needed for its limits."""

    source = f"SOURce{channel}:"
    trigger = f"TRIGger{channel}:"
    enabled = [
        name
        for name in _ADVANCED_MODULATION_PREFIXES
        if f"{source}{name}:STATe ON" in commands
    ]
    if len(enabled) > 1:
        raise WaveformParameterError("Only one Advanced Mode may be verified.")
    active = enabled[0] if enabled else None

    if active is not None:
        prefixes = (f"{source}{active}:",)
        if active == "BURSt":
            prefixes += (trigger,)
    else:
        frequency_modes = [
            command.split(" ", 1)[1]
            for command in commands
            if command.startswith(f"{source}FREQuency:MODE ")
        ]
        frequency_mode = frequency_modes[-1].upper() if frequency_modes else "CW"
        if frequency_mode == "LIST":
            prefixes = (
                f"{source}LIST:",
                f"{source}FREQuency:MODE",
                trigger,
            )
        elif frequency_mode == "SWEEP":
            prefixes = (
                f"{source}FREQuency:STARt",
                f"{source}FREQuency:STOP",
                f"{source}SWEep:",
                f"{source}FREQuency:MODE",
                trigger,
            )
        else:
            raise WaveformParameterError(
                "Advanced Mode readback requires AM, FM, PM, FSK, BPSK, "
                "PWM, Sum, Burst, Sweep, or List Sweep."
            )

    selected: dict[str, str] = {}
    for command in commands:
        header, separator, expected = command.partition(" ")
        if separator and any(header.startswith(prefix) for prefix in prefixes):
            selected[header] = expected
    # Include the carrier values needed to check joint limits. Pulse timing
    # already has dedicated verification and is passed through by its caller.
    dependencies = set()
    if active == "FM" or source + "PM:INTernal:FREQuency" in selected:
        dependencies.add(source + "FREQuency")
    if source + "BURSt:NCYCles" in selected and source + "FUNCtion PULSe" not in commands:
        dependencies.add(source + "FREQuency")
    if active == "BURSt" and source + "FUNCtion PRBS" in commands:
        dependencies.update({source + "FUNCtion:PRBS:BRATe", source + "FUNCtion:PRBS:TRANsition:BOTH"})
    if active in {"FM", "FSKey", "BURSt"} and source + "FUNCtion SQUare" in commands:
        dependencies.update({source + "FREQuency", source + "FUNCtion:SQUare:DCYCle"})
    if active == "SUM":
        dependencies.update({source + "VOLTage", source + "VOLTage:OFFSet",
                             source + "VOLTage:UNIT", f"OUTPut{channel}:LOAD"})
    if dependencies:
        for command in commands:
            header, _, value = command.partition(" ")
            if header in dependencies:
                selected[header] = value
    if not selected:
        raise WaveformParameterError("No active Advanced Mode settings to verify.")
    return selected


_READBACK_ENUM_ALIASES = {
    "INT": "INTERNAL",
    "EXT": "EXTERNAL",
    "SIN": "SINUSOID",
    "SQU": "SQUARE",
    "TRI": "TRIANGLE",
    "NOIS": "NOISE",
    "NRAM": "NRAMP",
    "SINE": "SINUSOID",
    "TRIG": "TRIGGERED",
    "GAT": "GATED",
    "IMM": "IMMEDIATE",
    "TIM": "TIMER",
    "POS": "POSITIVE",
    "NEG": "NEGATIVE",
    "NORM": "NORMAL",
    "INV": "INVERTED",
    "LIN": "LINEAR",
    "LOG": "LOGARITHMIC",
    "SWE": "SWEEP",
    "FIX": "CW",
    "FIXED": "CW",
    "1": "ON",
    "0": "OFF",
}


_MODULATION_SHAPE_READBACK = {
    command.upper(): shape for shape, command in MODULATION_SHAPE_SCPI.items()
}
_MODULATION_SHAPE_READBACK.update(UPRAMP="up-ramp", DOWNRAMP="down-ramp")


def _canonical_readback_enum(value: str) -> str:
    normalized = value.strip().upper()
    return _READBACK_ENUM_ALIASES.get(normalized, normalized)


def _select_active_advanced_mode(choice, prefix: str) -> str:
    """Read mutually exclusive mode flags using the caller's strict enum reader."""
    modes = [
        name for name in _ADVANCED_MODULATION_PREFIXES
        if choice(prefix + name + ":STATe", frozenset({"ON", "OFF"})) == "on"
    ]
    frequency_mode = choice(prefix + "FREQuency:MODE", frozenset({"CW", "LIST", "SWEEP"}))
    if len(modes) > 1 or (modes and frequency_mode != "cw"):
        raise WaveformVerificationError("Advanced Mode instrument state is ambiguous.")
    return modes[0] if modes else frequency_mode.upper()


def _read_advanced_mode_session(
    session: VisaSession, context: IdentificationResult, channel: int, *, exact_timing: bool = False,
) -> tuple[int, str, dict[str, object]]:
    capabilities = _capabilities_for_identity(context.identity)
    selected = _validate_channel(
        channel, capabilities, context.identity.model
    )
    prefix = f"SOURce{selected}:"
    fields: dict[str, object] = {}

    def raw(header: str) -> str:
        command = f"{header}?"
        try:
            response = session.query(command)
        except Exception as exc:
            raise StatusQueryError(
                f"Advanced Mode query {command} failed or timed out.",
                backend=context.backend,
                transport=context.transport,
                identity=context.identity,
            ) from exc
        if not isinstance(response, str) or not response.strip():
            raise StatusQueryError(
                f"Advanced Mode query {command} returned an invalid response.",
                backend=context.backend,
                transport=context.transport,
                identity=context.identity,
            )
        return response.strip()

    def choice(header: str, allowed: frozenset[str]) -> str:
        value = _canonical_readback_enum(raw(header))
        if value not in allowed:
            raise StatusQueryError(
                f"Advanced Mode query {header}? returned an unknown value.",
                backend=context.backend,
                transport=context.transport,
                identity=context.identity,
            )
        return value.lower()

    def number(
        header: str, *, minimum: float | None = None, maximum: float | None = None,
    ) -> float | Fraction:
        value = _parse_status_decimal(raw(header), header + "?", minimum=minimum, maximum=maximum)
        return Fraction(value) if exact_timing else float(value)

    try:
        active = _select_active_advanced_mode(choice, prefix)
    except WaveformVerificationError as exc:
        raise StatusQueryError(
            str(exc), backend=context.backend, transport=context.transport,
            identity=context.identity,
        ) from exc
    if active == "CW":
        return selected, "CW", fields

    if active in {"AM", "FM", "PM", "FSKey", "BPSK", "PWM", "SUM"}:
        source_values = frozenset({"INTERNAL", "EXTERNAL"})
        if capabilities.channel_count == 2 and active in {"AM", "FM", "PM", "PWM", "SUM"}:
            source_values |= {f"CH{3-selected}"}
        source = choice(prefix + active + ":SOURce", source_values)
        fields["source"] = source
        if source == "internal":
            if active not in {"FSKey", "BPSK"}:
                internal_function = choice(
                    prefix + active + ":INTernal:FUNCtion",
                    frozenset({
                        "SINUSOID", "SQUARE", "TRIANGLE", "RAMP",
                        "NOISE", "PRBS", "ARB", "NRAMP", "UPRAMP", "DOWNRAMP",
                    }),
                )
                fields["internal_function"] = internal_function
                shape = _MODULATION_SHAPE_READBACK.get(internal_function.upper())
                if shape is not None:
                    fields["shape"] = shape
                # The legacy field is Hz except for PRBS (bit/s). Keep the
                # field name for compatibility; the contract and metadata
                # describe the unit according to internal_function.
                fields["internal_frequency_hz"] = number(
                    prefix + active + ":INTernal:FREQuency", minimum=0.0,
                )
            else:
                fields["rate_hz"] = number(
                    prefix + active + ":INTernal:RATE", minimum=0.0,
                )
        specific = {
            "AM": ("depth_percent", "DEPTh"),
            "FM": ("deviation_hz", "DEViation"),
            "PM": ("deviation_deg", "DEViation"),
            "FSKey": ("hop_frequency_hz", "FREQuency"),
            "BPSK": ("phase_shift_deg", "PHASe"),
            "PWM": ("deviation_s", "DEViation"),
            "SUM": ("amplitude_percent", "AMPLitude"),
        }
        field, suffix = specific[active]
        # Readback is not limited to our narrower configuration admission.
        # Trueform AM can report a valid depth above 100%, up to 120%.
        fields[field] = number(
            prefix + active + ":" + suffix, minimum=0.0,
            maximum=AM_MAX_READBACK_DEPTH_PERCENT if active == "AM" else None,
        )
        if active == "AM":
            dssc = choice(prefix + "AM:DSSC", frozenset({"ON", "OFF"}))
            return selected, "AM-DSSC" if dssc == "on" else "AM", fields
        return selected, "FSK" if active == "FSKey" else active, fields

    if active == "BURSt":
        burst_mode = choice(
            prefix + "BURSt:MODE", frozenset({"TRIGGERED", "GATED"})
        )
        fields["burst_mode"] = "counted" if burst_mode == "triggered" else "gated"
        # Noise gated Burst has no effective start phase. Do not query or
        # expose a retained phase setting as an active parameter.
        if burst_mode != "gated" or _canonical_readback_enum(raw(prefix + "FUNCtion")) != "NOISE":
            fields["phase_deg"], _ = _readback_phase(session, prefix + "BURSt:PHASe?")
        if burst_mode == "gated":
            fields["gate_polarity"] = choice(
                prefix + "BURSt:GATE:POLarity",
                frozenset({"NORMAL", "INVERTED"}),
            )
        else:
            count_reply = raw(prefix + "BURSt:NCYCles")
            if count_reply.upper() in {"INF", "INFINITY", "+INF", "+INFINITY"}:
                fields["count"] = "infinite"
            else:
                count = _parse_status_decimal(count_reply, "Burst cycle count", allow_infinity=True)
                if count == _SCPI_INFINITY:
                    fields["count"] = "infinite"
                elif BURST_MIN_COUNT <= count <= BURST_MAX_COUNT and count == count.to_integral_value():
                    fields["count"] = int(count)
                else:
                    raise StatusQueryError("Advanced Mode Burst cycle count is invalid.")
            trigger = choice(
                f"TRIGger{selected}:SOURce",
                frozenset({"IMMEDIATE", "BUS", "TIMER", "EXTERNAL"}),
            )
            fields["trigger_source"] = trigger
            fields["trigger_delay_s"] = number(
                f"TRIGger{selected}:DELay", minimum=0, maximum=TRIGGER_DELAY_MAX_S,
            )
            if trigger == "immediate":
                fields["period_s"] = number(
                    prefix + "BURSt:INTernal:PERiod", minimum=BURST_MIN_PERIOD_S, maximum=BURST_MAX_PERIOD_S,
                )
            elif trigger == "timer":
                fields["trigger_timer_s"] = number(
                    f"TRIGger{selected}:TIMer", minimum=TRIGGER_MIN_TIMER_S, maximum=TRIGGER_MAX_TIMER_S,
                )
            elif trigger == "external":
                fields["trigger_slope"] = choice(
                    f"TRIGger{selected}:SLOPe",
                    frozenset({"POSITIVE", "NEGATIVE"}),
                )
        return selected, "BURST", fields

    if active == "SWEEP":
        fields["start_frequency_hz"] = number(
            prefix + "FREQuency:STARt", minimum=FREQUENCY_LIST_MIN_FREQUENCY_HZ,
            maximum=capabilities.max_sine_square_pulse_noise_frequency_hz,
        )
        fields["stop_frequency_hz"] = number(
            prefix + "FREQuency:STOP", minimum=FREQUENCY_LIST_MIN_FREQUENCY_HZ,
            maximum=capabilities.max_sine_square_pulse_noise_frequency_hz,
        )
        if fields["start_frequency_hz"] == fields["stop_frequency_hz"]:
            raise StatusQueryError("Sweep start and stop frequencies must be distinct.")
        fields["spacing"] = choice(
            prefix + "SWEep:SPACing",
            frozenset({"LINEAR", "LOGARITHMIC"}),
        )
        fields["sweep_time_s"] = number(
            prefix + "SWEep:TIME", minimum=SINE_SWEEP_MIN_TIME_S,
            maximum=_maximum_sweep_time(fields["spacing"]),
        )
        fields["hold_time_s"] = number(
            prefix + "SWEep:HTIMe", minimum=0, maximum=SINE_SWEEP_HOLD_RETURN_MAX_TIME_S,
        )
        fields["return_time_s"] = number(
            prefix + "SWEep:RTIMe", minimum=0, maximum=SINE_SWEEP_HOLD_RETURN_MAX_TIME_S,
        )
        fields["trigger_delay_s"] = number(
            f"TRIGger{selected}:DELay", minimum=0, maximum=TRIGGER_DELAY_MAX_S,
        )
    elif active == "LIST":
        points = _list_frequencies(
            raw(prefix + "LIST:FREQuency"), capabilities.max_sine_square_pulse_noise_frequency_hz,
        )
        fields["frequencies_hz"] = points if exact_timing else [float(point) for point in points]
        # Keep the original precision until we know whether dwell is active.
        dwell = _parse_status_decimal(raw(prefix + "LIST:DWELl"), "LIST dwell")
        fields["dwell_s"] = Fraction(dwell) if exact_timing else float(dwell)
    else:
        raise StatusQueryError(
            "Advanced Mode frequency mode is unsupported.",
            backend=context.backend,
            transport=context.transport,
            identity=context.identity,
        )
    trigger = choice(
        f"TRIGger{selected}:SOURce",
        frozenset({"IMMEDIATE", "BUS", "TIMER", "EXTERNAL"}),
    )
    fields["trigger_source"] = trigger
    # Bus retains a dwell setting but does not use it.
    if (
        active == "LIST" and trigger == "immediate"
        and not Decimal(str(FREQUENCY_LIST_MIN_DWELL_S)) <= dwell <= Decimal(str(FREQUENCY_LIST_MAX_DWELL_S))
    ):
        raise StatusQueryError("Invalid List Sweep dwell time.")
    if trigger == "timer":
        fields["trigger_timer_s"] = number(
            f"TRIGger{selected}:TIMer", minimum=TRIGGER_MIN_TIMER_S, maximum=TRIGGER_MAX_TIMER_S,
        )
    elif trigger == "external":
        fields["trigger_slope"] = choice(
            f"TRIGger{selected}:SLOPe",
            frozenset({"POSITIVE", "NEGATIVE"}),
        )
    return selected, active, fields


def _list_frequencies(response: str, maximum: float) -> list[Fraction]:
    points = response.split(",", FREQUENCY_LIST_MAX_POINTS)
    if len(points) > FREQUENCY_LIST_MAX_POINTS:
        raise StatusQueryError("Advanced Mode LIST has too many frequencies.")
    return [
        Fraction(_parse_status_decimal(
            point, "LIST frequency", minimum=FREQUENCY_LIST_MIN_FREQUENCY_HZ, maximum=maximum,
        ))
        for point in points
    ]


def _validate_list_readback(
    replies: dict[str, str], channel: int, maximum: float, *, steps: tuple[float, ...] | None = None,
) -> Fraction:
    """Check the list before use. Only generated steps require strict ordering."""
    source = f"SOURce{channel}:"
    points = _list_frequencies(replies[source + "LIST:FREQuency"], maximum)
    if source + "LIST:DWELl" in replies:
        _parse_status_decimal(replies[source + "LIST:DWELl"], "LIST dwell",
                              minimum=FREQUENCY_LIST_MIN_DWELL_S, maximum=FREQUENCY_LIST_MAX_DWELL_S)
    if steps is not None:
        _parse_status_decimal(replies[source + "FREQuency"], "Frequency Step start",
                              minimum=FREQUENCY_LIST_MIN_FREQUENCY_HZ, maximum=maximum)
        ascending = steps[0] < steps[-1]
        if any(a >= b if ascending else a <= b for a, b in pairwise(points)):
            raise StatusQueryError("Frequency Step readback lost its step direction.")
    return max(points)


def _validate_advanced_readback(
    commands: tuple[str, ...], replies: dict[str, str], capabilities: WavegenCapabilities,
    channel: int, pulse_timing: tuple[Fraction, Fraction, Fraction, Fraction] | None,
    *, pending_waveform_headers: tuple[str, ...] = (),
) -> None:
    """Enforce hard limits even when every reply is close to the requested value."""
    source = f"SOURce{channel}:"
    timer = f"TRIGger{channel}:TIMer"
    mode = next((name for name in _ADVANCED_MODULATION_PREFIXES
                 if f"{source}{name}:STATe" in replies), None)

    def number(header: str, minimum: float | None = None, maximum: float | None = None) -> Fraction:
        value = Fraction(_parse_scpi_decimal(replies[header]))
        if (minimum is not None and value < _command_fraction(minimum)
                or maximum is not None and value > _command_fraction(maximum)):
            raise WaveformParameterError(f"{header} returned {replies[header].strip()[:80]} outside its permitted range.")
        return value

    plan = dict(command.split(" ", 1) for command in commands if " " in command)
    carrier = {"SIN": "sine", "SQUare": "square", "RAMP": "ramp", "TRIangle": "triangle",
               "PRBS": "prbs", "PULSe": "pulse"}[plan[source + "FUNCtion"]]
    if mode is None:
        maximum = _modulation_max_frequency(carrier, capabilities)
        if source + "LIST:FREQuency" in replies:
            peak = _validate_list_readback(replies, channel, maximum)
        else:
            frequency = source + "FREQuency"
            start, stop = frequency + ":STARt", frequency + ":STOP"
            points = [number(key, FREQUENCY_LIST_MIN_FREQUENCY_HZ, maximum) for key in (start, stop)]
            if (points[0] < points[1]) != (Fraction(plan[start]) < Fraction(plan[stop])):
                raise WaveformParameterError("Sweep readback reversed direction.")
            peak = max(points)
            sweep = source + "SWEep:"
            spacing = _canonical_readback_enum(replies[sweep + "SPACing"]).lower()
            limit = _maximum_sweep_time(spacing)
            duration = (
                number(sweep + "TIME", SINE_SWEEP_MIN_TIME_S, limit)
                + number(sweep + "HTIMe", 0, SINE_SWEEP_HOLD_RETURN_MAX_TIME_S)
                + number(sweep + "RTIMe", 0, SINE_SWEEP_HOLD_RETURN_MAX_TIME_S)
            )
            if duration > limit:
                raise WaveformParameterError("Sweep readback exceeds the total time limit.")
            if timer in replies and number(timer, TRIGGER_MIN_TIMER_S, TRIGGER_MAX_TIMER_S) < duration:
                raise WaveformParameterError("Trigger timer is too short for the observed sweep.")
        # When duty is also queried, _verify_waveform_limits checks it against
        # these observed endpoints. Use the plan only for an unqueried duty.
        duty = source + "FUNCtion:SQUare:DCYCle"
        if carrier == "square" and duty not in pending_waveform_headers:
            _validate_square_duty(Fraction(plan[duty]), peak)
        return

    prefix = source + mode + ":"

    def carrier_rate() -> Fraction:
        if pulse_timing is not None:
            return pulse_timing[0]
        if carrier == "prbs":
            return number(source + "FUNCtion:PRBS:BRATe", *limits.PRBS_BIT_RATE_RANGE_BPS)
        return number(source + "FREQuency", limits.MODULATION_MIN_FREQUENCY_HZ,
                      _modulation_max_frequency(carrier, capabilities))

    if pulse_timing is not None:
        _validate_pulse_timing(*pulse_timing, capabilities=capabilities)
    if carrier == "prbs" and source + "FUNCtion:PRBS:BRATe" in replies:
        _validate_prbs_timing(carrier_rate(), number(source + "FUNCtion:PRBS:TRANsition:BOTH"))
    duty = source + "FUNCtion:SQUare:DCYCle"
    if duty in replies:
        peak = carrier_rate()
        if mode == "FM":
            peak += number(prefix + "DEViation")
        elif mode == "FSKey":
            peak = max(peak, number(prefix + "FREQuency"))
        _validate_square_duty(number(duty), peak)

    internal = prefix + "INTernal:FREQuency"
    if internal in replies:
        shape = _MODULATION_SHAPE_READBACK[plan[prefix + "INTernal:FUNCtion"].upper()]
        frequency = number(internal, limits.MODULATION_MIN_FREQUENCY_HZ,
                           _modulation_max_frequency(shape, capabilities))
        if mode == "PM":
            _validate_pm_frequency(carrier_rate(), frequency)

    if mode == "AM":
        number(prefix + "DEPTh", 0, limits.AM_MAX_CONFIG_DEPTH_PERCENT)
    elif mode == "FM":
        _validate_fm_deviation(carrier, carrier_rate(), number(prefix + "DEViation"), capabilities)
    elif mode == "PM":
        _validate_pm_deviation(number(prefix + "DEViation"))
    elif mode == "FSKey":
        number(prefix + "INTernal:RATE", limits.FSK_MIN_RATE_HZ, limits.FSK_MAX_RATE_HZ)
        number(prefix + "FREQuency", limits.MODULATION_MIN_FREQUENCY_HZ,
               _modulation_max_frequency(carrier, capabilities))
    elif mode == "BPSK":
        number(prefix + "INTernal:RATE", limits.BPSK_MIN_RATE_HZ, limits.BPSK_MAX_RATE_HZ)
        _validate_bpsk_phase_shift(number(prefix + "PHASe"))
    elif mode == "PWM":
        if pulse_timing is None:
            raise WaveformParameterError("PWM verification requires pulse timing readback.")
        _validate_pwm_deviation(*pulse_timing, number(prefix + "DEViation"))
    elif mode == "SUM":
        percent = number(prefix + "AMPLitude", 0, limits.SUM_MAX_AMPLITUDE_PERCENT)
        load = _parse_status_load(replies[f"OUTPut{channel}:LOAD"])
        amplitude = number(source + "VOLTage")
        offset = number(source + "VOLTage:OFFSet")
        _validate_vpp_levels(amplitude, offset, load, "Carrier")
        _validate_vpp_levels(amplitude * (1 + percent / 100), offset, load, "Sum")
    elif mode == "BURSt" and prefix + "NCYCles" in replies:
        rate = carrier_rate()
        count = number(prefix + "NCYCles")
        if carrier in {"sine", "square"} and rate > limits.BURST_MAX_SINE_SQUARE_FREQUENCY_HZ:
            raise WaveformParameterError("Burst carrier exceeds its maximum frequency.")
        if prefix + "INTernal:PERiod" in replies:
            duration = number(prefix + "INTernal:PERiod", limits.BURST_MIN_PERIOD_S, limits.BURST_MAX_PERIOD_S)
        elif timer in replies:
            duration = number(timer, limits.TRIGGER_MIN_TIMER_S, limits.TRIGGER_MAX_TIMER_S)
        else:
            return
        if (rate < _command_fraction(limits.BURST_MIN_CARRIER_RATE_HZ)
                or duration < _minimum_burst_period(int(count), rate)):
            raise WaveformParameterError("Burst period or trigger timer is too short for the carrier.")


def _trigger_delay_matches(actual: Fraction, expected: Fraction) -> bool:
    return (0 <= actual <= limits.TRIGGER_DELAY_MAX_S
            and abs(actual - expected) <= Fraction(1, 1_000_000_000))


def _configuration_readback_matches(header: str, expected: str, response: str) -> bool:
    actual = response.strip()
    if not actual:
        return False
    if header.endswith(":LOAD"):
        try:
            return _parse_status_load(actual) == ("high-z" if expected == "INF" else expected)
        except StatusQueryError:
            return False
    if header.endswith(":LIST:FREQuency"):
        try:
            expected_points = tuple(float(item.strip()) for item in expected.split(","))
            actual_points = tuple(float(_parse_scpi_decimal(item)) for item in actual.split(",", FREQUENCY_LIST_MAX_POINTS))
        except (ValueError, OverflowError):
            return False
        return (
            len(expected_points) == len(actual_points)
            and all(
                math.isclose(
                    request,
                    value,
                    rel_tol=1e-4,
                    abs_tol=1e-12,
                )
                for request, value in zip(expected_points, actual_points)
            )
        )

    try:
        expected_number = float(expected)
    except (ValueError, OverflowError):
        expected_enum = _canonical_readback_enum(expected)
        actual_enum = _canonical_readback_enum(actual)
        if header.endswith(":INTernal:FUNCtion"):
            expected_enum = _MODULATION_SHAPE_READBACK.get(expected_enum, expected_enum)
            actual_enum = _MODULATION_SHAPE_READBACK.get(actual_enum, actual_enum)
        return expected_enum == actual_enum
    try:
        exact = _parse_scpi_decimal(actual)
    except ValueError:
        return False
    if header.endswith(":BURSt:PHASe"):
        return exact == Decimal(expected)
    if header.endswith((":BURSt:NCYCles", ":COUNt")):
        return exact == Decimal(expected) and exact == exact.to_integral_value()
    if header.startswith("TRIGger") and header.endswith(":DELay"):
        return _trigger_delay_matches(Fraction(exact), Fraction(expected))
    actual_number = float(exact)
    return math.isclose(
        expected_number, actual_number, rel_tol=1e-4, abs_tol=1e-12
    )


def _verify_configuration_readback(
    session: VisaSession, context: IdentificationResult, fields: dict[str, str], *,
    label: str, output_state: str | None = None,
) -> dict[str, str]:
    replies = {}
    # Fields describe one channel. A successful OFF write alone is not an observation.
    sweep_endpoint = None
    for header, expected in fields.items():
        query = f"{header}?"
        checking_output = header in {"OUTPut1", "OUTPut2"}
        try:
            actual = session.query(query)
        except Exception as exc:
            raise WaveformVerificationError(
                f"{label} readback failed for {query}: query error or timeout.",
                backend=context.backend,
                transport=context.transport,
                identity=context.identity,
                output_state=None if checking_output else output_state,
            ) from exc
        if checking_output:
            reply = _canonical_readback_enum(actual) if isinstance(actual, str) else ""
            output_state = {"ON": "on", "OFF": "off"}.get(reply)
        if not isinstance(actual, str) or not _configuration_readback_matches(
            header, expected, actual
        ):
            actual_label = repr(actual)[:120]
            raise WaveformVerificationError(
                f"{label} readback mismatch for {query}: "
                f"expected {expected!r}, actual {actual_label}.",
                backend=context.backend,
                transport=context.transport,
                identity=context.identity,
                output_state=output_state,
            )
        if header.endswith((":FREQuency:STARt", ":FREQuency:STOP")):
            endpoint = Decimal(actual.strip())
            if sweep_endpoint == endpoint:
                raise WaveformVerificationError(
                    "Sweep start and stop readbacks must be distinct.",
                    backend=context.backend, transport=context.transport,
                    identity=context.identity, output_state=output_state,
                )
            sweep_endpoint = endpoint
        replies[header] = actual
    return replies


def _verify_waveform_limits(
    context: IdentificationResult, channel: int, settings: dict[str, str], replies: dict[str, str],
    *, output_state: str | None = None, frequency: Fraction | None = None,
) -> None:
    """Check observed fields against their limits, using the plan for unqueried dependencies."""
    source = f"SOURce{channel}:"
    function = source + "FUNCtion:"
    values = settings | replies
    capabilities = _capabilities_for_identity(context.identity)
    ranges = {
        source + "PHASe": (-limits.PHASE_MAX_ABS_DEG, limits.PHASE_MAX_ABS_DEG),
        function + "RAMP:SYMMetry": limits.RAMP_SYMMETRY_RANGE_PERCENT,
        function + "NOISe:BANDwidth": (0.001, capabilities.max_sine_square_pulse_noise_frequency_hz),
    }
    try:
        for header, (low, high) in ranges.items():
            if header in replies:
                _parse_status_decimal(replies[header], header, minimum=low, maximum=high)
        header = function + "PRBS:TRANsition:BOTH"
        if header in replies:
            _validate_prbs_timing(
                Fraction(_parse_scpi_decimal(values[function + "PRBS:BRATe"])),
                Fraction(_parse_scpi_decimal(replies[header])),
            )
        header = source + "FREQuency"
        if header in replies:
            maximum = (limits.RAMP_TRIANGLE_MAX_FREQUENCY_HZ
                       if settings[source + "FUNCtion"] in {"RAMP", "TRIangle"}
                       else capabilities.max_sine_square_pulse_noise_frequency_hz)
            _parse_status_decimal(replies[header], header, minimum=FREQUENCY_LIST_MIN_FREQUENCY_HZ,
                                  maximum=maximum)
        header = function + "SQUare:DCYCle"
        if header in replies:
            peak = frequency if frequency is not None else Fraction(values[source + "FREQuency"])
            if source + "FREQuency:STARt" in values:
                peak = max(Fraction(values[source + "FREQuency:" + end]) for end in ("STARt", "STOP"))
            elif source + "FM:DEViation" in values:
                peak += Fraction(values[source + "FM:DEViation"])
            elif source + "FSKey:FREQuency" in values:
                peak = max(peak, Fraction(values[source + "FSKey:FREQuency"]))
            _validate_square_duty(Fraction(_parse_scpi_decimal(replies[header])), peak)
    except (StatusQueryError, WaveformParameterError, ValueError) as exc:
        raise WaveformVerificationError(
            f"Invalid waveform readback for {header}? {exc}", backend=context.backend,
            transport=context.transport, identity=context.identity, output_state=output_state,
        ) from exc


def _verify_waveform_configuration(
    session: VisaSession,
    context: IdentificationResult,
    commands: tuple[str, ...],
    headers: tuple[str, ...],
    selected_channel: int,
    verified: dict[str, str] | None = None,
) -> None:
    plan = _channelize_commands(commands, selected_channel)
    settings = dict(command.split(" ", 1) for command in plan if " " in command)
    channel_headers = _channelize_commands(headers, selected_channel)
    fields = {header: settings[header] for header in channel_headers}
    replies = _verify_configuration_readback(session, context, fields, label="Waveform setting")
    _verify_waveform_limits(context, selected_channel, settings | (verified or {}), replies)


def _verify_advanced_mode_configuration(
    session: VisaSession,
    context: IdentificationResult,
    commands: tuple[str, ...],
    *,
    selected_channel: int,
    output_state: str | None = None,
    pulse_timing: tuple[Fraction, Fraction, Fraction, Fraction] | None = None,
    pending_waveform_headers: tuple[str, ...] = (),
) -> dict[str, str]:
    """Independently compare active mode settings without changing output state."""

    plan = _channelize_commands(commands, selected_channel)
    fields = _advanced_mode_readback_fields(plan, channel=selected_channel)
    replies = _verify_configuration_readback(
        session, context, fields, label="Advanced Mode", output_state=output_state,
    )
    try:
        _validate_advanced_readback(
            plan, replies, _capabilities_for_identity(context.identity), selected_channel, pulse_timing,
            pending_waveform_headers=_channelize_commands(pending_waveform_headers, selected_channel),
        )
    except (WaveformParameterError, StatusQueryError) as exc:
        raise WaveformVerificationError(
            f"Channel {selected_channel} Advanced Mode readback is invalid. {exc}",
            output_state=output_state,
        ) from exc
    return replies
