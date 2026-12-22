"""Parameter validation and command plans for individual waveforms."""

from __future__ import annotations

from fractions import Fraction
import math

from wavegen_tool_core._limits import (
    EDGE_TIME_RANGE_S,
    PRBS_BIT_RATE_RANGE_BPS,
    PRBS_PATTERNS,
    PULSE_MIN_WIDTH_S,
    RAMP_SYMMETRY_RANGE_PERCENT,
    SQUARE_DUTY_RANGE_PERCENT,
)
from wavegen_tool_core._validation import (
    _command_fraction,
    _format_scpi_number,
    _normalize_finite_number,
    _normalize_load,
    _normalize_phase_deg,
    _normalize_pulse_edges,
    _validate_vpp_levels,
)
from wavegen_tool_core.capabilities import WavegenCapabilities
from wavegen_tool_core.errors import WaveformParameterError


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


def _validate_square_duty(duty_cycle: float | Fraction, duty_frequency: float | Fraction) -> None:
    # Readbacks use exact decimal values. Only input floats need rounding tolerance.
    exact = isinstance(duty_frequency, Fraction)
    width = _command_fraction(PULSE_MIN_WIDTH_S) if exact else PULSE_MIN_WIDTH_S
    low, high = SQUARE_DUTY_RANGE_PERCENT
    minimum = max(_command_fraction(low) if exact else low, 100 * width * duty_frequency)
    maximum = min(_command_fraction(high) if exact else high, 100 * (1 - width * duty_frequency))
    if minimum <= duty_cycle <= maximum:
        return
    if not exact and min(abs(duty_cycle - minimum), abs(duty_cycle - maximum)) <= 1e-12:
        return
    raise WaveformParameterError(
        "Square duty cycle must be between "
        f"{_format_scpi_number(float(minimum))}% and "
        f"{_format_scpi_number(float(maximum))}% at "
        f"{_format_scpi_number(float(duty_frequency))} Hz."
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
    _validate_square_duty(duty_cycle, duty_frequency)
    _validate_square_duty(_command_fraction(duty_cycle), _command_fraction(duty_frequency))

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


def _validate_pulse_timing(
    frequency: Fraction, width: Fraction, leading: Fraction, trailing: Fraction,
    *, capabilities: WavegenCapabilities,
) -> None:
    """Enforce exact limits on transmitted or observed carrier timing."""
    if not Fraction(1, 1_000_000) <= frequency <= capabilities.max_sine_square_pulse_noise_frequency_hz:
        raise WaveformParameterError("Pulse frequency is outside the supported range.")
    low, high = map(_command_fraction, EDGE_TIME_RANGE_S)
    if not (low <= leading <= high and low <= trailing <= high):
        raise WaveformParameterError("Pulse edge time is outside the supported range.")
    margin = max(_command_fraction(PULSE_MIN_WIDTH_S), Fraction(5, 8) * (leading + trailing))
    if not margin <= width <= 1 / frequency - margin:
        raise WaveformParameterError("Pulse width does not fit the frequency and edge times.")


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
    phase_command = _format_scpi_number(_normalize_phase_deg(phase_deg, waveform="Pulse"))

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

    _validate_pulse_timing(
        _command_fraction(frequency), _command_fraction(pulse_width),
        _command_fraction(leading_edge), _command_fraction(trailing_edge),
        capabilities=capabilities,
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
        f"SOURce1:PHASe {phase_command}",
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
        float(phase_command),
        commands,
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


def _validate_prbs_timing(bit_rate: Fraction, edge_time: Fraction) -> None:
    minimum, maximum = map(_command_fraction, PRBS_BIT_RATE_RANGE_BPS)
    if not minimum <= bit_rate <= maximum:
        raise WaveformParameterError("PRBS bit rate is outside the supported range.")
    minimum, maximum = map(_command_fraction, EDGE_TIME_RANGE_S)
    if not minimum <= edge_time <= maximum:
        raise WaveformParameterError("PRBS edge time is outside the supported range.")
    if edge_time > 1 / bit_rate:
        raise WaveformParameterError("PRBS edge time must fit within the selected bit period.")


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
    _validate_prbs_timing(_command_fraction(bit_rate), _command_fraction(edge_time))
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
