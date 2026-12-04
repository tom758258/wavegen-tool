"""Safe VISA lifecycles for explicit live resource access."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from contextlib import contextmanager
from contextvars import ContextVar
import csv
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation
from io import StringIO
import math
from time import monotonic
from typing import Protocol

from pyvisa.constants import RENLineOperation

from wavegen_tool_core._modulation_shapes import MODULATION_SHAPES, MODULATION_SHAPE_SCPI
from wavegen_tool_core.backends import (
    PYVISA_PY_BACKEND,
    SYSTEM_BACKEND,
    VisaBackend,
    normalize_backend,
    validate_backend_transport,
)
from wavegen_tool_core.capabilities import (
    WavegenCapabilities,
    capabilities_for_model_id,
)
from wavegen_tool_core.errors import (
    ErrorQueueQueryError,
    IdnQueryError,
    MalformedIdnError,
    ProductLiveFeatureError,
    ResourceDiscoveryError,
    ResourceManagerError,
    ResourceOpenError,
    SoftwareSequenceCancelled,
    SoftwareSequenceInterrupted,
    StatusQueryError,
    UnsupportedInstrumentError,
    UnsupportedTransportError,
    VisaCleanupError,
    VisaWriteError,
    WaveformParameterError,
    WaveformVerificationError,
    WavegenError,
)
from wavegen_tool_core.identity import (
    InstrumentIdentity,
    ModelInfo,
    SUPPORT_POLICY_MODE_PRODUCT,
    SUPPORT_POLICY_MODE_VALIDATION,
    classify_discovered_identity,
    model_info_for_model_id,
    parse_idn,
    registered_model_ids,
    resolve_supported_identity,
)
from wavegen_tool_core.simulator import (
    SimulatedResourceManager,
    SimulatedResourceManagerFactory,
)
from wavegen_tool_core.transport import (
    ASRL_TRANSPORT,
    TCPIP_TRANSPORT,
    USB_TRANSPORT,
    classify_transport,
    detect_resource_transport,
    normalize_resource,
)


IDN_QUERY = "*IDN?"
SYSTEM_ERROR_QUERY = "SYSTem:ERRor?"
DEFAULT_ERROR_QUEUE_MAX_READS = 20
ERROR_QUEUE_MAX_READS_MIN = 1
ERROR_QUEUE_MAX_READS_MAX = 100
ERROR_QUEUE_NO_ERROR_CODE = 0
RAMP_TRIANGLE_MAX_FREQUENCY_HZ = 200_000.0
FREQUENCY_LIST_MIN_POINTS = 1
FREQUENCY_LIST_MAX_POINTS = 128
FREQUENCY_LIST_MIN_FREQUENCY_HZ = 0.000001
FREQUENCY_LIST_MIN_DWELL_S = 0.000001
FREQUENCY_LIST_MAX_DWELL_S = 1000.0
FM_MAX_DEVIATION_HZ = 15_000_000.0
FM_UPPER_FREQUENCY_MARGIN_HZ = 100_000.0
AM_MAX_CONFIG_DEPTH_PERCENT = 100.0
AM_MAX_READBACK_DEPTH_PERCENT = 120.0
PHASE_MODULATION_MAX_DEG = 360.0
SUM_MAX_AMPLITUDE_PERCENT = 100.0
MODULATION_MIN_FREQUENCY_HZ = 0.000001
FSK_MIN_RATE_HZ = 0.000125
FSK_MAX_RATE_HZ = 1_000_000.0
BPSK_MIN_RATE_HZ = 0.001
BPSK_MAX_RATE_HZ = 1_000_000.0
PWM_MAX_DEVIATION_S = 500_000.0
PULSE_MIN_WIDTH_S = 16e-9
PHASE_MAX_ABS_DEG = 360.0
SQUARE_DUTY_RANGE_PERCENT = (0.01, 99.99)
RAMP_SYMMETRY_RANGE_PERCENT = (0, 100)
PRBS_PATTERNS = ("PN7", "PN9", "PN11", "PN15", "PN20", "PN23")
PRBS_BIT_RATE_RANGE_BPS = (0.001, 50_000_000)
EDGE_TIME_RANGE_S = (8.4e-9, 1e-6)
VPP_LEVEL_LIMITS_BY_LOAD = {"50": (0.001, 10.0, 5.0), "high-z": (0.002, 20.0, 10.0)}
BURST_MIN_COUNT = 1
BURST_MAX_COUNT = 100_000_000
BURST_MIN_PERIOD_S = 1e-6
BURST_MAX_PERIOD_S = 8000.0
# Deliberately follows the SCPI Programming Reference BURSt subsystem (page 225),
# rather than the 126 uHz value elsewhere in Operating Information, to fail closed.
BURST_MIN_CARRIER_RATE_HZ = 0.002001
BURST_MAX_SINE_SQUARE_FREQUENCY_HZ = 6_000_000.0
BURST_PERIOD_MARGIN_S = 1e-6
TRIGGER_MIN_TIMER_S = 1e-6
TRIGGER_MAX_TIMER_S = 8000.0
TRIGGER_DELAY_MAX_S = 1000
TRIGGER_DELAY_STEP_NS = 4
STATUS_QUERIES = (
    "OUTPut1?",
    "SOURce1:FUNCtion?",
    "SOURce1:VOLTage:OFFSet?",
    "OUTPut1:LOAD?",
)
STATUS_COMMON_QUERIES = STATUS_QUERIES
STATUS_FREQUENCY_AMPLITUDE_QUERIES = (
    "SOURce1:FREQuency?",
    "SOURce1:VOLTage:UNIT?",
    "SOURce1:VOLTage?",
)
STATUS_NOISE_QUERIES = (
    "SOURce1:VOLTage:UNIT?",
    "SOURce1:VOLTage?",
    "SOURce1:FUNCtion:NOISe:BANDwidth?",
)
STATUS_PRBS_QUERIES = (
    "SOURce1:FUNCtion:PRBS:BRATe?",
    "SOURce1:VOLTage:UNIT?",
    "SOURce1:VOLTage?",
)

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


def _check_independent_channel_guard(
    session: VisaSession,
    capabilities: WavegenCapabilities,
    context: IdentificationResult,
    *, recover_modulation_receiver: int | None = None,
    check_cross_dependencies: bool = True,
) -> bool:
    if capabilities.channel_count <= 1:
        return False

    try:
        freq_coup = session.query("SOURce1:FREQuency:COUPle:STATe?").strip().upper()
    except Exception as exc:
        raise WaveformVerificationError(
            "Failed to query frequency coupling state.",
            backend=context.backend,
            transport=context.transport,
            identity=context.identity,
        ) from exc
    if freq_coup not in {"0", "OFF"}:
        raise WaveformVerificationError(
            "Independent channel operation rejected: frequency coupling is active.",
            backend=context.backend,
            transport=context.transport,
            identity=context.identity,
        )

    try:
        volt_coup = session.query("SOURce1:VOLTage:COUPle:STATe?").strip().upper()
    except Exception as exc:
        raise WaveformVerificationError(
            "Failed to query voltage coupling state.",
            backend=context.backend,
            transport=context.transport,
            identity=context.identity,
        ) from exc
    if volt_coup not in {"0", "OFF"}:
        raise WaveformVerificationError(
            "Independent channel operation rejected: voltage coupling is active.",
            backend=context.backend,
            transport=context.transport,
            identity=context.identity,
        )

    for trk_cmd in ("SOURce1:TRACk?", "SOURce2:TRACk?"):
        try:
            track_resp = session.query(trk_cmd).strip().upper()
        except Exception as exc:
            raise WaveformVerificationError(
                "Failed to query channel tracking state.",
                backend=context.backend,
                transport=context.transport,
                identity=context.identity,
            ) from exc
        if track_resp != "OFF":
            raise WaveformVerificationError(
                "Independent channel operation rejected: channel tracking is active.",
                backend=context.backend,
                transport=context.transport,
                identity=context.identity,
            )


    if check_cross_dependencies:
        return _check_cross_channel_dependencies(session, recover_modulation_receiver)
    return False


def _check_cross_channel_dependencies(session, recover_modulation_receiver=None):
    # A normal independent write must never change a dependent output on the
    # other connector. Only explicit contributor receiver reconfiguration may
    # remove an existing other-channel modulation route with both outputs OFF.
    from .dual_channel import _query, _state, _require_off
    recovering = False
    for ch in (1, 2):
        combine = _query(session, f"SOURce{ch}:COMBine:FEED?")
        if combine != "NONE":
            raise WaveformVerificationError("Independent channel operation rejected: combine is active or unknown.")
        for mode in ("AM", "FM", "PM", "PWM", "SUM"):
            prefix = f"SOURce{ch}:{mode}"
            if not _state(session, prefix + ":STATe?"):
                continue
            source = _query(session, prefix + ":SOURce?")
            if source not in {"INT", "INTERNAL", "EXT", "EXTERNAL", f"CH{3-ch}"}:
                raise WaveformVerificationError("Independent channel operation rejected: unknown modulation source.")
            if source == f"CH{3-ch}":
                if recover_modulation_receiver != ch:
                    raise WaveformVerificationError("Independent channel operation rejected: other-channel modulation is active.")
                _require_off(session, (1, 2))
                recovering = True
    return recovering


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

_PHASE_READBACK_HEADERS = ("SOURce1:PHASe",)

PULSE_TIMING_REL_TOLERANCE = 0.0
PULSE_TIMING_ABS_TOLERANCE_S = 100e-12
PULSE_FREQUENCY_ABS_TOLERANCE_HZ = 1e-6
DEFAULT_TIMEOUT_MS = 5000
LIVE_VERIFY_TIMEOUT_MS = 1000
SINE_SWEEP_MIN_TIME_S = 0.001
SINE_SWEEP_LINEAR_MAX_TIME_S = 8000.0
SINE_SWEEP_LOGARITHMIC_MAX_TIME_S = 500.0
SINE_SWEEP_HOLD_RETURN_MAX_TIME_S = 3600.0
SERIAL_TERMINATIONS = ("CR", "LF", "CRLF", "NONE")
_SERIAL_TERMINATION_VALUES = {
    "CR": "\r",
    "LF": "\n",
    "CRLF": "\r\n",
    "NONE": None,
}


class VisaSession(Protocol):
    """Minimum VISA session behavior required by the live VISA paths."""

    timeout: int
    baud_rate: int
    read_termination: str | None
    write_termination: str | None

    def query(self, command: str) -> str:
        """Return one query response."""

    def write(self, command: str) -> object:
        """Send one state-changing command."""

    def write_raw(self, message: bytes) -> int:
        """Send one complete binary message and return bytes written."""

    def control_ren(self, mode: RENLineOperation) -> None:
        """Control the VISA remote-enable line."""

    def close(self) -> None:
        """Close the session."""


class VisaResourceManager(Protocol):
    """Minimum ResourceManager behavior required by the live VISA paths."""

    def list_resources(self) -> Iterable[str]:
        """List resource strings without opening instrument sessions."""

    def open_resource(self, resource_name: str, **kwargs: object) -> VisaSession:
        """Open one explicit VISA resource."""

    def close(self) -> None:
        """Close the ResourceManager."""


ResourceManagerFactory = Callable[[str], VisaResourceManager]

# Private to Core. The workflow observer sees the identity already resolved
# for each admitted operation, without opening another session or querying it.
_runtime_identity_observer: ContextVar[Callable[[InstrumentIdentity], None] | None] = (
    ContextVar("runtime_identity_observer", default=None)
)


@contextmanager
def _observe_runtime_identity(observer: Callable[[InstrumentIdentity], None] | None):
    token = _runtime_identity_observer.set(observer)
    try:
        yield
    finally:
        _runtime_identity_observer.reset(token)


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
class OutputConfig:
    """Selected-channel output configuration (partial update)."""

    load: object = None
    polarity: object = None
    voltage_limit_low: object = None
    voltage_limit_high: object = None
    voltage_limits_enabled: object = None
    autorange_enabled: object = None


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


def normalize_serial_baud_rate(value: int | str) -> int:
    """Return a positive serial baud rate."""

    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise ValueError("serial baud rate must be a positive integer")
    try:
        baud_rate = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("serial baud rate must be a positive integer") from exc
    if baud_rate <= 0:
        raise ValueError("serial baud rate must be a positive integer")
    return baud_rate


def normalize_serial_termination(value: str) -> str | None:
    """Map one explicit serial termination token to its Python value."""

    if not isinstance(value, str):
        raise ValueError("serial termination must be CR, LF, CRLF, or NONE")
    try:
        return _SERIAL_TERMINATION_VALUES[value.strip().upper()]
    except KeyError as exc:
        raise ValueError("serial termination must be CR, LF, CRLF, or NONE") from exc


def create_resource_manager(pyvisa_library: str) -> VisaResourceManager:
    """Use PyVISA's default for System VISA, without Wavegen-owned fallback."""

    import pyvisa

    if pyvisa_library == "@ivi":
        return pyvisa.ResourceManager()
    return pyvisa.ResourceManager(pyvisa_library)


def list_resources(
    backend: str | None = None,
    *,
    live_only: bool = False,
    serial_baud_rate: int | str | None = None,
    serial_read_termination: str | None = None,
    serial_write_termination: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None = None,
) -> ResourceListResult:
    """List raw resources or retain candidates that answer one bounded *IDN? query."""

    backend_selection = normalize_backend(backend)
    normalized_baud_rate = (
        normalize_serial_baud_rate(serial_baud_rate)
        if serial_baud_rate is not None
        else None
    )
    read_termination_provided = serial_read_termination is not None
    normalized_read_termination = (
        normalize_serial_termination(serial_read_termination)
        if read_termination_provided
        else None
    )
    write_termination_provided = serial_write_termination is not None
    normalized_write_termination = (
        normalize_serial_termination(serial_write_termination)
        if write_termination_provided
        else None
    )
    factory = resource_manager_factory or create_resource_manager
    try:
        manager = factory(backend_selection.pyvisa_library)
    except Exception as exc:
        error = ResourceManagerError(
            "Could not create the requested VISA ResourceManager.",
            backend=backend_selection.name,
        )
        raise error from exc

    result: ResourceListResult | None = None
    primary_error: ResourceDiscoveryError | None = None
    primary_cause: Exception | None = None
    session_cleanup_errors: tuple[str, ...] = ()
    try:
        try:
            resource_names = tuple(manager.list_resources())
        except Exception as exc:
            primary_error = ResourceDiscoveryError(
                "Could not list VISA resources.",
                backend=backend_selection.name,
            )
            primary_cause = exc
        else:
            if live_only:
                resources, session_cleanup_errors = _filter_live_resources(
                    manager,
                    backend_selection,
                    resource_names,
                    serial_baud_rate=normalized_baud_rate,
                    serial_read_termination=normalized_read_termination,
                    serial_read_termination_provided=read_termination_provided,
                    serial_write_termination=normalized_write_termination,
                    serial_write_termination_provided=write_termination_provided,
                )
            else:
                resources = tuple(
                    ResourceListEntry(resource=resource) for resource in resource_names
                )
            result = ResourceListResult(
                backend=backend_selection.name,
                resources=resources,
            )
    finally:
        cleanup_errors = session_cleanup_errors + _close_resource_manager(manager)

    if primary_error is not None:
        primary_error.attach_cleanup_errors(cleanup_errors)
        raise primary_error from primary_cause
    if cleanup_errors:
        raise VisaCleanupError(
            "VISA cleanup failed: " + "; ".join(cleanup_errors) + ".",
            backend=backend_selection.name,
        )
    if result is None:  # pragma: no cover - defensive invariant
        raise RuntimeError("resource listing completed without a result or error")
    return result


def _filter_live_resources(
    manager: VisaResourceManager,
    backend_selection: VisaBackend,
    resources: tuple[str, ...],
    *,
    serial_baud_rate: int | None,
    serial_read_termination: str | None,
    serial_read_termination_provided: bool,
    serial_write_termination: str | None,
    serial_write_termination_provided: bool,
) -> tuple[tuple[ResourceListEntry, ...], tuple[str, ...]]:
    live_resources: list[ResourceListEntry] = []
    cleanup_errors: list[str] = []

    for resource in resources:
        try:
            transport = detect_resource_transport(resource)
        except UnsupportedTransportError:
            continue
        if not _is_live_discovery_candidate(backend_selection, transport):
            continue

        session: VisaSession | None = None
        try:
            if transport == ASRL_TRANSPORT:
                session = manager.open_resource(
                    resource,
                    open_timeout=LIVE_VERIFY_TIMEOUT_MS,
                )
            else:
                session = manager.open_resource(resource)
            session.timeout = LIVE_VERIFY_TIMEOUT_MS
            if transport == ASRL_TRANSPORT:
                if serial_baud_rate is not None:
                    session.baud_rate = serial_baud_rate
                if serial_read_termination_provided:
                    session.read_termination = serial_read_termination
                if serial_write_termination_provided:
                    session.write_termination = serial_write_termination
            response = session.query(IDN_QUERY)
            if isinstance(response, str) and response.strip():
                try:
                    identity = parse_idn(response)
                except MalformedIdnError:
                    live_resources.append(
                        ResourceListEntry(
                            resource=resource,
                            model_support_status="unidentified",
                        )
                    )
                else:
                    model_id, model_support_status = classify_discovered_identity(
                        identity
                    )
                    live_resources.append(
                        ResourceListEntry(
                            resource=resource,
                            manufacturer=identity.manufacturer,
                            model=identity.model,
                            model_id=model_id,
                            model_support_status=model_support_status,
                        )
                    )
        except Exception:
            continue
        finally:
            cleanup_errors.extend(
                _close_visa_resources(
                    session,
                    manager,
                    backend=backend_selection.name,
                    transport=transport,
                    close_manager=False,
                )
            )

    return tuple(live_resources), tuple(cleanup_errors)


def _is_live_discovery_candidate(
    backend_selection: VisaBackend,
    transport: str,
) -> bool:
    if backend_selection.name == SYSTEM_BACKEND:
        return transport in {USB_TRANSPORT, TCPIP_TRANSPORT, ASRL_TRANSPORT}
    return (
        backend_selection.name == PYVISA_PY_BACKEND
        and transport == TCPIP_TRANSPORT
    )


def identify_instrument(
    resource: str,
    backend: str | None = None,
    *,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None = None,
) -> IdentificationResult:
    """Open one resource, send only *IDN?, resolve exact model recognition, and close."""

    backend_selection = normalize_backend(backend)
    resource_name = normalize_resource(resource)
    try:
        transport = classify_transport(resource_name)
    except WavegenError as exc:
        raise exc.attach_context(backend=backend_selection.name)
    validate_backend_transport(backend_selection, transport)

    factory = resource_manager_factory or create_resource_manager
    try:
        manager = factory(backend_selection.pyvisa_library)
    except Exception as exc:
        error = ResourceManagerError(
            "Could not create the requested VISA ResourceManager.",
            backend=backend_selection.name,
            transport=transport,
        )
        raise error from exc

    session: VisaSession | None = None
    result: IdentificationResult | None = None
    primary_error: WavegenError | None = None
    primary_cause: Exception | None = None

    try:
        try:
            session = manager.open_resource(resource_name)
            session.timeout = DEFAULT_TIMEOUT_MS
        except Exception as exc:
            primary_error = ResourceOpenError(
                "Could not open the explicit VISA resource.",
                backend=backend_selection.name,
                transport=transport,
            )
            primary_cause = exc
        else:
            try:
                raw_idn = session.query(IDN_QUERY)
            except Exception as exc:
                primary_error = IdnQueryError(
                    "The instrument identification query failed or timed out.",
                    backend=backend_selection.name,
                    transport=transport,
                )
                primary_cause = exc
            else:
                try:
                    identity = _resolve_runtime_identity(
                        raw_idn,
                        manager=manager,
                        factory=factory,
                        support_policy_mode=support_policy_mode,
                        expected_model_id=expected_model_id,
                    )
                except WavegenError as exc:
                    primary_error = exc.attach_context(
                        backend=backend_selection.name,
                        transport=transport,
                    )
                else:
                    result = IdentificationResult(
                        resource=resource_name,
                        backend=backend_selection.name,
                        transport=transport,
                        identity=identity,
                    )
    finally:
        cleanup_errors = _close_visa_resources(
            session,
            manager,
            backend=backend_selection.name,
            transport=transport,
        )

    if primary_error is not None:
        primary_error.attach_cleanup_errors(cleanup_errors)
        if primary_cause is not None:
            raise primary_error from primary_cause
        raise primary_error
    if cleanup_errors:
        raise VisaCleanupError(
            "VISA cleanup failed: " + "; ".join(cleanup_errors) + ".",
            backend=backend_selection.name,
            transport=transport,
            identity=result.identity if result is not None else None,
        )
    if result is None:  # pragma: no cover - defensive invariant
        raise RuntimeError("identification completed without a result or error")
    return result


def query_status(
    resource: str,
    backend: str | None = None,
    *,
    channel: int = 1,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None = None,
) -> StatusResult:
    """Read selected-channel status from one policy-admitted instrument."""

    backend_selection = normalize_backend(backend)
    resource_name = normalize_resource(resource)
    try:
        transport = classify_transport(resource_name)
    except WavegenError as exc:
        raise exc.attach_context(backend=backend_selection.name)
    validate_backend_transport(backend_selection, transport)

    factory = resource_manager_factory or create_resource_manager
    try:
        manager = factory(backend_selection.pyvisa_library)
    except Exception as exc:
        raise ResourceManagerError(
            "Could not create the requested VISA ResourceManager.",
            backend=backend_selection.name,
            transport=transport,
        ) from exc

    session: VisaSession | None = None
    identity: InstrumentIdentity | None = None
    result: StatusResult | None = None
    primary_error: WavegenError | None = None
    primary_cause: Exception | None = None
    try:
        try:
            session = manager.open_resource(resource_name)
            session.timeout = DEFAULT_TIMEOUT_MS
        except Exception as exc:
            primary_error = ResourceOpenError(
                "Could not open the explicit VISA resource.",
                backend=backend_selection.name,
                transport=transport,
            )
            primary_cause = exc
        else:
            try:
                raw_idn = session.query(IDN_QUERY)
            except Exception as exc:
                primary_error = IdnQueryError(
                    "The instrument identification query failed or timed out.",
                    backend=backend_selection.name,
                    transport=transport,
                )
                primary_cause = exc
            else:
                try:
                    identity = _resolve_runtime_identity(
                        raw_idn,
                        manager=manager,
                        factory=factory,
                        support_policy_mode=support_policy_mode,
                        expected_model_id=expected_model_id,
                    )
                except WavegenError as exc:
                    primary_error = exc.attach_context(
                        backend=backend_selection.name,
                        transport=transport,
                    )
                else:
                    capabilities = _capabilities_for_identity(identity)
                    try:
                        selected_channel = _validate_channel(
                            channel,
                            capabilities,
                            identity.model,
                        )
                    except WavegenError as exc:
                        primary_error = exc.attach_context(
                            backend=backend_selection.name,
                            transport=transport,
                            identity=identity,
                        )
                        selected_channel = None
                    if primary_error is not None:
                        selected_channel = None
                    if selected_channel is None:
                        pass
                    else:
                        channel_queries = tuple(
                            command.replace("1", str(selected_channel), 1)
                            for command in STATUS_COMMON_QUERIES
                        )
                        responses: dict[str, str] = {}
                        current_command = "status"
                        try:
                            for command in channel_queries:
                                current_command = command
                                responses[command] = session.query(command)
                            function_query = channel_queries[1]
                            function = _parse_status_function(
                                responses[function_query]
                            )
                            if function == "DC":
                                function_queries = ()
                            elif function in {"NOIS", "NOISE"}:
                                function_queries = STATUS_NOISE_QUERIES
                            elif function == "PRBS":
                                function_queries = STATUS_PRBS_QUERIES
                            elif function == "ARB":
                                function_queries = (
                                    "SOURce1:FUNCtion:ARBitrary:SRATe?",
                                    *STATUS_FREQUENCY_AMPLITUDE_QUERIES[1:],
                                )
                            else:
                                function_queries = STATUS_FREQUENCY_AMPLITUDE_QUERIES
                            function_queries = tuple(
                                command.replace("1", str(selected_channel), 1)
                                for command in function_queries
                            )
                            for command in function_queries:
                                current_command = command
                                responses[command] = session.query(command)
                        except Exception as exc:
                            primary_error = StatusQueryError(
                                f"Status query {current_command} failed or timed out.",
                                backend=backend_selection.name,
                                transport=transport,
                                identity=identity,
                            )
                            primary_cause = exc
                        if primary_error is None:
                            try:
                                frequency_query = f"SOURce{selected_channel}:FREQuency?"
                                unit_query = f"SOURce{selected_channel}:VOLTage:UNIT?"
                                amplitude_query = f"SOURce{selected_channel}:VOLTage?"
                                bandwidth_query = (
                                    f"SOURce{selected_channel}:FUNCtion:NOISe:BANDwidth?"
                                )
                                bit_rate_query = (
                                    f"SOURce{selected_channel}:FUNCtion:PRBS:BRATe?"
                                )
                                offset_query = (
                                    f"SOURce{selected_channel}:VOLTage:OFFSet?"
                                )
                                output_query = f"OUTPut{selected_channel}?"
                                load_query = f"OUTPut{selected_channel}:LOAD?"
                                frequency_hz = (
                                    _parse_status_number(
                                        responses[frequency_query],
                                        "frequency",
                                    )
                                    if frequency_query in responses
                                    else None
                                )
                                amplitude_unit = (
                                    _parse_status_unit(responses[unit_query])
                                    if unit_query in responses
                                    else None
                                )
                                amplitude = (
                                    _parse_status_number(
                                        responses[amplitude_query],
                                        "amplitude",
                                    )
                                    if amplitude_query in responses
                                    else None
                                )
                                bandwidth_hz = (
                                    _parse_status_number(
                                        responses[bandwidth_query],
                                        "noise bandwidth",
                                    )
                                    if bandwidth_query in responses
                                    else None
                                )
                                bit_rate_bps = (
                                    _parse_status_number(
                                        responses[bit_rate_query],
                                        "PRBS bit rate",
                                    )
                                    if bit_rate_query in responses
                                    else None
                                )
                                status_type = StatusResult
                                specific_fields = {}
                                if function == "ARB":
                                    status_type = ArbitraryStatusResult
                                    specific_fields["sample_rate_hz"] = _parse_status_number(
                                        responses[f"SOURce{selected_channel}:FUNCtion:ARBitrary:SRATe?"],
                                        "sample rate",
                                    )
                                result = status_type(
                                    resource=resource_name,
                                    backend=backend_selection.name,
                                    transport=transport,
                                    identity=identity,
                                    output_state=_parse_status_output(
                                        responses[output_query]
                                    ),
                                    function=function,
                                    frequency_hz=frequency_hz,
                                    amplitude=amplitude,
                                    amplitude_unit=amplitude_unit,
                                    bandwidth_hz=bandwidth_hz,
                                    offset_v=_parse_status_number(
                                        responses[offset_query],
                                        "offset",
                                    ),
                                    load=_parse_status_load(responses[load_query]),
                                    channel=selected_channel,
                                    bit_rate_bps=bit_rate_bps,
                                    **specific_fields,
                                )
                            except StatusQueryError as exc:
                                primary_error = exc.attach_context(
                                    backend=backend_selection.name,
                                    transport=transport,
                                    identity=identity,
                                )
    finally:
        cleanup_errors = _close_visa_resources(
            session,
            manager,
            backend=backend_selection.name,
            transport=transport,
        )

    if primary_error is not None:
        primary_error.attach_cleanup_errors(cleanup_errors)
        if primary_cause is not None:
            raise primary_error from primary_cause
        raise primary_error
    if cleanup_errors:
        raise VisaCleanupError(
            "VISA cleanup failed: " + "; ".join(cleanup_errors) + ".",
            backend=backend_selection.name,
            transport=transport,
            identity=identity,
        )
    if result is None:  # pragma: no cover - defensive invariant
        raise RuntimeError("status query completed without a result or error")
    return result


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


def _parse_status_function(response: object) -> str:
    return _parse_status_text(response, "function").upper()


def _parse_status_number(response: object, field: str) -> float:
    value = _parse_status_text(response, field)
    try:
        number = float(value)
    except (ValueError, OverflowError) as exc:
        raise StatusQueryError(f"Malformed status response for {field}.") from exc
    if not math.isfinite(number):
        raise StatusQueryError(f"Malformed status response for {field}.")
    return number


def _parse_status_unit(response: object) -> str:
    unit = _parse_status_text(response, "amplitude unit").upper()
    if unit not in {"VPP", "VRMS", "DBM"}:
        raise StatusQueryError("Malformed status response for amplitude unit.")
    return unit


def _parse_status_load(response: object) -> str:
    load = _parse_status_number(response, "output-load setting")
    if load == 9.9e37:
        return "high-z"
    try:
        return _normalize_output_load(load)
    except WaveformParameterError as exc:
        raise StatusQueryError("Malformed status response for output-load setting.") from exc


def configure_sine(
    resource: str,
    frequency_hz: object,
    amplitude_vpp: object,
    offset_v: object = 0,
    load: object = 50,
    backend: str | None = None,
    phase_deg: object = 0.0,
    *,
    channel: int = 1,
    verify_readback: bool = False,
    am: AMConfig | None = None,
    fm: FMConfig | None = None,
    pm: PMConfig | None = None,
    fsk: FSKConfig | None = None,
    bpsk: BPSKConfig | None = None,
    burst: BurstConfig | None = None,
    sum: SumConfig | None = None,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None = None,
) -> SineConfigurationResult:
    """Validate and configure a selected-channel sine wave while keeping output off."""

    def prepare_configuration(
        capabilities: WavegenCapabilities,
    ) -> tuple[tuple[object, ...], tuple[str, ...]]:
        _validate_modulation_exclusive(am, fm, pm, fsk, bpsk, sum_config=sum)
        prepared = _prepare_sine(
            frequency_hz,
            amplitude_vpp,
            offset_v,
            load,
            phase_deg,
            capabilities=capabilities,
        )
        normalized_am, am_commands = _prepare_am(
            "sine",
            am,
            capabilities=capabilities,
        )
        normalized_fm, fm_commands = _prepare_fm(
            "sine",
            prepared[0],
            fm,
            capabilities=capabilities,
        )
        normalized_pm, pm_commands = _prepare_pm(
            "sine",
            prepared[0],
            pm,
            capabilities=capabilities,
        )
        normalized_fsk, fsk_commands = _prepare_fsk(
            "sine",
            fsk,
            capabilities=capabilities,
        )
        normalized_bpsk, bpsk_commands = _prepare_bpsk("sine", bpsk)
        normalized_sum, sum_commands = _prepare_sum(
            "sine",
            prepared[1],
            prepared[2],
            prepared[3],
            sum,
            capabilities=capabilities,
        )
        normalized_burst, burst_commands = _prepare_counted_burst(
            "sine",
            prepared[0],
            burst,
            am,
            fm,
            pm,
            fsk,
            bpsk,
            sum,
            ordinary_phase_deg=prepared[4],
        )
        return (
            *prepared[:-1],
            normalized_am,
            normalized_fm,
            normalized_pm,
            normalized_fsk,
            normalized_bpsk,
            normalized_burst,
            normalized_sum,
        ), (
            *prepared[-1],
            *am_commands,
            *fm_commands,
            *pm_commands,
            *fsk_commands,
            *bpsk_commands,
            *sum_commands,
            *burst_commands,
        )

    context, prepared = _prepare_and_write_to_supported_instrument(
        resource,
        backend,
        prepare_configuration,
        channel=channel,
        independent_channel_guard=True,
        verify_readback=verify_readback,
        resource_manager_factory=resource_manager_factory,
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
    )
    (
        frequency,
        amplitude,
        offset,
        normalized_load,
        phase,
        normalized_am,
        normalized_fm,
        normalized_pm,
        normalized_fsk,
        normalized_bpsk,
        normalized_burst,
        normalized_sum,
    ) = prepared
    return SineConfigurationResult(
        resource=context.resource,
        backend=context.backend,
        transport=context.transport,
        identity=context.identity,
        frequency_hz=frequency,
        amplitude_vpp=amplitude,
        offset_v=offset,
        load=normalized_load,
        phase_deg=phase,
        channel=channel,
        am=normalized_am,
        fm=normalized_fm,
        pm=normalized_pm,
        fsk=normalized_fsk,
        bpsk=normalized_bpsk,
        burst=normalized_burst,
        sum=normalized_sum,
    )


