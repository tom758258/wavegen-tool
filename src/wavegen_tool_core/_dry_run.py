"""Hardware-free previews of waveform, output and Sync configurations."""

from __future__ import annotations

from wavegen_tool_core._configs import (
    AMConfig,
    BPSKConfig,
    BurstConfig,
    FMConfig,
    FSKConfig,
    OutputConfig,
    PMConfig,
    PWMConfig,
    SumConfig,
    SyncConfig,
)
from wavegen_tool_core._modulation import (
    _prepare_am,
    _prepare_bpsk,
    _prepare_counted_burst,
    _prepare_fm,
    _prepare_fsk,
    _prepare_pm,
    _prepare_pwm,
    _prepare_sum,
    _validate_modulated_square_duty,
    _validate_modulation_exclusive,
)
from wavegen_tool_core._output import _prepare_output, _sync_configuration_commands
from wavegen_tool_core._results import (
    DcDryRunResult,
    NoiseDryRunResult,
    OutputDryRunResult,
    PrbsDryRunResult,
    PulseDryRunResult,
    RampDryRunResult,
    RampListSweepDryRunResult,
    RampSweepDryRunResult,
    SineDryRunResult,
    SineListSweepDryRunResult,
    SineSweepDryRunResult,
    SquareDryRunResult,
    SquareListSweepDryRunResult,
    SquareSweepDryRunResult,
    SyncDryRunResult,
    TriangleDryRunResult,
    TriangleListSweepDryRunResult,
    TriangleSweepDryRunResult,
)
from wavegen_tool_core._sweep import (
    _prepare_ramp_list_sweep,
    _prepare_ramp_sweep,
    _prepare_sine_list_sweep,
    _prepare_sine_sweep,
    _prepare_square_list_sweep,
    _prepare_square_sweep,
    _prepare_triangle_list_sweep,
    _prepare_triangle_sweep,
)
from wavegen_tool_core._validation import (
    _channelize_commands,
    _require_hardware_free_model,
    _validate_channel,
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
    _validate_modulated_square_duty(frequency, duty_cycle, normalized_fm, normalized_fsk)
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
