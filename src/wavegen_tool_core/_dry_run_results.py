"""Hardware-free configuration previews with no instrument dependencies."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SineSweepDryRunResult:
    """A hardware-free preview of a selected-channel sine frequency sweep."""

    model: str
    canonical_model_id: str
    start_frequency_hz: float
    stop_frequency_hz: float
    spacing: str
    sweep_time_s: float
    hold_time_s: float
    return_time_s: float
    trigger_source: str
    trigger_timer_s: float | None
    amplitude_vpp: float
    offset_v: float
    phase_deg: float
    load: str
    commands: tuple[str, ...]
    executed: bool = False
    output_state: str = "off"
    channel: int = 1
    trigger_slope: str | None = None
    trigger_delay_s: float | None = None


@dataclass(frozen=True)
class SquareSweepDryRunResult:
    """A hardware-free preview of a selected-channel square frequency sweep."""

    model: str
    canonical_model_id: str
    start_frequency_hz: float
    stop_frequency_hz: float
    spacing: str
    sweep_time_s: float
    hold_time_s: float
    return_time_s: float
    trigger_source: str
    trigger_timer_s: float | None
    amplitude_vpp: float
    offset_v: float
    phase_deg: float
    duty_cycle_percent: float
    load: str
    commands: tuple[str, ...]
    executed: bool = False
    output_state: str = "off"
    channel: int = 1
    trigger_slope: str | None = None
    trigger_delay_s: float | None = None


@dataclass(frozen=True)
class RampSweepDryRunResult:
    """A hardware-free preview of a selected-channel ramp frequency sweep."""

    model: str
    canonical_model_id: str
    start_frequency_hz: float
    stop_frequency_hz: float
    spacing: str
    sweep_time_s: float
    hold_time_s: float
    return_time_s: float
    trigger_source: str
    trigger_timer_s: float | None
    amplitude_vpp: float
    offset_v: float
    phase_deg: float
    symmetry_percent: float
    load: str
    commands: tuple[str, ...]
    executed: bool = False
    output_state: str = "off"
    channel: int = 1
    trigger_slope: str | None = None
    trigger_delay_s: float | None = None


@dataclass(frozen=True)
class TriangleSweepDryRunResult:
    """A hardware-free preview of a selected-channel triangle frequency sweep."""

    model: str
    canonical_model_id: str
    start_frequency_hz: float
    stop_frequency_hz: float
    spacing: str
    sweep_time_s: float
    hold_time_s: float
    return_time_s: float
    trigger_source: str
    trigger_timer_s: float | None
    amplitude_vpp: float
    offset_v: float
    phase_deg: float
    load: str
    commands: tuple[str, ...]
    executed: bool = False
    output_state: str = "off"
    channel: int = 1
    trigger_slope: str | None = None
    trigger_delay_s: float | None = None


@dataclass(frozen=True)
class DcDryRunResult:
    """A hardware-free preview of a DC configuration."""

    model: str
    canonical_model_id: str
    voltage_v: float
    load: str
    commands: tuple[str, ...]
    executed: bool = False
    output_state: str = "off"
    channel: int = 1


@dataclass(frozen=True)
class NoiseDryRunResult:
    """A hardware-free preview of a noise configuration."""

    model: str
    canonical_model_id: str
    amplitude_vpp: float
    offset_v: float
    bandwidth_hz: float
    load: str
    commands: tuple[str, ...]
    executed: bool = False
    output_state: str = "off"
    channel: int = 1


@dataclass(frozen=True)
class SineListSweepDryRunResult:
    """A hardware-free preview of a selected-channel sine frequency List Sweep."""

    model: str
    canonical_model_id: str
    frequencies_hz: tuple[float, ...]
    dwell_s: float | None
    trigger_source: str
    amplitude_vpp: float
    offset_v: float
    phase_deg: float
    load: str
    commands: tuple[str, ...]
    executed: bool = False
    output_state: str = "off"
    channel: int = 1


@dataclass(frozen=True)
class SquareListSweepDryRunResult:
    """A hardware-free preview of a selected-channel square frequency List Sweep."""

    model: str
    canonical_model_id: str
    frequencies_hz: tuple[float, ...]
    dwell_s: float | None
    trigger_source: str
    amplitude_vpp: float
    offset_v: float
    phase_deg: float
    duty_cycle_percent: float
    load: str
    commands: tuple[str, ...]
    executed: bool = False
    output_state: str = "off"
    channel: int = 1


@dataclass(frozen=True)
class RampListSweepDryRunResult:
    """A hardware-free preview of a selected-channel ramp frequency List Sweep."""

    model: str
    canonical_model_id: str
    frequencies_hz: tuple[float, ...]
    dwell_s: float | None
    trigger_source: str
    amplitude_vpp: float
    offset_v: float
    phase_deg: float
    symmetry_percent: float
    load: str
    commands: tuple[str, ...]
    executed: bool = False
    output_state: str = "off"
    channel: int = 1


@dataclass(frozen=True)
class TriangleListSweepDryRunResult:
    """A hardware-free preview of a selected-channel triangle frequency List Sweep."""

    model: str
    canonical_model_id: str
    frequencies_hz: tuple[float, ...]
    dwell_s: float | None
    trigger_source: str
    amplitude_vpp: float
    offset_v: float
    phase_deg: float
    load: str
    commands: tuple[str, ...]
    executed: bool = False
    output_state: str = "off"
    channel: int = 1


# Keep the public type and pickle paths used by existing callers.
for _result_type in (
    DcDryRunResult,
    NoiseDryRunResult,
    RampListSweepDryRunResult,
    RampSweepDryRunResult,
    SineListSweepDryRunResult,
    SineSweepDryRunResult,
    SquareListSweepDryRunResult,
    SquareSweepDryRunResult,
    TriangleListSweepDryRunResult,
    TriangleSweepDryRunResult,
):
    _result_type.__module__ = "wavegen_tool_core.visa"
