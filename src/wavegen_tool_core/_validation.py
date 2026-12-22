"""Waveform parameter validation and SCPI value and channel formatting."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from fractions import Fraction
import math

from wavegen_tool_core._limits import (
    EDGE_TIME_RANGE_S,
    PHASE_MAX_ABS_DEG,
    TRIGGER_DELAY_MAX_S,
    TRIGGER_DELAY_STEP_NS,
    VPP_LEVEL_LIMITS_BY_LOAD,
)
from wavegen_tool_core.capabilities import WavegenCapabilities, capabilities_for_model_id
from wavegen_tool_core.errors import UnsupportedInstrumentError, WaveformParameterError
from wavegen_tool_core.identity import InstrumentIdentity, ModelInfo, model_info_for_model_id


def _validate_channel(
    channel: object,
    capabilities: WavegenCapabilities | None = None,
    model_name: str | None = None,
) -> int:
    if isinstance(channel, bool) or not isinstance(channel, int):
        raise WaveformParameterError("channel must be 1 or 2.")
    if channel not in (1, 2):
        raise WaveformParameterError("channel must be 1 or 2.")
    if capabilities is not None and channel > capabilities.channel_count:
        label = f"Keysight {model_name}" if model_name else "this model"
        raise WaveformParameterError(
            f"Channel {channel} is not supported on {label}."
        )
    return channel


def _require_capabilities_for_model_id(model_id: str) -> WavegenCapabilities:
    capabilities = capabilities_for_model_id(model_id)
    if capabilities is None:
        raise RuntimeError(f"missing capability profile for model ID {model_id!r}")
    return capabilities


def _capabilities_for_identity(
    identity: InstrumentIdentity,
) -> WavegenCapabilities:
    if identity.canonical_model_id is None:
        raise RuntimeError("resolved identity is missing its canonical model ID")
    return _require_capabilities_for_model_id(identity.canonical_model_id)


def _require_hardware_free_model(
    model: object,
    waveform: str,
) -> tuple[ModelInfo, WavegenCapabilities]:
    model_info = model_info_for_model_id(model) if isinstance(model, str) else None
    if model_info is None:
        raise UnsupportedInstrumentError(
            f"Unsupported {waveform} dry-run model; "
            "expected an exact registered model ID."
        )
    return model_info, _require_capabilities_for_model_id(model_info.model_id)


def _channelize_commands(commands: tuple[str, ...], channel: int) -> tuple[str, ...]:
    """Apply the selected channel to channel-specific commands."""
    for command in commands:
        if command.endswith(f":SOURce CH{channel}") and any(
            f":{mode}:SOURce " in command for mode in ("AM", "FM", "PM", "PWM", "SUM")
        ):
            raise WaveformParameterError("A channel cannot be its own modulation source.")

    if channel == 1:
        return commands
    return tuple(
        command.replace("SOURce1", "SOURce2")
        .replace("OUTPut1", "OUTPut2")
        .replace("TRIGger1", "TRIGger2")
        for command in commands
    )


def _normalize_finite_number(
    value: object,
    label: str,
    *,
    waveform: str = "Sine",
) -> float:
    if isinstance(value, bool):
        raise WaveformParameterError(
            f"{waveform} {label} must be a finite number."
        )
    try:
        normalized = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise WaveformParameterError(
            f"{waveform} {label} must be a finite number."
        ) from exc
    if not math.isfinite(normalized):
        raise WaveformParameterError(
            f"{waveform} {label} must be a finite number."
        )
    return normalized


def _normalize_phase_deg(value: object, *, waveform: str) -> float:
    phase = _normalize_finite_number(value, "phase", waveform=waveform)
    if not -PHASE_MAX_ABS_DEG <= phase <= PHASE_MAX_ABS_DEG:
        raise WaveformParameterError(
            f"{waveform} phase must be between -360 and 360 degrees."
        )
    return phase


def _normalize_burst_start_phase(value: object) -> float:
    phase = _normalize_phase_deg(value, waveform="Burst start")
    # Compare against the original input so decimal text cannot round onto a valid step.
    try:
        on_step = Decimal(str(value)) == Decimal(f"{phase:.1f}")
    except InvalidOperation:
        on_step = False
    if not on_step:
        raise WaveformParameterError("Burst start phase must use 0.1-degree increments.")
    return phase or 0.0


def _normalize_trigger_delay(value: object, *, waveform: str) -> float | None:
    if value is None:
        return None
    delay = _normalize_finite_number(value, "trigger delay", waveform=waveform)
    try:
        exact = Decimal(str(value))
    except InvalidOperation as exc:
        raise WaveformParameterError(f"{waveform} trigger delay must be a finite number.") from exc
    if not 0 <= exact <= TRIGGER_DELAY_MAX_S:
        raise WaveformParameterError(f"{waveform} trigger delay must be between 0 and 1000 s.")
    # Compare the original input with the nanosecond grid before converting to SCPI.
    grid_value = f"{delay:.9f}"
    if (
        exact != Decimal(grid_value)
        or int(grid_value.replace(".", "")) % TRIGGER_DELAY_STEP_NS != 0
    ):
        raise WaveformParameterError(f"{waveform} trigger delay must use 4 ns increments.")
    return delay or 0.0


def resolve_voltage_inputs(
    amplitude_vpp: object,
    offset_v: object | None,
    high_level_v: object | None,
    low_level_v: object | None,
    load: object,
    waveform: str,
) -> tuple[float, float]:
    """Resolve one waveform voltage representation to amplitude and offset."""

    has_high = high_level_v is not None
    has_low = low_level_v is not None
    if has_high != has_low:
        raise WaveformParameterError(
            f"{waveform} high_level_v and low_level_v must be provided together."
        )

    if has_high:
        if amplitude_vpp is not None or offset_v is not None:
            raise WaveformParameterError(
                f"{waveform} high/low voltage cannot be combined with "
                "amplitude_vpp or offset_v."
            )
        high = _normalize_finite_number(
            high_level_v,
            "high level",
            waveform=waveform,
        )
        low = _normalize_finite_number(
            low_level_v,
            "low level",
            waveform=waveform,
        )
        if high <= low:
            raise WaveformParameterError(
                f"{waveform} high level must be greater than low level."
            )
        # Resolve the decimal input representation before binary subtraction.
        # Do not round or relax the existing Vpp/peak validation limits.
        high_decimal, low_decimal = Decimal(str(high)), Decimal(str(low))
        amplitude = float(high_decimal - low_decimal)
        offset = float((high_decimal + low_decimal) / 2)
    else:
        if amplitude_vpp is None:
            raise WaveformParameterError(
                f"{waveform} requires amplitude_vpp or a complete high/low pair."
            )
        amplitude = _normalize_finite_number(
            amplitude_vpp,
            "amplitude",
            waveform=waveform,
        )
        offset = (
            0.0
            if offset_v is None
            else _normalize_finite_number(offset_v, "offset", waveform=waveform)
        )

    normalized_load = _normalize_load(load, waveform=waveform)
    _validate_vpp_levels(amplitude, offset, normalized_load, waveform)
    return amplitude, offset


def _normalize_pulse_edges(
    edge_time_s: object,
    leading_edge_s: object,
    trailing_edge_s: object,
) -> tuple[float | None, float, float]:
    has_independent_edge = (
        leading_edge_s is not None or trailing_edge_s is not None
    )
    if has_independent_edge:
        if edge_time_s is not None:
            raise WaveformParameterError(
                "Pulse edge_time_s cannot be combined with leading_edge_s "
                "or trailing_edge_s."
            )
        if leading_edge_s is None or trailing_edge_s is None:
            raise WaveformParameterError(
                "Pulse leading_edge_s and trailing_edge_s must be provided together."
            )
        leading = _normalize_finite_number(
            leading_edge_s,
            "leading edge time",
            waveform="Pulse",
        )
        trailing = _normalize_finite_number(
            trailing_edge_s,
            "trailing edge time",
            waveform="Pulse",
        )
        _validate_pulse_edge_range(leading, "leading")
        _validate_pulse_edge_range(trailing, "trailing")
        return None, leading, trailing

    edge = 10e-9 if edge_time_s is None else _normalize_finite_number(
        edge_time_s,
        "edge time",
        waveform="Pulse",
    )
    _validate_pulse_edge_range(edge, "")
    return edge, edge, edge


def _validate_pulse_edge_range(edge_time: float, label: str) -> None:
    if EDGE_TIME_RANGE_S[0] <= edge_time <= EDGE_TIME_RANGE_S[1]:
        return
    edge_label = f" {label}" if label else ""
    raise WaveformParameterError(
        f"Pulse{edge_label} edge time must be between "
        "0.0000000084 s and 0.000001 s."
    )


def _normalize_load(value: object, *, waveform: str = "Sine") -> str:
    if isinstance(value, bool):
        raise WaveformParameterError(f"{waveform} load must be 50 or high-z.")
    if isinstance(value, str):
        normalized = value.strip().casefold()
        if normalized in {"50", "high-z"}:
            return normalized
    elif value == 50:
        return "50"
    raise WaveformParameterError(f"{waveform} load must be 50 or high-z.")


def _normalize_output_load(value: object) -> str:
    if isinstance(value, str) and value.strip().casefold() == "high-z":
        return "high-z"
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise WaveformParameterError("Output load must be high-z or between 1 and 10000.")
    try:
        numeric = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise WaveformParameterError("Output load must be high-z or between 1 and 10000.") from exc
    if not 1 <= numeric <= 10000:
        raise WaveformParameterError("Output load must be between 1 and 10000.")
    return _format_scpi_number(numeric)


def _normalize_output_polarity(value: object) -> str:
    if not isinstance(value, str):
        raise WaveformParameterError("Output polarity must be normal or inverted.")
    normalized = value.strip().casefold()
    if normalized not in {"normal", "inverted"}:
        raise WaveformParameterError("Output polarity must be normal or inverted.")
    return normalized


def _normalize_output_bool(value: object, label: str) -> bool:
    if not isinstance(value, bool):
        raise WaveformParameterError(f"{label} must be a boolean.")
    return value


def _validate_vpp_levels(
    amplitude: float | Fraction,
    offset: float | Fraction,
    load: str,
    waveform: str,
) -> None:
    amplitude_min, amplitude_max, voltage_limit = VPP_LEVEL_LIMITS_BY_LOAD[
        "50" if load == "50" else "high-z"
    ]
    minimum = _command_fraction(amplitude_min) if isinstance(amplitude, Fraction) else amplitude_min
    if not minimum <= amplitude <= amplitude_max:
        raise WaveformParameterError(
            f"{waveform} amplitude for {load} load must be between "
            f"{amplitude_min:g} Vpp and {amplitude_max:g} Vpp."
        )
    if abs(offset) + amplitude / 2 > voltage_limit:
        raise WaveformParameterError(
            f"{waveform} amplitude and offset exceed the "
            f"{voltage_limit:g} V peak limit for {load} load."
        )


def _format_scpi_number(value: float) -> str:
    return format(value, ".15g")


def _command_fraction(value: float) -> Fraction:
    """Calculate with the exact SCPI command, independent of Decimal context."""
    return Fraction(_format_scpi_number(value))
