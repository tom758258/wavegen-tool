"""Sweep, list sweep and trigger validation and command plans."""

from __future__ import annotations

from collections.abc import Iterable
from fractions import Fraction
from itertools import islice

from wavegen_tool_core._limits import (
    FREQUENCY_LIST_MAX_DWELL_S,
    FREQUENCY_LIST_MAX_POINTS,
    FREQUENCY_LIST_MIN_DWELL_S,
    FREQUENCY_LIST_MIN_FREQUENCY_HZ,
    FREQUENCY_LIST_MIN_POINTS,
    RAMP_TRIANGLE_MAX_FREQUENCY_HZ,
    SINE_SWEEP_HOLD_RETURN_MAX_TIME_S,
    SINE_SWEEP_LINEAR_MAX_TIME_S,
    SINE_SWEEP_LOGARITHMIC_MAX_TIME_S,
    SINE_SWEEP_MIN_TIME_S,
    TRIGGER_MAX_TIMER_S,
    TRIGGER_MIN_TIMER_S,
)
from wavegen_tool_core._validation import (
    _command_fraction,
    _format_scpi_number,
    _normalize_finite_number,
    _normalize_trigger_delay,
)
from wavegen_tool_core._waveforms import (
    _prepare_ramp,
    _prepare_sine,
    _prepare_square,
    _prepare_triangle,
)
from wavegen_tool_core.capabilities import WavegenCapabilities
from wavegen_tool_core.errors import WaveformParameterError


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
        for value in islice(values, FREQUENCY_LIST_MAX_POINTS + 1)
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


def _sweep_duration(sweep: float, hold: float, return_time: float) -> Fraction:
    return _command_fraction(sweep) + _command_fraction(hold) + _command_fraction(return_time)


def _maximum_sweep_time(spacing: str) -> float:
    return (SINE_SWEEP_LINEAR_MAX_TIME_S if spacing == "linear"
            else SINE_SWEEP_LOGARITHMIC_MAX_TIME_S)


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
    maximum_sweep_time = _maximum_sweep_time(normalized_spacing)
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
    total_time_s = _sweep_duration(sweep_time, hold_time, return_time)
    if total_time_s > _command_fraction(maximum_sweep_time):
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
    minimum_timer_s: Fraction | None = None,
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
    if minimum_timer_s is not None and _command_fraction(timer) < minimum_timer_s:
        raise WaveformParameterError(
            f"{waveform} trigger timer is too short for the configured operation."
        )
    return source, timer


def _prepare_sweep_trigger(
    trigger_source: object,
    trigger_timer_s: object,
    trigger_slope: object,
    trigger_delay_s: object,
    *,
    waveform: str,
    minimum_timer_s: Fraction,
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
    if _format_scpi_number(start_frequency) == _format_scpi_number(stop_frequency):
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
        minimum_timer_s=_sweep_duration(sweep_time, hold_time, return_time),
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
    if _format_scpi_number(start_frequency) == _format_scpi_number(stop_frequency):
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
        minimum_timer_s=_sweep_duration(sweep_time, hold_time, return_time),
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
    if _format_scpi_number(start_frequency) == _format_scpi_number(stop_frequency):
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
        minimum_timer_s=_sweep_duration(sweep_time, hold_time, return_time),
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
    if _format_scpi_number(start_frequency) == _format_scpi_number(stop_frequency):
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
        minimum_timer_s=_sweep_duration(sweep_time, hold_time, return_time),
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
