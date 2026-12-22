"""Modulation and burst validation and command plans."""

from __future__ import annotations

from fractions import Fraction

from wavegen_tool_core._configs import (
    AMConfig,
    BPSKConfig,
    BurstConfig,
    CountedBurstConfig,
    FMConfig,
    FSKConfig,
    GatedBurstConfig,
    PMConfig,
    PWMConfig,
    SumConfig,
)
from wavegen_tool_core._limits import (
    AM_MAX_CONFIG_DEPTH_PERCENT,
    BPSK_MAX_RATE_HZ,
    BPSK_MIN_RATE_HZ,
    BURST_MAX_COUNT,
    BURST_MAX_PERIOD_S,
    BURST_MAX_SINE_SQUARE_FREQUENCY_HZ,
    BURST_MIN_CARRIER_RATE_HZ,
    BURST_MIN_COUNT,
    BURST_MIN_PERIOD_S,
    BURST_PERIOD_MARGIN_S,
    FM_MAX_DEVIATION_HZ,
    FM_UPPER_FREQUENCY_MARGIN_HZ,
    FSK_MAX_RATE_HZ,
    FSK_MIN_RATE_HZ,
    MODULATION_MIN_FREQUENCY_HZ,
    PHASE_MODULATION_MAX_DEG,
    PULSE_MIN_WIDTH_S,
    PWM_MAX_DEVIATION_S,
    RAMP_TRIANGLE_MAX_FREQUENCY_HZ,
    SUM_MAX_AMPLITUDE_PERCENT,
)
from wavegen_tool_core._modulation_shapes import MODULATION_SHAPES, MODULATION_SHAPE_SCPI
from wavegen_tool_core._sweep import (
    _build_trigger_commands,
    _prepare_trigger,
    _trigger_delay_commands,
)
from wavegen_tool_core._validation import (
    _command_fraction,
    _format_scpi_number,
    _normalize_burst_start_phase,
    _normalize_finite_number,
    _normalize_trigger_delay,
    _validate_vpp_levels,
)
from wavegen_tool_core._waveforms import _validate_square_duty
from wavegen_tool_core.capabilities import WavegenCapabilities
from wavegen_tool_core.errors import WaveformParameterError


def _modulation_max_frequency(shape: str, capabilities: WavegenCapabilities) -> float:
    if shape in {"sine", "square"}:
        return capabilities.max_sine_square_pulse_noise_frequency_hz
    return RAMP_TRIANGLE_MAX_FREQUENCY_HZ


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
    maximum_frequency = _modulation_max_frequency(shape, capabilities)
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


def _validate_modulated_square_duty(
    frequency: float, duty: float, fm: FMConfig | None, fsk: FSKConfig | None,
) -> None:
    """Check both the requested peak and the peak of the transmitted operands."""
    if fm is not None:
        peak = frequency + fm.deviation_hz
        command_peak = _command_fraction(frequency) + _command_fraction(fm.deviation_hz)
    elif fsk is not None:
        peak = max(frequency, fsk.hop_frequency_hz)
        command_peak = _command_fraction(peak)
    else:
        return
    _validate_square_duty(duty, peak)
    _validate_square_duty(_command_fraction(duty), command_peak)


def _validate_frequency_modulation_carrier(carrier: str, mode: str) -> None:
    if carrier not in {"sine", "square", "ramp", "triangle"}:
        raise WaveformParameterError(
            f"{carrier.upper()} carrier is not supported for {mode} configuration."
        )


def _validate_fm_deviation(
    carrier: str, carrier_frequency: float | Fraction, deviation: float | Fraction,
    capabilities: WavegenCapabilities,
) -> None:
    function_maximum = _modulation_max_frequency(carrier, capabilities)
    maximum_deviation = min(
        FM_MAX_DEVIATION_HZ,
        carrier_frequency,
        Fraction(function_maximum + FM_UPPER_FREQUENCY_MARGIN_HZ) - carrier_frequency,
    )
    minimum = (_command_fraction(MODULATION_MIN_FREQUENCY_HZ)
               if isinstance(deviation, Fraction) else MODULATION_MIN_FREQUENCY_HZ)
    if not minimum <= deviation <= maximum_deviation:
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
    _validate_fm_deviation(
        carrier, _command_fraction(carrier_frequency), _command_fraction(deviation), capabilities,
    )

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


def _validate_pm_deviation(deviation: float | Fraction) -> None:
    if not 0 <= deviation <= PHASE_MODULATION_MAX_DEG:
        raise WaveformParameterError(
            "PM deviation must be between 0 and 360 degrees."
        )


def _validate_pm_frequency(carrier: float | Fraction, modulation: float | Fraction) -> None:
    if carrier <= 20 * modulation:
        raise WaveformParameterError(
            "PM carrier frequency must be greater than 20 times the modulation frequency."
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
    if modulation_frequency is not None:
        _validate_pm_frequency(carrier_frequency, modulation_frequency)
        _validate_pm_frequency(_command_fraction(carrier_frequency), _command_fraction(modulation_frequency))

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
    carrier: str, hop_frequency: float | Fraction, capabilities: WavegenCapabilities,
) -> None:
    maximum_frequency = (
        capabilities.max_sine_square_pulse_noise_frequency_hz
        if carrier not in {"ramp", "triangle"}
        else RAMP_TRIANGLE_MAX_FREQUENCY_HZ
    )
    minimum = (_command_fraction(MODULATION_MIN_FREQUENCY_HZ)
               if isinstance(hop_frequency, Fraction) else MODULATION_MIN_FREQUENCY_HZ)
    if not minimum <= hop_frequency <= maximum_frequency:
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


def _validate_bpsk_phase_shift(phase_shift: float | Fraction) -> None:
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
    carrier_frequency_hz: float | Fraction, pulse_width_s: float | Fraction,
    leading_edge_s: float | Fraction, trailing_edge_s: float | Fraction, deviation: float | Fraction,
) -> None:
    if not 0 <= deviation <= PWM_MAX_DEVIATION_S:
        raise WaveformParameterError(
            "PWM width deviation must be between 0 and 500000 seconds."
        )

    period = 1 / carrier_frequency_hz
    edge_allowance = Fraction(4, 5) * leading_edge_s + Fraction(4, 5) * trailing_edge_s
    margin = max(_command_fraction(PULSE_MIN_WIDTH_S), edge_allowance)
    maximum_deviation = min(pulse_width_s, period - pulse_width_s) - margin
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
    _validate_pwm_deviation(
        _command_fraction(carrier_frequency_hz), _command_fraction(pulse_width_s),
        _command_fraction(leading_edge_s), _command_fraction(trailing_edge_s),
        _command_fraction(deviation),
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
    command_vpp = _command_fraction(amplitude_vpp) * (1 + _command_fraction(amplitude_percent) / 100)
    _validate_vpp_levels(command_vpp, _command_fraction(offset_v), load, f"{carrier.title()} Sum")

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


def _minimum_burst_period(count: int, rate: Fraction) -> Fraction:
    return count / rate + _command_fraction(BURST_PERIOD_MARGIN_S)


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
        minimum_period = _minimum_burst_period(config.count, rate)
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
