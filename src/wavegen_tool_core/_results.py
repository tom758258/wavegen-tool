"""Results of identification, configuration, previews and instrument queries."""

from __future__ import annotations

from dataclasses import dataclass

from wavegen_tool_core._configs import (
    AMConfig,
    BPSKConfig,
    BurstConfig,
    FMConfig,
    FSKConfig,
    PMConfig,
    PWMConfig,
    SumConfig,
)
from wavegen_tool_core.identity import InstrumentIdentity


@dataclass(frozen=True)
class IdentificationResult:
    """A successful recognized-model identification."""

    resource: str
    backend: str
    transport: str
    identity: InstrumentIdentity


@dataclass(frozen=True)
class StatusResult:
    """A successful read-only status readback."""

    resource: str
    backend: str
    transport: str
    identity: InstrumentIdentity
    output_state: str
    function: str
    frequency_hz: float | None
    amplitude: float | None
    amplitude_unit: str | None
    bandwidth_hz: float | None
    offset_v: float
    load: str
    channel: int = 1
    bit_rate_bps: float | None = None


@dataclass(frozen=True)
class ArbitraryStatusResult(StatusResult):
    """Status of an arbitrary waveform or sequence."""

    sample_rate_hz: float | None = None


@dataclass(frozen=True)
class SineConfigurationResult:
    """A successful sine configuration."""

    resource: str
    backend: str
    transport: str
    identity: InstrumentIdentity
    frequency_hz: float
    amplitude_vpp: float
    offset_v: float
    load: str
    output_state: str = "off"
    phase_deg: float = 0.0
    channel: int = 1
    am: AMConfig | None = None
    fm: FMConfig | None = None
    pm: PMConfig | None = None
    fsk: FSKConfig | None = None
    bpsk: BPSKConfig | None = None
    burst: BurstConfig | None = None
    sum: SumConfig | None = None


@dataclass(frozen=True)
class SineDryRunResult:
    """A hardware-free preview of a sine configuration."""

    model: str
    canonical_model_id: str
    frequency_hz: float
    amplitude_vpp: float
    offset_v: float
    load: str
    commands: tuple[str, ...]
    executed: bool = False
    output_state: str = "off"
    phase_deg: float = 0.0
    channel: int = 1
    am: AMConfig | None = None
    fm: FMConfig | None = None
    pm: PMConfig | None = None
    fsk: FSKConfig | None = None
    bpsk: BPSKConfig | None = None
    burst: BurstConfig | None = None
    sum: SumConfig | None = None


@dataclass(frozen=True)
class SineSweepConfigurationResult:
    """A successful selected-channel sine frequency sweep configuration."""

    resource: str
    backend: str
    transport: str
    identity: InstrumentIdentity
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
    output_state: str = "off"
    channel: int = 1
    trigger_slope: str | None = None
    trigger_delay_s: float | None = None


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
class SquareSweepConfigurationResult:
    """A successful selected-channel square frequency sweep configuration."""

    resource: str
    backend: str
    transport: str
    identity: InstrumentIdentity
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
class RampSweepConfigurationResult:
    """A successful selected-channel ramp frequency sweep configuration."""

    resource: str
    backend: str
    transport: str
    identity: InstrumentIdentity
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
class TriangleSweepConfigurationResult:
    """A successful selected-channel triangle frequency sweep configuration."""

    resource: str
    backend: str
    transport: str
    identity: InstrumentIdentity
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
class SquareConfigurationResult:
    """A successful square configuration."""

    resource: str
    backend: str
    transport: str
    identity: InstrumentIdentity
    frequency_hz: float
    amplitude_vpp: float
    offset_v: float
    duty_cycle_percent: float
    load: str
    output_state: str = "off"
    phase_deg: float = 0.0
    channel: int = 1
    am: AMConfig | None = None
    fm: FMConfig | None = None
    pm: PMConfig | None = None
    fsk: FSKConfig | None = None
    bpsk: BPSKConfig | None = None
    burst: BurstConfig | None = None
    sum: SumConfig | None = None


