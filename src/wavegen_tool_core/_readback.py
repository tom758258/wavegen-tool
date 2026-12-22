"""Status parsing, settings queries and configuration readback comparisons."""

from __future__ import annotations

from decimal import Context, Decimal, InvalidOperation
from fractions import Fraction
import math
import re
from typing import TYPE_CHECKING

from wavegen_tool_core import _limits as limits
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
from wavegen_tool_core._validation import _command_fraction, _normalize_output_load, _validate_vpp_levels
from wavegen_tool_core._waveforms import (
    _validate_prbs_timing,
    _validate_pulse_timing,
    _validate_square_duty,
)
from wavegen_tool_core.errors import StatusQueryError, WaveformParameterError

if TYPE_CHECKING:
    from wavegen_tool_core.capabilities import WavegenCapabilities
    from wavegen_tool_core.visa import VisaSession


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


def _parse_pulse_verification_number(response: object) -> float:
    return float(_parse_pulse_timing(response))


def _parse_phase_verification_number(response: object) -> float:
    return float(_parse_scpi_decimal(response))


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
    value = _readback_number(session, command)
    phase = math.degrees(value) if unit == "RAD" else value
    if not math.isfinite(phase) or abs(phase) > limits.PHASE_MAX_ABS_DEG + 1e-9:
        raise StatusQueryError(f"Settings query {command} returned an invalid phase.")
    # Allow harmless conversion rounding at the +/-360 degree endpoints.
    return max(-limits.PHASE_MAX_ABS_DEG, min(limits.PHASE_MAX_ABS_DEG, phase)), unit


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


def _validate_advanced_readback(
    commands: tuple[str, ...], replies: dict[str, str], capabilities: WavegenCapabilities,
    channel: int, pulse_timing: tuple[Fraction, Fraction, Fraction, Fraction] | None,
) -> None:
    """Enforce hard limits even when every reply is close to the requested value."""
    source = f"SOURce{channel}:"
    timer = f"TRIGger{channel}:TIMer"
    mode = next((name for name in _ADVANCED_MODULATION_PREFIXES
                 if f"{source}{name}:STATe" in replies), None)
    if mode is None:
        return  # Sweep and List have separate timing rules.

    def number(header: str, minimum: float | None = None, maximum: float | None = None) -> Fraction:
        value = Fraction(_parse_scpi_decimal(replies[header]))
        if (minimum is not None and value < _command_fraction(minimum)
                or maximum is not None and value > _command_fraction(maximum)):
            raise WaveformParameterError(f"{header} returned {replies[header].strip()[:80]} outside its permitted range.")
        return value

    prefix = source + mode + ":"
    plan = dict(command.split(" ", 1) for command in commands if " " in command)
    carrier = {"SIN": "sine", "SQUare": "square", "RAMP": "ramp", "TRIangle": "triangle",
               "PRBS": "prbs", "PULSe": "pulse"}[plan[source + "FUNCtion"]]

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
            actual_points = tuple(float(_parse_scpi_decimal(item)) for item in actual.split(","))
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