def dry_run_sine(
    model: str,
    frequency_hz: object,
    amplitude_vpp: object,
    offset_v: object = 0,
    load: object = 50,
    phase_deg: object = 0.0,
    *,
    channel: int = 1,
    am: AMConfig | None = None,
    fm: FMConfig | None = None,
    pm: PMConfig | None = None,
    fsk: FSKConfig | None = None,
    bpsk: BPSKConfig | None = None,
    burst: BurstConfig | None = None,
    sum: SumConfig | None = None,
) -> SineDryRunResult:
    """Preview a validated Channel 1 sine configuration without VISA I/O."""

    model_info, capabilities = _require_hardware_free_model(model, "sine")
    selected_channel = _validate_channel(
        channel, capabilities, model_info.canonical_model
    )

    _validate_modulation_exclusive(am, fm, pm, fsk, bpsk, sum_config=sum)
    frequency, amplitude, offset, normalized_load, phase, commands = _prepare_sine(
        frequency_hz,
        amplitude_vpp,
        offset_v,
        load,
        phase_deg,
        capabilities=capabilities,
    )
    normalized_am, am_commands = _prepare_am(
        "sine",
        am,
        capabilities=capabilities,
    )
    normalized_fm, fm_commands = _prepare_fm(
        "sine",
        frequency,
        fm,
        capabilities=capabilities,
    )
    normalized_pm, pm_commands = _prepare_pm(
        "sine",
        frequency,
        pm,
        capabilities=capabilities,
    )
    normalized_fsk, fsk_commands = _prepare_fsk(
        "sine",
        fsk,
        capabilities=capabilities,
    )
    normalized_bpsk, bpsk_commands = _prepare_bpsk("sine", bpsk)
    normalized_sum, sum_commands = _prepare_sum(
        "sine",
        amplitude,
        offset,
        normalized_load,
        sum,
        capabilities=capabilities,
    )
    normalized_burst, burst_commands = _prepare_counted_burst(
        "sine",
        frequency,
        burst,
        am,
        fm,
        pm,
        fsk,
        bpsk,
        sum,
        ordinary_phase_deg=phase,
    )
    return SineDryRunResult(
        model=model_info.canonical_model,
        canonical_model_id=model_info.model_id,
        frequency_hz=frequency,
        amplitude_vpp=amplitude,
        offset_v=offset,
        load=normalized_load,
        phase_deg=phase,
        commands=_channelize_commands(
            (
                *commands,
                *am_commands,
                *fm_commands,
                *pm_commands,
                *fsk_commands,
                *bpsk_commands,
                *sum_commands,
                *burst_commands,
            ),
            selected_channel,
        ),
        channel=selected_channel,
        am=normalized_am,
        fm=normalized_fm,
        pm=normalized_pm,
        fsk=normalized_fsk,
        bpsk=normalized_bpsk,
        burst=normalized_burst,
        sum=normalized_sum,
    )


def configure_sine_sweep(
    resource: str,
    start_frequency_hz: object,
    stop_frequency_hz: object,
    spacing: object,
    sweep_time_s: object,
    amplitude_vpp: object,
    offset_v: object = 0,
    hold_time_s: object = 0,
    return_time_s: object = 0,
    load: object = 50,
    backend: str | None = None,
    phase_deg: object = 0.0,
    *,
    trigger_source: object = "immediate",
    trigger_timer_s: object = None,
    trigger_slope: object = None,
    trigger_delay_s: object = None,
    channel: int = 1,
    verify_readback: bool = False,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None = None,
) -> SineSweepConfigurationResult:
    """Validate and configure a selected-channel sine frequency sweep."""

    trigger_source, validation_only_feature = _prepare_live_sweep_source(
        trigger_source, trigger_delay_s, waveform="Sine sweep"
    )

    def prepare_configuration(
        capabilities: WavegenCapabilities,
    ) -> tuple[tuple[object, ...], tuple[str, ...]]:
        prepared = _prepare_sine_sweep(
            start_frequency_hz,
            stop_frequency_hz,
            spacing,
            sweep_time_s,
            hold_time_s,
            return_time_s,
            amplitude_vpp,
            offset_v,
            load,
            phase_deg,
            trigger_source,
            trigger_timer_s,
            trigger_slope,
            trigger_delay_s,
            capabilities=capabilities,
        )
        return prepared[:-1], prepared[-1]

    context, prepared = _prepare_and_write_to_supported_instrument(
        resource,
        backend,
        prepare_configuration,
        channel=channel,
        independent_channel_guard=True,
        verify_readback=verify_readback,
        resource_manager_factory=resource_manager_factory,
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
        validation_only_feature=validation_only_feature,
    )
    (
        start_frequency,
        stop_frequency,
        normalized_spacing,
        sweep_time,
        hold_time,
        return_time,
        amplitude,
        offset,
        normalized_load,
        phase,
        normalized_trigger_source,
        normalized_trigger_timer,
        normalized_trigger_slope,
        normalized_trigger_delay,
    ) = prepared
    return SineSweepConfigurationResult(
        resource=context.resource,
        backend=context.backend,
        transport=context.transport,
        identity=context.identity,
        start_frequency_hz=start_frequency,
        stop_frequency_hz=stop_frequency,
        spacing=normalized_spacing,
        sweep_time_s=sweep_time,
        hold_time_s=hold_time,
        return_time_s=return_time,
        trigger_source=normalized_trigger_source,
        trigger_timer_s=normalized_trigger_timer,
        trigger_slope=normalized_trigger_slope,
        trigger_delay_s=normalized_trigger_delay,
        amplitude_vpp=amplitude,
        offset_v=offset,
        phase_deg=phase,
        load=normalized_load,
        channel=channel,
    )


def dry_run_sine_sweep(
    model: str,
    start_frequency_hz: object,
    stop_frequency_hz: object,
    spacing: object,
    sweep_time_s: object,
    amplitude_vpp: object,
    offset_v: object = 0,
    hold_time_s: object = 0,
    return_time_s: object = 0,
    load: object = 50,
    phase_deg: object = 0.0,
    *,
    trigger_source: object = "immediate",
    trigger_timer_s: object = None,
    trigger_slope: object = None,
    trigger_delay_s: object = None,
    channel: int = 1,
) -> SineSweepDryRunResult:
    """Preview a validated selected-channel sine sweep without VISA I/O."""

    model_info, capabilities = _require_hardware_free_model(model, "sine sweep")
    selected_channel = _validate_channel(
        channel, capabilities, model_info.canonical_model
    )
    (
        start_frequency,
        stop_frequency,
        normalized_spacing,
        sweep_time,
        hold_time,
        return_time,
        amplitude,
        offset,
        normalized_load,
        phase,
        normalized_trigger_source,
        normalized_trigger_timer,
        normalized_trigger_slope,
        normalized_trigger_delay,
        commands,
    ) = _prepare_sine_sweep(
        start_frequency_hz,
        stop_frequency_hz,
        spacing,
        sweep_time_s,
        hold_time_s,
        return_time_s,
        amplitude_vpp,
        offset_v,
        load,
        phase_deg,
        trigger_source,
        trigger_timer_s,
        trigger_slope,
        trigger_delay_s,
        capabilities=capabilities,
    )
    return SineSweepDryRunResult(
        model=model_info.canonical_model,
        canonical_model_id=model_info.model_id,
        start_frequency_hz=start_frequency,
        stop_frequency_hz=stop_frequency,
        spacing=normalized_spacing,
        sweep_time_s=sweep_time,
        hold_time_s=hold_time,
        return_time_s=return_time,
        trigger_source=normalized_trigger_source,
        trigger_timer_s=normalized_trigger_timer,
        trigger_slope=normalized_trigger_slope,
        trigger_delay_s=normalized_trigger_delay,
        amplitude_vpp=amplitude,
        offset_v=offset,
        phase_deg=phase,
        load=normalized_load,
        commands=_channelize_commands(commands, selected_channel),
        channel=selected_channel,
    )


def configure_square_sweep(
    resource: str,
    start_frequency_hz: object,
    stop_frequency_hz: object,
    spacing: object,
    sweep_time_s: object,
    amplitude_vpp: object,
    offset_v: object = 0,
    hold_time_s: object = 0,
    return_time_s: object = 0,
    load: object = 50,
    backend: str | None = None,
    phase_deg: object = 0.0,
    duty_cycle_percent: object = 50,
    *,
    trigger_source: object = "immediate",
    trigger_timer_s: object = None,
    trigger_slope: object = None,
    trigger_delay_s: object = None,
    channel: int = 1,
    verify_readback: bool = False,
    verify_waveform_readback: bool = False,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None = None,
) -> SquareSweepConfigurationResult:
    """Validate and configure a selected-channel square frequency sweep."""

    trigger_source, validation_only_feature = _prepare_live_sweep_source(
        trigger_source, trigger_delay_s, waveform="Square sweep"
    )

    def prepare_configuration(
        capabilities: WavegenCapabilities,
    ) -> tuple[tuple[object, ...], tuple[str, ...]]:
        prepared = _prepare_square_sweep(
            start_frequency_hz,
            stop_frequency_hz,
            spacing,
            sweep_time_s,
            hold_time_s,
            return_time_s,
            amplitude_vpp,
            offset_v,
            duty_cycle_percent,
            load,
            phase_deg,
            trigger_source,
            trigger_timer_s,
            trigger_slope,
            trigger_delay_s,
            capabilities=capabilities,
        )
        return prepared[:-1], prepared[-1]

    context, prepared = _prepare_and_write_to_supported_instrument(
        resource,
        backend,
        prepare_configuration,
        channel=channel,
        independent_channel_guard=True,
        verify_readback=verify_readback,
        waveform_readback_headers=(
            ("SOURce1:FUNCtion:SQUare:DCYCle",) if verify_waveform_readback else ()
        ),
        resource_manager_factory=resource_manager_factory,
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
        validation_only_feature=validation_only_feature,
    )
    (
        start_frequency,
        stop_frequency,
        normalized_spacing,
        sweep_time,
        hold_time,
        return_time,
        amplitude,
        offset,
        normalized_load,
        phase,
        duty_cycle,
        normalized_trigger_source,
        normalized_trigger_timer,
        normalized_trigger_slope,
        normalized_trigger_delay,
    ) = prepared
    return SquareSweepConfigurationResult(
        resource=context.resource,
        backend=context.backend,
        transport=context.transport,
        identity=context.identity,
        start_frequency_hz=start_frequency,
        stop_frequency_hz=stop_frequency,
        spacing=normalized_spacing,
        sweep_time_s=sweep_time,
        hold_time_s=hold_time,
        return_time_s=return_time,
        trigger_source=normalized_trigger_source,
        trigger_timer_s=normalized_trigger_timer,
        trigger_slope=normalized_trigger_slope,
        trigger_delay_s=normalized_trigger_delay,
        amplitude_vpp=amplitude,
        offset_v=offset,
        phase_deg=phase,
        duty_cycle_percent=duty_cycle,
        load=normalized_load,
        channel=channel,
    )


def dry_run_square_sweep(
    model: str,
    start_frequency_hz: object,
    stop_frequency_hz: object,
    spacing: object,
    sweep_time_s: object,
    amplitude_vpp: object,
    offset_v: object = 0,
    hold_time_s: object = 0,
    return_time_s: object = 0,
    load: object = 50,
    phase_deg: object = 0.0,
    duty_cycle_percent: object = 50,
    *,
    trigger_source: object = "immediate",
    trigger_timer_s: object = None,
    trigger_slope: object = None,
    trigger_delay_s: object = None,
    channel: int = 1,
) -> SquareSweepDryRunResult:
    """Preview a validated selected-channel square sweep without VISA I/O."""

    model_info, capabilities = _require_hardware_free_model(model, "square sweep")
    selected_channel = _validate_channel(
        channel, capabilities, model_info.canonical_model
    )
    (
        start_frequency,
        stop_frequency,
        normalized_spacing,
        sweep_time,
        hold_time,
        return_time,
        amplitude,
        offset,
        normalized_load,
        phase,
        duty_cycle,
        normalized_trigger_source,
        normalized_trigger_timer,
        normalized_trigger_slope,
        normalized_trigger_delay,
        commands,
    ) = _prepare_square_sweep(
        start_frequency_hz,
        stop_frequency_hz,
        spacing,
        sweep_time_s,
        hold_time_s,
        return_time_s,
        amplitude_vpp,
        offset_v,
        duty_cycle_percent,
        load,
        phase_deg,
        trigger_source,
        trigger_timer_s,
        trigger_slope,
        trigger_delay_s,
        capabilities=capabilities,
    )
    return SquareSweepDryRunResult(
        model=model_info.canonical_model,
        canonical_model_id=model_info.model_id,
        start_frequency_hz=start_frequency,
        stop_frequency_hz=stop_frequency,
        spacing=normalized_spacing,
        sweep_time_s=sweep_time,
        hold_time_s=hold_time,
        return_time_s=return_time,
        trigger_source=normalized_trigger_source,
        trigger_timer_s=normalized_trigger_timer,
        trigger_slope=normalized_trigger_slope,
        trigger_delay_s=normalized_trigger_delay,
        amplitude_vpp=amplitude,
        offset_v=offset,
        phase_deg=phase,
        duty_cycle_percent=duty_cycle,
        load=normalized_load,
        commands=_channelize_commands(commands, selected_channel),
        channel=selected_channel,
    )


def configure_ramp_sweep(
    resource: str,
    start_frequency_hz: object,
    stop_frequency_hz: object,
    spacing: object,
    sweep_time_s: object,
    amplitude_vpp: object,
    offset_v: object = 0,
    hold_time_s: object = 0,
    return_time_s: object = 0,
    load: object = 50,
    backend: str | None = None,
    phase_deg: object = 0.0,
    symmetry_percent: object = 100,
    *,
    trigger_source: object = "immediate",
    trigger_timer_s: object = None,
    trigger_slope: object = None,
    trigger_delay_s: object = None,
    channel: int = 1,
    verify_readback: bool = False,
    verify_waveform_readback: bool = False,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None = None,
) -> RampSweepConfigurationResult:
    """Validate and configure a selected-channel ramp frequency sweep."""

    trigger_source, validation_only_feature = _prepare_live_sweep_source(
        trigger_source, trigger_delay_s, waveform="Ramp sweep"
    )

    (
        start_frequency,
        stop_frequency,
        normalized_spacing,
        sweep_time,
        hold_time,
        return_time,
        amplitude,
        offset,
        normalized_load,
        phase,
        symmetry,
        normalized_trigger_source,
        normalized_trigger_timer,
        normalized_trigger_slope,
        normalized_trigger_delay,
        commands,
    ) = _prepare_ramp_sweep(
        start_frequency_hz,
        stop_frequency_hz,
        spacing,
        sweep_time_s,
        hold_time_s,
        return_time_s,
        amplitude_vpp,
        offset_v,
        symmetry_percent,
        load,
        phase_deg,
        trigger_source,
        trigger_timer_s,
        trigger_slope,
        trigger_delay_s,
    )
    context = _write_to_supported_instrument(
        resource,
        backend,
        commands,
        output_state_after_writes="off",
        channel=channel,
        independent_channel_guard=True,
        verify_readback=verify_readback,
        waveform_readback_headers=(
            ("SOURce1:FUNCtion:RAMP:SYMMetry",) if verify_waveform_readback else ()
        ),
        resource_manager_factory=resource_manager_factory,
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
        validation_only_feature=validation_only_feature,
    )
    return RampSweepConfigurationResult(
        resource=context.resource,
        backend=context.backend,
        transport=context.transport,
        identity=context.identity,
        start_frequency_hz=start_frequency,
        stop_frequency_hz=stop_frequency,
        spacing=normalized_spacing,
        sweep_time_s=sweep_time,
        hold_time_s=hold_time,
        return_time_s=return_time,
        trigger_source=normalized_trigger_source,
        trigger_timer_s=normalized_trigger_timer,
        trigger_slope=normalized_trigger_slope,
        trigger_delay_s=normalized_trigger_delay,
        amplitude_vpp=amplitude,
        offset_v=offset,
        phase_deg=phase,
        symmetry_percent=symmetry,
        load=normalized_load,
        channel=channel,
    )


def dry_run_ramp_sweep(
    model: str,
    start_frequency_hz: object,
    stop_frequency_hz: object,
    spacing: object,
    sweep_time_s: object,
    amplitude_vpp: object,
    offset_v: object = 0,
    hold_time_s: object = 0,
    return_time_s: object = 0,
    load: object = 50,
    phase_deg: object = 0.0,
    symmetry_percent: object = 100,
    *,
    trigger_source: object = "immediate",
    trigger_timer_s: object = None,
    trigger_slope: object = None,
    trigger_delay_s: object = None,
    channel: int = 1,
) -> RampSweepDryRunResult:
    """Preview a validated selected-channel ramp sweep without VISA I/O."""

    model_info, capabilities = _require_hardware_free_model(model, "ramp sweep")
    selected_channel = _validate_channel(
        channel, capabilities, model_info.canonical_model
    )
    (
        start_frequency,
        stop_frequency,
        normalized_spacing,
        sweep_time,
        hold_time,
        return_time,
        amplitude,
        offset,
        normalized_load,
        phase,
        symmetry,
        normalized_trigger_source,
        normalized_trigger_timer,
        normalized_trigger_slope,
        normalized_trigger_delay,
        commands,
    ) = _prepare_ramp_sweep(
        start_frequency_hz,
        stop_frequency_hz,
        spacing,
        sweep_time_s,
        hold_time_s,
        return_time_s,
        amplitude_vpp,
        offset_v,
        symmetry_percent,
        load,
        phase_deg,
        trigger_source,
        trigger_timer_s,
        trigger_slope,
        trigger_delay_s,
    )
    return RampSweepDryRunResult(
        model=model_info.canonical_model,
        canonical_model_id=model_info.model_id,
        start_frequency_hz=start_frequency,
        stop_frequency_hz=stop_frequency,
        spacing=normalized_spacing,
        sweep_time_s=sweep_time,
        hold_time_s=hold_time,
        return_time_s=return_time,
        trigger_source=normalized_trigger_source,
        trigger_timer_s=normalized_trigger_timer,
        trigger_slope=normalized_trigger_slope,
        trigger_delay_s=normalized_trigger_delay,
        amplitude_vpp=amplitude,
        offset_v=offset,
        phase_deg=phase,
        symmetry_percent=symmetry,
        load=normalized_load,
        commands=_channelize_commands(commands, selected_channel),
        channel=selected_channel,
    )


def configure_triangle_sweep(
    resource: str,
    start_frequency_hz: object,
    stop_frequency_hz: object,
    spacing: object,
    sweep_time_s: object,
    amplitude_vpp: object,
    offset_v: object = 0,
    hold_time_s: object = 0,
    return_time_s: object = 0,
    load: object = 50,
    backend: str | None = None,
    phase_deg: object = 0.0,
    *,
    trigger_source: object = "immediate",
    trigger_timer_s: object = None,
    trigger_slope: object = None,
    trigger_delay_s: object = None,
    channel: int = 1,
    verify_readback: bool = False,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None = None,
) -> TriangleSweepConfigurationResult:
    """Validate and configure a selected-channel triangle frequency sweep."""

    trigger_source, validation_only_feature = _prepare_live_sweep_source(
        trigger_source, trigger_delay_s, waveform="Triangle sweep"
    )

    (
        start_frequency,
        stop_frequency,
        normalized_spacing,
        sweep_time,
        hold_time,
        return_time,
        amplitude,
        offset,
        normalized_load,
        phase,
        normalized_trigger_source,
        normalized_trigger_timer,
        normalized_trigger_slope,
        normalized_trigger_delay,
        commands,
    ) = _prepare_triangle_sweep(
        start_frequency_hz,
        stop_frequency_hz,
        spacing,
        sweep_time_s,
        hold_time_s,
        return_time_s,
        amplitude_vpp,
        offset_v,
        load,
        phase_deg,
        trigger_source,
        trigger_timer_s,
        trigger_slope,
        trigger_delay_s,
    )
    context = _write_to_supported_instrument(
        resource,
        backend,
        commands,
        output_state_after_writes="off",
        channel=channel,
        independent_channel_guard=True,
        verify_readback=verify_readback,
        resource_manager_factory=resource_manager_factory,
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
        validation_only_feature=validation_only_feature,
    )
    return TriangleSweepConfigurationResult(
        resource=context.resource,
        backend=context.backend,
        transport=context.transport,
        identity=context.identity,
        start_frequency_hz=start_frequency,
        stop_frequency_hz=stop_frequency,
        spacing=normalized_spacing,
        sweep_time_s=sweep_time,
        hold_time_s=hold_time,
        return_time_s=return_time,
        trigger_source=normalized_trigger_source,
        trigger_timer_s=normalized_trigger_timer,
        trigger_slope=normalized_trigger_slope,
        trigger_delay_s=normalized_trigger_delay,
        amplitude_vpp=amplitude,
        offset_v=offset,
        phase_deg=phase,
        load=normalized_load,
        channel=channel,
    )


def dry_run_triangle_sweep(
    model: str,
    start_frequency_hz: object,
    stop_frequency_hz: object,
    spacing: object,
    sweep_time_s: object,
    amplitude_vpp: object,
    offset_v: object = 0,
    hold_time_s: object = 0,
    return_time_s: object = 0,
    load: object = 50,
    phase_deg: object = 0.0,
    *,
    trigger_source: object = "immediate",
    trigger_timer_s: object = None,
    trigger_slope: object = None,
    trigger_delay_s: object = None,
    channel: int = 1,
) -> TriangleSweepDryRunResult:
    """Preview a validated selected-channel triangle sweep without VISA I/O."""

    model_info, capabilities = _require_hardware_free_model(model, "triangle sweep")
    selected_channel = _validate_channel(
        channel, capabilities, model_info.canonical_model
    )
    (
        start_frequency,
        stop_frequency,
        normalized_spacing,
        sweep_time,
        hold_time,
        return_time,
        amplitude,
        offset,
        normalized_load,
        phase,
        normalized_trigger_source,
        normalized_trigger_timer,
        normalized_trigger_slope,
        normalized_trigger_delay,
        commands,
    ) = _prepare_triangle_sweep(
        start_frequency_hz,
        stop_frequency_hz,
        spacing,
        sweep_time_s,
        hold_time_s,
        return_time_s,
        amplitude_vpp,
        offset_v,
        load,
        phase_deg,
        trigger_source,
        trigger_timer_s,
        trigger_slope,
        trigger_delay_s,
    )
    return TriangleSweepDryRunResult(
        model=model_info.canonical_model,
        canonical_model_id=model_info.model_id,
        start_frequency_hz=start_frequency,
        stop_frequency_hz=stop_frequency,
        spacing=normalized_spacing,
        sweep_time_s=sweep_time,
        hold_time_s=hold_time,
        return_time_s=return_time,
        trigger_source=normalized_trigger_source,
        trigger_timer_s=normalized_trigger_timer,
        trigger_slope=normalized_trigger_slope,
        trigger_delay_s=normalized_trigger_delay,
        amplitude_vpp=amplitude,
        offset_v=offset,
        phase_deg=phase,
        load=normalized_load,
        commands=_channelize_commands(commands, selected_channel),
        channel=selected_channel,
    )


def configure_sine_list_sweep(
    resource: str,
    frequencies_hz: object,
    amplitude_vpp: object,
    offset_v: object = 0,
    load: object = 50,
    backend: str | None = None,
    phase_deg: object = 0.0,
    *,
    dwell_s: object = None,
    trigger_source: object = "immediate",
    channel: int = 1,
    verify_readback: bool = False,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None = None,
) -> SineListSweepConfigurationResult:
    """Validate and configure a selected-channel sine frequency List Sweep."""

    frequency_values = _normalize_frequency_list(
        frequencies_hz,
        waveform="Sine List Sweep",
    )

    def prepare_configuration(
        capabilities: WavegenCapabilities,
    ) -> tuple[tuple[object, ...], tuple[str, ...]]:
        prepared = _prepare_sine_list_sweep(
            frequency_values,
            dwell_s,
            trigger_source,
            amplitude_vpp,
            offset_v,
            load,
            phase_deg,
            capabilities=capabilities,
        )
        return prepared[:-1], prepared[-1]

    context, prepared = _prepare_and_write_to_supported_instrument(
        resource,
        backend,
        prepare_configuration,
        channel=channel,
        independent_channel_guard=True,
        verify_readback=verify_readback,
        resource_manager_factory=resource_manager_factory,
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
    )
    (
        frequencies,
        dwell,
        normalized_trigger_source,
        amplitude,
        offset,
        normalized_load,
        phase,
    ) = prepared
    return SineListSweepConfigurationResult(
        resource=context.resource,
        backend=context.backend,
        transport=context.transport,
        identity=context.identity,
        frequencies_hz=frequencies,
        dwell_s=dwell,
        trigger_source=normalized_trigger_source,
        amplitude_vpp=amplitude,
        offset_v=offset,
        phase_deg=phase,
        load=normalized_load,
        channel=channel,
    )


def dry_run_sine_list_sweep(
    model: str,
    frequencies_hz: object,
    amplitude_vpp: object,
    offset_v: object = 0,
    load: object = 50,
    phase_deg: object = 0.0,
    *,
    dwell_s: object = None,
    trigger_source: object = "immediate",
    channel: int = 1,
) -> SineListSweepDryRunResult:
    """Preview a validated selected-channel sine frequency List Sweep."""

    model_info, capabilities = _require_hardware_free_model(model, "sine List Sweep")
    selected_channel = _validate_channel(
        channel, capabilities, model_info.canonical_model
    )
    (
        frequencies,
        dwell,
        normalized_trigger_source,
        amplitude,
        offset,
        normalized_load,
        phase,
        commands,
    ) = _prepare_sine_list_sweep(
        frequencies_hz,
        dwell_s,
        trigger_source,
        amplitude_vpp,
        offset_v,
        load,
        phase_deg,
        capabilities=capabilities,
    )
    return SineListSweepDryRunResult(
        model=model_info.canonical_model,
        canonical_model_id=model_info.model_id,
        frequencies_hz=frequencies,
        dwell_s=dwell,
        trigger_source=normalized_trigger_source,
        amplitude_vpp=amplitude,
        offset_v=offset,
        phase_deg=phase,
        load=normalized_load,
        commands=_channelize_commands(commands, selected_channel),
        channel=selected_channel,
    )


@dataclass(frozen=True)
class _SingleListSweep:
    sweep: SineListSweepDryRunResult

    @property
    def seconds(self) -> float:
        return float(Decimal(str(self.sweep.dwell_s)) * len(self.sweep.frequencies_hz))

    def trigger_settings(self) -> dict[str, str]:
        channel = self.sweep.channel
        # Counted Immediate triggers advance the list on the instrument's clock.
        return {
            f"INITiate{channel}:CONTinuous": "OFF",
            f"TRIGger{channel}:COUNt": str(len(self.sweep.frequencies_hz)),
            f"TRIGger{channel}:DELay": "0",
        }

    def readback(self) -> dict[str, str]:
        channel = self.sweep.channel
        return {
            f"OUTPut{channel}": "OFF",
            f"SOURce{channel}:FUNCtion": "SINusoid",
            f"SOURce{channel}:FREQuency": _format_scpi_number(self.sweep.frequencies_hz[0]),
            **_advanced_mode_readback_fields(self.sweep.commands, channel=channel),
            f"SOURce{channel}:FREQuency:MODE": "CW",
            **self.trigger_settings(),
        }

    def setup(self) -> tuple[str, ...]:
        # Reuse List Sweep configuration, deferring its final transition into LIST.
        return self.sweep.commands[:-1] + tuple(
            f"{command} {value}" for command, value in self.trigger_settings().items()
        )

    def start(self) -> tuple[str, ...]:
        channel = self.sweep.channel
        return f"OUTPut{channel} ON", self.sweep.commands[-1], f"INITiate{channel}:IMMediate"

    def summary(self) -> dict[str, object]:
        return {
            "channel": self.sweep.channel,
            "frequencies_hz": self.sweep.frequencies_hz,
            "dwell_s": self.sweep.dwell_s,
            "trigger_source": self.sweep.trigger_source,
            "amplitude_vpp": self.sweep.amplitude_vpp,
            "offset_v": self.sweep.offset_v,
            "phase_deg": self.sweep.phase_deg,
            "load": self.sweep.load,
            "seconds": self.seconds,
            "output_state": "off",
        }


_OPERATION_CONDITION_QUERY = "STATus:OPERation:CONDition?"


def _plan_sine_list_sweep_once(model: str, arguments: dict[str, object]) -> dict[str, object]:
    plan = _SingleListSweep(dry_run_sine_list_sweep(model, **arguments))
    channel = plan.sweep.channel
    return {
        **plan.summary(),
        "commands": (
            *(f"{header}?" for header in plan.trigger_settings()),
            *plan.setup(),
            *(f"{header}?" for header in plan.readback()),
            SYSTEM_ERROR_QUERY,
            *plan.start(),
            SYSTEM_ERROR_QUERY,
            _OPERATION_CONDITION_QUERY,
            f"OUTPut{channel} OFF",
            f"OUTPut{channel}?",
            SYSTEM_ERROR_QUERY,
            f"SOURce{channel}:FREQuency:MODE CW",
            SYSTEM_ERROR_QUERY,
        ),
    }


def _wait_for_counted_list(
    session: VisaSession, channel: int, dwell_deadline: float, wait: Callable[[float], None]
) -> None:
    # Allow the last point its entire nominal dwell even if the trigger count
    # reaches zero as that point is selected. The startup query ran during dwell.
    wait(max(0.0, dwell_deadline - monotonic()))
    deadline = monotonic() + DEFAULT_TIMEOUT_MS / 1000
    initiated = 1 << (channel + 2)
    while True:
        try:
            condition = int(session.query(_OPERATION_CONDITION_QUERY))
            if not 0 <= condition <= 65535:
                raise ValueError("Invalid operation condition register.")
        except Exception as exc:
            raise StatusQueryError("Could not read Frequency Step completion state.") from exc
        if not condition & initiated:
            return
        if monotonic() >= deadline:
            raise WaveformVerificationError("Frequency Step did not complete within the instrument wait limit.")
        wait(0.02)


def _query_frequency_step_error(session: VisaSession, when: str) -> SystemErrorEntry:
    try:
        return _parse_error_queue_entry(session.query(SYSTEM_ERROR_QUERY))
    except Exception as exc:
        raise ErrorQueueQueryError(f"Could not read the Frequency Step error queue {when}.") from exc


def _check_frequency_step_errors(session: VisaSession, phase: str) -> None:
    entry = _query_frequency_step_error(session, f"after {phase}")
    if entry.code != ERROR_QUEUE_NO_ERROR_CODE:
        raise VisaWriteError(f"Frequency Step {phase} instrument error ({entry.code}): {entry.message}")


def _drain_frequency_step_errors(
    session: VisaSession, when: str
) -> tuple[VisaWriteError | None, ErrorQueueQueryError | SoftwareSequenceInterrupted | None]:
    entries = []
    read_error = None
    # Allow the no-error response after the normal queue depth and bound reads
    # if the instrument keeps reporting errors.
    for _ in range(DEFAULT_ERROR_QUEUE_MAX_READS + 1):
        try:
            entry = _query_frequency_step_error(session, when)
        except ErrorQueueQueryError as exc:
            read_error = exc
            break
        except KeyboardInterrupt as exc:
            # Previous reads have already removed their entries from the instrument.
            read_error = SoftwareSequenceInterrupted(f"Frequency Step error queue read was interrupted {when}.")
            read_error.__cause__ = exc
            break
        if entry.code == ERROR_QUEUE_NO_ERROR_CODE:
            break
        entries.append(f"({entry.code}): {entry.message}")
    else:
        read_error = ErrorQueueQueryError(
            f"Could not confirm an empty Frequency Step error queue {when} within the read limit."
        )
    instrument_error = None
    if entries:
        instrument_error = VisaWriteError(f"Frequency Step instrument errors {when}: " + " | ".join(entries))
    return instrument_error, read_error