@dataclass(frozen=True)
class SquareDryRunResult:
    """A hardware-free preview of a square configuration."""

    model: str
    canonical_model_id: str
    frequency_hz: float
    amplitude_vpp: float
    offset_v: float
    duty_cycle_percent: float
    load: str
    commands: tuple[str, ...]
    executed: bool = False
    output_state: str = "off"
    phase_deg: float = 0.0
    channel: int = 1
    am: AMConfig | None = None
    fm: FMConfig | None = None
    pm: PMConfig | None = None
    fsk: FSKConfig | None = None
    bpsk: BPSKConfig | None = None
    burst: BurstConfig | None = None
    sum: SumConfig | None = None


@dataclass(frozen=True)
class RampConfigurationResult:
    """A successful ramp configuration."""

    resource: str
    backend: str
    transport: str
    identity: InstrumentIdentity
    frequency_hz: float
    amplitude_vpp: float
    offset_v: float
    symmetry_percent: float
    load: str
    output_state: str = "off"
    phase_deg: float = 0.0
    channel: int = 1
    am: AMConfig | None = None
    fm: FMConfig | None = None
    pm: PMConfig | None = None
    fsk: FSKConfig | None = None
    bpsk: BPSKConfig | None = None
    burst: BurstConfig | None = None
    sum: SumConfig | None = None


@dataclass(frozen=True)
class RampDryRunResult:
    """A hardware-free preview of a ramp configuration."""

    model: str
    canonical_model_id: str
    frequency_hz: float
    amplitude_vpp: float
    offset_v: float
    symmetry_percent: float
    load: str
    commands: tuple[str, ...]
    executed: bool = False
    output_state: str = "off"
    phase_deg: float = 0.0
    channel: int = 1
    am: AMConfig | None = None
    fm: FMConfig | None = None
    pm: PMConfig | None = None
    fsk: FSKConfig | None = None
    bpsk: BPSKConfig | None = None
    burst: BurstConfig | None = None
    sum: SumConfig | None = None


@dataclass(frozen=True)
class TriangleConfigurationResult:
    """A successful triangle configuration."""

    resource: str
    backend: str
    transport: str
    identity: InstrumentIdentity
    frequency_hz: float
    amplitude_vpp: float
    offset_v: float
    load: str
    output_state: str = "off"
    phase_deg: float = 0.0
    channel: int = 1
    am: AMConfig | None = None
    fm: FMConfig | None = None
    pm: PMConfig | None = None
    fsk: FSKConfig | None = None
    bpsk: BPSKConfig | None = None
    burst: BurstConfig | None = None
    sum: SumConfig | None = None


@dataclass(frozen=True)
class TriangleDryRunResult:
    """A hardware-free preview of a triangle configuration."""

    model: str
    canonical_model_id: str
    frequency_hz: float
    amplitude_vpp: float
    offset_v: float
    load: str
    commands: tuple[str, ...]
    executed: bool = False
    output_state: str = "off"
    phase_deg: float = 0.0
    channel: int = 1
    am: AMConfig | None = None
    fm: FMConfig | None = None
    pm: PMConfig | None = None
    fsk: FSKConfig | None = None
    bpsk: BPSKConfig | None = None
    burst: BurstConfig | None = None
    sum: SumConfig | None = None


@dataclass(frozen=True)
class PulseConfigurationResult:
    """A successful pulse configuration."""

    resource: str
    backend: str
    transport: str
    identity: InstrumentIdentity
    frequency_hz: float
    amplitude_vpp: float
    offset_v: float
    pulse_width_s: float
    edge_time_s: float | None
    load: str
    output_state: str = "off"
    phase_deg: float = 0.0
    leading_edge_s: float | None = None
    trailing_edge_s: float | None = None
    channel: int = 1
    am: AMConfig | None = None
    pwm: PWMConfig | None = None
    burst: BurstConfig | None = None
    sum: SumConfig | None = None


