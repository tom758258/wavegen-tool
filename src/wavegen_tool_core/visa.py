"""Safe VISA lifecycles for explicit live resource access."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from contextlib import contextmanager
from contextvars import ContextVar
import csv
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation as InvalidOperation
from fractions import Fraction
from io import StringIO
import math
from time import monotonic
from typing import Protocol

from pyvisa.constants import RENLineOperation

# Re-export the extracted helpers and limits for existing imports from visa.
from wavegen_tool_core import _readback
from wavegen_tool_core._limits import (
    EDGE_TIME_RANGE_S,
    FREQUENCY_LIST_MAX_DWELL_S as FREQUENCY_LIST_MAX_DWELL_S,
    FREQUENCY_LIST_MAX_POINTS as FREQUENCY_LIST_MAX_POINTS,
    FREQUENCY_LIST_MIN_DWELL_S as FREQUENCY_LIST_MIN_DWELL_S,
    FREQUENCY_LIST_MIN_FREQUENCY_HZ,
    FREQUENCY_LIST_MIN_POINTS as FREQUENCY_LIST_MIN_POINTS,
    PHASE_MAX_ABS_DEG as PHASE_MAX_ABS_DEG,
    PRBS_BIT_RATE_RANGE_BPS,
    PRBS_PATTERNS,
    PULSE_MIN_WIDTH_S,
    RAMP_SYMMETRY_RANGE_PERCENT,
    RAMP_TRIANGLE_MAX_FREQUENCY_HZ,
    SINE_SWEEP_HOLD_RETURN_MAX_TIME_S as SINE_SWEEP_HOLD_RETURN_MAX_TIME_S,
    SINE_SWEEP_LINEAR_MAX_TIME_S as SINE_SWEEP_LINEAR_MAX_TIME_S,
    SINE_SWEEP_LOGARITHMIC_MAX_TIME_S as SINE_SWEEP_LOGARITHMIC_MAX_TIME_S,
    SINE_SWEEP_MIN_TIME_S as SINE_SWEEP_MIN_TIME_S,
    SQUARE_DUTY_RANGE_PERCENT,
    TRIGGER_DELAY_MAX_S as TRIGGER_DELAY_MAX_S,
    TRIGGER_DELAY_STEP_NS as TRIGGER_DELAY_STEP_NS,
    TRIGGER_MAX_TIMER_S as TRIGGER_MAX_TIMER_S,
    TRIGGER_MIN_TIMER_S as TRIGGER_MIN_TIMER_S,
    VPP_LEVEL_LIMITS_BY_LOAD as VPP_LEVEL_LIMITS_BY_LOAD,
)
from wavegen_tool_core._modulation_shapes import MODULATION_SHAPES, MODULATION_SHAPE_SCPI
from wavegen_tool_core._readback import (
    _ADVANCED_MODULATION_PREFIXES,
    _MODULATION_SHAPE_READBACK,
    _READBACK_ENUM_ALIASES as _READBACK_ENUM_ALIASES,
    _advanced_mode_readback_fields,
    _canonical_readback_enum,
    _configuration_readback_matches,
    _parse_phase_verification_number,
    _parse_pulse_verification_number,
    _parse_status_decimal,
    _parse_status_function,
    _parse_status_load,
    _parse_status_number,
    _parse_status_output,
    _parse_status_text as _parse_status_text,
    _parse_status_unit,
    _read_main_output_state,
    _readback_choice,
    _readback_number,
    _readback_phase,
    _readback_query,
)
from wavegen_tool_core._sweep import (
    _build_list_sweep_commands as _build_list_sweep_commands,
    _build_sweep_tail as _build_sweep_tail,
    _build_trigger_commands,
    _maximum_sweep_time,
    _normalize_frequency_list,
    _normalize_list_dwell as _normalize_list_dwell,
    _normalize_sine_sweep_spacing as _normalize_sine_sweep_spacing,
    _normalize_sweep_spacing as _normalize_sweep_spacing,
    _normalize_trigger_source,
    _prepare_list_trigger as _prepare_list_trigger,
    _prepare_ramp_list_sweep,
    _prepare_ramp_sweep,
    _prepare_sine_list_sweep,
    _prepare_sine_sweep,
    _prepare_square_list_sweep,
    _prepare_square_sweep,
    _prepare_sweep_timing as _prepare_sweep_timing,
    _prepare_sweep_trigger as _prepare_sweep_trigger,
    _prepare_triangle_list_sweep,
    _prepare_triangle_sweep,
    _prepare_trigger,
    _trigger_delay_commands,
)
from wavegen_tool_core._validation import (
    _channelize_commands,
    _command_fraction,
    _format_scpi_number,
    _normalize_burst_start_phase,
    _normalize_finite_number,
    _normalize_load,
    _normalize_output_bool,
    _normalize_output_load,
    _normalize_output_polarity,
    _normalize_phase_deg as _normalize_phase_deg,
    _normalize_pulse_edges as _normalize_pulse_edges,
    _normalize_trigger_delay,
    _validate_pulse_edge_range as _validate_pulse_edge_range,
    _validate_vpp_levels,
    resolve_voltage_inputs as resolve_voltage_inputs,
)
from wavegen_tool_core._waveforms import (
    _prepare_dc,
    _prepare_noise,
    _prepare_prbs,
    _prepare_pulse,
    _prepare_ramp,
    _prepare_sine,
    _prepare_square,
    _prepare_triangle,
)
from wavegen_tool_core.backends import (
    PYVISA_PY_BACKEND,
    SYSTEM_BACKEND,
    VisaBackend,
    normalize_backend,
    validate_backend_transport,
    validate_product_live_model_backend,
)
from wavegen_tool_core.capabilities import (
    WavegenCapabilities,
    capabilities_for_model_id,
)
from wavegen_tool_core.errors import (
    ErrorQueueQueryError,
    IdnQueryError,
    MalformedIdnError,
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
BURST_MIN_COUNT = 1
BURST_MAX_COUNT = 100_000_000
BURST_MIN_PERIOD_S = 1e-6
BURST_MAX_PERIOD_S = 8000.0
# Deliberately follows the SCPI Programming Reference BURSt subsystem (page 225),
# rather than the 126 uHz value elsewhere in Operating Information, to fail closed.
BURST_MIN_CARRIER_RATE_HZ = 0.002001
BURST_MAX_SINE_SQUARE_FREQUENCY_HZ = 6_000_000.0
BURST_PERIOD_MARGIN_S = 1e-6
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
            internal_reason="independent_frequency",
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
            internal_reason="independent_voltage",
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
                internal_reason="independent_tracking",
                backend=context.backend,
                transport=context.transport,
                identity=context.identity,
            )


    if check_cross_dependencies:
        return _check_cross_channel_dependencies(session, recover_modulation_receiver)
    return False


def _check_cross_channel_dependencies(session, recover_modulation_receiver=None):
    # A normal independent write must never change a dependent output on the
    # other connector. Only explicit receiver reconfiguration may remove an
    # existing other-channel modulation route with both outputs OFF.
    from .dual_channel import _query, _state, _require_off
    recovering = False
    for ch in (1, 2):
        combine = _query(session, f"SOURce{ch}:COMBine:FEED?")
        if combine != "NONE":
            raise WaveformVerificationError(
                "Independent channel operation rejected: combine is active or unknown.",
                internal_reason="independent_combine",
            )
        for mode in ("AM", "FM", "PM", "PWM", "SUM"):
            prefix = f"SOURce{ch}:{mode}"
            if not _state(session, prefix + ":STATe?"):
                continue
            source = _query(session, prefix + ":SOURce?")
            if source not in {"INT", "INTERNAL", "EXT", "EXTERNAL", f"CH{3-ch}"}:
                raise WaveformVerificationError(
                    "Independent channel operation rejected: unknown modulation source.",
                    internal_reason="independent_modulation",
                )
            if source == f"CH{3-ch}":
                if recover_modulation_receiver != ch:
                    raise WaveformVerificationError(
                        "Independent channel operation rejected: other-channel modulation is active.",
                        internal_reason="independent_modulation",
                    )
                _require_off(session, (1, 2))
                recovering = True
    return recovering


_PHASE_READBACK_HEADERS = ("SOURce1:PHASe",)

PULSE_TIMING_REL_TOLERANCE = 0.0
PULSE_TIMING_ABS_TOLERANCE_S = 100e-12
PULSE_FREQUENCY_ABS_TOLERANCE_HZ = 1e-6
DEFAULT_TIMEOUT_MS = 5000
LIVE_VERIFY_TIMEOUT_MS = 1000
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


# Resolve deferred readback annotations without importing visa from _readback.
_readback.VisaSession = VisaSession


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


_main_output_observer: ContextVar[Callable[[InstrumentIdentity, int, str | None], None] | None] = (
    ContextVar("main_output_observer", default=None)
)
_main_output_identity: ContextVar[InstrumentIdentity | None] = ContextVar(
    "main_output_identity", default=None,
)


@contextmanager
def observe_main_outputs(observer: Callable[[InstrumentIdentity, int, str | None], None]):
    """Observe reads independently of the workflow's write-target identity hook."""
    token = _main_output_observer.set(observer)
    try:
        yield
    finally:
        _main_output_observer.reset(token)