def _run_sine_list_sweep_once(
    resource: str,
    backend: str | None,
    arguments: dict[str, object],
    *,
    wait: Callable[[float], None],
    check_cancel: Callable[[], None],
    **options,
) -> dict[str, object]:
    def run(session: VisaSession, context: IdentificationResult) -> dict[str, object]:
        plan = _SingleListSweep(dry_run_sine_list_sweep(context.identity.canonical_model_id, **arguments))
        channel = plan.sweep.channel
        output = f"OUTPut{channel}"
        _check_independent_channel_guard(session, _capabilities_for_identity(context.identity), context)
        check_cancel()
        # Restore these selected-channel trigger settings after the workflow.
        continuous, count, delay = plan.trigger_settings()
        saved_continuous = _parse_status_output(session.query(f"{continuous}?"))
        saved_count = _parse_status_number(session.query(f"{count}?"), "trigger count")
        saved_delay = _parse_status_number(session.query(f"{delay}?"), "trigger delay")
        if not saved_count.is_integer() or not 1 <= saved_count <= 1_000_000 or not 0 <= saved_delay <= 1000:
            raise StatusQueryError("Invalid Frequency Step trigger settings.")

        primary_error = None
        primary_cause = None
        try:
            for command in plan.setup():
                session.write(command)
            _verify_configuration_readback(session, context, plan.readback(), label="Frequency Step")
            _check_frequency_step_errors(session, "configuration")
            check_cancel()
            on, list_mode, initiate = plan.start()
            session.write(on)
            session.write(list_mode)
            check_cancel()
            session.write(initiate)
            dwell_deadline = monotonic() + plan.seconds
            _check_frequency_step_errors(session, "startup")
            _wait_for_counted_list(session, channel, dwell_deadline, wait)
            check_cancel()
        except KeyboardInterrupt as exc:
            primary_error = SoftwareSequenceInterrupted("Software sequence interrupted.")
            primary_cause = exc
        except WavegenError as exc:
            primary_error = exc
        except Exception as exc:
            primary_error = VisaWriteError("Could not apply the Frequency Step command.")
            primary_cause = exc
        finally:
            cleanup_errors = []
            cleanup_cause = None
            cleanup_interrupt = None
            output_off = False
            cleanup_message = "Could not complete Frequency Step output OFF and trigger cleanup."
            try:
                session.write(f"{output} OFF")
                if _parse_status_output(session.query(f"{output}?")) != "off":
                    raise WaveformVerificationError(f"Channel {channel} output must be confirmed OFF.")
                output_off = True
                # The queue is FIFO. Establish an empty queue before restoration
                # so pending errors cannot be attributed to restoration writes.
                pending_error, read_error = _drain_frequency_step_errors(session, "before trigger restoration")
                if read_error is not None:
                    cleanup_errors.append(str(read_error))
                    cleanup_cause = read_error
                    if isinstance(read_error, SoftwareSequenceInterrupted):
                        cleanup_interrupt = read_error
                if pending_error is not None:
                    # An instrument failure takes precedence over cooperative cancellation.
                    if primary_error is None or isinstance(primary_error, SoftwareSequenceCancelled):
                        primary_cause = primary_error
                        primary_error = pending_error
                    else:
                        primary_error.args = (f"{primary_error} {pending_error}",)
                session.write(f"SOURce{channel}:FREQuency:MODE CW")
                session.write(f"{delay} {_format_scpi_number(saved_delay)}")
                session.write(f"{count} {int(saved_count)}")
                session.write(f"{continuous} {saved_continuous.upper()}")
                when = "after trigger restoration"
                if read_error is not None:
                    when += " (source unconfirmed)"
                for error in _drain_frequency_step_errors(session, when):
                    if error is not None:
                        cleanup_errors.append(str(error))
                        cleanup_cause = error
                        if isinstance(error, SoftwareSequenceInterrupted):
                            cleanup_interrupt = error
            except KeyboardInterrupt as exc:
                phase = "trigger restoration" if output_off else "output OFF confirmation"
                cleanup_errors.append(f"Frequency Step {phase} was interrupted.")
                cleanup_cause = cleanup_interrupt = exc
            except Exception as exc:
                cleanup_errors.append(str(exc) if isinstance(exc, WavegenError) else cleanup_message)
                cleanup_cause = exc
            if cleanup_interrupt is not None and not isinstance(primary_error, SoftwareSequenceInterrupted):
                message = "Software sequence interrupted."
                if primary_error is not None:
                    message += f" {primary_error}"
                interrupted = SoftwareSequenceInterrupted(message)
                if primary_error is not None:
                    interrupted.attach_cleanup_errors(primary_error.cleanup_errors)
                primary_cause = primary_error or cleanup_interrupt
                primary_error = interrupted
            if output_off and primary_error is not None:
                primary_error.attach_context(output_state="off")
            if cleanup_errors:
                if primary_error is None:
                    raise VisaCleanupError(cleanup_message).attach_cleanup_errors(tuple(cleanup_errors)) from cleanup_cause
                primary_error.attach_cleanup_errors((*primary_error.cleanup_errors, *cleanup_errors))

        if primary_error is not None:
            if primary_cause is not None:
                raise primary_error from primary_cause
            raise primary_error
        return plan.summary()

    _, result = _run_on_supported_instrument(resource, backend, run, **options)
    return result


def configure_square_list_sweep(
    resource: str,
    frequencies_hz: object,
    amplitude_vpp: object,
    offset_v: object = 0,
    load: object = 50,
    backend: str | None = None,
    phase_deg: object = 0.0,
    duty_cycle_percent: object = 50,
    *,
    dwell_s: object = None,
    trigger_source: object = "immediate",
    channel: int = 1,
    verify_readback: bool = False,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None = None,
) -> SquareListSweepConfigurationResult:
    """Validate and configure a selected-channel square frequency List Sweep."""

    frequency_values = _normalize_frequency_list(
        frequencies_hz,
        waveform="Square List Sweep",
    )

    def prepare_configuration(
        capabilities: WavegenCapabilities,
    ) -> tuple[tuple[object, ...], tuple[str, ...]]:
        prepared = _prepare_square_list_sweep(
            frequency_values,
            dwell_s,
            trigger_source,
            amplitude_vpp,
            offset_v,
            duty_cycle_percent,
            load,
            phase_deg,
            capabilities=capabilities,
        )
        return prepared[:-1], prepared[-1]

    context, prepared = _prepare_and_write_to_supported_instrument(
        resource,
        backend,
        prepare_configuration,
        channel=channel,
        independent_channel_guard=True,
        verify_readback=verify_readback,
        resource_manager_factory=resource_manager_factory,
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
    )
    (
        frequencies,
        dwell,
        normalized_trigger_source,
        amplitude,
        offset,
        duty_cycle,
        normalized_load,
        phase,
    ) = prepared
    return SquareListSweepConfigurationResult(
        resource=context.resource,
        backend=context.backend,
        transport=context.transport,
        identity=context.identity,
        frequencies_hz=frequencies,
        dwell_s=dwell,
        trigger_source=normalized_trigger_source,
        amplitude_vpp=amplitude,
        offset_v=offset,
        phase_deg=phase,
        duty_cycle_percent=duty_cycle,
        load=normalized_load,
        channel=channel,
    )


def dry_run_square_list_sweep(
    model: str,
    frequencies_hz: object,
    amplitude_vpp: object,
    offset_v: object = 0,
    load: object = 50,
    phase_deg: object = 0.0,
    duty_cycle_percent: object = 50,
    *,
    dwell_s: object = None,
    trigger_source: object = "immediate",
    channel: int = 1,
) -> SquareListSweepDryRunResult:
    """Preview a validated selected-channel square frequency List Sweep."""

    model_info, capabilities = _require_hardware_free_model(model, "square List Sweep")
    selected_channel = _validate_channel(
        channel, capabilities, model_info.canonical_model
    )
    (
        frequencies,
        dwell,
        normalized_trigger_source,
        amplitude,
        offset,
        duty_cycle,
        normalized_load,
        phase,
        commands,
    ) = _prepare_square_list_sweep(
        frequencies_hz,
        dwell_s,
        trigger_source,
        amplitude_vpp,
        offset_v,
        duty_cycle_percent,
        load,
        phase_deg,
        capabilities=capabilities,
    )
    return SquareListSweepDryRunResult(
        model=model_info.canonical_model,
        canonical_model_id=model_info.model_id,
        frequencies_hz=frequencies,
        dwell_s=dwell,
        trigger_source=normalized_trigger_source,
        amplitude_vpp=amplitude,
        offset_v=offset,
        phase_deg=phase,
        duty_cycle_percent=duty_cycle,
        load=normalized_load,
        commands=_channelize_commands(commands, selected_channel),
        channel=selected_channel,
    )


def configure_ramp_list_sweep(
    resource: str,
    frequencies_hz: object,
    amplitude_vpp: object,
    offset_v: object = 0,
    load: object = 50,
    backend: str | None = None,
    phase_deg: object = 0.0,
    symmetry_percent: object = 100,
    *,
    dwell_s: object = None,
    trigger_source: object = "immediate",
    channel: int = 1,
    verify_readback: bool = False,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None = None,
) -> RampListSweepConfigurationResult:
    """Validate and configure a selected-channel ramp frequency List Sweep."""

    frequency_values = _normalize_frequency_list(
        frequencies_hz,
        waveform="Ramp List Sweep",
        maximum_frequency_hz=RAMP_TRIANGLE_MAX_FREQUENCY_HZ,
    )

    def prepare_configuration(
        _capabilities: WavegenCapabilities,
    ) -> tuple[tuple[object, ...], tuple[str, ...]]:
        prepared = _prepare_ramp_list_sweep(
            frequency_values,
            dwell_s,
            trigger_source,
            amplitude_vpp,
            offset_v,
            symmetry_percent,
            load,
            phase_deg,
        )
        return prepared[:-1], prepared[-1]

    context, prepared = _prepare_and_write_to_supported_instrument(
        resource,
        backend,
        prepare_configuration,
        channel=channel,
        independent_channel_guard=True,
        verify_readback=verify_readback,
        resource_manager_factory=resource_manager_factory,
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
    )
    (
        frequencies,
        dwell,
        normalized_trigger_source,
        amplitude,
        offset,
        symmetry,
        normalized_load,
        phase,
    ) = prepared
    return RampListSweepConfigurationResult(
        resource=context.resource,
        backend=context.backend,
        transport=context.transport,
        identity=context.identity,
        frequencies_hz=frequencies,
        dwell_s=dwell,
        trigger_source=normalized_trigger_source,
        amplitude_vpp=amplitude,
        offset_v=offset,
        phase_deg=phase,
        symmetry_percent=symmetry,
        load=normalized_load,
        channel=channel,
    )


def dry_run_ramp_list_sweep(
    model: str,
    frequencies_hz: object,
    amplitude_vpp: object,
    offset_v: object = 0,
    load: object = 50,
    phase_deg: object = 0.0,
    symmetry_percent: object = 100,
    *,
    dwell_s: object = None,
    trigger_source: object = "immediate",
    channel: int = 1,
) -> RampListSweepDryRunResult:
    """Preview a validated selected-channel ramp frequency List Sweep."""

    model_info, capabilities = _require_hardware_free_model(model, "ramp List Sweep")
    selected_channel = _validate_channel(
        channel, capabilities, model_info.canonical_model
    )
    (
        frequencies,
        dwell,
        normalized_trigger_source,
        amplitude,
        offset,
        symmetry,
        normalized_load,
        phase,
        commands,
    ) = _prepare_ramp_list_sweep(
        frequencies_hz,
        dwell_s,
        trigger_source,
        amplitude_vpp,
        offset_v,
        symmetry_percent,
        load,
        phase_deg,
    )
    return RampListSweepDryRunResult(
        model=model_info.canonical_model,
        canonical_model_id=model_info.model_id,
        frequencies_hz=frequencies,
        dwell_s=dwell,
        trigger_source=normalized_trigger_source,
        amplitude_vpp=amplitude,
        offset_v=offset,
        phase_deg=phase,
        symmetry_percent=symmetry,
        load=normalized_load,
        commands=_channelize_commands(commands, selected_channel),
        channel=selected_channel,
    )


def configure_triangle_list_sweep(
    resource: str,
    frequencies_hz: object,
    amplitude_vpp: object,
    offset_v: object = 0,
    load: object = 50,
    backend: str | None = None,
    phase_deg: object = 0.0,
    *,
    dwell_s: object = None,
    trigger_source: object = "immediate",
    channel: int = 1,
    verify_readback: bool = False,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None = None,
) -> TriangleListSweepConfigurationResult:
    """Validate and configure a selected-channel triangle frequency List Sweep."""

    frequency_values = _normalize_frequency_list(
        frequencies_hz,
        waveform="Triangle List Sweep",
        maximum_frequency_hz=RAMP_TRIANGLE_MAX_FREQUENCY_HZ,
    )

    def prepare_configuration(
        _capabilities: WavegenCapabilities,
    ) -> tuple[tuple[object, ...], tuple[str, ...]]:
        prepared = _prepare_triangle_list_sweep(
            frequency_values,
            dwell_s,
            trigger_source,
            amplitude_vpp,
            offset_v,
            load,
            phase_deg,
        )
        return prepared[:-1], prepared[-1]

    context, prepared = _prepare_and_write_to_supported_instrument(
        resource,
        backend,
        prepare_configuration,
        channel=channel,
        independent_channel_guard=True,
        verify_readback=verify_readback,
        resource_manager_factory=resource_manager_factory,
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
    )
    (
        frequencies,
        dwell,
        normalized_trigger_source,
        amplitude,
        offset,
        normalized_load,
        phase,
    ) = prepared
    return TriangleListSweepConfigurationResult(
        resource=context.resource,
        backend=context.backend,
        transport=context.transport,
        identity=context.identity,
        frequencies_hz=frequencies,
        dwell_s=dwell,
        trigger_source=normalized_trigger_source,
        amplitude_vpp=amplitude,
        offset_v=offset,
        phase_deg=phase,
        load=normalized_load,
        channel=channel,
    )


def dry_run_triangle_list_sweep(
    model: str,
    frequencies_hz: object,
    amplitude_vpp: object,
    offset_v: object = 0,
    load: object = 50,
    phase_deg: object = 0.0,
    *,
    dwell_s: object = None,
    trigger_source: object = "immediate",
    channel: int = 1,
) -> TriangleListSweepDryRunResult:
    """Preview a validated selected-channel triangle frequency List Sweep."""

    model_info, capabilities = _require_hardware_free_model(model, "triangle List Sweep")
    selected_channel = _validate_channel(
        channel, capabilities, model_info.canonical_model
    )
    (
        frequencies,
        dwell,
        normalized_trigger_source,
        amplitude,
        offset,
        normalized_load,
        phase,
        commands,
    ) = _prepare_triangle_list_sweep(
        frequencies_hz,
        dwell_s,
        trigger_source,
        amplitude_vpp,
        offset_v,
        load,
        phase_deg,
    )
    return TriangleListSweepDryRunResult(
        model=model_info.canonical_model,
        canonical_model_id=model_info.model_id,
        frequencies_hz=frequencies,
        dwell_s=dwell,
        trigger_source=normalized_trigger_source,
        amplitude_vpp=amplitude,
        offset_v=offset,
        phase_deg=phase,
        load=normalized_load,
        commands=_channelize_commands(commands, selected_channel),
        channel=selected_channel,
    )


def _normalize_frequency_list(
    values: object,
    *,
    waveform: str,
    maximum_frequency_hz: float | None = None,
) -> tuple[float, ...]:
    if isinstance(values, (str, bytes)) or not isinstance(values, Iterable):
        raise WaveformParameterError(
            f"{waveform} frequencies must be an iterable of finite numbers."
        )
    normalized = tuple(
        _normalize_finite_number(value, "frequency", waveform=waveform)
        for value in values
    )
    if not FREQUENCY_LIST_MIN_POINTS <= len(normalized) <= FREQUENCY_LIST_MAX_POINTS:
        raise WaveformParameterError(
            f"{waveform} must contain between 1 and 128 frequencies."
        )
    maximum = maximum_frequency_hz
    for frequency in normalized:
        if frequency < FREQUENCY_LIST_MIN_FREQUENCY_HZ or (
            maximum is not None and frequency > maximum
        ):
            maximum_text = (
                f" and {_format_scpi_number(maximum)} Hz"
                if maximum is not None
                else ""
            )
            raise WaveformParameterError(
                f"{waveform} frequencies must be between 0.000001 Hz"
                f"{maximum_text}."
            )
    return normalized


def _normalize_list_dwell(value: object, *, waveform: str) -> float:
    dwell = _normalize_finite_number(value, "dwell", waveform=waveform)
    if not FREQUENCY_LIST_MIN_DWELL_S <= dwell <= FREQUENCY_LIST_MAX_DWELL_S:
        raise WaveformParameterError(
            f"{waveform} dwell must be between 0.000001 s and 1000 s."
        )
    return dwell


def _prepare_list_trigger(
    trigger_source: object,
    dwell_s: object,
    *,
    waveform: str,
) -> tuple[str, float | None]:
    try:
        source = _normalize_trigger_source(trigger_source, waveform=waveform)
    except WaveformParameterError as exc:
        raise WaveformParameterError(
            f"{waveform} trigger source must be immediate or bus."
        ) from exc
    if source not in {"immediate", "bus"}:
        raise WaveformParameterError(
            f"{waveform} trigger source must be immediate or bus."
        )
    if source == "immediate":
        if dwell_s is None:
            raise WaveformParameterError(
                f"{waveform} dwell is required for immediate trigger source."
            )
        return source, _normalize_list_dwell(dwell_s, waveform=waveform)
    if dwell_s is not None:
        raise WaveformParameterError(
            f"{waveform} dwell must be omitted for bus trigger source."
        )
    return source, None


def _build_list_sweep_commands(
    base_commands: tuple[str, ...],
    frequencies_hz: tuple[float, ...],
    dwell_s: float | None,
    trigger_source: str,
) -> tuple[str, ...]:
    frequency_list = ",".join(_format_scpi_number(value) for value in frequencies_hz)
    dwell_commands = (
        ()
        if dwell_s is None
        else (f"SOURce1:LIST:DWELl {_format_scpi_number(dwell_s)}",)
    )
    return (
        base_commands[0],
        "SOURce1:FREQuency:MODE CW",
        "SOURce1:AM:STATe OFF",
        "SOURce1:FM:STATe OFF",
        "SOURce1:PM:STATe OFF",
        "SOURce1:FSKey:STATe OFF",
        "SOURce1:BPSK:STATe OFF",
        "SOURce1:PWM:STATe OFF",
        "SOURce1:BURSt:STATe OFF",
        "SOURce1:SUM:STATe OFF",
        *base_commands[1:],
        f"SOURce1:LIST:FREQuency {frequency_list}",
        *dwell_commands,
        *_build_trigger_commands(trigger_source, None),
        "SOURce1:FREQuency:MODE LIST",
    )


def _prepare_sine_list_sweep(
    frequencies_hz: object,
    dwell_s: object,
    trigger_source: object,
    amplitude_vpp: object,
    offset_v: object,
    load: object,
    phase_deg: object,
    *,
    capabilities: WavegenCapabilities,
) -> tuple[
    tuple[float, ...],
    float | None,
    str,
    float,
    float,
    str,
    float,
    tuple[str, ...],
]:
    waveform = "Sine List Sweep"
    frequencies = _normalize_frequency_list(
        frequencies_hz,
        waveform=waveform,
        maximum_frequency_hz=capabilities.max_sine_square_pulse_noise_frequency_hz,
    )
    normalized_trigger_source, dwell = _prepare_list_trigger(
        trigger_source,
        dwell_s,
        waveform=waveform,
    )
    _, amplitude, offset, normalized_load, phase, base_commands = _prepare_sine(
        frequencies[0],
        amplitude_vpp,
        offset_v,
        load,
        phase_deg,
        capabilities=capabilities,
        include_cw_mode=False,
    )
    commands = _build_list_sweep_commands(
        base_commands,
        frequencies,
        dwell,
        normalized_trigger_source,
    )
    return (
        frequencies,
        dwell,
        normalized_trigger_source,
        amplitude,
        offset,
        normalized_load,
        phase,
        commands,
    )


def _prepare_square_list_sweep(
    frequencies_hz: object,
    dwell_s: object,
    trigger_source: object,
    amplitude_vpp: object,
    offset_v: object,
    duty_cycle_percent: object,
    load: object,
    phase_deg: object,
    *,
    capabilities: WavegenCapabilities,
) -> tuple[
    tuple[float, ...],
    float | None,
    str,
    float,
    float,
    float,
    str,
    float,
    tuple[str, ...],
]:
    waveform = "Square List Sweep"
    frequencies = _normalize_frequency_list(
        frequencies_hz,
        waveform=waveform,
        maximum_frequency_hz=capabilities.max_sine_square_pulse_noise_frequency_hz,
    )
    normalized_trigger_source, dwell = _prepare_list_trigger(
        trigger_source,
        dwell_s,
        waveform=waveform,
    )
    (
        _,
        amplitude,
        offset,
        duty_cycle,
        normalized_load,
        phase,
        base_commands,
    ) = _prepare_square(
        frequencies[0],
        amplitude_vpp,
        offset_v,
        duty_cycle_percent,
        load,
        phase_deg,
        capabilities=capabilities,
        include_cw_mode=False,
        duty_cycle_validation_frequency_hz=max(frequencies),
    )
    commands = _build_list_sweep_commands(
        base_commands,
        frequencies,
        dwell,
        normalized_trigger_source,
    )
    return (
        frequencies,
        dwell,
        normalized_trigger_source,
        amplitude,
        offset,
        duty_cycle,
        normalized_load,
        phase,
        commands,
    )


def _prepare_ramp_list_sweep(
    frequencies_hz: object,
    dwell_s: object,
    trigger_source: object,
    amplitude_vpp: object,
    offset_v: object,
    symmetry_percent: object,
    load: object,
    phase_deg: object,
) -> tuple[
    tuple[float, ...],
    float | None,
    str,
    float,
    float,
    float,
    str,
    float,
    tuple[str, ...],
]:
    waveform = "Ramp List Sweep"
    frequencies = _normalize_frequency_list(
        frequencies_hz,
        waveform=waveform,
        maximum_frequency_hz=RAMP_TRIANGLE_MAX_FREQUENCY_HZ,
    )
    normalized_trigger_source, dwell = _prepare_list_trigger(
        trigger_source,
        dwell_s,
        waveform=waveform,
    )
    (
        _,
        amplitude,
        offset,
        symmetry,
        normalized_load,
        phase,
        base_commands,
    ) = _prepare_ramp(
        frequencies[0],
        amplitude_vpp,
        offset_v,
        symmetry_percent,
        load,
        phase_deg,
        include_cw_mode=False,
    )
    commands = _build_list_sweep_commands(
        base_commands,
        frequencies,
        dwell,
        normalized_trigger_source,
    )
    return (
        frequencies,
        dwell,
        normalized_trigger_source,
        amplitude,
        offset,
        symmetry,
        normalized_load,
        phase,
        commands,
    )


def _prepare_triangle_list_sweep(
    frequencies_hz: object,
    dwell_s: object,
    trigger_source: object,
    amplitude_vpp: object,
    offset_v: object,
    load: object,
    phase_deg: object,
) -> tuple[
    tuple[float, ...],
    float | None,
    str,
    float,
    float,
    str,
    float,
    tuple[str, ...],
]:
    waveform = "Triangle List Sweep"
    frequencies = _normalize_frequency_list(
        frequencies_hz,
        waveform=waveform,
        maximum_frequency_hz=RAMP_TRIANGLE_MAX_FREQUENCY_HZ,
    )
    normalized_trigger_source, dwell = _prepare_list_trigger(
        trigger_source,
        dwell_s,
        waveform=waveform,
    )
    _, amplitude, offset, normalized_load, phase, base_commands = _prepare_triangle(
        frequencies[0],
        amplitude_vpp,
        offset_v,
        load,
        phase_deg,
        include_cw_mode=False,
    )
    commands = _build_list_sweep_commands(
        base_commands,
        frequencies,
        dwell,
        normalized_trigger_source,
    )
    return (
        frequencies,
        dwell,
        normalized_trigger_source,
        amplitude,
        offset,
        normalized_load,
        phase,
        commands,
    )


def _require_capabilities_for_model_id(model_id: str) -> WavegenCapabilities:
    capabilities = capabilities_for_model_id(model_id)
    if capabilities is None:
        raise RuntimeError(f"missing capability profile for model ID {model_id!r}")
    return capabilities


def _preflight_capabilities_for_configuration(
    resource_manager_factory: ResourceManagerFactory | None,
) -> WavegenCapabilities:
    if isinstance(resource_manager_factory, SimulatedResourceManagerFactory):
        return _require_capabilities_for_model_id(resource_manager_factory.model_id)

    maximum_frequency_hz = max(
        _require_capabilities_for_model_id(
            model_id
        ).max_sine_square_pulse_noise_frequency_hz
        for model_id in registered_model_ids()
    )
    return WavegenCapabilities(maximum_frequency_hz, channel_count=2)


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


def _resolve_runtime_identity(
    raw_idn: str,
    *,
    manager: VisaResourceManager,
    factory: ResourceManagerFactory,
    support_policy_mode: str,
    expected_model_id: str | None,
) -> InstrumentIdentity:
    parsed_identity = parse_idn(raw_idn)
    if not (
        isinstance(factory, SimulatedResourceManagerFactory)
        and isinstance(manager, SimulatedResourceManager)
    ):
        identity = resolve_supported_identity(
            parsed_identity,
            support_policy_mode=support_policy_mode,
        )
    else:
        if manager.state is not factory.state:
            raise RuntimeError("simulator factory and manager state do not match")
        model_info = model_info_for_model_id(factory.model_id)
        if model_info is None or parsed_identity.model != model_info.canonical_model:
            raise UnsupportedInstrumentError(
                "Simulator identity does not match its registered model context.",
                identity=parsed_identity,
            )
        identity = replace(
            parsed_identity,
            model=model_info.canonical_model,
            canonical_model_id=model_info.model_id,
            model_supported=True,
        )

    if (
        expected_model_id is not None
        and identity.canonical_model_id != expected_model_id
    ):
        raise UnsupportedInstrumentError(
            "Detected instrument does not match the expected exact model ID "
            f"{expected_model_id!r}.",
            identity=identity,
        )
    return identity


def _prepare_sweep_timing(
    spacing: object,
    sweep_time_s: object,
    hold_time_s: object,
    return_time_s: object,
    *,
    waveform: str,
) -> tuple[str, float, float, float, str]:
    normalized_spacing = _normalize_sweep_spacing(spacing, waveform=waveform)
    sweep_time = _normalize_finite_number(
        sweep_time_s,
        "sweep time",
        waveform=waveform,
    )
    maximum_sweep_time = (
        SINE_SWEEP_LINEAR_MAX_TIME_S
        if normalized_spacing == "linear"
        else SINE_SWEEP_LOGARITHMIC_MAX_TIME_S
    )
    if not SINE_SWEEP_MIN_TIME_S <= sweep_time <= maximum_sweep_time:
        raise WaveformParameterError(
            f"{waveform} time must be between 0.001 s and "
            f"{_format_scpi_number(maximum_sweep_time)} s for "
            f"{normalized_spacing} spacing."
        )

    hold_time = _normalize_finite_number(
        hold_time_s,
        "hold time",
        waveform=waveform,
    )
    return_time = _normalize_finite_number(
        return_time_s,
        "return time",
        waveform=waveform,
    )
    if not 0 <= hold_time <= SINE_SWEEP_HOLD_RETURN_MAX_TIME_S:
        raise WaveformParameterError(
            f"{waveform} hold time must be between 0 s and 3600 s."
        )
    if not 0 <= return_time <= SINE_SWEEP_HOLD_RETURN_MAX_TIME_S:
        raise WaveformParameterError(
            f"{waveform} return time must be between 0 s and 3600 s."
        )
    total_time_s = sweep_time + hold_time + return_time
    if total_time_s > maximum_sweep_time:
        raise WaveformParameterError(
            f"{waveform} total time must not exceed "
            f"{_format_scpi_number(maximum_sweep_time)} s for "
            f"{normalized_spacing} spacing."
        )

    spacing_command = "LINear" if normalized_spacing == "linear" else "LOGarithmic"
    return (
        normalized_spacing,
        sweep_time,
        hold_time,
        return_time,
        spacing_command,
    )


def _build_sweep_tail(
    start_frequency: float,
    stop_frequency: float,
    spacing_command: str,
    sweep_time: float,
    hold_time: float,
    return_time: float,
    trigger_source: str,
    trigger_timer_s: float | None,
    trigger_slope: str | None,
    trigger_delay_s: float | None,
) -> tuple[str, ...]:
    if trigger_slope is None:
        trigger_commands = _build_trigger_commands(trigger_source, trigger_timer_s)
    else:
        slope_command = "POSitive" if trigger_slope == "positive" else "NEGative"
        trigger_commands = (
            "TRIGger1:SOURce EXTernal",
            f"TRIGger1:SLOPe {slope_command}",
        )
    return (
        f"SOURce1:FREQuency:STARt {_format_scpi_number(start_frequency)}",
        f"SOURce1:FREQuency:STOP {_format_scpi_number(stop_frequency)}",
        f"SOURce1:SWEep:SPACing {spacing_command}",
        f"SOURce1:SWEep:TIME {_format_scpi_number(sweep_time)}",
        f"SOURce1:SWEep:HTIMe {_format_scpi_number(hold_time)}",
        f"SOURce1:SWEep:RTIMe {_format_scpi_number(return_time)}",
        *_trigger_delay_commands(trigger_delay_s),
        *trigger_commands,
        "SOURce1:FREQuency:MODE SWEep",
    )


def _normalize_trigger_source(
    value: object, *, waveform: str, allow_external: bool = False
) -> str:
    normalized = value.strip().casefold() if isinstance(value, str) else ""
    if allow_external and normalized == "external":
        return normalized
    if normalized not in {"immediate", "bus", "timer"}:
        choices = (
            "immediate, bus, timer, or external" if allow_external else "immediate, bus, or timer"
        )
        raise WaveformParameterError(f"{waveform} trigger source must be {choices}.")
    return normalized


def _prepare_trigger(
    trigger_source: object = "immediate",
    trigger_timer_s: object = None,
    *,
    waveform: str,
    minimum_timer_s: float | None = None,
    allow_external: bool = False,
) -> tuple[str, float | None]:
    source = _normalize_trigger_source(
        trigger_source, waveform=waveform, allow_external=allow_external
    )
    if source != "timer":
        if trigger_timer_s is not None:
            raise WaveformParameterError(
                f"{waveform} trigger timer must be omitted for {source} trigger source."
            )
        return source, None
    if trigger_timer_s is None:
        raise WaveformParameterError(
            f"{waveform} trigger timer is required for timer trigger source."
        )
    timer = _normalize_finite_number(
        trigger_timer_s,
        "trigger timer",
        waveform=waveform,
    )
    if not TRIGGER_MIN_TIMER_S <= timer <= TRIGGER_MAX_TIMER_S:
        raise WaveformParameterError(
            f"{waveform} trigger timer must be between 0.000001 s and 8000 s."
        )
    if minimum_timer_s is not None and timer < minimum_timer_s:
        raise WaveformParameterError(
            f"{waveform} trigger timer is too short for the configured operation."
        )
    return source, timer


def _prepare_live_sweep_source(
    trigger_source: object, trigger_delay_s: object, *, waveform: str
) -> tuple[str, str | None]:
    source = _normalize_trigger_source(trigger_source, waveform=waveform, allow_external=True)
    if trigger_delay_s is not None:
        return source, "Trigger Delay"
    feature = "External trigger for ordinary sweeps" if source == "external" else None
    return source, feature


