"""Status parsing, settings queries and configuration readback comparisons."""

from __future__ import annotations

from decimal import Context, Decimal, InvalidOperation
from fractions import Fraction
import math
import re
from typing import TYPE_CHECKING

from wavegen_tool_core._limits import PHASE_MAX_ABS_DEG
from wavegen_tool_core._modulation_shapes import MODULATION_SHAPE_SCPI
from wavegen_tool_core._validation import _normalize_output_load
from wavegen_tool_core.errors import StatusQueryError, WaveformParameterError

if TYPE_CHECKING:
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


def _parse_pulse_verification_number(response: object) -> float:
    value = float(_parse_scpi_decimal(response))
    if value <= 0:
        raise ValueError("response must be a positive number")
    return value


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
    if not math.isfinite(phase) or abs(phase) > PHASE_MAX_ABS_DEG + 1e-9:
        raise StatusQueryError(f"Settings query {command} returned an invalid phase.")
    # Allow harmless conversion rounding at the +/-360 degree endpoints.
    return max(-PHASE_MAX_ABS_DEG, min(PHASE_MAX_ABS_DEG, phase)), unit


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
    """Select only the active mode's settings from an already validated SCPI plan."""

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


def _trigger_delay_matches(actual: Fraction, expected: Fraction) -> bool:
    return abs(actual - expected) <= Fraction(1, 1_000_000_000)


def _configuration_readback_matches(header: str, expected: str, response: str) -> bool:
    actual = response.strip()
    if not actual:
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
    if header.endswith((":BURSt:NCYCles", ":COUNt")):
        return exact == Decimal(expected) and exact == exact.to_integral_value()
    if header.startswith("TRIGger") and header.endswith(":DELay"):
        return _trigger_delay_matches(Fraction(exact), Fraction(expected))
    actual_number = float(exact)
    return math.isclose(
        expected_number, actual_number, rel_tol=1e-4, abs_tol=1e-12
    )