@contextmanager
def _observed_session(identity: InstrumentIdentity):
    token = _main_output_identity.set(identity)
    try:
        observer = _runtime_identity_observer.get()
        if observer is not None:
            try:
                observer(identity)
            except Exception:
                # An observer failure is not an instrument failure.
                pass
        yield
    finally:
        _main_output_identity.reset(token)


def _record_main_output(
    channel: int, state: str | None, *, identity: InstrumentIdentity | None = None,
) -> None:
    observer = _main_output_observer.get()
    if identity is None:
        identity = _main_output_identity.get()
    if observer is not None and identity is not None:
        try:
            observer(identity, channel, state)
        except Exception:
            # Like workflow progress, observation cannot interrupt instrument control.
            pass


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
    """Select the normalized PyVISA wrapper explicitly, without fallback."""

    import pyvisa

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
    primary_error: ResourceDiscoveryError | KeyboardInterrupt | None = None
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
    except KeyboardInterrupt as exc:
        primary_error = exc
        raise
    finally:
        cleanup_errors = _close_resource_manager(
            manager, primary_error=primary_error, prior_errors=session_cleanup_errors,
        )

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
    cleanup_errors: tuple[str, ...] = ()

    for resource in resources:
        try:
            transport = detect_resource_transport(resource)
        except UnsupportedTransportError:
            continue
        if not _is_live_discovery_candidate(backend_selection, transport):
            continue

        session: VisaSession | None = None
        interrupted = None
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
        except KeyboardInterrupt as exc:
            interrupted = exc
            raise
        finally:
            cleanup_errors = _close_visa_resources(
                session,
                manager,
                backend=backend_selection.name,
                transport=transport,
                close_manager=False,
                primary_error=interrupted,
                prior_errors=cleanup_errors,
            )

    return tuple(live_resources), cleanup_errors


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
    primary_error: WavegenError | KeyboardInterrupt | None = None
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
                        backend_selection=backend_selection,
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
    except KeyboardInterrupt as exc:
        primary_error = exc
        raise
    finally:
        cleanup_errors = _close_visa_resources(
            session,
            manager,
            backend=backend_selection.name,
            transport=transport,
            primary_error=primary_error,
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
    primary_error: WavegenError | KeyboardInterrupt | None = None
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
                        backend_selection=backend_selection,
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
                        output_query = f"OUTPut{selected_channel}?"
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
                        finally:
                            # Status reads output first, in its own session. Preserve
                            # partial evidence without changing validation order below.
                            if _main_output_observer.get() is not None:
                                try:
                                    state = _parse_status_output(responses.get(output_query))
                                except StatusQueryError:
                                    state = None
                                _record_main_output(selected_channel, state, identity=identity)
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
                                load_query = f"OUTPut{selected_channel}:LOAD?"
                                frequency_hz = (
                                    _parse_status_number(
                                        responses[frequency_query],
                                        "frequency",
                                        minimum=FREQUENCY_LIST_MIN_FREQUENCY_HZ,
                                        maximum=_maximum_waveform_frequency(function, capabilities),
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
                                        minimum=None if amplitude_unit == "DBM" else 0.0,
                                        maximum=None if amplitude_unit == "DBM" else 20.0,
                                    )
                                    if amplitude_query in responses
                                    else None
                                )
                                bandwidth_hz = (
                                    _parse_status_number(
                                        responses[bandwidth_query],
                                        "noise bandwidth", minimum=0.001,
                                        maximum=capabilities.max_sine_square_pulse_noise_frequency_hz,
                                    )
                                    if bandwidth_query in responses
                                    else None
                                )
                                bit_rate_bps = (
                                    _parse_status_number(
                                        responses[bit_rate_query],
                                        "PRBS bit rate", minimum=PRBS_BIT_RATE_RANGE_BPS[0],
                                        maximum=PRBS_BIT_RATE_RANGE_BPS[1],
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
                                        "sample rate", minimum=1e-6,
                                        maximum=capabilities.max_arbitrary_sample_rate_hz,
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
    except KeyboardInterrupt as exc:
        primary_error = exc
        raise
    finally:
        cleanup_errors = _close_visa_resources(
            session,
            manager,
            backend=backend_selection.name,
            transport=transport,
            primary_error=primary_error,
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

    trigger_source = _normalize_trigger_source(
        trigger_source, waveform="Sine sweep", allow_external=True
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

    trigger_source = _normalize_trigger_source(
        trigger_source, waveform="Square sweep", allow_external=True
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

    trigger_source = _normalize_trigger_source(
        trigger_source, waveform="Ramp sweep", allow_external=True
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
        channel=channel,
        independent_channel_guard=True,
        verify_readback=verify_readback,
        waveform_readback_headers=(
            ("SOURce1:FUNCtion:RAMP:SYMMetry",) if verify_waveform_readback else ()
        ),
        resource_manager_factory=resource_manager_factory,
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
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

    trigger_source = _normalize_trigger_source(
        trigger_source, waveform="Triangle sweep", allow_external=True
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
        channel=channel,
        independent_channel_guard=True,
        verify_readback=verify_readback,
        resource_manager_factory=resource_manager_factory,
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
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
        return float(Fraction(str(self.sweep.dwell_s)) * len(self.sweep.frequencies_hz))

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
            reply = session.query(_OPERATION_CONDITION_QUERY).strip()
            digits = reply[1:] if reply.startswith(("+", "-")) else reply
            if not digits.isascii() or not digits.isdecimal():
                raise ValueError("Invalid operation condition register.")
            condition = int(reply)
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
        saved_count = _parse_status_decimal(session.query(f"{count}?"), "trigger count")
        saved_delay = _parse_status_number(session.query(f"{delay}?"), "trigger delay")
        if (
            not 1 <= saved_count <= 1_000_000 or saved_count != saved_count.to_integral_value()
            or not 0 <= saved_delay <= TRIGGER_DELAY_MAX_S
        ):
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
            # A later cleanup confirmation must not replace missing or contrary readback evidence.
            if output_off and primary_error is not None and not isinstance(
                primary_error, WaveformVerificationError
            ):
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
    backend_selection: VisaBackend,
    support_policy_mode: str,
    expected_model_id: str | None,
) -> InstrumentIdentity:
    """Resolve the detected identity and admit it for the selected backend.

    This is the single live-admission authority: every identify, status,
    readback, error-queue and control entry point resolves identity here
    before any control write. The detected model, not an expected or planned
    model, decides model/backend admission. A genuine simulator session is
    exempt from the Product Live model/backend restriction.
    """

    parsed_identity = parse_idn(raw_idn)
    simulated = isinstance(factory, SimulatedResourceManagerFactory) and isinstance(
        manager, SimulatedResourceManager
    )
    if not simulated:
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
    if not simulated:
        try:
            validate_product_live_model_backend(
                backend_selection,
                identity.canonical_model_id or "",
                support_policy_mode=support_policy_mode,
            )
        except WavegenError as exc:
            raise exc.attach_context(identity=identity) from None
    return identity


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
    carrier_rate_hz: float | Fraction,
    config: BurstConfig | None,
    *modulations: object,
    ordinary_phase_deg: float | None = None,
    readback: bool = False,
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
    if trigger_source in {"immediate", "timer"}:
        # Existing rates and times are exact readbacks. Only new settings
        # are subject to the precision of the outgoing command.
        minimum_rate = _command_fraction(BURST_MIN_CARRIER_RATE_HZ) if readback else BURST_MIN_CARRIER_RATE_HZ
        if carrier_rate_hz < minimum_rate:
            raise WaveformParameterError(
                "Burst carrier frequency or PRBS bit rate must be at least 0.002001 Hz."
            )
        rate = carrier_rate_hz if readback else _command_fraction(carrier_rate_hz)
        minimum_period = config.count / rate + _command_fraction(BURST_PERIOD_MARGIN_S)
    if (
        carrier in {"sine", "square"}
        and carrier_rate_hz > BURST_MAX_SINE_SQUARE_FREQUENCY_HZ
    ):
        raise WaveformParameterError(
            "Burst Sine and Square carrier frequency must not exceed 6000000 Hz."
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
        duration = config.period_s if readback else _command_fraction(period)
        if duration < minimum_period:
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
        )
        duration = config.trigger_timer_s if readback else _command_fraction(trigger_timer)
        if duration < minimum_period:
            raise WaveformParameterError("Burst trigger timer is too short for the configured operation.")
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
            (*_PHASE_READBACK_HEADERS, "SOURce1:FUNCtion:SQUare:DCYCle")
            if verify_waveform_readback else ()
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

    # Validate parameters before any VISA I/O.
    prepare_configuration(_preflight_capabilities_for_configuration(resource_manager_factory))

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
        recovering = _check_independent_channel_guard(
            session, capabilities, context, recover_modulation_receiver=selected_channel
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
        # An OFF write alone does not confirm the output state.
        for command in commands[:18]:
            write_pulse_command(command, None)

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
            write_pulse_command(commands[18], None)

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
            write_pulse_command(command, None)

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
            output_state=output_state,
        )
        readback_frequency = _query_pulse_verification(
            session,
            f"{source_prefix}:FREQuency?",
            "frequency",
            _parse_pulse_verification_number,
            output_state=output_state,
        )
        readback_width = _query_pulse_verification(
            session,
            f"{source_prefix}:FUNCtion:PULSe:WIDTh?",
            "pulse width",
            _parse_pulse_verification_number,
            output_state=output_state,
        )
        if edge_time is not None:
            readback_edge = _query_pulse_verification(
                session,
                f"{source_prefix}:FUNCtion:PULSe:TRANsition?",
                "BOTH edge",
                _parse_pulse_verification_number,
                output_state=output_state,
            )
            readback_leading = readback_edge
            readback_trailing = readback_edge
        else:
            readback_leading = _query_pulse_verification(
                session,
                f"{source_prefix}:FUNCtion:PULSe:TRANsition:LEADing?",
                "leading edge",
                _parse_pulse_verification_number,
                output_state=output_state,
            )
            readback_trailing = _query_pulse_verification(
                session,
                f"{source_prefix}:FUNCtion:PULSe:TRANsition:TRAiling?",
                "trailing edge",
                _parse_pulse_verification_number,
                output_state=output_state,
            )
        readback_phase = _query_pulse_verification(
            session,
            f"{source_prefix}:PHASe?",
            "phase",
            _parse_phase_verification_number,
            output_state=output_state,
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
        _check_trigger_delay_configuration(
            session, advanced_commands, before_writes=False, output_state=output_state,
        )
        if other:
            _verify_other_channel_modulation(
                session, context, advanced_commands, selected_channel, carrier_commands=commands
            )
        elif verify_readback:
            _verify_advanced_mode_configuration(
                session,
                context,
                advanced_commands,
                selected_channel=selected_channel, output_state=output_state,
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
        # Keep the possible ON warning on teardown failure. OFF was not read back.
        output_state_after_writes="on" if normalized_state == "on" else None,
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
                _read_main_output_state(session, selected) != "on"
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
            state = _read_main_output_state(session, selected)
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


def _reset_and_wait(session: VisaSession) -> None:
    """Reset the selected device and require completion within its VISA timeout."""
    session.write("*RST")
    if str(session.query("*OPC?")).strip() != "1":
        raise WaveformVerificationError("Instrument reset did not complete.")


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
    )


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
) -> tuple[IdentificationResult, object]:
    factory = resource_manager_factory or create_resource_manager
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

    session: VisaSession | None = None
    identity: InstrumentIdentity | None = None
    context: IdentificationResult | None = None
    operation_result: object | None = None
    operation_completed = False
    primary_error: WavegenError | KeyboardInterrupt | None = None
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
                        backend_selection=backend_selection,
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
                        with _observed_session(identity):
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
    except KeyboardInterrupt as exc:
        primary_error = exc
        raise
    finally:
        cleanup_errors = _close_visa_resources(
            session,
            manager,
            backend=backend_selection.name,
            transport=transport,
            recover_sync_off=sync_enabled_after_operation and operation_completed,
            primary_error=primary_error,
            output_state=output_state_after_operation if operation_completed else None,
        )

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


def _maximum_waveform_frequency(function: str, capabilities: WavegenCapabilities) -> float:
    if function in {"RAMP", "TRI", "TRIANGLE"}:
        return RAMP_TRIANGLE_MAX_FREQUENCY_HZ
    return capabilities.max_sine_square_pulse_noise_frequency_hz


def _readback_main_output(session: VisaSession, channel: int) -> str:
    _record_main_output(channel, None)
    state = _readback_choice(session, f"OUTPut{channel}?", _SYNC_STATE_REPLIES)
    _record_main_output(channel, state)
    return state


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
            "output_state": _readback_main_output(session, selected),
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
            maximum_frequency = _maximum_waveform_frequency(
                function, _capabilities_for_identity(context.identity)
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
            "output_state": _readback_main_output(session, selected),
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
    ) -> float:
        return _parse_status_number(raw(header), header + "?", minimum=minimum, maximum=maximum)

    def timing(header: str, *, minimum: float, maximum: float) -> float | Fraction:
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
                count = _parse_status_decimal(count_reply, "Burst cycle count", allow_infinity=True)
                if count == _readback._SCPI_INFINITY:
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
            fields["trigger_delay_s"] = timing(
                f"TRIGger{selected}:DELay", minimum=0, maximum=TRIGGER_DELAY_MAX_S,
            )
            if trigger == "immediate":
                fields["period_s"] = timing(
                    prefix + "BURSt:INTernal:PERiod", minimum=BURST_MIN_PERIOD_S, maximum=BURST_MAX_PERIOD_S,
                )
            elif trigger == "timer":
                fields["trigger_timer_s"] = timing(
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
        fields["sweep_time_s"] = timing(
            prefix + "SWEep:TIME", minimum=SINE_SWEEP_MIN_TIME_S,
            maximum=_maximum_sweep_time(fields["spacing"]),
        )
        fields["hold_time_s"] = timing(
            prefix + "SWEep:HTIMe", minimum=0, maximum=SINE_SWEEP_HOLD_RETURN_MAX_TIME_S,
        )
        fields["return_time_s"] = timing(
            prefix + "SWEep:RTIMe", minimum=0, maximum=SINE_SWEEP_HOLD_RETURN_MAX_TIME_S,
        )
        fields["trigger_delay_s"] = timing(
            f"TRIGger{selected}:DELay", minimum=0, maximum=TRIGGER_DELAY_MAX_S,
        )
    elif active == "LIST":
        response = raw(prefix + "LIST:FREQuency")
        points = response.split(",", FREQUENCY_LIST_MAX_POINTS)
        if len(points) > FREQUENCY_LIST_MAX_POINTS:
            raise StatusQueryError("Advanced Mode LIST has too many frequencies.")
        fields["frequencies_hz"] = [
            _parse_status_number(
                point, "LIST frequency", minimum=FREQUENCY_LIST_MIN_FREQUENCY_HZ,
                maximum=capabilities.max_sine_square_pulse_noise_frequency_hz,
            )
            for point in points
        ]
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
    # Bus retains a dwell setting but does not use it.
    if (
        active == "LIST" and trigger == "immediate"
        and not FREQUENCY_LIST_MIN_DWELL_S <= fields["dwell_s"] <= FREQUENCY_LIST_MAX_DWELL_S
    ):
        raise StatusQueryError("Invalid List Sweep dwell time.")
    if trigger == "timer":
        fields["trigger_timer_s"] = timing(
            f"TRIGger{selected}:TIMer", minimum=TRIGGER_MIN_TIMER_S, maximum=TRIGGER_MAX_TIMER_S,
        )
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


def _verify_advanced_mode_configuration(
    session: VisaSession,
    context: IdentificationResult,
    commands: tuple[str, ...],
    *,
    selected_channel: int,
    output_state: str | None = None,
) -> None:
    """Independently compare active mode settings without changing output state."""

    fields = _advanced_mode_readback_fields(commands, channel=1)
    _verify_configuration_readback(
        session, context,
        dict(zip(_channelize_commands(tuple(fields), selected_channel), fields.values())),
        label="Advanced Mode", output_state=output_state,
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
    session: VisaSession, context: IdentificationResult, fields: dict[str, str], *,
    label: str, output_state: str | None = None,
) -> None:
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


def _check_trigger_delay_configuration(
    session: VisaSession, commands: tuple[str, ...], *, before_writes: bool,
    output_state: str | None = None,
) -> None:
    if not any(command.startswith("TRIGger1:DELay ") for command in commands):
        return
    stage = "before" if before_writes else "after"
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
    _verify_configuration_readback(session, context, fields, label="Other-channel carrier", output_state="off")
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
            # Receiver reconfiguration (the plan turns every advanced mode
            # OFF) may release an existing other-channel modulation route
            # under the same both-outputs-OFF safety flow in every mode.
            recover = selected_channel if any(
                cmd == "SOURce1:AM:STATe OFF" for cmd in preflight[1]
            ) else None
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
        resource_manager_factory=resource_manager_factory,
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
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
    primary_error: WavegenError | KeyboardInterrupt | None = None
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
                        backend_selection=backend_selection,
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
    except KeyboardInterrupt as exc:
        primary_error = exc
        raise
    finally:
        cleanup_errors = _close_visa_resources(
            session,
            manager,
            backend=backend_selection.name,
            transport=transport,
            primary_error=primary_error,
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
    backend: str | None = None,
    transport: str | None = None,
    close_manager: bool = True,
    recover_sync_off: bool = False,
    primary_error: WavegenError | KeyboardInterrupt | None = None,
    output_state: str | None = None,
    prior_errors: tuple[str, ...] = (),
) -> tuple[str, ...]:
    errors = list(prior_errors)
    interruption = primary_error if isinstance(primary_error, KeyboardInterrupt) else None

    def attempt(label: str, operation: Callable[[], None]) -> bool:
        nonlocal interruption
        try:
            operation()
            return True
        except KeyboardInterrupt as exc:
            interruption = interruption or exc
            errors.append(f"{label} interrupted")
        except Exception:
            errors.append(f"{label} failed")
        return False

    sync_recovery = None
    if session is not None:
        if (
            backend == SYSTEM_BACKEND
            and transport == USB_TRANSPORT
            and not isinstance(manager, SimulatedResourceManager)
        ):
            # Return to local and any Sync recovery need the open session.
            local = attempt("return to local", lambda: session.control_ren(RENLineOperation.address_gtl))
            if not local and recover_sync_off:
                sync_recovery = _sync_off_failure(session) or "Sync OFF was confirmed"
        closed = attempt("session close", lambda: session.close())
        if not closed and recover_sync_off and sync_recovery is None:
            sync_recovery = _sync_off_failure(session) or "Sync OFF was confirmed"
    if close_manager:
        attempt("ResourceManager close", lambda: manager.close())
    if errors and recover_sync_off:
        errors.append(sync_recovery or "Sync OFF was not confirmed. Sync may remain ON")

    # The operation error and its original cause take precedence. If Ctrl+C
    # came first, preserve that interruption and append all cleanup evidence.
    if interruption is not None and not isinstance(primary_error, WavegenError):
        if errors:
            interruption.cleanup_errors = (*getattr(interruption, "cleanup_errors", ()), *errors)
            if output_state == "on":
                interruption.output_state = "on"
                warning = "Selected output may remain on. "
            else:
                warning = ""
            diagnostics = "; ".join(errors)
            interruption.args = (f"{interruption} {warning}VISA cleanup: {diagnostics}.".strip(),)
        if primary_error is None:
            raise interruption
    return tuple(errors)


def _close_resource_manager(
    manager: VisaResourceManager, *,
    primary_error: WavegenError | KeyboardInterrupt | None = None,
    prior_errors: tuple[str, ...] = (),
) -> tuple[str, ...]:
    return _close_visa_resources(None, manager, primary_error=primary_error, prior_errors=prior_errors)