def _prepare_sweep_trigger(
    trigger_source: object,
    trigger_timer_s: object,
    trigger_slope: object,
    trigger_delay_s: object,
    *,
    waveform: str,
    minimum_timer_s: float,
) -> tuple[str, float | None, str | None, float | None]:
    source, timer = _prepare_trigger(
        trigger_source,
        trigger_timer_s,
        waveform=waveform,
        minimum_timer_s=minimum_timer_s,
        allow_external=True,
    )
    delay = _normalize_trigger_delay(trigger_delay_s, waveform=waveform)
    if source != "external":
        if trigger_slope is not None:
            raise WaveformParameterError(
                f"{waveform} trigger slope is only valid for external trigger source."
            )
        return source, timer, None, delay

    if trigger_slope is None:
        trigger_slope = "positive"
    slope = trigger_slope.strip().casefold() if isinstance(trigger_slope, str) else ""
    if slope not in {"positive", "negative"}:
        raise WaveformParameterError(f"{waveform} trigger slope must be positive or negative.")
    return source, timer, slope, delay


def _build_trigger_commands(
    trigger_source: str,
    trigger_timer_s: float | None,
) -> tuple[str, ...]:
    source_command = {
        "immediate": "IMMediate",
        "bus": "BUS",
        "timer": "TIMer",
    }[trigger_source]
    if trigger_timer_s is None:
        return (f"TRIGger1:SOURce {source_command}",)
    return (
        f"TRIGger1:TIMer {_format_scpi_number(trigger_timer_s)}",
        f"TRIGger1:SOURce {source_command}",
    )


def _trigger_delay_commands(delay: float | None) -> tuple[str, ...]:
    if delay is None:
        return ()
    return (f"TRIGger1:DELay {_format_scpi_number(delay)}",)


def _prepare_square_sweep(
    start_frequency_hz: object,
    stop_frequency_hz: object,
    spacing: object,
    sweep_time_s: object,
    hold_time_s: object,
    return_time_s: object,
    amplitude_vpp: object,
    offset_v: object,
    duty_cycle_percent: object,
    load: object,
    phase_deg: object,
    trigger_source: object = "immediate",
    trigger_timer_s: object = None,
    trigger_slope: object = None,
    trigger_delay_s: object = None,
    *,
    capabilities: WavegenCapabilities,
) -> tuple[
    float,
    float,
    str,
    float,
    float,
    float,
    float,
    float,
    str,
    float,
    float,
    str,
    float | None,
    str | None,
    float | None,
    tuple[str, ...],
]:
    start_frequency = _normalize_finite_number(
        start_frequency_hz,
        "start frequency",
        waveform="Square sweep",
    )
    stop_frequency = _normalize_finite_number(
        stop_frequency_hz,
        "stop frequency",
        waveform="Square sweep",
    )
    maximum_supported_frequency = (
        capabilities.max_sine_square_pulse_noise_frequency_hz
    )
    if not 0.000001 <= start_frequency <= maximum_supported_frequency:
        raise WaveformParameterError(
            "Square sweep start frequency must be between "
            "0.000001 Hz and "
            f"{_format_scpi_number(maximum_supported_frequency)} Hz."
        )
    if not 0.000001 <= stop_frequency <= maximum_supported_frequency:
        raise WaveformParameterError(
            "Square sweep stop frequency must be between "
            "0.000001 Hz and "
            f"{_format_scpi_number(maximum_supported_frequency)} Hz."
        )
    if start_frequency == stop_frequency:
        raise WaveformParameterError(
            "Square sweep start and stop frequencies must not be equal."
        )

    maximum_frequency = max(start_frequency, stop_frequency)
    (
        _,
        amplitude,
        offset,
        duty_cycle,
        normalized_load,
        phase,
        base_commands,
    ) = _prepare_square(
        start_frequency,
        amplitude_vpp,
        offset_v,
        duty_cycle_percent,
        load,
        phase_deg,
        capabilities=capabilities,
        include_cw_mode=False,
        duty_cycle_validation_frequency_hz=maximum_frequency,
    )
    (
        normalized_spacing,
        sweep_time,
        hold_time,
        return_time,
        spacing_command,
    ) = _prepare_sweep_timing(
        spacing,
        sweep_time_s,
        hold_time_s,
        return_time_s,
        waveform="Square sweep",
    )
    (
        normalized_trigger_source,
        normalized_trigger_timer,
        normalized_trigger_slope,
        normalized_trigger_delay,
    ) = _prepare_sweep_trigger(
        trigger_source,
        trigger_timer_s,
        trigger_slope,
        trigger_delay_s,
        waveform="Square sweep",
        minimum_timer_s=sweep_time + hold_time + return_time,
    )
    commands = (
        base_commands[0],
        "SOURce1:AM:STATe OFF",
        "SOURce1:FM:STATe OFF",
        "SOURce1:PM:STATe OFF",
        "SOURce1:FSKey:STATe OFF",
        "SOURce1:BPSK:STATe OFF",
        "SOURce1:PWM:STATe OFF",
        "SOURce1:BURSt:STATe OFF",
        "SOURce1:SUM:STATe OFF",
        *base_commands[1:],
        *_build_sweep_tail(
            start_frequency,
            stop_frequency,
            spacing_command,
            sweep_time,
            hold_time,
            return_time,
            normalized_trigger_source,
            normalized_trigger_timer,
            normalized_trigger_slope,
            normalized_trigger_delay,
        ),
    )
    return (
        start_frequency,
        stop_frequency,
        normalized_spacing,
        sweep_time,
        hold_time,
        return_time,
        amplitude,
        offset,
        normalized_load,
        phase,
        duty_cycle,
        normalized_trigger_source,
        normalized_trigger_timer,
        normalized_trigger_slope,
        normalized_trigger_delay,
        commands,
    )


def _prepare_ramp_sweep(
    start_frequency_hz: object,
    stop_frequency_hz: object,
    spacing: object,
    sweep_time_s: object,
    hold_time_s: object,
    return_time_s: object,
    amplitude_vpp: object,
    offset_v: object,
    symmetry_percent: object,
    load: object,
    phase_deg: object,
    trigger_source: object = "immediate",
    trigger_timer_s: object = None,
    trigger_slope: object = None,
    trigger_delay_s: object = None,
) -> tuple[
    float,
    float,
    str,
    float,
    float,
    float,
    float,
    float,
    str,
    float,
    float,
    str,
    float | None,
    str | None,
    float | None,
    tuple[str, ...],
]:
    start_frequency = _normalize_finite_number(
        start_frequency_hz,
        "start frequency",
        waveform="Ramp sweep",
    )
    stop_frequency = _normalize_finite_number(
        stop_frequency_hz,
        "stop frequency",
        waveform="Ramp sweep",
    )
    if not 0.000001 <= start_frequency <= 200_000:
        raise WaveformParameterError(
            "Ramp sweep start frequency must be between "
            "0.000001 Hz and 200000 Hz."
        )
    if not 0.000001 <= stop_frequency <= 200_000:
        raise WaveformParameterError(
            "Ramp sweep stop frequency must be between "
            "0.000001 Hz and 200000 Hz."
        )
    if start_frequency == stop_frequency:
        raise WaveformParameterError(
            "Ramp sweep start and stop frequencies must not be equal."
        )

    (
        _,
        amplitude,
        offset,
        symmetry,
        normalized_load,
        phase,
        base_commands,
    ) = _prepare_ramp(
        start_frequency,
        amplitude_vpp,
        offset_v,
        symmetry_percent,
        load,
        phase_deg,
        include_cw_mode=False,
    )
    (
        normalized_spacing,
        sweep_time,
        hold_time,
        return_time,
        spacing_command,
    ) = _prepare_sweep_timing(
        spacing,
        sweep_time_s,
        hold_time_s,
        return_time_s,
        waveform="Ramp sweep",
    )
    (
        normalized_trigger_source,
        normalized_trigger_timer,
        normalized_trigger_slope,
        normalized_trigger_delay,
    ) = _prepare_sweep_trigger(
        trigger_source,
        trigger_timer_s,
        trigger_slope,
        trigger_delay_s,
        waveform="Ramp sweep",
        minimum_timer_s=sweep_time + hold_time + return_time,
    )
    commands = (
        base_commands[0],
        "SOURce1:AM:STATe OFF",
        "SOURce1:FM:STATe OFF",
        "SOURce1:PM:STATe OFF",
        "SOURce1:FSKey:STATe OFF",
        "SOURce1:BPSK:STATe OFF",
        "SOURce1:PWM:STATe OFF",
        "SOURce1:BURSt:STATe OFF",
        "SOURce1:SUM:STATe OFF",
        *base_commands[1:],
        *_build_sweep_tail(
            start_frequency,
            stop_frequency,
            spacing_command,
            sweep_time,
            hold_time,
            return_time,
            normalized_trigger_source,
            normalized_trigger_timer,
            normalized_trigger_slope,
            normalized_trigger_delay,
        ),
    )
    return (
        start_frequency,
        stop_frequency,
        normalized_spacing,
        sweep_time,
        hold_time,
        return_time,
        amplitude,
        offset,
        normalized_load,
        phase,
        symmetry,
        normalized_trigger_source,
        normalized_trigger_timer,
        normalized_trigger_slope,
        normalized_trigger_delay,
        commands,
    )


def _prepare_triangle_sweep(
    start_frequency_hz: object,
    stop_frequency_hz: object,
    spacing: object,
    sweep_time_s: object,
    hold_time_s: object,
    return_time_s: object,
    amplitude_vpp: object,
    offset_v: object,
    load: object,
    phase_deg: object,
    trigger_source: object = "immediate",
    trigger_timer_s: object = None,
    trigger_slope: object = None,
    trigger_delay_s: object = None,
) -> tuple[
    float,
    float,
    str,
    float,
    float,
    float,
    float,
    float,
    str,
    float,
    str,
    float | None,
    str | None,
    float | None,
    tuple[str, ...],
]:
    start_frequency = _normalize_finite_number(
        start_frequency_hz,
        "start frequency",
        waveform="Triangle sweep",
    )
    stop_frequency = _normalize_finite_number(
        stop_frequency_hz,
        "stop frequency",
        waveform="Triangle sweep",
    )
    if not 0.000001 <= start_frequency <= 200_000:
        raise WaveformParameterError(
            "Triangle sweep start frequency must be between "
            "0.000001 Hz and 200000 Hz."
        )
    if not 0.000001 <= stop_frequency <= 200_000:
        raise WaveformParameterError(
            "Triangle sweep stop frequency must be between "
            "0.000001 Hz and 200000 Hz."
        )
    if start_frequency == stop_frequency:
        raise WaveformParameterError(
            "Triangle sweep start and stop frequencies must not be equal."
        )

    (
        _,
        amplitude,
        offset,
        normalized_load,
        phase,
        base_commands,
    ) = _prepare_triangle(
        start_frequency,
        amplitude_vpp,
        offset_v,
        load,
        phase_deg,
        include_cw_mode=False,
    )
    (
        normalized_spacing,
        sweep_time,
        hold_time,
        return_time,
        spacing_command,
    ) = _prepare_sweep_timing(
        spacing,
        sweep_time_s,
        hold_time_s,
        return_time_s,
        waveform="Triangle sweep",
    )
    (
        normalized_trigger_source,
        normalized_trigger_timer,
        normalized_trigger_slope,
        normalized_trigger_delay,
    ) = _prepare_sweep_trigger(
        trigger_source,
        trigger_timer_s,
        trigger_slope,
        trigger_delay_s,
        waveform="Triangle sweep",
        minimum_timer_s=sweep_time + hold_time + return_time,
    )
    commands = (
        base_commands[0],
        "SOURce1:AM:STATe OFF",
        "SOURce1:FM:STATe OFF",
        "SOURce1:PM:STATe OFF",
        "SOURce1:FSKey:STATe OFF",
        "SOURce1:BPSK:STATe OFF",
        "SOURce1:PWM:STATe OFF",
        "SOURce1:BURSt:STATe OFF",
        "SOURce1:SUM:STATe OFF",
        *base_commands[1:],
        *_build_sweep_tail(
            start_frequency,
            stop_frequency,
            spacing_command,
            sweep_time,
            hold_time,
            return_time,
            normalized_trigger_source,
            normalized_trigger_timer,
            normalized_trigger_slope,
            normalized_trigger_delay,
        ),
    )
    return (
        start_frequency,
        stop_frequency,
        normalized_spacing,
        sweep_time,
        hold_time,
        return_time,
        amplitude,
        offset,
        normalized_load,
        phase,
        normalized_trigger_source,
        normalized_trigger_timer,
        normalized_trigger_slope,
        normalized_trigger_delay,
        commands,
    )


def _prepare_sine_sweep(
    start_frequency_hz: object,
    stop_frequency_hz: object,
    spacing: object,
    sweep_time_s: object,
    hold_time_s: object,
    return_time_s: object,
    amplitude_vpp: object,
    offset_v: object,
    load: object,
    phase_deg: object,
    trigger_source: object = "immediate",
    trigger_timer_s: object = None,
    trigger_slope: object = None,
    trigger_delay_s: object = None,
    *,
    capabilities: WavegenCapabilities,
) -> tuple[
    float,
    float,
    str,
    float,
    float,
    float,
    float,
    float,
    str,
    float,
    str,
    float | None,
    str | None,
    float | None,
    tuple[str, ...],
]:
    (
        start_frequency,
        amplitude,
        offset,
        normalized_load,
        phase,
        base_commands,
    ) = _prepare_sine(
        start_frequency_hz,
        amplitude_vpp,
        offset_v,
        load,
        phase_deg,
        capabilities=capabilities,
        include_cw_mode=False,
    )
    stop_frequency = _normalize_finite_number(
        stop_frequency_hz,
        "stop frequency",
        waveform="Sine sweep",
    )
    maximum_supported_frequency = (
        capabilities.max_sine_square_pulse_noise_frequency_hz
    )
    if not 0.000001 <= stop_frequency <= maximum_supported_frequency:
        raise WaveformParameterError(
            "Sine sweep stop frequency must be between "
            "0.000001 Hz and "
            f"{_format_scpi_number(maximum_supported_frequency)} Hz."
        )
    if start_frequency == stop_frequency:
        raise WaveformParameterError(
            "Sine sweep start and stop frequencies must not be equal."
        )

    (
        normalized_spacing,
        sweep_time,
        hold_time,
        return_time,
        spacing_command,
    ) = _prepare_sweep_timing(
        spacing,
        sweep_time_s,
        hold_time_s,
        return_time_s,
        waveform="Sine sweep",
    )
    (
        normalized_trigger_source,
        normalized_trigger_timer,
        normalized_trigger_slope,
        normalized_trigger_delay,
    ) = _prepare_sweep_trigger(
        trigger_source,
        trigger_timer_s,
        trigger_slope,
        trigger_delay_s,
        waveform="Sine sweep",
        minimum_timer_s=sweep_time + hold_time + return_time,
    )
    commands = (
        base_commands[0],
        "SOURce1:AM:STATe OFF",
        "SOURce1:FM:STATe OFF",
        "SOURce1:PM:STATe OFF",
        "SOURce1:FSKey:STATe OFF",
        "SOURce1:BPSK:STATe OFF",
        "SOURce1:PWM:STATe OFF",
        "SOURce1:BURSt:STATe OFF",
        "SOURce1:SUM:STATe OFF",
        *base_commands[1:],
        *_build_sweep_tail(
            start_frequency,
            stop_frequency,
            spacing_command,
            sweep_time,
            hold_time,
            return_time,
            normalized_trigger_source,
            normalized_trigger_timer,
            normalized_trigger_slope,
            normalized_trigger_delay,
        ),
    )
    return (
        start_frequency,
        stop_frequency,
        normalized_spacing,
        sweep_time,
        hold_time,
        return_time,
        amplitude,
        offset,
        normalized_load,
        phase,
        normalized_trigger_source,
        normalized_trigger_timer,
        normalized_trigger_slope,
        normalized_trigger_delay,
        commands,
    )


def _normalize_sweep_spacing(value: object, *, waveform: str) -> str:
    if not isinstance(value, str):
        raise WaveformParameterError(
            f"{waveform} spacing must be linear or logarithmic."
        )
    normalized = value.strip().casefold()
    if normalized not in {"linear", "logarithmic"}:
        raise WaveformParameterError(
            f"{waveform} spacing must be linear or logarithmic."
        )
    return normalized


def _normalize_sine_sweep_spacing(value: object) -> str:
    return _normalize_sweep_spacing(value, waveform="Sine sweep")


def _normalize_modulation_shape_and_frequency(
    shape: object,
    value: object,
    *,
    modulation: str,
    capabilities: WavegenCapabilities,
) -> tuple[str, float]:
    if not isinstance(shape, str) or shape not in MODULATION_SHAPE_SCPI:
        raise WaveformParameterError(
            f"{modulation} shape must be one of: {', '.join(MODULATION_SHAPES)}."
        )
    frequency = _normalize_finite_number(
        value,
        "modulation frequency",
        waveform=modulation,
    )
    maximum_frequency = (
        capabilities.max_sine_square_pulse_noise_frequency_hz
        if shape in {"sine", "square"}
        else RAMP_TRIANGLE_MAX_FREQUENCY_HZ
    )
    if not MODULATION_MIN_FREQUENCY_HZ <= frequency <= maximum_frequency:
        raise WaveformParameterError(
            f"{modulation} modulation frequency must be between 0.000001 Hz and "
            f"{_format_scpi_number(maximum_frequency)} Hz."
        )
    return shape, frequency


def _advanced_mode_validation_only_feature(configs: tuple[object, ...]) -> str | None:
    if any(isinstance(config, (AMConfig, FMConfig, PMConfig, PWMConfig, SumConfig))
           and config.source != "internal" for config in configs):
        return "Other channel modulation"
    if any(
        isinstance(config, CountedBurstConfig) and config.trigger_delay_s is not None
        for config in configs
    ):
        return "Trigger Delay"
    if any(
        isinstance(config, (CountedBurstConfig, GatedBurstConfig))
        and config.start_phase_deg != 0.0
        for config in configs
    ):
        return "Nonzero Burst start phase"
    if any(
        isinstance(config, (AMConfig, FMConfig, PMConfig, PWMConfig, SumConfig))
        and config.shape != "sine"
        for config in configs
    ):
        return "Non-sine modulation shapes"
    return None


def _validate_modulation_exclusive(
    am: AMConfig | None,
    fm: FMConfig | None,
    pm: PMConfig | None,
    fsk: FSKConfig | None,
    bpsk: BPSKConfig | None,
    pwm: PWMConfig | None = None,
    sum_config: SumConfig | None = None,
) -> None:
    if sum(
        config is not None
        for config in (am, fm, pm, fsk, bpsk, pwm, sum_config)
    ) > 1:
        raise WaveformParameterError(
            "AM, FM, PM, FSK, BPSK, PWM, and Sum cannot be configured at the same time."
        )


def _prepare_counted_burst(
    carrier: str,
    carrier_rate_hz: float,
    config: BurstConfig | None,
    *modulations: object,
    ordinary_phase_deg: float | None = None,
) -> tuple[BurstConfig | None, tuple[str, ...]]:
    if config is None:
        return None, ()
    if not isinstance(config, (CountedBurstConfig, GatedBurstConfig)):
        raise WaveformParameterError(
            "Burst configuration must use CountedBurstConfig or GatedBurstConfig."
        )
    if any(modulation is not None for modulation in modulations):
        raise WaveformParameterError(
            "Burst cannot be configured with AM, FM, PM, FSK, BPSK, PWM, or Sum."
        )
    if ordinary_phase_deg is not None and ordinary_phase_deg != 0.0:
        raise WaveformParameterError(
            "Waveform phase must be 0 degrees when Burst is enabled."
        )
    start_phase = _normalize_burst_start_phase(config.start_phase_deg)
    phase_command = f"SOURce1:BURSt:PHASe {_format_scpi_number(start_phase)}"
    # PRBS has no ordinary phase setting, so its carrier plan omits angle units.
    # Zero is independent of the current unit and retains the existing plan.
    angle_unit_commands = (
        ("UNIT:ANGLe DEGree",) if carrier == "prbs" and start_phase != 0.0 else ()
    )
    if isinstance(config, GatedBurstConfig):
        if not isinstance(config.polarity, str):
            raise WaveformParameterError(
                "Gated Burst polarity must be normal or inverted."
            )
        polarity = config.polarity.strip().casefold()
        if polarity not in {"normal", "inverted"}:
            raise WaveformParameterError(
                "Gated Burst polarity must be normal or inverted."
            )
        normalized = GatedBurstConfig(polarity=polarity, start_phase_deg=start_phase)
        return normalized, (
            *angle_unit_commands,
            "SOURce1:BURSt:MODE GATed",
            f"SOURce1:BURSt:GATE:POLarity {'NORMal' if polarity == 'normal' else 'INVerted'}",
            phase_command,
            "SOURce1:BURSt:STATe ON",
        )
    if isinstance(config.count, bool) or not isinstance(config.count, int):
        raise WaveformParameterError(
            "Burst count must be an integer between 1 and 100000000."
        )
    if not BURST_MIN_COUNT <= config.count <= BURST_MAX_COUNT:
        raise WaveformParameterError(
            "Burst count must be an integer between 1 and 100000000."
        )
    if not isinstance(config.trigger_source, str):
        raise WaveformParameterError(
            "Burst trigger source must be immediate, bus, timer, or external."
        )
    trigger_source = config.trigger_source.strip().casefold()
    if trigger_source not in {"immediate", "bus", "timer", "external"}:
        raise WaveformParameterError(
            "Burst trigger source must be immediate, bus, timer, or external."
        )
    if (
        trigger_source in {"immediate", "timer"}
        and carrier_rate_hz < BURST_MIN_CARRIER_RATE_HZ
    ):
        raise WaveformParameterError(
            "Burst carrier frequency or PRBS bit rate must be at least 0.002001 Hz."
        )
    if (
        carrier in {"sine", "square"}
        and carrier_rate_hz > BURST_MAX_SINE_SQUARE_FREQUENCY_HZ
    ):
        raise WaveformParameterError(
            "Burst Sine and Square carrier frequency must not exceed 6000000 Hz."
        )
    minimum_period = (
        config.count / carrier_rate_hz + BURST_PERIOD_MARGIN_S
        if trigger_source in {"immediate", "timer"}
        else None
    )
    trigger_slope: str | None = None
    if config.trigger_slope is not None:
        if not isinstance(config.trigger_slope, str):
            raise WaveformParameterError(
                "Burst trigger slope must be positive or negative and is only valid for external trigger source."
            )
        trigger_slope = config.trigger_slope.strip().casefold()
        if trigger_slope not in {"positive", "negative"}:
            raise WaveformParameterError(
                "Burst trigger slope must be positive or negative and is only valid for external trigger source."
            )
        if trigger_source != "external":
            raise WaveformParameterError(
                "Burst trigger slope is only valid for external trigger source."
            )
    period: float | None = None
    trigger_timer: float | None = None
    if trigger_source == "immediate":
        if config.period_s is None:
            raise WaveformParameterError(
                "Burst period is required for immediate trigger source."
            )
        period = _normalize_finite_number(
            config.period_s,
            "period",
            waveform="Burst",
        )
        if not BURST_MIN_PERIOD_S <= period <= BURST_MAX_PERIOD_S:
            raise WaveformParameterError(
                "Burst period must be between 0.000001 s and 8000 s."
            )
        if period < minimum_period:
            raise WaveformParameterError(
                "Burst period must be at least count divided by carrier frequency or "
                "PRBS bit rate plus 0.000001 s."
            )
        if config.trigger_timer_s is not None:
            raise WaveformParameterError(
                "Burst trigger timer must be omitted for immediate trigger source."
            )
    elif trigger_source == "bus":
        if config.period_s is not None or config.trigger_timer_s is not None:
            raise WaveformParameterError(
                "Burst period and trigger timer must be omitted for bus trigger source."
            )
    elif trigger_source == "timer":
        if config.period_s is not None:
            raise WaveformParameterError(
                "Burst period must be omitted for timer trigger source."
            )
        _, trigger_timer = _prepare_trigger(
            trigger_source,
            config.trigger_timer_s,
            waveform="Burst",
            minimum_timer_s=minimum_period,
        )
    else:
        if config.period_s is not None:
            raise WaveformParameterError(
                "Burst period must be omitted for external trigger source."
            )
        if config.trigger_timer_s is not None:
            raise WaveformParameterError(
                "Burst trigger timer must be omitted for external trigger source."
            )
        trigger_slope = trigger_slope or "positive"
    trigger_delay = _normalize_trigger_delay(config.trigger_delay_s, waveform="Burst")
    normalized = CountedBurstConfig(
        count=config.count,
        period_s=period,
        trigger_source=trigger_source,
        trigger_timer_s=trigger_timer,
        trigger_slope=trigger_slope,
        start_phase_deg=start_phase,
        trigger_delay_s=trigger_delay,
    )
    period_commands = (
        (f"SOURce1:BURSt:INTernal:PERiod {_format_scpi_number(period)}",)
        if period is not None
        else ()
    )
    commands = (
        *angle_unit_commands,
        "SOURce1:BURSt:MODE TRIGgered",
        f"SOURce1:BURSt:NCYCles {config.count}",
        *period_commands,
        *(
            (f"TRIGger1:TIMer {_format_scpi_number(trigger_timer)}",)
            if trigger_timer is not None
            else ()
        ),
        phase_command,
        *_trigger_delay_commands(trigger_delay),
        (
            "TRIGger1:SOURce EXTernal"
            if trigger_source == "external"
            else _build_trigger_commands(trigger_source, None)[0]
        ),
        *(
            (
                f"TRIGger1:SLOPe {'POSitive' if trigger_slope == 'positive' else 'NEGative'}",
            )
            if trigger_source == "external"
            else ()
        ),
        "SOURce1:BURSt:STATe ON",
    )
    return normalized, commands


def _modulation_inputs(config, mode, capabilities):
    source = config.source
    if not isinstance(source, str) or source not in {"internal", "ch1", "ch2"}:
        raise WaveformParameterError(f"{mode} source must be internal, ch1 or ch2.")
    if source == "internal":
        shape, frequency = _normalize_modulation_shape_and_frequency(
            config.shape, config.modulation_frequency_hz, modulation=mode, capabilities=capabilities
        )
        return source, shape, frequency
    if capabilities.channel_count != 2:
        raise WaveformParameterError("Other channel modulation requires a two-channel model.")
    if config.modulation_frequency_hz is not None or config.shape not in (None, "sine"):
        raise WaveformParameterError("Omit internal modulation frequency and shape for other-channel source.")
    return source, None, None


def _modulation_source_token(source):
    return "INTernal" if source == "internal" else source.upper()


def _modulation_internal_commands(mode, source, shape, frequency):
    if source != "internal":
        return ()
    return (
        f"SOURce1:{mode}:INTernal:FUNCtion {MODULATION_SHAPE_SCPI[shape]}",
        f"SOURce1:{mode}:INTernal:FREQuency {_format_scpi_number(frequency)}",
    )


def _prepare_am(
    carrier: str,
    config: AMConfig | None,
    *,
    capabilities: WavegenCapabilities,
) -> tuple[AMConfig | None, tuple[str, ...]]:
    if config is None:
        return None, ()
    if not isinstance(config, AMConfig):
        raise WaveformParameterError("AM configuration must use AMConfig.")
    if carrier not in {"sine", "square", "ramp", "triangle", "pulse"}:
        raise WaveformParameterError(
            f"{carrier.upper()} carrier is not supported for AM configuration."
        )

    source, shape, frequency = _modulation_inputs(config, "AM", capabilities)
    depth = _normalize_finite_number(
        config.depth_percent,
        "depth",
        waveform="AM",
    )
    if not isinstance(config.am_type, str):
        raise WaveformParameterError("AM type must be normal or dssc.")
    am_type = config.am_type.strip().casefold()
    if am_type not in {"normal", "dssc"}:
        raise WaveformParameterError("AM type must be normal or dssc.")

    if not 0 <= depth <= AM_MAX_CONFIG_DEPTH_PERCENT:
        raise WaveformParameterError("AM depth must be between 0% and 100%.")

    normalized = AMConfig(
        modulation_frequency_hz=frequency,
        shape=shape,
        source=source,
        depth_percent=depth,
        am_type=am_type,
    )
    commands = (
        f"SOURce1:AM:SOURce {_modulation_source_token(source)}",
        f"SOURce1:AM:DSSC {'ON' if am_type == 'dssc' else 'OFF'}",
        *_modulation_internal_commands("AM", source, shape, frequency),
        f"SOURce1:AM:DEPTh {_format_scpi_number(depth)}",
        "SOURce1:AM:STATe ON",
    )
    return normalized, commands


def _validate_frequency_modulation_carrier(carrier: str, mode: str) -> None:
    if carrier not in {"sine", "square", "ramp", "triangle"}:
        raise WaveformParameterError(
            f"{carrier.upper()} carrier is not supported for {mode} configuration."
        )


def _validate_fm_deviation(
    carrier: str, carrier_frequency: float, deviation: float,
    capabilities: WavegenCapabilities,
) -> None:
    function_maximum = (
        capabilities.max_sine_square_pulse_noise_frequency_hz
        if carrier in {"sine", "square"}
        else RAMP_TRIANGLE_MAX_FREQUENCY_HZ
    )
    maximum_deviation = min(
        FM_MAX_DEVIATION_HZ,
        carrier_frequency,
        function_maximum + FM_UPPER_FREQUENCY_MARGIN_HZ - carrier_frequency,
    )
    if not MODULATION_MIN_FREQUENCY_HZ <= deviation <= maximum_deviation:
        raise WaveformParameterError(
            "FM deviation must be at least 0.000001 Hz and no more "
            "than the minimum of 15000000 Hz, the carrier frequency, and the "
            "selected function maximum plus 100000 Hz minus the carrier frequency."
        )


def _prepare_fm(
    carrier: str,
    carrier_frequency_hz: object,
    config: FMConfig | None,
    *,
    capabilities: WavegenCapabilities,
) -> tuple[FMConfig | None, tuple[str, ...]]:
    if config is None:
        return None, ()
    if not isinstance(config, FMConfig):
        raise WaveformParameterError("FM configuration must use FMConfig.")
    _validate_frequency_modulation_carrier(carrier, "FM")

    carrier_frequency = _normalize_finite_number(
        carrier_frequency_hz,
        "carrier frequency",
        waveform="FM",
    )
    source, shape, modulation_frequency = _modulation_inputs(config, "FM", capabilities)
    deviation = _normalize_finite_number(
        config.deviation_hz,
        "deviation",
        waveform="FM",
    )
    _validate_fm_deviation(carrier, carrier_frequency, deviation, capabilities)

    normalized = FMConfig(
        modulation_frequency_hz=modulation_frequency,
        shape=shape,
        source=source,
        deviation_hz=deviation,
    )
    commands = (
        f"SOURce1:FM:SOURce {_modulation_source_token(source)}",
        *_modulation_internal_commands("FM", source, shape, modulation_frequency),
        f"SOURce1:FM:DEViation {_format_scpi_number(deviation)}",
        "SOURce1:FM:STATe ON",
    )
    return normalized, commands


def _validate_pm_deviation(deviation: float) -> None:
    if not 0 <= deviation <= PHASE_MODULATION_MAX_DEG:
        raise WaveformParameterError(
            "PM deviation must be between 0 and 360 degrees."
        )


def _prepare_pm(
    carrier: str,
    carrier_frequency_hz: object,
    config: PMConfig | None,
    *,
    capabilities: WavegenCapabilities,
) -> tuple[PMConfig | None, tuple[str, ...]]:
    if config is None:
        return None, ()
    if not isinstance(config, PMConfig):
        raise WaveformParameterError("PM configuration must use PMConfig.")
    _validate_frequency_modulation_carrier(carrier, "PM")

    carrier_frequency = _normalize_finite_number(
        carrier_frequency_hz,
        "carrier frequency",
        waveform="PM",
    )
    source, shape, modulation_frequency = _modulation_inputs(config, "PM", capabilities)
    deviation = _normalize_finite_number(
        config.deviation_deg,
        "deviation",
        waveform="PM",
    )
    _validate_pm_deviation(deviation)
    if modulation_frequency is not None and carrier_frequency <= 20 * modulation_frequency:
        raise WaveformParameterError(
            "PM carrier frequency must be greater than 20 times the modulation frequency."
        )

    normalized = PMConfig(
        modulation_frequency_hz=modulation_frequency,
        shape=shape,
        source=source,
        deviation_deg=deviation,
    )
    commands = (
        f"SOURce1:PM:SOURce {_modulation_source_token(source)}",
        *_modulation_internal_commands("PM", source, shape, modulation_frequency),
        f"SOURce1:PM:DEViation {_format_scpi_number(deviation)}",
        "SOURce1:PM:STATe ON",
    )
    return normalized, commands


