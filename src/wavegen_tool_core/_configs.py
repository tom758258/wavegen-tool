"""Configuration types for modulation, burst, output and Sync."""

from __future__ import annotations

from dataclasses import dataclass

from wavegen_tool_core.errors import WaveformParameterError


@dataclass(frozen=True)
class AMConfig:
    """Internal amplitude-modulation settings."""

    modulation_frequency_hz: object = None
    depth_percent: object = None
    am_type: object = "normal"
    shape: object = "sine"
    source: object = "internal"


@dataclass(frozen=True)
class FMConfig:
    """Internal frequency-modulation settings."""

    modulation_frequency_hz: object = None
    deviation_hz: object = None
    shape: object = "sine"
    source: object = "internal"


@dataclass(frozen=True)
class PMConfig:
    """Internal phase-modulation settings."""

    modulation_frequency_hz: object = None
    deviation_deg: object = None
    shape: object = "sine"
    source: object = "internal"


@dataclass(frozen=True)
class FSKConfig:
    """Internal frequency-shift-keying settings."""

    hop_frequency_hz: object
    rate_hz: object


@dataclass(frozen=True)
class BPSKConfig:
    """Internal binary phase-shift-keying settings."""

    phase_shift_deg: object
    rate_hz: object


@dataclass(frozen=True)
class PWMConfig:
    """Internal pulse-width-modulation settings."""

    modulation_frequency_hz: object = None
    deviation_s: object = None
    shape: object = "sine"
    source: object = "internal"


@dataclass(frozen=True)
class SumConfig:
    """Internal summing-waveform settings."""

    modulation_frequency_hz: object = None
    amplitude_percent: object = None
    shape: object = "sine"
    source: object = "internal"


@dataclass(frozen=True)
class CountedBurstConfig:
    """Triggered counted-burst settings."""

    count: object
    period_s: object = None
    trigger_source: object = "immediate"
    trigger_timer_s: object = None
    trigger_slope: object = None
    start_phase_deg: object = 0.0
    trigger_delay_s: object = None


@dataclass(frozen=True)
class GatedBurstConfig:
    """Gated-burst settings."""

    polarity: object = "normal"
    start_phase_deg: object = 0.0


BurstConfig = CountedBurstConfig | GatedBurstConfig


@dataclass(frozen=True)
class OutputConfig:
    """Selected-channel output configuration (partial update)."""

    load: object = None
    polarity: object = None
    voltage_limit_low: object = None
    voltage_limit_high: object = None
    voltage_limits_enabled: object = None
    autorange_enabled: object = None


@dataclass(frozen=True)
class SyncConfig:
    """Settings for the instrument-wide Sync connector's selected source."""

    source_channel: int
    mode: str
    polarity: str

    def __post_init__(self) -> None:
        if type(self.source_channel) is not int or self.source_channel not in (1, 2):
            raise WaveformParameterError("Sync source_channel must be 1 or 2.")
        if not isinstance(self.mode, str) or self.mode not in ("normal", "carrier"):
            raise WaveformParameterError("Sync mode must be normal or carrier.")
        if not isinstance(self.polarity, str) or self.polarity not in ("normal", "inverted"):
            raise WaveformParameterError("Sync polarity must be normal or inverted.")
