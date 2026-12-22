"""Output and Sync configuration validation and command plans."""

from __future__ import annotations

import math

from wavegen_tool_core._configs import OutputConfig, SyncConfig
from wavegen_tool_core._validation import (
    _format_scpi_number,
    _normalize_finite_number,
    _normalize_output_bool,
    _normalize_output_load,
    _normalize_output_polarity,
)
from wavegen_tool_core.errors import WaveformParameterError


_SYNC_OFF = "OUTPut:SYNC OFF"
_SYNC_MODES = {"normal": "NORMal", "carrier": "CARRier"}
_SYNC_POLARITIES = {"normal": "NORMal", "inverted": "INVerted"}


def _prepare_output(config: OutputConfig) -> tuple[
    str | None,
    str | None,
    float | None,
    float | None,
    bool | None,
    bool | None,
    tuple[str, ...],
]:
    if not isinstance(config, OutputConfig):
        raise WaveformParameterError("Output configuration must use OutputConfig.")
    has_load = config.load is not None
    has_polarity = config.polarity is not None
    has_low = config.voltage_limit_low is not None
    has_high = config.voltage_limit_high is not None
    has_limits_enabled = config.voltage_limits_enabled is not None
    has_autorange = config.autorange_enabled is not None

    if not any((has_load, has_polarity, has_low, has_high, has_limits_enabled, has_autorange)):
        raise WaveformParameterError(
            "At least one output configuration field must be provided."
        )

    normalized_load: str | None = None
    normalized_polarity: str | None = None
    normalized_low: float | None = None
    normalized_high: float | None = None
    normalized_limits_enabled: bool | None = None
    normalized_autorange: bool | None = None

    if has_load:
        normalized_load = _normalize_output_load(config.load)
    if has_polarity:
        normalized_polarity = _normalize_output_polarity(config.polarity)
    if has_low or has_high:
        if has_low != has_high:
            raise WaveformParameterError(
                "Output voltage limits require both low and high values."
            )
        normalized_low = _normalize_finite_number(
            config.voltage_limit_low, "voltage limit low", waveform="Output"
        )
        normalized_high = _normalize_finite_number(
            config.voltage_limit_high, "voltage limit high", waveform="Output"
        )
        gap = normalized_high - normalized_low
        if gap < 0.001 and not math.isclose(
            gap,
            0.001,
            rel_tol=0.0,
            abs_tol=1e-12,
        ):
            raise WaveformParameterError(
                "Output voltage limit high must be at least 0.001 V above low."
            )
    if has_limits_enabled:
        normalized_limits_enabled = _normalize_output_bool(
            config.voltage_limits_enabled, "Output voltage limits"
        )
    if has_autorange:
        normalized_autorange = _normalize_output_bool(
            config.autorange_enabled, "Output autorange"
        )

    # Cross-field rules
    if normalized_limits_enabled is True and not (has_low and has_high):
        raise WaveformParameterError(
            "Enabling output voltage limits requires a complete low/high pair.",
            internal_reason="output_limits_pair",
        )
    if has_load and (has_low or has_high) and normalized_limits_enabled is None:
        raise WaveformParameterError(
            "Output load and voltage limits require explicit voltage-limits state when adjusting limits together."
        )

    # Build ordered SCPI plan (request-dependent)
    commands: list[str] = []
    commands.append("OUTPut1 OFF")
    if has_load and has_limits_enabled:
        commands.append("SOURce1:VOLTage:LIMit:STATe OFF")
    if normalized_load is not None:
        load_cmd = "INF" if normalized_load == "high-z" else normalized_load
        commands.append(f"OUTPut1:LOAD {load_cmd}")
    if normalized_polarity is not None:
        pol = "NORMal" if normalized_polarity == "normal" else "INVerted"
        commands.append(f"OUTPut1:POLarity {pol}")
    if normalized_low is not None and normalized_high is not None:
        commands.append(f"SOURce1:VOLTage:LIMit:LOW {_format_scpi_number(normalized_low)}")
        commands.append(f"SOURce1:VOLTage:LIMit:HIGH {_format_scpi_number(normalized_high)}")
    if normalized_autorange is not None:
        auto_cmd = "ON" if normalized_autorange else "OFF"
        commands.append(f"SOURce1:VOLTage:RANGe:AUTO {auto_cmd}")
    if normalized_limits_enabled is not None:
        lim_cmd = "ON" if normalized_limits_enabled else "OFF"
        commands.append(f"SOURce1:VOLTage:LIMit:STATe {lim_cmd}")
    commands.append("OUTPut1 OFF")
    return (
        normalized_load,
        normalized_polarity,
        normalized_low,
        normalized_high,
        normalized_limits_enabled,
        normalized_autorange,
        tuple(commands),
    )


def _sync_configuration_commands(config: SyncConfig) -> tuple[str, ...]:
    if not isinstance(config, SyncConfig):
        raise WaveformParameterError("Sync configuration must be a SyncConfig.")
    return (
        _SYNC_OFF,
        f"OUTPut:SYNC:SOURce CH{config.source_channel}",
        f"OUTPut{config.source_channel}:SYNC:MODE {_SYNC_MODES[config.mode]}",
        f"OUTPut{config.source_channel}:SYNC:POLarity {_SYNC_POLARITIES[config.polarity]}",
        _SYNC_OFF,
    )