def _validate_fsk_hop_frequency(
    carrier: str, hop_frequency: float, capabilities: WavegenCapabilities,
) -> None:
    maximum_frequency = (
        capabilities.max_sine_square_pulse_noise_frequency_hz
        if carrier not in {"ramp", "triangle"}
        else RAMP_TRIANGLE_MAX_FREQUENCY_HZ
    )
    if not MODULATION_MIN_FREQUENCY_HZ <= hop_frequency <= maximum_frequency:
        raise WaveformParameterError(
            "FSK hop frequency must be between 0.000001 Hz and "
            f"{_format_scpi_number(maximum_frequency)} Hz."
        )


def _prepare_fsk(
    carrier: str,
    config: FSKConfig | None,
    *,
    capabilities: WavegenCapabilities,
) -> tuple[FSKConfig | None, tuple[str, ...]]:
    if config is None:
        return None, ()
    if not isinstance(config, FSKConfig):
        raise WaveformParameterError("FSK configuration must use FSKConfig.")
    _validate_frequency_modulation_carrier(carrier, "FSK")

    hop_frequency = _normalize_finite_number(
        config.hop_frequency_hz,
        "hop frequency",
        waveform="FSK",
    )
    rate = _normalize_finite_number(config.rate_hz, "rate", waveform="FSK")
    _validate_fsk_hop_frequency(carrier, hop_frequency, capabilities)
    if not FSK_MIN_RATE_HZ <= rate <= FSK_MAX_RATE_HZ:
        raise WaveformParameterError(
            "FSK rate must be between 0.000125 Hz and 1000000 Hz."
        )

    normalized = FSKConfig(hop_frequency_hz=hop_frequency, rate_hz=rate)
    commands = (
        "SOURce1:FSKey:SOURce INTernal",
        f"SOURce1:FSKey:FREQuency {_format_scpi_number(hop_frequency)}",
        f"SOURce1:FSKey:INTernal:RATE {_format_scpi_number(rate)}",
        "SOURce1:FSKey:STATe ON",
    )
    return normalized, commands


def _validate_bpsk_phase_shift(phase_shift: float) -> None:
    if not 0 <= phase_shift <= PHASE_MODULATION_MAX_DEG:
        raise WaveformParameterError(
            "BPSK phase shift must be between 0 and 360 degrees."
        )


def _prepare_bpsk(
    carrier: str,
    config: BPSKConfig | None,
) -> tuple[BPSKConfig | None, tuple[str, ...]]:
    if config is None:
        return None, ()
    if not isinstance(config, BPSKConfig):
        raise WaveformParameterError("BPSK configuration must use BPSKConfig.")
    _validate_frequency_modulation_carrier(carrier, "BPSK")

    phase_shift = _normalize_finite_number(
        config.phase_shift_deg,
        "phase shift",
        waveform="BPSK",
    )
    rate = _normalize_finite_number(config.rate_hz, "rate", waveform="BPSK")
    _validate_bpsk_phase_shift(phase_shift)
    if not BPSK_MIN_RATE_HZ <= rate <= BPSK_MAX_RATE_HZ:
        raise WaveformParameterError(
            "BPSK rate must be between 0.001 Hz and 1000000 Hz."
        )

    normalized = BPSKConfig(phase_shift_deg=phase_shift, rate_hz=rate)
    commands = (
        "SOURce1:BPSK:SOURce INTernal",
        f"SOURce1:BPSK:PHASe {_format_scpi_number(phase_shift)}",
        f"SOURce1:BPSK:INTernal:RATE {_format_scpi_number(rate)}",
        "SOURce1:BPSK:STATe ON",
    )
    return normalized, commands


def _validate_pwm_deviation(
    carrier_frequency_hz: float, pulse_width_s: float,
    leading_edge_s: float, trailing_edge_s: float, deviation: float,
) -> None:
    if not 0 <= deviation <= PWM_MAX_DEVIATION_S:
        raise WaveformParameterError(
            "PWM width deviation must be between 0 and 500000 seconds."
        )

    period = 1 / carrier_frequency_hz
    edge_allowance = 0.8 * leading_edge_s + 0.8 * trailing_edge_s
    maximum_deviation = min(
        pulse_width_s - PULSE_MIN_WIDTH_S,
        period - pulse_width_s - PULSE_MIN_WIDTH_S,
        pulse_width_s - edge_allowance,
        period - pulse_width_s - edge_allowance,
    )
    if maximum_deviation <= 0 or deviation >= maximum_deviation:
        raise WaveformParameterError(
            "PWM width deviation must be strictly less than the available "
            "pulse width, period, and edge-time margin."
        )


def _prepare_pwm(
    carrier_frequency_hz: float,
    pulse_width_s: float,
    leading_edge_s: float,
    trailing_edge_s: float,
    config: PWMConfig | None,
    *,
    capabilities: WavegenCapabilities,
) -> tuple[PWMConfig | None, tuple[str, ...]]:
    if config is None:
        return None, ()
    if not isinstance(config, PWMConfig):
        raise WaveformParameterError("PWM configuration must use PWMConfig.")

    source, shape, modulation_frequency = _modulation_inputs(config, "PWM", capabilities)
    deviation = _normalize_finite_number(
        config.deviation_s,
        "width deviation",
        waveform="PWM",
    )
    _validate_pwm_deviation(
        carrier_frequency_hz, pulse_width_s, leading_edge_s, trailing_edge_s, deviation,
    )

    normalized = PWMConfig(
        modulation_frequency_hz=modulation_frequency,
        shape=shape,
        source=source,
        deviation_s=deviation,
    )
    commands = (
        f"SOURce1:PWM:SOURce {_modulation_source_token(source)}",
        *_modulation_internal_commands("PWM", source, shape, modulation_frequency),
        f"SOURce1:PWM:DEViation {_format_scpi_number(deviation)}",
        "SOURce1:PWM:STATe ON",
    )
    return normalized, commands


def _prepare_sum(
    carrier: str,
    amplitude_vpp: float,
    offset_v: float,
    load: str,
    config: SumConfig | None,
    *,
    capabilities: WavegenCapabilities,
) -> tuple[SumConfig | None, tuple[str, ...]]:
    if config is None:
        return None, ()
    if not isinstance(config, SumConfig):
        raise WaveformParameterError("Sum configuration must use SumConfig.")
    if carrier not in {"sine", "square", "ramp", "triangle", "pulse"}:
        raise WaveformParameterError(
            f"{carrier.upper()} carrier is not supported for Sum configuration."
        )

    source, shape, frequency = _modulation_inputs(config, "Sum", capabilities)
    amplitude_percent = _normalize_finite_number(
        config.amplitude_percent,
        "amplitude percent",
        waveform="Sum",
    )
    if not 0 <= amplitude_percent <= SUM_MAX_AMPLITUDE_PERCENT:
        raise WaveformParameterError(
            "Sum amplitude must be between 0% and 100%."
        )

    effective_vpp = amplitude_vpp * (1 + amplitude_percent / 100)
    _validate_vpp_levels(effective_vpp, offset_v, load, f"{carrier.title()} Sum")

    normalized = SumConfig(
        modulation_frequency_hz=frequency,
        shape=shape,
        source=source,
        amplitude_percent=amplitude_percent,
    )
    commands = (
        f"SOURce1:SUM:SOURce {_modulation_source_token(source)}",
        *_modulation_internal_commands("SUM", source, shape, frequency),
        "SOURce1:SUM:AMPLitude "
        f"{_format_scpi_number(amplitude_percent)}",
        "SOURce1:SUM:STATe ON",
    )
    return normalized, commands


def _prepare_sine(
    frequency_hz: object,
    amplitude_vpp: object,
    offset_v: object,
    load: object,
    phase_deg: object,
    *,
    capabilities: WavegenCapabilities,
    include_cw_mode: bool = True,
) -> tuple[float, float, float, str, float, tuple[str, ...]]:
    frequency = _normalize_finite_number(frequency_hz, "frequency")
    amplitude = _normalize_finite_number(amplitude_vpp, "amplitude")
    offset = _normalize_finite_number(offset_v, "offset")
    normalized_load = _normalize_load(load)
    phase = _normalize_phase_deg(phase_deg, waveform="Sine")

    maximum_frequency = capabilities.max_sine_square_pulse_noise_frequency_hz
    if not 0.000001 <= frequency <= maximum_frequency:
        raise WaveformParameterError(
            "Sine frequency must be between 0.000001 Hz and "
            f"{_format_scpi_number(maximum_frequency)} Hz."
        )

    _validate_vpp_levels(amplitude, offset, normalized_load, "Sine")

    load_command = "50" if normalized_load == "50" else "INF"
    static_recovery_commands = (
        (
            "SOURce1:AM:STATe OFF",
            "SOURce1:FM:STATe OFF",
            "SOURce1:PM:STATe OFF",
            "SOURce1:FSKey:STATe OFF",
            "SOURce1:BPSK:STATe OFF",
            "SOURce1:PWM:STATe OFF",
            "SOURce1:BURSt:STATe OFF",
            "SOURce1:SUM:STATe OFF",
            "SOURce1:FREQuency:MODE CW",
        )
        if include_cw_mode
        else ()
    )
    commands = (
        "OUTPut1 OFF",
        *static_recovery_commands,
        f"OUTPut1:LOAD {load_command}",
        "SOURce1:VOLTage:UNIT VPP",
        "SOURce1:FUNCtion SIN",
        f"SOURce1:FREQuency {_format_scpi_number(frequency)}",
        f"SOURce1:VOLTage {_format_scpi_number(amplitude)}",
        f"SOURce1:VOLTage:OFFSet {_format_scpi_number(offset)}",
        "UNIT:ANGLe DEGree",
        f"SOURce1:PHASe {_format_scpi_number(phase)}",
    )
    return frequency, amplitude, offset, normalized_load, phase, commands


def configure_square(
    resource: str,
    frequency_hz: object,
    amplitude_vpp: object,
    offset_v: object = 0,
    duty_cycle_percent: object = 50,
    load: object = 50,
    backend: str | None = None,
    phase_deg: object = 0.0,
    *,
    channel: int = 1,
    verify_readback: bool = False,
    verify_waveform_readback: bool = False,
    am: AMConfig | None = None,
    fm: FMConfig | None = None,
    pm: PMConfig | None = None,
    fsk: FSKConfig | None = None,
    bpsk: BPSKConfig | None = None,
    burst: BurstConfig | None = None,
    sum: SumConfig | None = None,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None = None,
) -> SquareConfigurationResult:
    """Validate and configure a Channel 1 square wave while keeping output off."""

    def prepare_configuration(
        capabilities: WavegenCapabilities,
    ) -> tuple[tuple[object, ...], tuple[str, ...]]:
        _validate_modulation_exclusive(am, fm, pm, fsk, bpsk, sum_config=sum)
        prepared = _prepare_square(
            frequency_hz,
            amplitude_vpp,
            offset_v,
            duty_cycle_percent,
            load,
            phase_deg,
            capabilities=capabilities,
        )
        normalized_fm, fm_commands = _prepare_fm(
            "square",
            prepared[0],
            fm,
            capabilities=capabilities,
        )
        normalized_fsk, fsk_commands = _prepare_fsk(
            "square",
            fsk,
            capabilities=capabilities,
        )
        normalized_bpsk, bpsk_commands = _prepare_bpsk("square", bpsk)
        normalized_sum, sum_commands = _prepare_sum(
            "square",
            prepared[1],
            prepared[2],
            prepared[4],
            sum,
            capabilities=capabilities,
        )
        if normalized_fm is not None or normalized_fsk is not None:
            duty_cycle_validation_frequency = prepared[0]
            if normalized_fm is not None:
                duty_cycle_validation_frequency = (
                    prepared[0] + normalized_fm.deviation_hz
                )
            if normalized_fsk is not None:
                duty_cycle_validation_frequency = max(
                    prepared[0], normalized_fsk.hop_frequency_hz
                )
            prepared = _prepare_square(
                frequency_hz,
                amplitude_vpp,
                offset_v,
                duty_cycle_percent,
                load,
                phase_deg,
                capabilities=capabilities,
                duty_cycle_validation_frequency_hz=duty_cycle_validation_frequency,
            )
        normalized_am, am_commands = _prepare_am(
            "square",
            am,
            capabilities=capabilities,
        )
        normalized_pm, pm_commands = _prepare_pm(
            "square",
            prepared[0],
            pm,
            capabilities=capabilities,
        )
        normalized_burst, burst_commands = _prepare_counted_burst(
            "square",
            prepared[0],
            burst,
            am,
            fm,
            pm,
            fsk,
            bpsk,
            sum,
            ordinary_phase_deg=prepared[5],
        )
        return (
            *prepared[:-1],
            normalized_am,
            normalized_fm,
            normalized_pm,
            normalized_fsk,
            normalized_bpsk,
            normalized_burst,
            normalized_sum,
        ), (
            *prepared[-1],
            *am_commands,
            *fm_commands,
            *pm_commands,
            *fsk_commands,
            *bpsk_commands,
            *sum_commands,
            *burst_commands,
        )

    context, prepared = _prepare_and_write_to_supported_instrument(
        resource,
        backend,
        prepare_configuration,
        channel=channel,
        independent_channel_guard=True,
        verify_readback=verify_readback,
        waveform_readback_headers=(
            _PHASE_READBACK_HEADERS if verify_waveform_readback else ()
        ),
        resource_manager_factory=resource_manager_factory,
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
    )
    (
        frequency,
        amplitude,
        offset,
        duty_cycle,
        normalized_load,
        phase,
        normalized_am,
        normalized_fm,
        normalized_pm,
        normalized_fsk,
        normalized_bpsk,
        normalized_burst,
        normalized_sum,
    ) = prepared
    return SquareConfigurationResult(
        resource=context.resource,
        backend=context.backend,
        transport=context.transport,
        identity=context.identity,
        frequency_hz=frequency,
        amplitude_vpp=amplitude,
        offset_v=offset,
        duty_cycle_percent=duty_cycle,
        load=normalized_load,
        phase_deg=phase,
        channel=channel,
        am=normalized_am,
        fm=normalized_fm,
        pm=normalized_pm,
        fsk=normalized_fsk,
        bpsk=normalized_bpsk,
        burst=normalized_burst,
        sum=normalized_sum,
    )


def dry_run_square(
    model: str,
    frequency_hz: object,
    amplitude_vpp: object,
    offset_v: object = 0,
    duty_cycle_percent: object = 50,
    load: object = 50,
    phase_deg: object = 0.0,
    *,
    channel: int = 1,
    am: AMConfig | None = None,
    fm: FMConfig | None = None,
    pm: PMConfig | None = None,
    fsk: FSKConfig | None = None,
    bpsk: BPSKConfig | None = None,
    burst: BurstConfig | None = None,
    sum: SumConfig | None = None,
) -> SquareDryRunResult:
    """Preview a validated Channel 1 square configuration without VISA I/O."""

    model_info, capabilities = _require_hardware_free_model(model, "square")
    selected_channel = _validate_channel(
        channel, capabilities, model_info.canonical_model
    )
    _validate_modulation_exclusive(am, fm, pm, fsk, bpsk, sum_config=sum)
    (
        frequency,
        amplitude,
        offset,
        duty_cycle,
        normalized_load,
        phase,
        commands,
    ) = _prepare_square(
        frequency_hz,
        amplitude_vpp,
        offset_v,
        duty_cycle_percent,
        load,
        phase_deg,
        capabilities=capabilities,
    )
    normalized_fm, fm_commands = _prepare_fm(
        "square",
        frequency,
        fm,
        capabilities=capabilities,
    )
    normalized_fsk, fsk_commands = _prepare_fsk(
        "square",
        fsk,
        capabilities=capabilities,
    )
    normalized_bpsk, bpsk_commands = _prepare_bpsk("square", bpsk)
    if normalized_fm is not None or normalized_fsk is not None:
        duty_cycle_validation_frequency = frequency
        if normalized_fm is not None:
            duty_cycle_validation_frequency = frequency + normalized_fm.deviation_hz
        if normalized_fsk is not None:
            duty_cycle_validation_frequency = max(
                frequency, normalized_fsk.hop_frequency_hz
            )
        (
            frequency,
            amplitude,
            offset,
            duty_cycle,
            normalized_load,
            phase,
            commands,
        ) = _prepare_square(
            frequency_hz,
            amplitude_vpp,
            offset_v,
            duty_cycle_percent,
            load,
            phase_deg,
            capabilities=capabilities,
            duty_cycle_validation_frequency_hz=duty_cycle_validation_frequency,
        )
    normalized_am, am_commands = _prepare_am(
        "square",
        am,
        capabilities=capabilities,
    )
    normalized_pm, pm_commands = _prepare_pm(
        "square",
        frequency,
        pm,
        capabilities=capabilities,
    )
    normalized_sum, sum_commands = _prepare_sum(
        "square",
        amplitude,
        offset,
        normalized_load,
        sum,
        capabilities=capabilities,
    )
    normalized_burst, burst_commands = _prepare_counted_burst(
        "square",
        frequency,
        burst,
        am,
        fm,
        pm,
        fsk,
        bpsk,
        sum,
        ordinary_phase_deg=phase,
    )
    return SquareDryRunResult(
        model=model_info.canonical_model,
        canonical_model_id=model_info.model_id,
        frequency_hz=frequency,
        amplitude_vpp=amplitude,
        offset_v=offset,
        duty_cycle_percent=duty_cycle,
        load=normalized_load,
        phase_deg=phase,
        commands=_channelize_commands(
            (
                *commands,
                *am_commands,
                *fm_commands,
                *pm_commands,
                *fsk_commands,
                *bpsk_commands,
                *sum_commands,
                *burst_commands,
            ),
            selected_channel,
        ),
        channel=selected_channel,
        am=normalized_am,
        fm=normalized_fm,
        pm=normalized_pm,
        fsk=normalized_fsk,
        bpsk=normalized_bpsk,
        burst=normalized_burst,
        sum=normalized_sum,
    )


def _prepare_square(
    frequency_hz: object,
    amplitude_vpp: object,
    offset_v: object,
    duty_cycle_percent: object,
    load: object,
    phase_deg: object,
    *,
    capabilities: WavegenCapabilities,
    include_cw_mode: bool = True,
    duty_cycle_validation_frequency_hz: float | None = None,
) -> tuple[float, float, float, float, str, float, tuple[str, ...]]:
    frequency = _normalize_finite_number(
        frequency_hz,
        "frequency",
        waveform="Square",
    )
    amplitude = _normalize_finite_number(
        amplitude_vpp,
        "amplitude",
        waveform="Square",
    )
    offset = _normalize_finite_number(offset_v, "offset", waveform="Square")
    duty_cycle = _normalize_finite_number(
        duty_cycle_percent,
        "duty cycle",
        waveform="Square",
    )
    normalized_load = _normalize_load(load, waveform="Square")
    phase = _normalize_phase_deg(phase_deg, waveform="Square")

    maximum_frequency = capabilities.max_sine_square_pulse_noise_frequency_hz
    if not 0.000001 <= frequency <= maximum_frequency:
        raise WaveformParameterError(
            "Square frequency must be between 0.000001 Hz and "
            f"{_format_scpi_number(maximum_frequency)} Hz."
        )
    _validate_vpp_levels(amplitude, offset, normalized_load, "Square")

    duty_frequency = (
        frequency
        if duty_cycle_validation_frequency_hz is None
        else duty_cycle_validation_frequency_hz
    )
    minimum_duty = max(SQUARE_DUTY_RANGE_PERCENT[0], 100 * PULSE_MIN_WIDTH_S * duty_frequency)
    maximum_duty = min(SQUARE_DUTY_RANGE_PERCENT[1], 100 * (1 - PULSE_MIN_WIDTH_S * duty_frequency))
    below_minimum = duty_cycle < minimum_duty and not math.isclose(
        duty_cycle,
        minimum_duty,
        rel_tol=0.0,
        abs_tol=1e-12,
    )
    above_maximum = duty_cycle > maximum_duty and not math.isclose(
        duty_cycle,
        maximum_duty,
        rel_tol=0.0,
        abs_tol=1e-12,
    )
    if below_minimum or above_maximum:
        raise WaveformParameterError(
            "Square duty cycle must be between "
            f"{_format_scpi_number(minimum_duty)}% and "
            f"{_format_scpi_number(maximum_duty)}% at "
            f"{_format_scpi_number(duty_frequency)} Hz."
        )

    load_command = "50" if normalized_load == "50" else "INF"
    static_recovery_commands = (
        (
            "SOURce1:AM:STATe OFF",
            "SOURce1:FM:STATe OFF",
            "SOURce1:PM:STATe OFF",
            "SOURce1:FSKey:STATe OFF",
            "SOURce1:BPSK:STATe OFF",
            "SOURce1:PWM:STATe OFF",
            "SOURce1:BURSt:STATe OFF",
            "SOURce1:SUM:STATe OFF",
            "SOURce1:FREQuency:MODE CW",
        )
        if include_cw_mode
        else ()
    )
    commands = (
        "OUTPut1 OFF",
        *static_recovery_commands,
        f"OUTPut1:LOAD {load_command}",
        "SOURce1:VOLTage:UNIT VPP",
        "SOURce1:FUNCtion SQUare",
        f"SOURce1:FREQuency {_format_scpi_number(frequency)}",
        "SOURce1:FUNCtion:SQUare:DCYCle "
        f"{_format_scpi_number(duty_cycle)}",
        f"SOURce1:VOLTage {_format_scpi_number(amplitude)}",
        f"SOURce1:VOLTage:OFFSet {_format_scpi_number(offset)}",
        "UNIT:ANGLe DEGree",
        f"SOURce1:PHASe {_format_scpi_number(phase)}",
    )
    return (
        frequency,
        amplitude,
        offset,
        duty_cycle,
        normalized_load,
        phase,
        commands,
    )


def configure_ramp(
    resource: str,
    frequency_hz: object,
    amplitude_vpp: object,
    offset_v: object = 0,
    symmetry_percent: object = 100,
    load: object = 50,
    backend: str | None = None,
    phase_deg: object = 0.0,
    *,
    channel: int = 1,
    verify_readback: bool = False,
    verify_waveform_readback: bool = False,
    am: AMConfig | None = None,
    fm: FMConfig | None = None,
    pm: PMConfig | None = None,
    fsk: FSKConfig | None = None,
    bpsk: BPSKConfig | None = None,
    burst: BurstConfig | None = None,
    sum: SumConfig | None = None,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None = None,
) -> RampConfigurationResult:
    """Validate and configure a selected-channel ramp wave while keeping output off."""

    def prepare_configuration(
        capabilities: WavegenCapabilities,
    ) -> tuple[tuple[object, ...], tuple[str, ...]]:
        _validate_modulation_exclusive(am, fm, pm, fsk, bpsk, sum_config=sum)
        prepared = _prepare_ramp(
            frequency_hz,
            amplitude_vpp,
            offset_v,
            symmetry_percent,
            load,
            phase_deg,
        )
        normalized_am, am_commands = _prepare_am(
            "ramp",
            am,
            capabilities=capabilities,
        )
        normalized_fm, fm_commands = _prepare_fm(
            "ramp",
            prepared[0],
            fm,
            capabilities=capabilities,
        )
        normalized_pm, pm_commands = _prepare_pm(
            "ramp",
            prepared[0],
            pm,
            capabilities=capabilities,
        )
        normalized_fsk, fsk_commands = _prepare_fsk(
            "ramp",
            fsk,
            capabilities=capabilities,
        )
        normalized_bpsk, bpsk_commands = _prepare_bpsk("ramp", bpsk)
        normalized_sum, sum_commands = _prepare_sum(
            "ramp",
            prepared[1],
            prepared[2],
            prepared[4],
            sum,
            capabilities=capabilities,
        )
        normalized_burst, burst_commands = _prepare_counted_burst(
            "ramp",
            prepared[0],
            burst,
            am,
            fm,
            pm,
            fsk,
            bpsk,
            sum,
            ordinary_phase_deg=prepared[5],
        )
        return (
            *prepared[:-1],
            normalized_am,
            normalized_fm,
            normalized_pm,
            normalized_fsk,
            normalized_bpsk,
            normalized_burst,
            normalized_sum,
        ), (
            *prepared[-1],
            *am_commands,
            *fm_commands,
            *pm_commands,
            *fsk_commands,
            *bpsk_commands,
            *sum_commands,
            *burst_commands,
        )

    context, prepared = _prepare_and_write_to_supported_instrument(
        resource,
        backend,
        prepare_configuration,
        channel=channel,
        independent_channel_guard=True,
        verify_readback=verify_readback,
        waveform_readback_headers=(
            _PHASE_READBACK_HEADERS if verify_waveform_readback else ()
        ),
        resource_manager_factory=resource_manager_factory,
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
    )
    (
        frequency,
        amplitude,
        offset,
        symmetry,
        normalized_load,
        phase,
        normalized_am,
        normalized_fm,
        normalized_pm,
        normalized_fsk,
        normalized_bpsk,
        normalized_burst,
        normalized_sum,
    ) = prepared
    return RampConfigurationResult(
        resource=context.resource,
        backend=context.backend,
        transport=context.transport,
        identity=context.identity,
        frequency_hz=frequency,
        amplitude_vpp=amplitude,
        offset_v=offset,
        symmetry_percent=symmetry,
        load=normalized_load,
        phase_deg=phase,
        channel=channel,
        am=normalized_am,
        fm=normalized_fm,
        pm=normalized_pm,
        fsk=normalized_fsk,
        bpsk=normalized_bpsk,
        burst=normalized_burst,
        sum=normalized_sum,
    )


def dry_run_ramp(
    model: str,
    frequency_hz: object,
    amplitude_vpp: object,
    offset_v: object = 0,
    symmetry_percent: object = 100,
    load: object = 50,
    phase_deg: object = 0.0,
    *,
    channel: int = 1,
    am: AMConfig | None = None,
    fm: FMConfig | None = None,
    pm: PMConfig | None = None,
    fsk: FSKConfig | None = None,
    bpsk: BPSKConfig | None = None,
    burst: BurstConfig | None = None,
    sum: SumConfig | None = None,
) -> RampDryRunResult:
    """Preview a validated Channel 1 ramp configuration without VISA I/O."""

    model_info, capabilities = _require_hardware_free_model(model, "ramp")
    selected_channel = _validate_channel(
        channel, capabilities, model_info.canonical_model
    )
    _validate_modulation_exclusive(am, fm, pm, fsk, bpsk, sum_config=sum)
    (
        frequency,
        amplitude,
        offset,
        symmetry,
        normalized_load,
        phase,
        commands,
    ) = _prepare_ramp(
        frequency_hz,
        amplitude_vpp,
        offset_v,
        symmetry_percent,
        load,
        phase_deg,
    )
    normalized_am, am_commands = _prepare_am(
        "ramp",
        am,
        capabilities=capabilities,
    )
    normalized_fm, fm_commands = _prepare_fm(
        "ramp",
        frequency,
        fm,
        capabilities=capabilities,
    )
    normalized_pm, pm_commands = _prepare_pm(
        "ramp",
        frequency,
        pm,
        capabilities=capabilities,
    )
    normalized_fsk, fsk_commands = _prepare_fsk(
        "ramp",
        fsk,
        capabilities=capabilities,
    )
    normalized_bpsk, bpsk_commands = _prepare_bpsk("ramp", bpsk)
    normalized_sum, sum_commands = _prepare_sum(
        "ramp",
        amplitude,
        offset,
        normalized_load,
        sum,
        capabilities=capabilities,
    )
    normalized_burst, burst_commands = _prepare_counted_burst(
        "ramp",
        frequency,
        burst,
        am,
        fm,
        pm,
        fsk,
        bpsk,
        sum,
        ordinary_phase_deg=phase,
    )
    return RampDryRunResult(
        model=model_info.canonical_model,
        canonical_model_id=model_info.model_id,
        frequency_hz=frequency,
        amplitude_vpp=amplitude,
        offset_v=offset,
        symmetry_percent=symmetry,
        load=normalized_load,
        phase_deg=phase,
        commands=_channelize_commands(
            (
                *commands,
                *am_commands,
                *fm_commands,
                *pm_commands,
                *fsk_commands,
                *bpsk_commands,
                *sum_commands,
                *burst_commands,
            ),
            selected_channel,
        ),
        channel=selected_channel,
        am=normalized_am,
        fm=normalized_fm,
        pm=normalized_pm,
        fsk=normalized_fsk,
        bpsk=normalized_bpsk,
        burst=normalized_burst,
        sum=normalized_sum,
    )


def _prepare_ramp(
    frequency_hz: object,
    amplitude_vpp: object,
    offset_v: object,
    symmetry_percent: object,
    load: object,
    phase_deg: object,
    *,
    include_cw_mode: bool = True,
) -> tuple[float, float, float, float, str, float, tuple[str, ...]]:
    frequency = _normalize_finite_number(
        frequency_hz,
        "frequency",
        waveform="Ramp",
    )
    amplitude = _normalize_finite_number(
        amplitude_vpp,
        "amplitude",
        waveform="Ramp",
    )
    offset = _normalize_finite_number(offset_v, "offset", waveform="Ramp")
    symmetry = _normalize_finite_number(
        symmetry_percent,
        "symmetry",
        waveform="Ramp",
    )
    normalized_load = _normalize_load(load, waveform="Ramp")
    phase = _normalize_phase_deg(phase_deg, waveform="Ramp")

    if not 0.000001 <= frequency <= 200_000:
        raise WaveformParameterError(
            "Ramp frequency must be between 0.000001 Hz and 200000 Hz."
        )
    if not RAMP_SYMMETRY_RANGE_PERCENT[0] <= symmetry <= RAMP_SYMMETRY_RANGE_PERCENT[1]:
        raise WaveformParameterError(
            "Ramp symmetry must be between 0% and 100%."
        )
    _validate_vpp_levels(amplitude, offset, normalized_load, "Ramp")

    load_command = "50" if normalized_load == "50" else "INF"
    static_recovery_commands = (
        (
            "SOURce1:AM:STATe OFF",
            "SOURce1:FM:STATe OFF",
            "SOURce1:PM:STATe OFF",
            "SOURce1:FSKey:STATe OFF",
            "SOURce1:BPSK:STATe OFF",
            "SOURce1:PWM:STATe OFF",
            "SOURce1:BURSt:STATe OFF",
            "SOURce1:SUM:STATe OFF",
            "SOURce1:FREQuency:MODE CW",
        )
        if include_cw_mode
        else ()
    )
    commands = (
        "OUTPut1 OFF",
        *static_recovery_commands,
        f"OUTPut1:LOAD {load_command}",
        "SOURce1:VOLTage:UNIT VPP",
        "SOURce1:FREQuency MINimum",
        "SOURce1:FUNCtion RAMP",
        f"SOURce1:FREQuency {_format_scpi_number(frequency)}",
        "SOURce1:FUNCtion:RAMP:SYMMetry "
        f"{_format_scpi_number(symmetry)}",
        f"SOURce1:VOLTage {_format_scpi_number(amplitude)}",
        f"SOURce1:VOLTage:OFFSet {_format_scpi_number(offset)}",
        "UNIT:ANGLe DEGree",
        f"SOURce1:PHASe {_format_scpi_number(phase)}",
    )
    return (
        frequency,
        amplitude,
        offset,
        symmetry,
        normalized_load,
        phase,
        commands,
    )