@dataclass(frozen=True)
class PulseDryRunResult:
    """A hardware-free preview of a pulse configuration."""

    model: str
    canonical_model_id: str
    frequency_hz: float
    amplitude_vpp: float
    offset_v: float
    pulse_width_s: float
    edge_time_s: float | None
    load: str
    commands: tuple[str, ...]
    executed: bool = False
    output_state: str = "off"
    phase_deg: float = 0.0
    leading_edge_s: float | None = None
    trailing_edge_s: float | None = None
    channel: int = 1
    am: AMConfig | None = None
    pwm: PWMConfig | None = None
    burst: BurstConfig | None = None
    sum: SumConfig | None = None


@dataclass(frozen=True)
class DcConfigurationResult:
    """A successful DC voltage configuration."""

    resource: str
    backend: str
    transport: str
    identity: InstrumentIdentity
    voltage_v: float
    load: str
    output_state: str = "off"
    channel: int = 1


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
class NoiseConfigurationResult:
    """A successful noise configuration."""

    resource: str
    backend: str
    transport: str
    identity: InstrumentIdentity
    amplitude_vpp: float
    offset_v: float
    bandwidth_hz: float
    load: str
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
class PrbsConfigurationResult:
    """A successful PRBS configuration."""

    resource: str
    backend: str
    transport: str
    identity: InstrumentIdentity
    bit_rate_bps: float
    amplitude_vpp: float
    pattern: str
    offset_v: float
    edge_time_s: float
    load: str
    output_state: str = "off"
    channel: int = 1
    burst: BurstConfig | None = None


@dataclass(frozen=True)
class PrbsDryRunResult:
    """A hardware-free preview of a PRBS configuration."""

    model: str
    canonical_model_id: str
    bit_rate_bps: float
    amplitude_vpp: float
    pattern: str
    offset_v: float
    edge_time_s: float
    load: str
    commands: tuple[str, ...]
    executed: bool = False
    output_state: str = "off"
    channel: int = 1
    burst: BurstConfig | None = None


@dataclass(frozen=True)
class OutputResult:
    """A successful explicit output-state change."""

    resource: str
    backend: str
    transport: str
    identity: InstrumentIdentity
    output_state: str
    channel: int = 1


@dataclass(frozen=True)
class OutputConfigurationResult:
    """Successful selected-channel output configuration (partial update)."""

    resource: str
    backend: str
    transport: str
    identity: InstrumentIdentity
    channel: int = 1
    output_state: str = "off"
    load: str | None = None
    polarity: str | None = None
    voltage_limit_low: float | None = None
    voltage_limit_high: float | None = None
    voltage_limits_enabled: bool | None = None
    autorange_enabled: bool | None = None
    commands: tuple[str, ...] = ()


@dataclass(frozen=True)
class OutputDryRunResult:
    """Hardware-free preview of selected-channel output configuration."""

    model: str
    canonical_model_id: str
    channel: int = 1
    output_state: str = "off"
    executed: bool = False
    commands: tuple[str, ...] = ()
    load: str | None = None
    polarity: str | None = None
    voltage_limit_low: float | None = None
    voltage_limit_high: float | None = None
    voltage_limits_enabled: bool | None = None
    autorange_enabled: bool | None = None


@dataclass(frozen=True)
class SyncOutputResult:
    resource: str
    backend: str
    transport: str
    identity: InstrumentIdentity
    sync_state: str
    commands: tuple[str, ...]
    readback_verified: bool


@dataclass(frozen=True)
class SyncConfigurationResult(SyncOutputResult):
    source_channel: int
    sync_mode: str
    polarity: str


@dataclass(frozen=True)
class SyncDryRunResult:
    model: str
    canonical_model_id: str
    source_channel: int
    sync_mode: str
    polarity: str
    commands: tuple[str, ...]
    sync_state: str = "off"
    executed: bool = False