def configure_triangle(
    resource: str,
    frequency_hz: object,
    amplitude_vpp: object,
    offset_v: object = 0,
    load: object = 50,
    backend: str | None = None,
    phase_deg: object = 0.0,
    *,
    channel: int = 1,
    verify_readback: bool = False,
    verify_waveform_readback: bool = False,
    am: AMConfig | None = None,
    fm: FMConfig | None = None,
    pm: PMConfig | None = None,
    fsk: FSKConfig | None = None,
    bpsk: BPSKConfig | None = None,
    burst: BurstConfig | None = None,
    sum: SumConfig | None = None,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None = None,
) -> TriangleConfigurationResult:
    """Validate and configure a selected-channel triangle wave while keeping output off."""

    def prepare_configuration(
        capabilities: WavegenCapabilities,
    ) -> tuple[tuple[object, ...], tuple[str, ...]]:
        _validate_modulation_exclusive(am, fm, pm, fsk, bpsk, sum_config=sum)
        prepared = _prepare_triangle(
            frequency_hz,
            amplitude_vpp,
            offset_v,
            load,
            phase_deg,
        )
        normalized_am, am_commands = _prepare_am(
            "triangle",
            am,
            capabilities=capabilities,
        )
        normalized_fm, fm_commands = _prepare_fm(
            "triangle",
            prepared[0],
            fm,
            capabilities=capabilities,
        )
        normalized_pm, pm_commands = _prepare_pm(
            "triangle",
            prepared[0],
            pm,
            capabilities=capabilities,
        )
        normalized_fsk, fsk_commands = _prepare_fsk(
            "triangle",
            fsk,
            capabilities=capabilities,
        )
        normalized_bpsk, bpsk_commands = _prepare_bpsk("triangle", bpsk)
        normalized_sum, sum_commands = _prepare_sum(
            "triangle",
            prepared[1],
            prepared[2],
            prepared[3],
            sum,
            capabilities=capabilities,
        )
        normalized_burst, burst_commands = _prepare_counted_burst(
            "triangle",
            prepared[0],
            burst,
            am,
            fm,
            pm,
            fsk,
            bpsk,
            sum,
            ordinary_phase_deg=prepared[4],
        )
        return (
            *prepared[:-1],
            normalized_am,
            normalized_fm,
            normalized_pm,
            normalized_fsk,
            normalized_bpsk,
            normalized_burst,
            normalized_sum,
        ), (
            *prepared[-1],
            *am_commands,
            *fm_commands,
            *pm_commands,
            *fsk_commands,
            *bpsk_commands,
            *sum_commands,
            *burst_commands,
        )

    context, prepared = _prepare_and_write_to_supported_instrument(
        resource,
        backend,
        prepare_configuration,
        channel=channel,
        independent_channel_guard=True,
        verify_readback=verify_readback,
        waveform_readback_headers=(
            _PHASE_READBACK_HEADERS if verify_waveform_readback else ()
        ),
        resource_manager_factory=resource_manager_factory,
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
    )
    (
        frequency,
        amplitude,
        offset,
        normalized_load,
        phase,
        normalized_am,
        normalized_fm,
        normalized_pm,
        normalized_fsk,
        normalized_bpsk,
        normalized_burst,
        normalized_sum,
    ) = prepared
    return TriangleConfigurationResult(
        resource=context.resource,
        backend=context.backend,
        transport=context.transport,
        identity=context.identity,
        frequency_hz=frequency,
        amplitude_vpp=amplitude,
        offset_v=offset,
        load=normalized_load,
        phase_deg=phase,
        channel=channel,
        am=normalized_am,
        fm=normalized_fm,
        pm=normalized_pm,
        fsk=normalized_fsk,
        bpsk=normalized_bpsk,
        burst=normalized_burst,
        sum=normalized_sum,
    )


def dry_run_triangle(
    model: str,
    frequency_hz: object,
    amplitude_vpp: object,
    offset_v: object = 0,
    load: object = 50,
    phase_deg: object = 0.0,
    *,
    channel: int = 1,
    am: AMConfig | None = None,
    fm: FMConfig | None = None,
    pm: PMConfig | None = None,
    fsk: FSKConfig | None = None,
    bpsk: BPSKConfig | None = None,
    burst: BurstConfig | None = None,
    sum: SumConfig | None = None,
) -> TriangleDryRunResult:
    """Preview a validated Channel 1 triangle configuration without VISA I/O."""

    model_info, capabilities = _require_hardware_free_model(model, "triangle")
    selected_channel = _validate_channel(
        channel, capabilities, model_info.canonical_model
    )
    _validate_modulation_exclusive(am, fm, pm, fsk, bpsk, sum_config=sum)
    frequency, amplitude, offset, normalized_load, phase, commands = _prepare_triangle(
        frequency_hz,
        amplitude_vpp,
        offset_v,
        load,
        phase_deg,
    )
    normalized_am, am_commands = _prepare_am(
        "triangle",
        am,
        capabilities=capabilities,
    )
    normalized_fm, fm_commands = _prepare_fm(
        "triangle",
        frequency,
        fm,
        capabilities=capabilities,
    )
    normalized_pm, pm_commands = _prepare_pm(
        "triangle",
        frequency,
        pm,
        capabilities=capabilities,
    )
    normalized_fsk, fsk_commands = _prepare_fsk(
        "triangle",
        fsk,
        capabilities=capabilities,
    )
    normalized_bpsk, bpsk_commands = _prepare_bpsk("triangle", bpsk)
    normalized_sum, sum_commands = _prepare_sum(
        "triangle",
        amplitude,
        offset,
        normalized_load,
        sum,
        capabilities=capabilities,
    )
    normalized_burst, burst_commands = _prepare_counted_burst(
        "triangle",
        frequency,
        burst,
        am,
        fm,
        pm,
        fsk,
        bpsk,
        sum,
        ordinary_phase_deg=phase,
    )
    return TriangleDryRunResult(
        model=model_info.canonical_model,
        canonical_model_id=model_info.model_id,
        frequency_hz=frequency,
        amplitude_vpp=amplitude,
        offset_v=offset,
        load=normalized_load,
        phase_deg=phase,
        commands=_channelize_commands(
            (
                *commands,
                *am_commands,
                *fm_commands,
                *pm_commands,
                *fsk_commands,
                *bpsk_commands,
                *sum_commands,
                *burst_commands,
            ),
            selected_channel,
        ),
        channel=selected_channel,
        am=normalized_am,
        fm=normalized_fm,
        pm=normalized_pm,
        fsk=normalized_fsk,
        bpsk=normalized_bpsk,
        burst=normalized_burst,
        sum=normalized_sum,
    )


def _prepare_triangle(
    frequency_hz: object,
    amplitude_vpp: object,
    offset_v: object,
    load: object,
    phase_deg: object,
    *,
    include_cw_mode: bool = True,
) -> tuple[float, float, float, str, float, tuple[str, ...]]:
    frequency = _normalize_finite_number(
        frequency_hz,
        "frequency",
        waveform="Triangle",
    )
    amplitude = _normalize_finite_number(
        amplitude_vpp,
        "amplitude",
        waveform="Triangle",
    )
    offset = _normalize_finite_number(offset_v, "offset", waveform="Triangle")
    normalized_load = _normalize_load(load, waveform="Triangle")
    phase = _normalize_phase_deg(phase_deg, waveform="Triangle")

    if not 0.000001 <= frequency <= 200_000:
        raise WaveformParameterError(
            "Triangle frequency must be between 0.000001 Hz and 200000 Hz."
        )
    _validate_vpp_levels(amplitude, offset, normalized_load, "Triangle")

    load_command = "50" if normalized_load == "50" else "INF"
    static_recovery_commands = (
        (
            "SOURce1:AM:STATe OFF",
            "SOURce1:FM:STATe OFF",
            "SOURce1:PM:STATe OFF",
            "SOURce1:FSKey:STATe OFF",
            "SOURce1:BPSK:STATe OFF",
            "SOURce1:PWM:STATe OFF",
            "SOURce1:BURSt:STATe OFF",
            "SOURce1:SUM:STATe OFF",
            "SOURce1:FREQuency:MODE CW",
        )
        if include_cw_mode
        else ()
    )
    commands = (
        "OUTPut1 OFF",
        *static_recovery_commands,
        f"OUTPut1:LOAD {load_command}",
        "SOURce1:VOLTage:UNIT VPP",
        "SOURce1:FREQuency MINimum",
        "SOURce1:FUNCtion TRIangle",
        f"SOURce1:FREQuency {_format_scpi_number(frequency)}",
        f"SOURce1:VOLTage {_format_scpi_number(amplitude)}",
        f"SOURce1:VOLTage:OFFSet {_format_scpi_number(offset)}",
        "UNIT:ANGLe DEGree",
        f"SOURce1:PHASe {_format_scpi_number(phase)}",
    )
    return frequency, amplitude, offset, normalized_load, phase, commands


def configure_pulse(
    resource: str,
    frequency_hz: object,
    amplitude_vpp: object,
    pulse_width_s: object,
    offset_v: object = 0,
    edge_time_s: object = None,
    load: object = 50,
    backend: str | None = None,
    phase_deg: object = 0.0,
    leading_edge_s: object = None,
    trailing_edge_s: object = None,
    *,
    channel: int = 1,
    verify_readback: bool = False,
    am: AMConfig | None = None,
    pwm: PWMConfig | None = None,
    burst: BurstConfig | None = None,
    sum: SumConfig | None = None,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None = None,
) -> PulseConfigurationResult:
    """Validate and configure a selected-channel pulse wave while keeping output off."""

    def prepare_configuration(
        capabilities: WavegenCapabilities,
    ) -> tuple[object, ...]:
        _validate_modulation_exclusive(
            am,
            None,
            None,
            None,
            None,
            pwm,
            sum,
        )
        prepared = _prepare_pulse(
            frequency_hz,
            amplitude_vpp,
            pulse_width_s,
            offset_v,
            edge_time_s,
            load,
            phase_deg,
            leading_edge_s,
            trailing_edge_s,
            capabilities=capabilities,
        )
        normalized_am, am_commands = _prepare_am(
            "pulse",
            am,
            capabilities=capabilities,
        )
        normalized_pwm, pwm_commands = _prepare_pwm(
            prepared[0],
            prepared[3],
            prepared[5],
            prepared[6],
            pwm,
            capabilities=capabilities,
        )
        normalized_sum, sum_commands = _prepare_sum(
            "pulse",
            prepared[1],
            prepared[2],
            prepared[7],
            sum,
            capabilities=capabilities,
        )
        normalized_burst, burst_commands = _prepare_counted_burst(
            "pulse",
            prepared[0],
            burst,
            am,
            pwm,
            sum,
            ordinary_phase_deg=prepared[8],
        )
        return (
            *prepared,
            normalized_am,
            am_commands,
            normalized_pwm,
            pwm_commands,
            normalized_sum,
            sum_commands,
            normalized_burst,
            burst_commands,
        )

    if verify_readback and not any(value is not None for value in (am, pwm, sum, burst)):
        raise WaveformParameterError("Advanced Mode readback requires an Advanced Mode.")

    preflight = prepare_configuration(
        _preflight_capabilities_for_configuration(resource_manager_factory)
    )

    @_guard_other_channel_configuration
    def operate(
        session: VisaSession,
        context: IdentificationResult,
        mark_joint_write,
    ) -> tuple[object, ...]:
        capabilities = _capabilities_for_identity(context.identity)
        selected_channel = _validate_channel(
            channel,
            capabilities,
            context.identity.model,
        )
        recover = selected_channel if (
            support_policy_mode == SUPPORT_POLICY_MODE_VALIDATION
            or isinstance(resource_manager_factory, SimulatedResourceManagerFactory)
        ) else None
        recovering = _check_independent_channel_guard(
            session, capabilities, context, recover_modulation_receiver=recover
        )
        (
            frequency,
            amplitude,
            offset,
            pulse_width,
            edge_time,
            leading_edge,
            trailing_edge,
            normalized_load,
            phase,
            commands,
            normalized_am,
            am_commands,
            normalized_pwm,
            pwm_commands,
            normalized_sum,
            sum_commands,
            normalized_burst,
            burst_commands,
        ) = prepare_configuration(capabilities)
        commands = _channelize_commands(commands, selected_channel)
        advanced_commands = (*am_commands, *pwm_commands, *sum_commands, *burst_commands)
        channel_advanced = _channelize_commands(advanced_commands, selected_channel)
        other = _other_channel_modulation_precheck(session, (*commands, *channel_advanced), selected_channel, context)
        source_prefix = f"SOURce{selected_channel}"
        output_prefix = f"OUTPut{selected_channel}"

        def write_pulse_command(command: str, output_state: str | None) -> None:
            try:
                session.write(command)
            except Exception as exc:
                raise VisaWriteError(
                    "Could not apply the requested instrument control write.",
                    output_state=output_state,
                ) from exc

        _check_trigger_delay_configuration(session, advanced_commands, before_writes=True)
        if other or recovering:
            mark_joint_write()
        write_pulse_command(commands[0], None)
        for command in commands[1:18]:
            write_pulse_command(command, "off")

        if edge_time is not None:
            maximum = _query_pulse_verification(
                session,
                f"{source_prefix}:FUNCtion:PULSe:TRANsition? MAXimum",
                "dynamic BOTH edge maximum",
                _parse_pulse_verification_number,
            )
            _validate_pulse_edge_maximum(
                edge_time,
                maximum,
                "BOTH",
                context,
            )
            remaining_commands = commands[18:]
        else:
            leading_maximum = _query_pulse_verification(
                session,
                f"{source_prefix}:FUNCtion:PULSe:TRANsition:LEADing? MAXimum",
                "dynamic leading edge maximum",
                _parse_pulse_verification_number,
            )
            _validate_pulse_edge_maximum(
                leading_edge,
                leading_maximum,
                "leading",
                context,
            )
            write_pulse_command(commands[18], "off")

            trailing_maximum = _query_pulse_verification(
                session,
                f"{source_prefix}:FUNCtion:PULSe:TRANsition:TRAiling? MAXimum",
                "dynamic trailing edge maximum",
                _parse_pulse_verification_number,
            )
            _validate_pulse_edge_maximum(
                trailing_edge,
                trailing_maximum,
                "trailing",
                context,
            )
            remaining_commands = commands[19:]

        for command in remaining_commands:
            write_pulse_command(command, "off")

        output_state = _query_pulse_verification(
            session,
            f"{output_prefix}?",
            "output state",
            _parse_status_output,
        )
        function = _query_pulse_verification(
            session,
            f"{source_prefix}:FUNCtion?",
            "function",
            _parse_status_function,
        )
        readback_frequency = _query_pulse_verification(
            session,
            f"{source_prefix}:FREQuency?",
            "frequency",
            _parse_pulse_verification_number,
        )
        readback_width = _query_pulse_verification(
            session,
            f"{source_prefix}:FUNCtion:PULSe:WIDTh?",
            "pulse width",
            _parse_pulse_verification_number,
        )
        if edge_time is not None:
            readback_edge = _query_pulse_verification(
                session,
                f"{source_prefix}:FUNCtion:PULSe:TRANsition?",
                "BOTH edge",
                _parse_pulse_verification_number,
            )
            readback_leading = readback_edge
            readback_trailing = readback_edge
        else:
            readback_leading = _query_pulse_verification(
                session,
                f"{source_prefix}:FUNCtion:PULSe:TRANsition:LEADing?",
                "leading edge",
                _parse_pulse_verification_number,
            )
            readback_trailing = _query_pulse_verification(
                session,
                f"{source_prefix}:FUNCtion:PULSe:TRANsition:TRAiling?",
                "trailing edge",
                _parse_pulse_verification_number,
            )
        readback_phase = _query_pulse_verification(
            session,
            f"{source_prefix}:PHASe?",
            "phase",
            _parse_phase_verification_number,
        )

        if output_state != "off":
            raise WaveformVerificationError(
                f"Pulse readback reported output state {output_state!r}; expected 'off'.",
                backend=context.backend,
                transport=context.transport,
                identity=context.identity,
                output_state=output_state,
            )
        if function not in {"PULS", "PULSE"}:
            raise WaveformVerificationError(
                f"Pulse readback reported function {function!r}; expected PULS or PULSE.",
                backend=context.backend,
                transport=context.transport,
                identity=context.identity,
                output_state="off",
            )
        _verify_pulse_readback(
            "frequency",
            frequency,
            readback_frequency,
            rel_tolerance=0.0,
            abs_tolerance=PULSE_FREQUENCY_ABS_TOLERANCE_HZ,
            context=context,
        )
        _verify_pulse_readback(
            "pulse width",
            pulse_width,
            readback_width,
            rel_tolerance=PULSE_TIMING_REL_TOLERANCE,
            abs_tolerance=PULSE_TIMING_ABS_TOLERANCE_S,
            context=context,
        )
        if edge_time is not None:
            _verify_pulse_readback(
                "BOTH edge",
                edge_time,
                readback_leading,
                rel_tolerance=PULSE_TIMING_REL_TOLERANCE,
                abs_tolerance=PULSE_TIMING_ABS_TOLERANCE_S,
                context=context,
            )
        else:
            _verify_pulse_readback(
                "leading edge",
                leading_edge,
                readback_leading,
                rel_tolerance=PULSE_TIMING_REL_TOLERANCE,
                abs_tolerance=PULSE_TIMING_ABS_TOLERANCE_S,
                context=context,
            )
            _verify_pulse_readback(
                "trailing edge",
                trailing_edge,
                readback_trailing,
                rel_tolerance=PULSE_TIMING_REL_TOLERANCE,
                abs_tolerance=PULSE_TIMING_ABS_TOLERANCE_S,
                context=context,
            )
        _verify_pulse_readback(
            "phase",
            phase,
            readback_phase,
            rel_tolerance=0.0,
            abs_tolerance=0.0,
            context=context,
        )
        for command in channel_advanced:
            write_pulse_command(command, "off")
        _check_trigger_delay_configuration(session, advanced_commands, before_writes=False)
        if other:
            _verify_other_channel_modulation(
                session, context, advanced_commands, selected_channel, carrier_commands=commands
            )
        elif verify_readback:
            _verify_advanced_mode_configuration(
                session,
                context,
                advanced_commands,
                selected_channel=selected_channel,
            )
        if recovering and not other:
            _verify_other_channel_release(session, selected_channel)
        return (
            amplitude,
            offset,
            edge_time,
            normalized_load,
            readback_frequency,
            readback_width,
            readback_leading,
            readback_trailing,
            readback_phase,
            normalized_am,
            normalized_pwm,
            normalized_sum,
            normalized_burst,
        )

    context, readback = _run_on_supported_instrument(
        resource,
        backend,
        operate,
        output_state_after_operation="off",
        resource_manager_factory=resource_manager_factory,
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
        validation_only_feature=_advanced_mode_validation_only_feature(preflight),
    )
    (
        amplitude,
        offset,
        edge_time,
        normalized_load,
        readback_frequency,
        readback_width,
        readback_leading,
        readback_trailing,
        readback_phase,
        normalized_am,
        normalized_pwm,
        normalized_sum,
        normalized_burst,
    ) = readback
    shared_edge = readback_leading if edge_time is not None else None
    return PulseConfigurationResult(
        resource=context.resource,
        backend=context.backend,
        transport=context.transport,
        identity=context.identity,
        frequency_hz=readback_frequency,
        amplitude_vpp=amplitude,
        offset_v=offset,
        pulse_width_s=readback_width,
        edge_time_s=shared_edge,
        load=normalized_load,
        phase_deg=readback_phase,
        leading_edge_s=readback_leading,
        trailing_edge_s=readback_trailing,
        channel=channel,
        am=normalized_am,
        pwm=normalized_pwm,
        burst=normalized_burst,
        sum=normalized_sum,
    )


def dry_run_pulse(
    model: str,
    frequency_hz: object,
    amplitude_vpp: object,
    pulse_width_s: object,
    offset_v: object = 0,
    edge_time_s: object = None,
    load: object = 50,
    phase_deg: object = 0.0,
    leading_edge_s: object = None,
    trailing_edge_s: object = None,
    *,
    channel: int = 1,
    am: AMConfig | None = None,
    pwm: PWMConfig | None = None,
    burst: BurstConfig | None = None,
    sum: SumConfig | None = None,
) -> PulseDryRunResult:
    """Preview a validated Channel 1 pulse configuration without VISA I/O."""

    model_info, capabilities = _require_hardware_free_model(model, "pulse")
    selected_channel = _validate_channel(
        channel, capabilities, model_info.canonical_model
    )
    _validate_modulation_exclusive(am, None, None, None, None, pwm, sum)
    (
        frequency,
        amplitude,
        offset,
        pulse_width,
        edge_time,
        leading_edge,
        trailing_edge,
        normalized_load,
        phase,
        commands,
    ) = _prepare_pulse(
        frequency_hz,
        amplitude_vpp,
        pulse_width_s,
        offset_v,
        edge_time_s,
        load,
        phase_deg,
        leading_edge_s,
        trailing_edge_s,
        capabilities=capabilities,
    )
    normalized_am, am_commands = _prepare_am(
        "pulse",
        am,
        capabilities=capabilities,
    )
    normalized_pwm, pwm_commands = _prepare_pwm(
        frequency,
        pulse_width,
        leading_edge,
        trailing_edge,
        pwm,
        capabilities=capabilities,
    )
    normalized_sum, sum_commands = _prepare_sum(
        "pulse",
        amplitude,
        offset,
        normalized_load,
        sum,
        capabilities=capabilities,
    )
    normalized_burst, burst_commands = _prepare_counted_burst(
        "pulse",
        frequency,
        burst,
        am,
        pwm,
        sum,
        ordinary_phase_deg=phase,
    )
    return PulseDryRunResult(
        model=model_info.canonical_model,
        canonical_model_id=model_info.model_id,
        frequency_hz=frequency,
        amplitude_vpp=amplitude,
        offset_v=offset,
        pulse_width_s=pulse_width,
        edge_time_s=edge_time,
        load=normalized_load,
        phase_deg=phase,
        leading_edge_s=leading_edge,
        trailing_edge_s=trailing_edge,
        commands=_channelize_commands(
            (
                *commands,
                *am_commands,
                *pwm_commands,
                *sum_commands,
                *burst_commands,
            ),
            selected_channel,
        ),
        channel=selected_channel,
        am=normalized_am,
        pwm=normalized_pwm,
        burst=normalized_burst,
        sum=normalized_sum,
    )


def _prepare_pulse(
    frequency_hz: object,
    amplitude_vpp: object,
    pulse_width_s: object,
    offset_v: object,
    edge_time_s: object,
    load: object,
    phase_deg: object,
    leading_edge_s: object,
    trailing_edge_s: object,
    *,
    capabilities: WavegenCapabilities,
) -> tuple[
    float,
    float,
    float,
    float,
    float | None,
    float,
    float,
    str,
    float,
    tuple[str, ...],
]:
    frequency = _normalize_finite_number(
        frequency_hz,
        "frequency",
        waveform="Pulse",
    )
    amplitude = _normalize_finite_number(
        amplitude_vpp,
        "amplitude",
        waveform="Pulse",
    )
    pulse_width = _normalize_finite_number(
        pulse_width_s,
        "width",
        waveform="Pulse",
    )
    offset = _normalize_finite_number(offset_v, "offset", waveform="Pulse")
    edge_time, leading_edge, trailing_edge = _normalize_pulse_edges(
        edge_time_s,
        leading_edge_s,
        trailing_edge_s,
    )
    normalized_load = _normalize_load(load, waveform="Pulse")
    phase = _normalize_phase_deg(phase_deg, waveform="Pulse")

    maximum_frequency = capabilities.max_sine_square_pulse_noise_frequency_hz
    if not 0.000001 <= frequency <= maximum_frequency:
        raise WaveformParameterError(
            "Pulse frequency must be between 0.000001 Hz and "
            f"{_format_scpi_number(maximum_frequency)} Hz."
        )
    _validate_vpp_levels(amplitude, offset, normalized_load, "Pulse")

    period = 1 / frequency
    edge_margin = 0.625 * (leading_edge + trailing_edge)
    minimum_width = max(PULSE_MIN_WIDTH_S, edge_margin)
    maximum_width = period - max(PULSE_MIN_WIDTH_S, edge_margin)
    invalid_width_window = (
        minimum_width > maximum_width
        and not math.isclose(
            minimum_width,
            maximum_width,
            rel_tol=0.0,
            abs_tol=1e-12,
        )
    )
    if invalid_width_window:
        raise WaveformParameterError(
            "Pulse frequency and edge time do not allow a valid pulse width."
        )
    below_minimum = pulse_width < minimum_width and not math.isclose(
        pulse_width,
        minimum_width,
        rel_tol=0.0,
        abs_tol=1e-12,
    )
    above_maximum = pulse_width > maximum_width and not math.isclose(
        pulse_width,
        maximum_width,
        rel_tol=0.0,
        abs_tol=1e-12,
    )
    if below_minimum or above_maximum:
        raise WaveformParameterError(
            "Pulse width must be between "
            f"{_format_scpi_number(minimum_width)} s and "
            f"{_format_scpi_number(maximum_width)} s at "
            f"{_format_scpi_number(frequency)} Hz."
        )

    load_command = "50" if normalized_load == "50" else "INF"
    edge_commands = (
        (
            f"SOURce1:FUNCtion:PULSe:TRANsition:LEADing "
            f"{_format_scpi_number(leading_edge)}",
            f"SOURce1:FUNCtion:PULSe:TRANsition:TRAiling "
            f"{_format_scpi_number(trailing_edge)}",
        )
        if edge_time is None
        else (
            "SOURce1:FUNCtion:PULSe:TRANsition:BOTH "
            f"{_format_scpi_number(edge_time)}",
        )
    )
    commands = (
        "OUTPut1 OFF",
        "SOURce1:AM:STATe OFF",
        "SOURce1:FM:STATe OFF",
        "SOURce1:PM:STATe OFF",
        "SOURce1:FSKey:STATe OFF",
        "SOURce1:BPSK:STATe OFF",
        "SOURce1:PWM:STATe OFF",
        "SOURce1:BURSt:STATe OFF",
        "SOURce1:SUM:STATe OFF",
        "SOURce1:FREQuency:MODE CW",
        f"OUTPut1:LOAD {load_command}",
        "SOURce1:VOLTage:UNIT VPP",
        "SOURce1:FUNCtion:PULSe:HOLD WIDTh",
        "SOURce1:FUNCtion:PULSe:TRANsition:BOTH MINimum",
        "SOURce1:FUNCtion:PULSe:WIDTh MINimum",
        "SOURce1:FUNCtion PULSe",
        f"SOURce1:FREQuency {_format_scpi_number(frequency)}",
        "SOURce1:FUNCtion:PULSe:WIDTh "
        f"{_format_scpi_number(pulse_width)}",
        *edge_commands,
        f"SOURce1:VOLTage {_format_scpi_number(amplitude)}",
        f"SOURce1:VOLTage:OFFSet {_format_scpi_number(offset)}",
        "UNIT:ANGLe DEGree",
        f"SOURce1:PHASe {_format_scpi_number(phase)}",
    )
    return (
        frequency,
        amplitude,
        offset,
        pulse_width,
        edge_time,
        leading_edge,
        trailing_edge,
        normalized_load,
        phase,
        commands,
    )


def configure_dc(
    resource: str,
    voltage_v: object,
    load: object = 50,
    backend: str | None = None,
    *,
    channel: int = 1,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None = None,
) -> DcConfigurationResult:
    """Validate and configure a selected-channel DC voltage while keeping output off."""

    voltage, normalized_load, commands = _prepare_dc(voltage_v, load)
    context = _write_to_supported_instrument(
        resource,
        backend,
        commands,
        output_state_after_writes="off",
        channel=channel,
        independent_channel_guard=True,
        resource_manager_factory=resource_manager_factory,
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
    )
    return DcConfigurationResult(
        resource=context.resource,
        backend=context.backend,
        transport=context.transport,
        identity=context.identity,
        voltage_v=voltage,
        load=normalized_load,
        channel=channel,
    )


def dry_run_dc(
    model: str,
    voltage_v: object,
    load: object = 50,
    *,
    channel: int = 1,
) -> DcDryRunResult:
    """Preview a validated Channel 1 DC configuration without VISA I/O."""

    model_info, capabilities = _require_hardware_free_model(model, "DC")
    selected_channel = _validate_channel(
        channel, capabilities, model_info.canonical_model
    )
    voltage, normalized_load, commands = _prepare_dc(voltage_v, load)
    return DcDryRunResult(
        model=model_info.canonical_model,
        canonical_model_id=model_info.model_id,
        voltage_v=voltage,
        load=normalized_load,
        commands=_channelize_commands(commands, selected_channel),
        channel=selected_channel,
    )


def _prepare_dc(
    voltage_v: object,
    load: object,
) -> tuple[float, str, tuple[str, ...]]:
    voltage = _normalize_finite_number(voltage_v, "voltage", waveform="DC")
    normalized_load = _normalize_load(load, waveform="DC")
    voltage_limit = 5.0 if normalized_load == "50" else 10.0
    if not -voltage_limit <= voltage <= voltage_limit:
        raise WaveformParameterError(
            f"DC voltage for {normalized_load} load must be between "
            f"{-voltage_limit:g} V and {voltage_limit:g} V."
        )

    load_command = "50" if normalized_load == "50" else "INF"
    commands = (
        "OUTPut1 OFF",
        "SOURce1:AM:STATe OFF",
        "SOURce1:FM:STATe OFF",
        "SOURce1:PM:STATe OFF",
        "SOURce1:FSKey:STATe OFF",
        "SOURce1:BPSK:STATe OFF",
        "SOURce1:PWM:STATe OFF",
        "SOURce1:BURSt:STATe OFF",
        "SOURce1:SUM:STATe OFF",
        f"OUTPut1:LOAD {load_command}",
        "SOURce1:FUNCtion DC",
        f"SOURce1:VOLTage:OFFSet {_format_scpi_number(voltage)}",
    )
    return voltage, normalized_load, commands


def configure_noise(
    resource: str,
    amplitude_vpp: object,
    bandwidth_hz: object,
    offset_v: object = 0,
    load: object = 50,
    backend: str | None = None,
    *,
    channel: int = 1,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None = None,
) -> NoiseConfigurationResult:
    """Validate and configure a Channel 1 noise wave while keeping output off."""

    def prepare_configuration(
        capabilities: WavegenCapabilities,
    ) -> tuple[tuple[object, ...], tuple[str, ...]]:
        prepared = _prepare_noise(
            amplitude_vpp,
            bandwidth_hz,
            offset_v,
            load,
            capabilities=capabilities,
        )
        return prepared[:-1], prepared[-1]

    context, prepared = _prepare_and_write_to_supported_instrument(
        resource,
        backend,
        prepare_configuration,
        channel=channel,
        independent_channel_guard=True,
        resource_manager_factory=resource_manager_factory,
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
    )
    amplitude, offset, bandwidth, normalized_load = prepared
    return NoiseConfigurationResult(
        resource=context.resource,
        backend=context.backend,
        transport=context.transport,
        identity=context.identity,
        amplitude_vpp=amplitude,
        offset_v=offset,
        bandwidth_hz=bandwidth,
        load=normalized_load,
        channel=channel,
    )


def dry_run_noise(
    model: str,
    amplitude_vpp: object,
    bandwidth_hz: object,
    offset_v: object = 0,
    load: object = 50,
    *,
    channel: int = 1,
) -> NoiseDryRunResult:
    """Preview a validated Channel 1 noise configuration without VISA I/O."""

    model_info, capabilities = _require_hardware_free_model(model, "noise")
    selected_channel = _validate_channel(
        channel, capabilities, model_info.canonical_model
    )
    (
        amplitude,
        offset,
        bandwidth,
        normalized_load,
        commands,
    ) = _prepare_noise(
        amplitude_vpp,
        bandwidth_hz,
        offset_v,
        load,
        capabilities=capabilities,
    )
    return NoiseDryRunResult(
        model=model_info.canonical_model,
        canonical_model_id=model_info.model_id,
        amplitude_vpp=amplitude,
        offset_v=offset,
        bandwidth_hz=bandwidth,
        load=normalized_load,
        commands=_channelize_commands(commands, selected_channel),
        channel=selected_channel,
    )