@dataclass(frozen=True)
class SineListSweepConfigurationResult:
    """A successful selected-channel sine frequency List Sweep configuration."""

    resource: str
    backend: str
    transport: str
    identity: InstrumentIdentity
    frequencies_hz: tuple[float, ...]
    dwell_s: float | None
    trigger_source: str
    amplitude_vpp: float
    offset_v: float
    phase_deg: float
    load: str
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
class SquareListSweepConfigurationResult:
    """A successful selected-channel square frequency List Sweep configuration."""

    resource: str
    backend: str
    transport: str
    identity: InstrumentIdentity
    frequencies_hz: tuple[float, ...]
    dwell_s: float | None
    trigger_source: str
    amplitude_vpp: float
    offset_v: float
    phase_deg: float
    duty_cycle_percent: float
    load: str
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
class RampListSweepConfigurationResult:
    """A successful selected-channel ramp frequency List Sweep configuration."""

    resource: str
    backend: str
    transport: str
    identity: InstrumentIdentity
    frequencies_hz: tuple[float, ...]
    dwell_s: float | None
    trigger_source: str
    amplitude_vpp: float
    offset_v: float
    phase_deg: float
    symmetry_percent: float
    load: str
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
class TriangleListSweepConfigurationResult:
    """A successful selected-channel triangle frequency List Sweep configuration."""

    resource: str
    backend: str
    transport: str
    identity: InstrumentIdentity
    frequencies_hz: tuple[float, ...]
    dwell_s: float | None
    trigger_source: str
    amplitude_vpp: float
    offset_v: float
    phase_deg: float
    load: str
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


@dataclass(frozen=True)
class BusTriggerResult:
    """A successful one-shot instrument-wide bus trigger."""

    resource: str
    backend: str
    transport: str
    identity: InstrumentIdentity


@dataclass(frozen=True)
class ResourceListEntry:
    """One raw resource with an optional parsed identity summary."""

    resource: str
    manufacturer: str | None = None
    model: str | None = None
    model_id: str | None = None
    model_support_status: str | None = None


@dataclass(frozen=True)
class ResourceListResult:
    """A successful resource listing from one selected VISA backend."""

    backend: str
    resources: tuple[ResourceListEntry, ...]


@dataclass(frozen=True)
class SystemErrorEntry:
    """One parsed System Error queue entry."""

    code: int
    message: str
    raw_response: str

    @property
    def is_no_error(self) -> bool:
        """Return True for the Keysight `+0,"No error"` sentinel."""

        return self.code == 0


@dataclass(frozen=True)
class ErrorQueueResult:
    """A bounded SYSTem:ERRor? drain of an exactly recognized supported instrument."""

    resource: str
    backend: str
    transport: str
    identity: InstrumentIdentity
    errors: tuple[SystemErrorEntry, ...]
    read_count: int
    max_reads: int
    empty_confirmed: bool
    limit_reached: bool

    def diagnostics(self) -> dict[str, object]:
        """Report consumed codes and drain progress without raw instrument text."""
        return {
            "errors": [{"code": entry.code} for entry in self.errors],
            "has_errors": bool(self.errors),
            "read_count": self.read_count,
            "max_reads": self.max_reads,
            "empty_confirmed": self.empty_confirmed,
            "limit_reached": self.limit_reached,
        }


@dataclass(frozen=True)
class WaveformSettingsResult:
    """Independently queried settings of the active basic waveform."""

    resource: str
    backend: str
    transport: str
    identity: InstrumentIdentity
    channel: int
    function: str
    settings: dict[str, object]


@dataclass(frozen=True)
class OutputSettingsResult:
    """Independently queried selected-channel output settings."""

    resource: str
    backend: str
    transport: str
    identity: InstrumentIdentity
    channel: int
    settings: dict[str, object]


@dataclass(frozen=True)
class SyncSettingsResult:
    """Independently queried instrument-wide Sync settings."""

    resource: str
    backend: str
    transport: str
    identity: InstrumentIdentity
    source_channel: int
    settings: dict[str, object]


@dataclass(frozen=True)
class AdvancedModeReadbackResult:
    """Current effective Advanced Mode settings, independently queried."""

    resource: str
    backend: str
    transport: str
    identity: InstrumentIdentity
    channel: int
    advanced_mode: str
    settings: dict[str, object]