def _prepare_noise(
    amplitude_vpp: object,
    bandwidth_hz: object,
    offset_v: object,
    load: object,
    *,
    capabilities: WavegenCapabilities,
) -> tuple[float, float, float, str, tuple[str, ...]]:
    amplitude = _normalize_finite_number(
        amplitude_vpp,
        "amplitude",
        waveform="Noise",
    )
    bandwidth = _normalize_finite_number(
        bandwidth_hz,
        "bandwidth",
        waveform="Noise",
    )
    offset = _normalize_finite_number(offset_v, "offset", waveform="Noise")
    normalized_load = _normalize_load(load, waveform="Noise")

    maximum_bandwidth = capabilities.max_sine_square_pulse_noise_frequency_hz
    if not 0.001 <= bandwidth <= maximum_bandwidth:
        raise WaveformParameterError(
            "Noise bandwidth must be between 0.001 Hz and "
            f"{_format_scpi_number(maximum_bandwidth)} Hz."
        )
    _validate_vpp_levels(amplitude, offset, normalized_load, "Noise")

    load_command = "50" if normalized_load == "50" else "INF"
    commands = (
        "OUTPut1 OFF",
        "SOURce1:AM:STATe OFF",
        "SOURce1:FM:STATe OFF",
        "SOURce1:PM:STATe OFF",
        "SOURce1:FSKey:STATe OFF",
        "SOURce1:BPSK:STATe OFF",
        "SOURce1:PWM:STATe OFF",
        "SOURce1:BURSt:STATe OFF",
        "SOURce1:SUM:STATe OFF",
        f"OUTPut1:LOAD {load_command}",
        "SOURce1:VOLTage:UNIT VPP",
        "SOURce1:FUNCtion NOISe",
        "SOURce1:FUNCtion:NOISe:BANDwidth "
        f"{_format_scpi_number(bandwidth)}",
        f"SOURce1:VOLTage {_format_scpi_number(amplitude)}",
        f"SOURce1:VOLTage:OFFSet {_format_scpi_number(offset)}",
    )
    return (
        amplitude,
        offset,
        bandwidth,
        normalized_load,
        commands,
    )


def configure_prbs(
    resource: str,
    bit_rate_bps: object,
    amplitude_vpp: object,
    pattern: object = "PN7",
    offset_v: object = 0,
    edge_time_s: object = 8.4e-9,
    load: object = 50,
    backend: str | None = None,
    *,
    channel: int = 1,
    verify_readback: bool = False,
    verify_waveform_readback: bool = False,
    burst: BurstConfig | None = None,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None = None,
) -> PrbsConfigurationResult:
    """Validate and configure selected-channel PRBS while keeping output off."""

    (
        bit_rate,
        amplitude,
        normalized_pattern,
        offset,
        edge_time,
        normalized_load,
        commands,
    ) = _prepare_prbs(
        bit_rate_bps,
        amplitude_vpp,
        pattern,
        offset_v,
        edge_time_s,
        load,
    )
    normalized_burst, burst_commands = _prepare_counted_burst(
        "prbs", bit_rate, burst
    )
    context = _write_to_supported_instrument(
        resource,
        backend,
        (*commands, *burst_commands),
        output_state_after_writes="off",
        channel=channel,
        independent_channel_guard=True,
        verify_readback=verify_readback,
        waveform_readback_headers=(
            ("SOURce1:FUNCtion:PRBS:DATA", "SOURce1:FUNCtion:PRBS:TRANsition:BOTH")
            if verify_waveform_readback
            else ()
        ),
        resource_manager_factory=resource_manager_factory,
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
        validation_only_feature=_advanced_mode_validation_only_feature((normalized_burst,)),
    )
    return PrbsConfigurationResult(
        resource=context.resource,
        backend=context.backend,
        transport=context.transport,
        identity=context.identity,
        bit_rate_bps=bit_rate,
        amplitude_vpp=amplitude,
        pattern=normalized_pattern,
        offset_v=offset,
        edge_time_s=edge_time,
        load=normalized_load,
        channel=channel,
        burst=normalized_burst,
    )


def dry_run_prbs(
    model: str,
    bit_rate_bps: object,
    amplitude_vpp: object,
    pattern: object = "PN7",
    offset_v: object = 0,
    edge_time_s: object = 8.4e-9,
    load: object = 50,
    *,
    channel: int = 1,
    burst: BurstConfig | None = None,
) -> PrbsDryRunResult:
    """Preview a validated Channel 1 PRBS configuration without VISA I/O."""

    model_info, capabilities = _require_hardware_free_model(model, "PRBS")
    selected_channel = _validate_channel(
        channel, capabilities, model_info.canonical_model
    )
    (
        bit_rate,
        amplitude,
        normalized_pattern,
        offset,
        edge_time,
        normalized_load,
        commands,
    ) = _prepare_prbs(
        bit_rate_bps,
        amplitude_vpp,
        pattern,
        offset_v,
        edge_time_s,
        load,
    )
    normalized_burst, burst_commands = _prepare_counted_burst(
        "prbs", bit_rate, burst
    )
    return PrbsDryRunResult(
        model=model_info.canonical_model,
        canonical_model_id=model_info.model_id,
        bit_rate_bps=bit_rate,
        amplitude_vpp=amplitude,
        pattern=normalized_pattern,
        offset_v=offset,
        edge_time_s=edge_time,
        load=normalized_load,
        commands=_channelize_commands((*commands, *burst_commands), selected_channel),
        channel=selected_channel,
        burst=normalized_burst,
    )


def _prepare_prbs(
    bit_rate_bps: object,
    amplitude_vpp: object,
    pattern: object,
    offset_v: object,
    edge_time_s: object,
    load: object,
) -> tuple[float, float, str, float, float, str, tuple[str, ...]]:
    bit_rate = _normalize_finite_number(
        bit_rate_bps,
        "bit rate",
        waveform="PRBS",
    )
    amplitude = _normalize_finite_number(
        amplitude_vpp,
        "amplitude",
        waveform="PRBS",
    )
    offset = _normalize_finite_number(offset_v, "offset", waveform="PRBS")
    edge_time = _normalize_finite_number(
        edge_time_s,
        "edge time",
        waveform="PRBS",
    )
    normalized_load = _normalize_load(load, waveform="PRBS")

    if not PRBS_BIT_RATE_RANGE_BPS[0] <= bit_rate <= PRBS_BIT_RATE_RANGE_BPS[1]:
        raise WaveformParameterError(
            "PRBS bit rate must be between 0.001 bit/s and 50000000 bit/s."
        )
    if not isinstance(pattern, str):
        raise WaveformParameterError(
            "PRBS pattern must be PN7, PN9, PN11, PN15, PN20, or PN23."
        )
    normalized_pattern = pattern.strip().upper()
    if normalized_pattern not in PRBS_PATTERNS:
        raise WaveformParameterError(
            "PRBS pattern must be PN7, PN9, PN11, PN15, PN20, or PN23."
        )
    if not EDGE_TIME_RANGE_S[0] <= edge_time <= EDGE_TIME_RANGE_S[1]:
        raise WaveformParameterError(
            "PRBS edge time must be between 8.4e-9 s and 1e-6 s."
        )
    if edge_time > 1 / bit_rate:
        raise WaveformParameterError(
            "PRBS edge time must fit within the selected bit period."
        )
    _validate_vpp_levels(amplitude, offset, normalized_load, "PRBS")

    load_command = "50" if normalized_load == "50" else "INF"
    commands = (
        "OUTPut1 OFF",
        "SOURce1:AM:STATe OFF",
        "SOURce1:FM:STATe OFF",
        "SOURce1:PM:STATe OFF",
        "SOURce1:FSKey:STATe OFF",
        "SOURce1:BPSK:STATe OFF",
        "SOURce1:PWM:STATe OFF",
        "SOURce1:BURSt:STATe OFF",
        "SOURce1:SUM:STATe OFF",
        f"OUTPut1:LOAD {load_command}",
        "SOURce1:VOLTage:UNIT VPP",
        "SOURce1:FUNCtion PRBS",
        f"SOURce1:FUNCtion:PRBS:BRATe {_format_scpi_number(bit_rate)}",
        f"SOURce1:FUNCtion:PRBS:DATA {normalized_pattern}",
        "SOURce1:FUNCtion:PRBS:TRANsition:BOTH "
        f"{_format_scpi_number(edge_time)}",
        f"SOURce1:VOLTage {_format_scpi_number(amplitude)}",
        f"SOURce1:VOLTage:OFFSet {_format_scpi_number(offset)}",
    )
    return (
        bit_rate,
        amplitude,
        normalized_pattern,
        offset,
        edge_time,
        normalized_load,
        commands,
    )


def set_output(
    resource: str,
    state: str,
    backend: str | None = None,
    *,
    channel: int | str = 1,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None = None,
) -> OutputResult | dict[str, object]:
    """Explicitly set a policy-admitted instrument's selected or joint output state."""

    if channel == "all":
        from .dual_channel import run_dual_channel
        if not isinstance(state, str) or state.strip().casefold() not in {"on", "off"}:
            raise WaveformParameterError("Output state must be on or off.")
        return run_dual_channel("output", {"channel": "all", "enabled": state.strip().casefold() == "on"},
                                resource=resource, backend=backend, support_policy_mode=support_policy_mode,
                                expected_model_id=expected_model_id, resource_manager_factory=resource_manager_factory)
    if not isinstance(state, str) or state.strip().casefold() not in {"on", "off"}:
        raise WaveformParameterError("Output state must be on or off.")
    normalized_state = state.strip().casefold()
    context = _write_to_supported_instrument(
        resource,
        backend,
        (f"OUTPut1 {normalized_state.upper()}",),
        channel=channel,
        independent_channel_guard=True,
        output_state_after_writes=normalized_state,
        resource_manager_factory=resource_manager_factory,
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
    )
    return OutputResult(
        resource=context.resource,
        backend=context.backend,
        transport=context.transport,
        identity=context.identity,
        output_state=normalized_state,
        channel=channel,
    )


def send_bus_trigger(
    resource: str,
    backend: str | None = None,
    *,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None = None,
) -> BusTriggerResult:
    """Send one instrument-wide IEEE-488.2 bus trigger without waiting."""

    def write_trigger(
        session: VisaSession,
        _context: IdentificationResult,
    ) -> None:
        session.write("*TRG")

    context, _ = _run_on_supported_instrument(
        resource,
        backend,
        write_trigger,
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
        resource_manager_factory=resource_manager_factory,
    )
    return BusTriggerResult(
        resource=context.resource,
        backend=context.backend,
        transport=context.transport,
        identity=context.identity,
    )


def update_sine_amplitude(
    resource: str,
    amplitude_vpp: object,
    backend: str | None = None,
    *,
    channel: int = 1,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None = None,
) -> dict[str, object]:
    """Update a Vpp sine amplitude with its output on, without changing its range setting."""
    amplitude = _normalize_finite_number(amplitude_vpp, "amplitude")
    if support_policy_mode == SUPPORT_POLICY_MODE_VALIDATION and expected_model_id is None:
        raise WaveformParameterError("Amplitude Ramp live validation requires an exact model.")

    def update(session: VisaSession, context: IdentificationResult) -> dict[str, object]:
        capabilities = _capabilities_for_identity(context.identity)
        selected = _validate_channel(channel, capabilities, context.identity.model)
        _check_independent_channel_guard(session, capabilities, context)
        source = f"SOURce{selected}"
        output = f"OUTPut{selected}"
        try:
            if (
                _parse_status_output(session.query(f"{output}?")) != "on"
                or _parse_status_function(session.query(f"{source}:FUNCtion?")) not in {"SIN", "SINUSOID"}
                or _parse_status_unit(session.query(f"{source}:VOLTage:UNIT?")) != "VPP"
            ):
                raise WaveformVerificationError("Amplitude Ramp requires an enabled sine output in Vpp.")
            load = _normalize_load(_parse_status_load(session.query(f"{output}:LOAD?")))
            offset = _parse_status_number(session.query(f"{source}:VOLTage:OFFSet?"), "offset")
        except WavegenError:
            raise
        except Exception as exc:
            raise StatusQueryError("Could not verify the active sine settings for Amplitude Ramp.") from exc
        _validate_vpp_levels(amplitude, offset, load, "Amplitude Ramp")
        session.write(f"{source}:VOLTage {_format_scpi_number(amplitude)}")
        try:
            actual = _parse_status_number(session.query(f"{source}:VOLTage?"), "amplitude")
            state = _parse_status_output(session.query(f"{output}?"))
        except Exception as exc:
            raise StatusQueryError("Could not verify the Amplitude Ramp update.") from exc
        if state != "on" or not math.isclose(actual, amplitude, rel_tol=1e-5, abs_tol=1e-9):
            raise WaveformVerificationError("Amplitude Ramp readback did not confirm the update with output ON.")
        return {"channel": selected, "amplitude_vpp": amplitude, "output_state": state}

    _, result = _run_on_supported_instrument(
        resource, backend, update,
        resource_manager_factory=resource_manager_factory,
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
        validation_only_feature="Amplitude Ramp",
    )
    return result


_SYNC_OFF = "OUTPut:SYNC OFF"
_SYNC_STATE_QUERY = "OUTPut:SYNC?"
_SYNC_STATE_REPLIES = {"0": "off", "1": "on", "OFF": "off", "ON": "on"}
_SYNC_MODES = {"normal": "NORMal", "carrier": "CARRier"}
_SYNC_POLARITIES = {"normal": "NORMal", "inverted": "INVerted"}
_SYNC_MODE_REPLIES = {"NORM": "normal", "NORMAL": "normal", "CARR": "carrier", "CARRIER": "carrier"}
_SYNC_POLARITY_REPLIES = {"NORM": "normal", "NORMAL": "normal", "INV": "inverted", "INVERTED": "inverted"}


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


def _write_sync(session: VisaSession, command: str) -> None:
    try:
        session.write(command)
    except Exception as exc:
        raise VisaWriteError(f"Could not send {command}.") from exc


def _verify_sync_reply(
    session: VisaSession, query: str, replies: dict[str, str], expected: str
) -> None:
    try:
        response = session.query(query)
        actual = replies[response.strip().upper()]
    except Exception as exc:
        raise WaveformVerificationError(f"Failed to read or interpret {query}.") from exc
    if actual != expected:
        raise WaveformVerificationError(f"{query} returned {actual}; expected {expected}.")


def _set_sync_off(session: VisaSession) -> None:
    _write_sync(session, _SYNC_OFF)
    _verify_sync_reply(session, _SYNC_STATE_QUERY, _SYNC_STATE_REPLIES, "off")


def _sync_off_failure(session: VisaSession) -> str | None:
    try:
        _set_sync_off(session)
    except (WavegenError, KeyboardInterrupt) as error:
        return f"Sync OFF was not confirmed. Sync may remain ON. {error}".strip()
    return None


def _attempt_sync_off(session: VisaSession, error: WavegenError | KeyboardInterrupt) -> bool:
    failure = _sync_off_failure(session)
    if failure:
        if isinstance(error, WavegenError):
            error.attach_cleanup_errors(error.cleanup_errors + (failure,))
        else:
            error.args = (f"{error} {failure}".strip(),)
    return failure is None


def _require_sync_validation(
    support_policy_mode: str, resource_manager_factory: ResourceManagerFactory | None
) -> None:
    if (
        support_policy_mode == SUPPORT_POLICY_MODE_PRODUCT
        and not isinstance(resource_manager_factory, SimulatedResourceManagerFactory)
    ):
        raise ProductLiveFeatureError(
            "Sync configuration and ON are outside Product Live feature scope."
        )


def dry_run_sync(model: str, config: SyncConfig) -> SyncDryRunResult:
    """Plan Sync configuration without opening a VISA session."""

    commands = _sync_configuration_commands(config)
    model_info, capabilities = _require_hardware_free_model(model, "Sync")
    _validate_channel(config.source_channel, capabilities, model_info.canonical_model)
    return SyncDryRunResult(
        model=model_info.canonical_model,
        canonical_model_id=model_info.model_id,
        source_channel=config.source_channel,
        sync_mode=config.mode,
        polarity=config.polarity,
        commands=commands,
    )


def configure_sync(
    resource: str,
    config: SyncConfig,
    backend: str | None = None,
    *,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None = None,
) -> SyncConfigurationResult:
    """Configure the Sync source, mode and polarity with Sync verified OFF."""

    commands = _sync_configuration_commands(config)
    _require_sync_validation(support_policy_mode, resource_manager_factory)
    source = f"CH{config.source_channel}"
    channel_sync = f"OUTPut{config.source_channel}:SYNC"

    def apply(session: VisaSession, context: IdentificationResult) -> None:
        capabilities = _capabilities_for_identity(context.identity)
        _validate_channel(config.source_channel, capabilities, context.identity.model)
        _check_independent_channel_guard(session, capabilities, context)
        try:
            _set_sync_off(session)
            for command in commands[1:]:
                _write_sync(session, command)
            _verify_sync_reply(session, _SYNC_STATE_QUERY, _SYNC_STATE_REPLIES, "off")
            _verify_sync_reply(
                session, "OUTPut:SYNC:SOURce?", {"CH1": "CH1", "CH2": "CH2"}, source
            )
            _verify_sync_reply(session, f"{channel_sync}:MODE?", _SYNC_MODE_REPLIES, config.mode)
            _verify_sync_reply(
                session, f"{channel_sync}:POLarity?", _SYNC_POLARITY_REPLIES, config.polarity
            )
        except (WavegenError, KeyboardInterrupt) as error:
            _attempt_sync_off(session, error)
            raise

    context, _ = _run_on_supported_instrument(
        resource, backend, apply,
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
        resource_manager_factory=resource_manager_factory,
    )
    return SyncConfigurationResult(
        resource=context.resource,
        backend=context.backend,
        transport=context.transport,
        identity=context.identity,
        sync_state="off",
        commands=commands,
        readback_verified=True,
        source_channel=config.source_channel,
        sync_mode=config.mode,
        polarity=config.polarity,
    )


def set_sync_output(
    resource: str,
    state: str,
    backend: str | None = None,
    *,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None = None,
) -> SyncOutputResult:
    """Set and verify the instrument-wide Sync state without changing main outputs."""

    if not isinstance(state, str) or state not in ("on", "off"):
        raise WaveformParameterError("Sync state must be on or off.")
    if state == "on":
        _require_sync_validation(support_policy_mode, resource_manager_factory)
    command = f"OUTPut:SYNC {state.upper()}"

    def apply(session: VisaSession, context: IdentificationResult) -> None:
        if state == "on":
            capabilities = _capabilities_for_identity(context.identity)
            _check_independent_channel_guard(session, capabilities, context)
        try:
            _write_sync(session, command)
            _verify_sync_reply(session, _SYNC_STATE_QUERY, _SYNC_STATE_REPLIES, state)
        except (WavegenError, KeyboardInterrupt) as error:
            _attempt_sync_off(session, error)
            raise

    context, _ = _run_on_supported_instrument(
        resource, backend, apply,
        sync_enabled_after_operation=state == "on",
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
        resource_manager_factory=resource_manager_factory,
    )
    return SyncOutputResult(
        resource=context.resource,
        backend=context.backend,
        transport=context.transport,
        identity=context.identity,
        sync_state=state,
        commands=(command,),
        readback_verified=True,
    )


class FullValidationOutputOnError(WaveformVerificationError):
    """A main output was read back ON at a Full validation reset boundary."""

    def __init__(self, channel: int, *, after_reset: bool) -> None:
        phase = "after" if after_reset else "before"
        super().__init__(
            f"CH{channel} output was ON {phase} Full validation reset.",
            output_state="on",
        )
        self.channel = channel
        self.after_reset = after_reset


def reset_for_live_full_validation(
    resource: str,
    backend: str | None = None,
    *,
    expected_model_id: str,
    resource_manager_factory: ResourceManagerFactory | None = None,
    record_sync_off: Callable[[str, bool], None] | None = None,
) -> None:
    """Reset one explicitly selected instrument and optionally record Sync OFF checks."""

    if not isinstance(expected_model_id, str) or not expected_model_id.strip():
        raise WaveformParameterError("Full validation reset requires an expected model.")

    def reset_and_verify(
        session: VisaSession,
        context: IdentificationResult,
    ) -> None:
        channel_count = _capabilities_for_identity(context.identity).channel_count

        def verify_main_outputs_off(*, after_reset: bool) -> None:
            for channel in range(1, channel_count + 1):
                if _parse_status_output(session.query(f"OUTPut{channel}?")) == "on":
                    raise FullValidationOutputOnError(channel, after_reset=after_reset)

        def verify_sync_off(stage: str) -> None:
            confirmed = False
            try:
                _set_sync_off(session)
                confirmed = True
            finally:
                if record_sync_off is not None:
                    record_sync_off(stage, confirmed)

        verify_main_outputs_off(after_reset=False)
        try:
            verify_sync_off("before_reset")
            session.write("*RST")
            if str(session.query("*OPC?")).strip() != "1":
                raise WaveformVerificationError("Full validation reset did not complete.")
            verify_sync_off("after_reset")
        except (Exception, KeyboardInterrupt) as exc:
            if isinstance(exc, (WavegenError, KeyboardInterrupt)):
                error = exc
            else:
                error = WaveformVerificationError("Failed to complete the Full validation reset.")
            confirmed = _attempt_sync_off(session, error)
            if record_sync_off is not None:
                record_sync_off("failure_cleanup", confirmed)
            if error is exc:
                raise
            raise error from exc
        verify_main_outputs_off(after_reset=True)

    _run_on_supported_instrument(
        resource,
        backend,
        reset_and_verify,
        support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
        expected_model_id=expected_model_id,
        resource_manager_factory=resource_manager_factory,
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
    if isinstance(value, bool):
        raise WaveformParameterError("Output load must be high-z or between 1 and 10000.")
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            raise WaveformParameterError("Output load must be high-z or between 1 and 10000.")
        if stripped.casefold() == "high-z":
            return "high-z"
        try:
            numeric = float(stripped)
        except (TypeError, ValueError, OverflowError) as exc:
            raise WaveformParameterError(
                "Output load must be high-z or between 1 and 10000."
            ) from exc
        if not math.isfinite(numeric):
            raise WaveformParameterError(
                "Output load must be high-z or between 1 and 10000."
            )
        if not 1 <= numeric <= 10000:
            raise WaveformParameterError("Output load must be between 1 and 10000.")
        return _format_scpi_number(numeric)
    if isinstance(value, (int, float)):
        numeric = float(value)
        if not math.isfinite(numeric):
            raise WaveformParameterError(
                "Output load must be high-z or between 1 and 10000."
            )
        if not 1 <= numeric <= 10000:
            raise WaveformParameterError("Output load must be between 1 and 10000.")
        return _format_scpi_number(numeric)
    raise WaveformParameterError("Output load must be high-z or between 1 and 10000.")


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
    if has_load and normalized_limits_enabled is True and not (has_low and has_high):
        raise WaveformParameterError(
            "Output load and voltage limits cannot be enabled without a complete low/high pair."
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


def configure_output(
    resource: str,
    config: OutputConfig,
    backend: str | None = None,
    *,
    channel: int = 1,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None = None,
) -> OutputConfigurationResult:
    """Validate and configure selected-channel output load/polarity/limits/autorange."""

    def prepare_configuration(
        capabilities: WavegenCapabilities,
    ) -> tuple[tuple[object, ...], tuple[str, ...]]:
        values = _prepare_output(config)
        return values[:-1], values[-1]

    context, prepared = _prepare_and_write_to_supported_instrument(
        resource,
        backend,
        prepare_configuration,
        channel=channel,
        independent_channel_guard=True,
        resource_manager_factory=resource_manager_factory,
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
    )
    (
        load,
        polarity,
        low,
        high,
        limits_enabled,
        autorange_enabled,
    ) = prepared
    return OutputConfigurationResult(
        resource=context.resource,
        backend=context.backend,
        transport=context.transport,
        identity=context.identity,
        channel=channel,
        output_state="off",
        load=load,
        polarity=polarity,
        voltage_limit_low=low,
        voltage_limit_high=high,
        voltage_limits_enabled=limits_enabled,
        autorange_enabled=autorange_enabled,
        commands=_channelize_commands(_prepare_output(config)[-1], channel),
    )


def dry_run_output(
    model: str,
    config: OutputConfig,
    *,
    channel: int = 1,
) -> OutputDryRunResult:
    """Preview selected-channel output configuration without VISA I/O."""

    model_info, capabilities = _require_hardware_free_model(model, "output")
    selected_channel = _validate_channel(
        channel, capabilities, model_info.canonical_model
    )
    load, polarity, low, high, limits_enabled, autorange, commands = _prepare_output(config)
    return OutputDryRunResult(
        model=model_info.canonical_model,
        canonical_model_id=model_info.model_id,
        channel=selected_channel,
        output_state="off",
        executed=False,
        commands=_channelize_commands(commands, selected_channel),
        load=load,
        polarity=polarity,
        voltage_limit_low=low,
        voltage_limit_high=high,
        voltage_limits_enabled=limits_enabled,
        autorange_enabled=autorange,
    )


def _validate_vpp_levels(
    amplitude: float,
    offset: float,
    load: str,
    waveform: str,
) -> None:
    amplitude_min, amplitude_max, voltage_limit = VPP_LEVEL_LIMITS_BY_LOAD[
        "50" if load == "50" else "high-z"
    ]
    if not amplitude_min <= amplitude <= amplitude_max:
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


def _query_pulse_verification(
    session: VisaSession,
    command: str,
    field: str,
    parser: Callable[[object], object],
) -> object:
    try:
        response = session.query(command)
    except Exception as exc:
        raise WaveformVerificationError(
            f"Pulse verification query {command} failed or timed out.",
            output_state="off",
        ) from exc
    try:
        return parser(response)
    except Exception as exc:
        raise WaveformVerificationError(
            f"Malformed Pulse verification response for {field}.",
            output_state="off",
        ) from exc


def _validate_pulse_edge_maximum(
    requested: float,
    maximum: float,
    label: str,
    context: IdentificationResult,
) -> None:
    if requested <= maximum or math.isclose(
        requested,
        maximum,
        rel_tol=PULSE_TIMING_REL_TOLERANCE,
        abs_tol=PULSE_TIMING_ABS_TOLERANCE_S,
    ):
        return
    raise WaveformVerificationError(
        f"Requested {label} edge time "
        f"{_format_scpi_number(requested)} s exceeds instrument maximum "
        f"{_format_scpi_number(maximum)} s.",
        backend=context.backend,
        transport=context.transport,
        identity=context.identity,
        output_state="off",
    )


def _parse_pulse_verification_number(response: object) -> float:
    if not isinstance(response, str) or not response.strip():
        raise ValueError("response must be a non-empty string")
    try:
        value = float(response.strip())
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("response must be numeric") from exc
    if not math.isfinite(value) or value <= 0:
        raise ValueError("response must be a finite positive number")
    return value


def _parse_phase_verification_number(response: object) -> float:
    if not isinstance(response, str) or not response.strip():
        raise ValueError("response must be a non-empty string")
    try:
        value = float(response.strip())
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("response must be numeric") from exc
    if not math.isfinite(value):
        raise ValueError("response must be a finite number")
    return value


def _verify_pulse_readback(
    field: str,
    requested: float,
    actual: float,
    *,
    rel_tolerance: float,
    abs_tolerance: float,
    context: IdentificationResult,
) -> None:
    if math.isclose(
        requested,
        actual,
        rel_tol=rel_tolerance,
        abs_tol=abs_tolerance,
    ):
        return
    raise WaveformVerificationError(
        f"Pulse readback mismatch for {field}: requested "
        f"{_format_scpi_number(requested)}, actual {_format_scpi_number(actual)}.",
        backend=context.backend,
        transport=context.transport,
        identity=context.identity,
        output_state="off",
    )


def _run_on_supported_instrument(
    resource: str,
    backend: str | None,
    operation: Callable[[VisaSession, IdentificationResult], object],
    *,
    output_state_after_operation: str | None = None,
    sync_enabled_after_operation: bool = False,
    resource_manager_factory: ResourceManagerFactory | None,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    validation_only_feature: str | None = None,
) -> tuple[IdentificationResult, object]:
    factory = resource_manager_factory or create_resource_manager
    live_feature_error = None
    if validation_only_feature is not None and support_policy_mode != SUPPORT_POLICY_MODE_VALIDATION:
        live_feature_error = ProductLiveFeatureError(
            f"{validation_only_feature} is outside Product Live feature scope."
        )
        if not isinstance(factory, SimulatedResourceManagerFactory):
            raise live_feature_error

    backend_selection = normalize_backend(backend)
    resource_name = normalize_resource(resource)
    try:
        transport = classify_transport(resource_name)
    except WavegenError as exc:
        raise exc.attach_context(backend=backend_selection.name)
    validate_backend_transport(backend_selection, transport)

    try:
        manager = factory(backend_selection.pyvisa_library)
    except Exception as exc:
        raise ResourceManagerError(
            "Could not create the requested VISA ResourceManager.",
            backend=backend_selection.name,
            transport=transport,
        ) from exc

    # A simulator factory qualifies only when it returns a simulator manager.
    if live_feature_error is not None and not isinstance(manager, SimulatedResourceManager):
        live_feature_error.attach_context(backend=backend_selection.name, transport=transport)
        raise live_feature_error.attach_cleanup_errors(_close_resource_manager(manager))

    session: VisaSession | None = None
    identity: InstrumentIdentity | None = None
    context: IdentificationResult | None = None
    operation_result: object | None = None
    operation_completed = False
    primary_error: WavegenError | None = None
    primary_cause: Exception | None = None
    try:
        try:
            session = manager.open_resource(resource_name)
            session.timeout = DEFAULT_TIMEOUT_MS
        except Exception as exc:
            primary_error = ResourceOpenError(
                "Could not open the explicit VISA resource.",
                backend=backend_selection.name,
                transport=transport,
            )
            primary_cause = exc
        else:
            try:
                raw_idn = session.query(IDN_QUERY)
            except Exception as exc:
                primary_error = IdnQueryError(
                    "The instrument identification query failed or timed out.",
                    backend=backend_selection.name,
                    transport=transport,
                )
                primary_cause = exc
            else:
                try:
                    identity = _resolve_runtime_identity(
                        raw_idn,
                        manager=manager,
                        factory=factory,
                        support_policy_mode=support_policy_mode,
                        expected_model_id=expected_model_id,
                    )
                except WavegenError as exc:
                    primary_error = exc.attach_context(
                        backend=backend_selection.name,
                        transport=transport,
                    )
                else:
                    context = IdentificationResult(
                        resource=resource_name,
                        backend=backend_selection.name,
                        transport=transport,
                        identity=identity,
                    )
                    try:
                        observer = _runtime_identity_observer.get()
                        if observer is not None:
                            observer(identity)
                        operation_result = operation(session, context)
                        operation_completed = True
                    except WavegenError as exc:
                        primary_error = exc.attach_context(
                            backend=backend_selection.name,
                            transport=transport,
                            identity=identity,
                        )
                    except Exception as exc:
                        primary_error = VisaWriteError(
                            "Could not apply the requested instrument control write.",
                            backend=backend_selection.name,
                            transport=transport,
                            identity=identity,
                        )
                        primary_cause = exc
    finally:
        recover_sync_off = sync_enabled_after_operation and operation_completed
        try:
            cleanup_errors = _close_visa_resources(
                session,
                manager,
                backend=backend_selection.name,
                transport=transport,
                recover_sync_off=recover_sync_off,
            )
        except KeyboardInterrupt as error:
            if recover_sync_off and session is not None:
                _attempt_sync_off(session, error)
            raise

    if primary_error is not None:
        primary_error.attach_cleanup_errors(primary_error.cleanup_errors + cleanup_errors)
        if primary_cause is not None:
            raise primary_error from primary_cause
        raise primary_error
    if cleanup_errors:
        if output_state_after_operation == "on":
            message = (
                "The selected output ON command was sent, but VISA cleanup failed; "
                "selected output may remain on: "
                + "; ".join(cleanup_errors)
                + "."
            )
        else:
            message = "VISA cleanup failed: " + "; ".join(cleanup_errors) + "."
        raise VisaCleanupError(
            message,
            backend=backend_selection.name,
            transport=transport,
            identity=identity,
            output_state=output_state_after_operation,
        )
    if context is None or not operation_completed:  # pragma: no cover - defensive invariant
        raise RuntimeError("instrument control completed without an identity or error")
    return context, operation_result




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
    value = _parse_status_number(_readback_query(session, command), command)
    # SCPI special numeric replies are not ordinary settings. Load and
    # infinite Burst count have their own explicit sentinel handling.
    if (
        abs(value) >= 9.9e37
        or (minimum is not None and value < minimum)
        or (maximum is not None and value > maximum)
    ):
        raise StatusQueryError(f"Settings query {command} returned an invalid number.")
    return value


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


_BASIC_READBACK_FUNCTIONS = {
    "SIN": "SIN", "SINUSOID": "SIN", "SQU": "SQU", "SQUARE": "SQU",
    "RAMP": "RAMP", "TRI": "TRI", "TRIANGLE": "TRI",
    "PULS": "PULS", "PULSE": "PULS", "DC": "DC",
    "NOIS": "NOIS", "NOISE": "NOIS", "PRBS": "PRBS",
}


def query_waveform_settings(
    resource: str,
    backend: str | None = None,
    *,
    channel: int = 1,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None = None,
) -> WaveformSettingsResult:
    """Read the active basic waveform without altering instrument state or units."""

    def operation(session: VisaSession, context: IdentificationResult):
        selected = _validate_channel(
            channel, _capabilities_for_identity(context.identity), context.identity.model
        )
        source = f"SOURce{selected}"
        output = f"OUTPut{selected}"
        function = _readback_choice(session, source + ":FUNCtion?", _BASIC_READBACK_FUNCTIONS)
        settings: dict[str, object] = {
            "output_state": _readback_choice(session, output + "?", _SYNC_STATE_REPLIES),
            "load": _parse_status_load(_readback_query(session, output + ":LOAD?")),
            "offset_v": _readback_number(session, source + ":VOLTage:OFFSet?"),
        }
        if function == "DC":
            settings["voltage_v"] = settings["offset_v"]
        else:
            unit = _parse_status_unit(_readback_query(session, source + ":VOLTage:UNIT?"))
            settings.update(
                amplitude_unit=unit,
                amplitude=_readback_number(
                    session, source + ":VOLTage?",
                    minimum=None if unit == "DBM" else 0.0,
                    maximum=None if unit == "DBM" else 20.0,
                ),
                high_level_v=_readback_number(session, source + ":VOLTage:HIGH?"),
                low_level_v=_readback_number(session, source + ":VOLTage:LOW?"),
            )
            if settings["high_level_v"] < settings["low_level_v"]:
                raise StatusQueryError("Waveform high level is below low level.")
        if function in {"SIN", "SQU", "RAMP", "TRI", "PULS"}:
            maximum_frequency = (
                RAMP_TRIANGLE_MAX_FREQUENCY_HZ if function in {"RAMP", "TRI"}
                else _capabilities_for_identity(context.identity).max_sine_square_pulse_noise_frequency_hz
            )
            settings["frequency_hz"] = _readback_number(
                session, source + ":FREQuency?",
                minimum=FREQUENCY_LIST_MIN_FREQUENCY_HZ, maximum=maximum_frequency,
            )
            settings["phase_deg"], settings["phase_unit"] = _readback_phase(
                session, source + ":PHASe?"
            )
        if function == "SQU":
            settings["duty_cycle_percent"] = _readback_number(
                session, source + ":FUNCtion:SQUare:DCYCle?",
                minimum=SQUARE_DUTY_RANGE_PERCENT[0], maximum=SQUARE_DUTY_RANGE_PERCENT[1],
            )
        elif function == "RAMP":
            settings["symmetry_percent"] = _readback_number(
                session, source + ":FUNCtion:RAMP:SYMMetry?",
                minimum=RAMP_SYMMETRY_RANGE_PERCENT[0], maximum=RAMP_SYMMETRY_RANGE_PERCENT[1],
            )
        elif function == "PULS":
            for field, suffix in (
                ("pulse_width_s", "WIDTh"),
                ("leading_edge_s", "TRANsition:LEADing"),
                ("trailing_edge_s", "TRANsition:TRAiling"),
            ):
                settings[field] = _readback_number(
                    session, source + ":FUNCtion:PULSe:" + suffix + "?",
                    minimum=PULSE_MIN_WIDTH_S if field == "pulse_width_s" else EDGE_TIME_RANGE_S[0],
                    maximum=None if field == "pulse_width_s" else EDGE_TIME_RANGE_S[1],
                )
        elif function == "NOIS":
            settings["bandwidth_hz"] = _readback_number(
                session, source + ":FUNCtion:NOISe:BANDwidth?", minimum=0.001,
                maximum=_capabilities_for_identity(context.identity).max_sine_square_pulse_noise_frequency_hz,
            )
        elif function == "PRBS":
            settings["bit_rate_bps"] = _readback_number(
                session, source + ":FUNCtion:PRBS:BRATe?",
                minimum=PRBS_BIT_RATE_RANGE_BPS[0], maximum=PRBS_BIT_RATE_RANGE_BPS[1],
            )
            settings["pattern"] = _readback_choice(session, source + ":FUNCtion:PRBS:DATA?", {
                pattern: pattern for pattern in PRBS_PATTERNS
            })
            settings["edge_time_s"] = _readback_number(
                session, source + ":FUNCtion:PRBS:TRANsition:BOTH?",
                minimum=EDGE_TIME_RANGE_S[0], maximum=EDGE_TIME_RANGE_S[1],
            )
        return selected, function, settings

    context, (selected, function, settings) = _run_on_supported_instrument(
        resource, backend, operation,
        resource_manager_factory=resource_manager_factory,
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
        validation_only_feature="Waveform settings readback",
    )
    return WaveformSettingsResult(
        context.resource, context.backend, context.transport, context.identity,
        selected, function, settings,
    )


def query_output_settings(
    resource: str,
    backend: str | None = None,
    *,
    channel: int = 1,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None = None,
) -> OutputSettingsResult:
    """Read selected-channel output settings, including disabled limits."""

    def operation(session: VisaSession, context: IdentificationResult):
        selected = _validate_channel(
            channel, _capabilities_for_identity(context.identity), context.identity.model
        )
        source = f"SOURce{selected}:VOLTage"
        output = f"OUTPut{selected}"
        settings = {
            "output_state": _readback_choice(session, output + "?", _SYNC_STATE_REPLIES),
            "load": _parse_status_load(_readback_query(session, output + ":LOAD?")),
            "polarity": _readback_choice(session, output + ":POLarity?", _SYNC_POLARITY_REPLIES),
            "voltage_limit_low": _readback_number(session, source + ":LIMit:LOW?"),
            "voltage_limit_high": _readback_number(session, source + ":LIMit:HIGH?"),
            "voltage_limits_enabled": _readback_choice(
                session, source + ":LIMit:STATe?", _SYNC_STATE_REPLIES
            ) == "on",
            "autorange_enabled": _readback_choice(
                session, source + ":RANGe:AUTO?", _SYNC_STATE_REPLIES
            ) == "on",
        }
        gap = settings["voltage_limit_high"] - settings["voltage_limit_low"]
        if gap < 0.001 and not math.isclose(gap, 0.001, rel_tol=0.0, abs_tol=1e-12):
            raise StatusQueryError("Output voltage limit high must be at least 0.001 V above low.")
        return selected, settings

    context, (selected, settings) = _run_on_supported_instrument(
        resource, backend, operation,
        resource_manager_factory=resource_manager_factory,
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
        validation_only_feature="Output settings readback",
    )
    return OutputSettingsResult(
        context.resource, context.backend, context.transport, context.identity, selected, settings
    )


def query_sync_settings(
    resource: str,
    backend: str | None = None,
    *,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None = None,
) -> SyncSettingsResult:
    """Read Sync state and its actual source-channel settings without writes."""

    def operation(session: VisaSession, context: IdentificationResult):
        source = _readback_choice(
            session, "OUTPut:SYNC:SOURce?", {"CH1": "1", "CH2": "2"}
        )
        selected = _validate_channel(
            int(source), _capabilities_for_identity(context.identity), context.identity.model
        )
        prefix = f"OUTPut{selected}:SYNC"
        settings = {
            "sync_state": _readback_choice(session, _SYNC_STATE_QUERY, _SYNC_STATE_REPLIES),
            "sync_mode": _readback_choice(
                session, prefix + ":MODE?", {**_SYNC_MODE_REPLIES, "MARK": "marker", "MARKER": "marker"}
            ),
            "polarity": _readback_choice(session, prefix + ":POLarity?", _SYNC_POLARITY_REPLIES),
        }
        return selected, settings

    context, (selected, settings) = _run_on_supported_instrument(
        resource, backend, operation,
        resource_manager_factory=resource_manager_factory,
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
        validation_only_feature="Sync settings readback",
    )
    return SyncSettingsResult(
        context.resource, context.backend, context.transport, context.identity, selected, settings
    )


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
    session: VisaSession, context: IdentificationResult, channel: int,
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
    ) -> float:
        try:
            value = float(raw(header))
        except ValueError as exc:
            raise StatusQueryError(
                f"Advanced Mode query {header}? returned an invalid number.",
                backend=context.backend,
                transport=context.transport,
                identity=context.identity,
            ) from exc
        if not math.isfinite(value):
            raise StatusQueryError(
                f"Advanced Mode query {header}? returned a non-finite number.",
                backend=context.backend,
                transport=context.transport,
                identity=context.identity,
            )
        if (
            abs(value) >= 9.9e37
            or (minimum is not None and value < minimum)
            or (maximum is not None and value > maximum)
        ):
            raise StatusQueryError(
                f"Advanced Mode query {header}? returned an invalid number.",
                backend=context.backend, transport=context.transport, identity=context.identity,
            )
        return value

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
                    prefix + active + ":INTernal:RATE"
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
                count = _parse_status_number(count_reply, "Burst cycle count")
                if count == 9.9e37:
                    fields["count"] = "infinite"
                elif BURST_MIN_COUNT <= count <= BURST_MAX_COUNT and count.is_integer():
                    fields["count"] = int(count)
                else:
                    raise StatusQueryError("Advanced Mode Burst cycle count is invalid.")
            trigger = choice(
                f"TRIGger{selected}:SOURce",
                frozenset({"IMMEDIATE", "BUS", "TIMER", "EXTERNAL"}),
            )
            fields["trigger_source"] = trigger
            fields["trigger_delay_s"] = number(f"TRIGger{selected}:DELay")
            if trigger == "immediate":
                fields["period_s"] = number(prefix + "BURSt:INTernal:PERiod")
            elif trigger == "timer":
                fields["trigger_timer_s"] = number(f"TRIGger{selected}:TIMer")
            elif trigger == "external":
                fields["trigger_slope"] = choice(
                    f"TRIGger{selected}:SLOPe",
                    frozenset({"POSITIVE", "NEGATIVE"}),
                )
        return selected, "BURST", fields

    if active == "SWEEP":
        fields["start_frequency_hz"] = number(prefix + "FREQuency:STARt")
        fields["stop_frequency_hz"] = number(prefix + "FREQuency:STOP")
        fields["spacing"] = choice(
            prefix + "SWEep:SPACing",
            frozenset({"LINEAR", "LOGARITHMIC"}),
        )
        fields["sweep_time_s"] = number(prefix + "SWEep:TIME")
        fields["hold_time_s"] = number(prefix + "SWEep:HTIMe")
        fields["return_time_s"] = number(prefix + "SWEep:RTIMe")
        fields["trigger_delay_s"] = number(f"TRIGger{selected}:DELay")
    elif active == "LIST":
        response = raw(prefix + "LIST:FREQuency")
        try:
            values = [float(part.strip()) for part in response.split(",")]
        except ValueError as exc:
            raise StatusQueryError(
                "Advanced Mode LIST frequencies are invalid.",
                backend=context.backend,
                transport=context.transport,
                identity=context.identity,
            ) from exc
        if not values or not all(math.isfinite(x) and 0 < x < 9.9e37 for x in values):
            raise StatusQueryError(
                "Advanced Mode LIST frequencies are invalid.",
                backend=context.backend,
                transport=context.transport,
                identity=context.identity,
            )
        fields["frequencies_hz"] = values
        fields["dwell_s"] = number(prefix + "LIST:DWELl")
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
    if trigger == "timer":
        fields["trigger_timer_s"] = number(f"TRIGger{selected}:TIMer")
    elif trigger == "external":
        fields["trigger_slope"] = choice(
            f"TRIGger{selected}:SLOPe",
            frozenset({"POSITIVE", "NEGATIVE"}),
        )
    return selected, active, fields


def query_advanced_mode(
    resource: str,
    backend: str | None = None,
    *,
    channel: int = 1,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None = None,
) -> AdvancedModeReadbackResult:
    """Read the active mode without sending any state-changing SCPI."""

    def operation(
        session: VisaSession, context: IdentificationResult
    ) -> tuple[int, str, dict[str, object]]:
        return _read_advanced_mode_session(session, context, channel)

    context, values = _run_on_supported_instrument(
        resource,
        backend,
        operation,
        resource_manager_factory=resource_manager_factory,
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
    )
    selected, mode, settings = values
    return AdvancedModeReadbackResult(
        resource=context.resource,
        backend=context.backend,
        transport=context.transport,
        identity=context.identity,
        channel=selected,
        advanced_mode=mode,
        settings=settings,
    )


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


def _configuration_readback_matches(header: str, expected: str, response: str) -> bool:
    actual = response.strip()
    if not actual:
        return False
    if header.endswith(":LIST:FREQuency"):
        try:
            expected_points = tuple(float(item.strip()) for item in expected.split(","))
            actual_points = tuple(float(item.strip()) for item in actual.split(","))
        except (ValueError, OverflowError):
            return False
        return (
            len(expected_points) == len(actual_points)
            and all(
                math.isfinite(value)
                and math.isclose(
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
        actual_number = float(actual)
    except (ValueError, OverflowError):
        return False
    if not math.isfinite(actual_number):
        return False
    # Burst cycle count is discrete; a one-cycle difference must not pass.
    if header.endswith((":BURSt:NCYCles", ":COUNt")):
        return expected_number == actual_number
    if header.startswith("TRIGger") and header.endswith(":DELay"):
        return math.isclose(expected_number, actual_number, rel_tol=0.0, abs_tol=1e-9)
    return math.isclose(
        expected_number, actual_number, rel_tol=1e-4, abs_tol=1e-12
    )


def _verify_advanced_mode_configuration(
    session: VisaSession,
    context: IdentificationResult,
    commands: tuple[str, ...],
    *,
    selected_channel: int,
) -> None:
    """Independently compare active mode settings without changing output state."""

    fields = _advanced_mode_readback_fields(commands, channel=1)
    _verify_configuration_readback(
        session, context,
        dict(zip(_channelize_commands(tuple(fields), selected_channel), fields.values())),
        label="Advanced Mode",
    )


def _verify_waveform_configuration(
    session: VisaSession,
    context: IdentificationResult,
    commands: tuple[str, ...],
    headers: tuple[str, ...],
    selected_channel: int,
) -> None:
    settings = {
        header: value
        for header, _, value in (command.partition(" ") for command in commands)
    }
    channel_headers = _channelize_commands(headers, selected_channel)
    fields = {
        channel_header: settings[header]
        for header, channel_header in zip(headers, channel_headers, strict=True)
    }
    _verify_configuration_readback(session, context, fields, label="Waveform setting")


def _verify_configuration_readback(
    session: VisaSession, context: IdentificationResult, fields: dict[str, str], *, label: str
) -> None:
    for header, expected in fields.items():
        query = f"{header}?"
        try:
            actual = session.query(query)
        except Exception as exc:
            raise WaveformVerificationError(
                f"{label} readback failed for {query}: query error or timeout.",
                backend=context.backend,
                transport=context.transport,
                identity=context.identity,
                output_state="off",
            ) from exc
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
                output_state="off",
            )


def _check_trigger_delay_configuration(
    session: VisaSession, commands: tuple[str, ...], *, before_writes: bool
) -> None:
    if not any(command.startswith("TRIGger1:DELay ") for command in commands):
        return
    stage = "before" if before_writes else "after"
    output_state = None if before_writes else "off"
    try:
        entry = _parse_error_queue_entry(session.query(SYSTEM_ERROR_QUERY))
    except ErrorQueueQueryError as exc:
        raise exc.attach_context(output_state=output_state)
    except Exception as exc:
        raise ErrorQueueQueryError(
            f"{SYSTEM_ERROR_QUERY} failed {stage} configuration with Trigger Delay.",
            output_state=output_state,
        ) from exc
    if entry.code != ERROR_QUEUE_NO_ERROR_CODE:
        if before_writes:
            raise VisaWriteError(
                "Configuration with Trigger Delay stopped before any writes due to a "
                f"pre-existing instrument error ({entry.code}): {entry.message}"
            )
        raise VisaWriteError(
            f"Instrument error reported after configuration with Trigger Delay ({entry.code}): "
            f"{entry.message}",
            output_state=output_state,
        )


def _write_to_supported_instrument(
    resource: str,
    backend: str | None,
    commands: tuple[str, ...],
    *,
    output_state_after_writes: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    channel: int = 1,
    independent_channel_guard: bool = False,
    verify_readback: bool = False,
    waveform_readback_headers: tuple[str, ...] = (),
    validation_only_feature: str | None = None,
) -> IdentificationResult:
    def write_commands(
        session: VisaSession,
        context: IdentificationResult,
    ) -> None:
        capabilities = _capabilities_for_identity(context.identity)
        selected_channel = _validate_channel(
            channel,
            capabilities,
            context.identity.model,
        )
        if independent_channel_guard:
            _check_independent_channel_guard(
                session, capabilities, context,
                check_cross_dependencies=commands != ("OUTPut1 OFF",),
            )
        if verify_readback:
            _advanced_mode_readback_fields(commands)
        _check_trigger_delay_configuration(session, commands, before_writes=True)
        for command in _channelize_commands(commands, selected_channel):
            session.write(command)
        _check_trigger_delay_configuration(session, commands, before_writes=False)
        if verify_readback:
            _verify_advanced_mode_configuration(
                session, context, commands, selected_channel=selected_channel
            )
        if waveform_readback_headers:
            _verify_waveform_configuration(
                session, context, commands, waveform_readback_headers, selected_channel
            )

    context, _ = _run_on_supported_instrument(
        resource,
        backend,
        write_commands,
        output_state_after_operation=output_state_after_writes,
        resource_manager_factory=resource_manager_factory,
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
        validation_only_feature=validation_only_feature,
    )
    return context


def _other_channel_pm_source_frequency(session, context, source, *, frequency_hz=None):
    """Use the source's configured frequency range, not just a nominal carrier."""
    from .dual_channel import _function_name, _numeric, _query

    def positive(value):
        if not math.isfinite(value) or value <= 0:
            raise WaveformVerificationError("Invalid other-channel PM source frequency readback.")
        return value

    prefix = f"SOURce{source}:"
    waveform = _function_name(_query(session, prefix + "FUNCtion?"))
    if waveform == "dc":
        return 0.0
    if waveform == "noise":
        return positive(_numeric(session, prefix + "FUNCtion:NOISe:BANDwidth?"))
    if waveform == "prbs":
        return positive(_numeric(session, prefix + "FUNCtion:PRBS:BRATe?"))
    if waveform == "arbitrary":
        return positive(_numeric(session, prefix + "FUNCtion:ARBitrary:FREQuency?"))
    frequency = positive(
        _numeric(session, prefix + "FREQuency?") if frequency_hz is None else frequency_hz
    )
    _, mode, settings = _read_advanced_mode_session(session, context, source)
    if mode == "SWEEP":
        return max(positive(settings["start_frequency_hz"]), positive(settings["stop_frequency_hz"]))
    if mode == "LIST":
        return max(positive(value) for value in settings["frequencies_hz"])
    if settings.get("source") == "external" or mode in {"PM", "BPSK"}:
        raise WaveformParameterError("Cannot confirm the other-channel PM source frequency range.")
    if mode == "FM":
        return positive(frequency + positive(settings["deviation_hz"]))
    if mode == "FSK":
        return max(frequency, positive(settings["hop_frequency_hz"]))
    if mode == "SUM":
        frequency = max(frequency, positive(settings.get("internal_frequency_hz", frequency)))
    return frequency


def _verify_other_channel_pm_frequency(session, context, channel, *, carrier_hz=None):
    from .dual_channel import _numeric

    frequency = _numeric(session, f"SOURce{channel}:FREQuency?") if carrier_hz is None else carrier_hz
    mod_frequency = _other_channel_pm_source_frequency(session, context, 3-channel)
    if frequency <= 20 * mod_frequency:
        raise WaveformParameterError("PM carrier frequency must be greater than 20 times the source frequency.")


def _guard_other_channel_configuration(operation):
    def run(session, context):
        from .dual_channel import _joint_configuration_cleanup

        with _joint_configuration_cleanup(session, (1, 2)) as mark_joint_write:
            return operation(session, context, mark_joint_write)
    return run


def _verify_other_channel_release(session, channel):
    from .dual_channel import _active_other_source

    if _active_other_source(session, channel):
        raise WaveformVerificationError("Other-channel modulation was not released.")


def _other_channel_modulation_precheck(session, commands, channel, context):
    """Check a requested cross-channel source before any configuration write."""
    sources = [(cmd.split(":")[1], cmd[-1]) for cmd in commands
               if cmd.endswith((":SOURce CH1", ":SOURce CH2"))]
    if not sources:
        return False
    from .dual_channel import _require_off, _active_other_source, _query, _check_levels
    _require_off(session, (1, 2))
    if len(sources) != 1 or int(sources[0][1]) != 3-channel:
        raise WaveformParameterError("Invalid other-channel modulation source.")
    mode, source = sources[0]
    source = int(source)
    if _active_other_source(session, source):
        raise WaveformParameterError("Circular other-channel modulation is not allowed.")
    source_function = _query(session, f"SOURce{source}:FUNCtion?")
    if source_function not in {"SIN", "SINUSOID", "SQU", "SQUARE", "RAMP", "TRI", "TRIANGLE",
                               "PULS", "PULSE", "DC", "NOIS", "NOISE", "PRBS", "ARB"}:
        raise WaveformVerificationError("Unknown modulation source waveform.")
    settings = dict(cmd.split(" ", 1) for cmd in commands if " " in cmd)
    prefix = f"SOURce{channel}:"
    if mode == "PM":
        _verify_other_channel_pm_frequency(
            session, context, channel, carrier_hz=float(settings[prefix + "FREQuency"])
        )
    if mode in {"AM", "SUM"}:
        amp = float(settings[prefix + "VOLTage"])
        offset = float(settings[prefix + "VOLTage:OFFSet"])
        fraction = float(settings[prefix + ("AM:DEPTh" if mode == "AM" else "SUM:AMPLitude")]) / 100
        effective = amp * (fraction if settings.get(prefix + "AM:DSSC") == "ON" else 1 + fraction)
        load = settings[f"OUTPut{channel}:LOAD"]
        _check_levels(session, channel, offset-effective/2, offset+effective/2,
                      load="high-z" if load == "INF" else load)
    return True


def _verify_other_channel_modulation(
    session, context, commands, selected_channel, *, carrier_commands=None
):
    from .dual_channel import (
        _check_levels, _check_other_channel_frequency, _equal, _error_free,
        _function_name, _query, _require_off, _signal_levels,
    )

    _error_free(session)
    _verify_advanced_mode_configuration(session, context, commands, selected_channel=selected_channel)
    _require_off(session, (1, 2))
    # A successful modulation readback is not sufficient if a carrier write
    # was ignored or clipped. Pulse already checks timing before enabling its
    # advanced mode; use its separate, channelized carrier plan here too.
    if carrier_commands is None:
        carrier_commands = _channelize_commands(commands, selected_channel)
    settings = dict(command.split(" ", 1) for command in carrier_commands if " " in command)
    prefix = f"SOURce{selected_channel}:"
    function = prefix + "FUNCtion"
    _equal(_function_name(_query(session, function + "?")),
           _function_name(settings[function].upper()), "Other-channel carrier function")
    load = f"OUTPut{selected_channel}:LOAD"
    expected_load = "high-z" if settings[load] == "INF" else _format_scpi_number(float(settings[load]))
    _equal(_parse_status_load(_query(session, load + "?")), expected_load, "Other-channel carrier load")
    fields = {
        prefix + suffix: settings[prefix + suffix]
        for suffix in ("FREQuency", "VOLTage:UNIT", "VOLTage", "VOLTage:OFFSet",
                       "PHASe", "FUNCtion:SQUare:DCYCle", "FUNCtion:RAMP:SYMMetry",
                       "FUNCtion:PULSe:WIDTh")
        if prefix + suffix in settings
    }
    _verify_configuration_readback(session, context, fields, label="Other-channel carrier")
    _check_other_channel_frequency(session, context, selected_channel)
    _check_levels(session, selected_channel, *_signal_levels(session, selected_channel))


def _prepare_and_write_to_supported_instrument(
    resource: str,
    backend: str | None,
    prepare_configuration: Callable[
        [WavegenCapabilities],
        tuple[tuple[object, ...], tuple[str, ...]],
    ],
    *,
    resource_manager_factory: ResourceManagerFactory | None,
    support_policy_mode: str,
    expected_model_id: str | None,
    channel: int = 1,
    independent_channel_guard: bool = False,
    verify_readback: bool = False,
    waveform_readback_headers: tuple[str, ...] = (),
    validation_only_feature: str | None = None,
) -> tuple[IdentificationResult, tuple[object, ...]]:
    preflight = prepare_configuration(
        _preflight_capabilities_for_configuration(resource_manager_factory)
    )
    if verify_readback:
        _advanced_mode_readback_fields(preflight[1])

    @_guard_other_channel_configuration
    def prepare_and_write(
        session: VisaSession,
        context: IdentificationResult,
        mark_joint_write,
    ) -> tuple[object, ...]:
        capabilities = _capabilities_for_identity(context.identity)
        selected_channel = _validate_channel(
            channel,
            capabilities,
            context.identity.model,
        )
        recovering = False
        if independent_channel_guard:
            recover = selected_channel if (
                support_policy_mode == SUPPORT_POLICY_MODE_VALIDATION
                or isinstance(resource_manager_factory, SimulatedResourceManagerFactory)
            ) and any(cmd == "SOURce1:AM:STATe OFF" for cmd in preflight[1]) else None
            recovering = _check_independent_channel_guard(
                session, capabilities, context, recover_modulation_receiver=recover
            )
        values, commands = prepare_configuration(capabilities)
        channel_commands = _channelize_commands(commands, selected_channel)
        other = _other_channel_modulation_precheck(session, channel_commands, selected_channel, context)
        _check_trigger_delay_configuration(session, commands, before_writes=True)
        if other or recovering:
            mark_joint_write()
        for command in channel_commands:
            session.write(command)
        _check_trigger_delay_configuration(session, commands, before_writes=False)
        if other:
            _verify_other_channel_modulation(session, context, commands, selected_channel)
        elif verify_readback:
            _verify_advanced_mode_configuration(
                session, context, commands, selected_channel=selected_channel
            )
        if waveform_readback_headers:
            _verify_waveform_configuration(
                session, context, commands, waveform_readback_headers, selected_channel
            )
        if recovering and not other:
            _verify_other_channel_release(session, selected_channel)
        return values

    context, values = _run_on_supported_instrument(
        resource,
        backend,
        prepare_and_write,
        output_state_after_operation="off",
        resource_manager_factory=resource_manager_factory,
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
        validation_only_feature=(
            validation_only_feature or _advanced_mode_validation_only_feature(preflight[0])
        ),
    )
    if not isinstance(values, tuple):  # pragma: no cover - defensive invariant
        raise RuntimeError("configuration completed without prepared values")
    return context, values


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


def read_error_queue(
    resource: str,
    backend: str | None = None,
    *,
    max_reads: int = DEFAULT_ERROR_QUEUE_MAX_READS,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None = None,
) -> ErrorQueueResult:
    """Drain the SYSTem:ERRor? queue of one policy-admitted instrument."""

    normalized_max_reads = _normalize_error_queue_max_reads(max_reads)
    backend_selection = normalize_backend(backend)
    resource_name = normalize_resource(resource)
    try:
        transport = classify_transport(resource_name)
    except WavegenError as exc:
        raise exc.attach_context(backend=backend_selection.name)
    validate_backend_transport(backend_selection, transport)

    factory = resource_manager_factory or create_resource_manager
    try:
        manager = factory(backend_selection.pyvisa_library)
    except Exception as exc:
        raise ResourceManagerError(
            "Could not create the requested VISA ResourceManager.",
            backend=backend_selection.name,
            transport=transport,
        ) from exc

    session: VisaSession | None = None
    identity: InstrumentIdentity | None = None
    result: ErrorQueueResult | None = None
    primary_error: WavegenError | None = None
    primary_cause: Exception | None = None
    current_command = "status"
    try:
        try:
            session = manager.open_resource(resource_name)
            session.timeout = DEFAULT_TIMEOUT_MS
        except Exception as exc:
            primary_error = ResourceOpenError(
                "Could not open the explicit VISA resource.",
                backend=backend_selection.name,
                transport=transport,
            )
            primary_cause = exc
        else:
            try:
                raw_idn = session.query(IDN_QUERY)
            except Exception as exc:
                primary_error = IdnQueryError(
                    "The instrument identification query failed or timed out.",
                    backend=backend_selection.name,
                    transport=transport,
                )
                primary_cause = exc
            else:
                try:
                    identity = _resolve_runtime_identity(
                        raw_idn,
                        manager=manager,
                        factory=factory,
                        support_policy_mode=support_policy_mode,
                        expected_model_id=expected_model_id,
                    )
                except WavegenError as exc:
                    primary_error = exc.attach_context(
                        backend=backend_selection.name,
                        transport=transport,
                    )
                else:
                    errors: list[SystemErrorEntry] = []
                    read_count = 0
                    empty_confirmed = False
                    limit_reached = False
                    try:
                        for _ in range(normalized_max_reads):
                            current_command = SYSTEM_ERROR_QUERY
                            raw_response = session.query(current_command)
                            read_count += 1
                            entry = _parse_error_queue_entry(raw_response)
                            if entry.code == ERROR_QUEUE_NO_ERROR_CODE:
                                empty_confirmed = True
                                break
                            errors.append(entry)
                        else:
                            limit_reached = True
                    except ErrorQueueQueryError as exc:
                        primary_error = exc.attach_context(
                            backend=backend_selection.name,
                            transport=transport,
                            identity=identity,
                        )
                    except Exception as exc:
                        primary_error = ErrorQueueQueryError(
                            f"SYSTem:ERRor? query {current_command} failed or timed out.",
                            backend=backend_selection.name,
                            transport=transport,
                            identity=identity,
                        )
                        primary_cause = exc
                    if primary_error is None:
                        result = ErrorQueueResult(
                            resource=resource_name,
                            backend=backend_selection.name,
                            transport=transport,
                            identity=identity,
                            errors=tuple(errors),
                            read_count=read_count,
                            max_reads=normalized_max_reads,
                            empty_confirmed=empty_confirmed,
                            limit_reached=limit_reached,
                        )
    finally:
        cleanup_errors = _close_visa_resources(
            session,
            manager,
            backend=backend_selection.name,
            transport=transport,
        )

    if primary_error is not None:
        primary_error.attach_cleanup_errors(cleanup_errors)
        if primary_cause is not None:
            raise primary_error from primary_cause
        raise primary_error
    if cleanup_errors:
        raise VisaCleanupError(
            "VISA cleanup failed: " + "; ".join(cleanup_errors) + ".",
            backend=backend_selection.name,
            transport=transport,
            identity=identity,
        )
    if result is None:  # pragma: no cover - defensive invariant
        raise RuntimeError("error queue query completed without a result or error")
    return result


def _close_visa_resources(
    session: VisaSession | None,
    manager: VisaResourceManager,
    *,
    backend: str,
    transport: str,
    close_manager: bool = True,
    recover_sync_off: bool = False,
) -> tuple[str, ...]:
    errors: list[str] = []
    sync_recovery: str | None = None
    if session is not None:
        if (
            backend == SYSTEM_BACKEND
            and transport == USB_TRANSPORT
            and not isinstance(manager, SimulatedResourceManager)
        ):
            try:
                session.control_ren(RENLineOperation.address_gtl)
            except Exception:
                errors.append("return to local failed")
                if recover_sync_off:
                    sync_recovery = _sync_off_failure(session) or "Sync OFF was confirmed"
        try:
            session.close()
        except Exception:
            errors.append("session close failed")
            if recover_sync_off and sync_recovery is None:
                sync_recovery = _sync_off_failure(session) or "Sync OFF was confirmed"
    if close_manager:
        errors.extend(_close_resource_manager(manager))
    if errors and recover_sync_off:
        errors.append(sync_recovery or "Sync OFF was not confirmed. Sync may remain ON")
    return tuple(errors)


def _close_resource_manager(manager: VisaResourceManager) -> tuple[str, ...]:
    try:
        manager.close()
    except Exception:
        return ("ResourceManager close failed",)
    return ()
