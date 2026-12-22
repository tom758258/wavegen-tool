from decimal import localcontext
from inspect import Parameter, signature

import pytest

import wavegen_tool_core.visa as visa_module
from wavegen_tool_core.capabilities import capabilities_for_model_id
from wavegen_tool_core.errors import WaveformParameterError
from wavegen_tool_core.visa import (
    IDN_QUERY,
    configure_ramp_sweep,
    configure_sine_list_sweep,
    configure_sine_sweep,
    configure_square_sweep,
    configure_triangle_sweep,
    dry_run_ramp_list_sweep,
    dry_run_ramp_sweep,
    dry_run_sine_list_sweep,
    dry_run_sine_sweep,
    dry_run_square_list_sweep,
    dry_run_square_sweep,
    dry_run_triangle_list_sweep,
    dry_run_triangle_sweep,
)

from visa_fakes import (
    FakeManager,
    FakeSession,
    RecordingFactory,
    USB_RESOURCE,
    fake_connection,
)


@pytest.mark.parametrize(
    ("spacing", "sweep_time", "spacing_command"),
    [
        ("linear", 1, "LINear"),
        ("LOGARITHMIC", 2, "LOGarithmic"),
    ],
)
def test_sine_sweep_core_and_dry_run_share_ordered_write_plan(
    spacing, sweep_time, spacing_command
):
    session, manager = fake_connection()
    result = configure_sine_sweep(
        USB_RESOURCE,
        1000,
        10000,
        spacing,
        sweep_time,
        0.2,
        0.1,
        3,
        4,
        "high-z",
        phase_deg=90,
        resource_manager_factory=RecordingFactory(manager),
    )
    expected_commands = (
        "OUTPut1 OFF",
        "SOURce1:AM:STATe OFF",
        "SOURce1:FM:STATe OFF",
        "SOURce1:PM:STATe OFF",
        "SOURce1:FSKey:STATe OFF",
        "SOURce1:BPSK:STATe OFF",
        "SOURce1:PWM:STATe OFF",
        "SOURce1:BURSt:STATe OFF",
        "SOURce1:SUM:STATe OFF",
        "OUTPut1:LOAD INF",
        "SOURce1:VOLTage:UNIT VPP",
        "SOURce1:FUNCtion SIN",
        "SOURce1:FREQuency 1000",
        "SOURce1:VOLTage 0.2",
        "SOURce1:VOLTage:OFFSet 0.1",
        "UNIT:ANGLe DEGree",
        "SOURce1:PHASe 90",
        "SOURce1:FREQuency:STARt 1000",
        "SOURce1:FREQuency:STOP 10000",
        f"SOURce1:SWEep:SPACing {spacing_command}",
        f"SOURce1:SWEep:TIME {sweep_time}",
        "SOURce1:SWEep:HTIMe 3",
        "SOURce1:SWEep:RTIMe 4",
        "TRIGger1:SOURce IMMediate",
        "SOURce1:FREQuency:MODE SWEep",
    )

    assert session.queries == [IDN_QUERY]
    assert session.writes == list(expected_commands)
    assert result.start_frequency_hz == 1000.0
    assert result.stop_frequency_hz == 10000.0
    assert result.spacing == spacing.casefold()
    assert result.sweep_time_s == float(sweep_time)
    assert result.hold_time_s == 3.0
    assert result.return_time_s == 4.0
    assert result.trigger_source == "immediate"
    assert result.trigger_slope is None
    assert result.amplitude_vpp == 0.2
    assert result.offset_v == 0.1
    assert result.phase_deg == 90.0
    assert result.load == "high-z"
    assert result.output_state == "off"
    assert result.channel == 1

    preview = dry_run_sine_sweep(
        "keysight-33521b",
        1000,
        10000,
        spacing,
        sweep_time,
        0.2,
        0.1,
        3,
        4,
        "high-z",
        90,
    )
    assert preview.commands == expected_commands
    assert preview.executed is False
    assert preview.output_state == "off"
    assert preview.channel == 1


@pytest.mark.parametrize("plan", [
    dry_run_sine_sweep, dry_run_square_sweep, dry_run_ramp_sweep, dry_run_triangle_sweep,
])
def test_sweep_checks_duration_and_distinct_endpoints_as_sent(plan):
    args = dict(start_frequency_hz=100, stop_frequency_hz=5000, amplitude_vpp=0.1,
                spacing="linear", sweep_time_s=0.1, hold_time_s=0.2, trigger_source="timer")
    result = plan("keysight-33521b", **args, trigger_timer_s=0.3)
    assert "TRIGger1:TIMer 0.3" in result.commands
    with localcontext() as ctx:
        ctx.prec = 6
        ctx.clear_flags()
        with pytest.raises(WaveformParameterError):
            plan("keysight-33521b", **dict(args, sweep_time_s=0.10000001), trigger_timer_s=0.3)
        with pytest.raises(WaveformParameterError):
            plan("keysight-33521b", 100, 5000, "linear", 8000, 0.1, hold_time_s=0.001)
        assert not any(ctx.flags.values())
    with pytest.raises(WaveformParameterError):
        plan("keysight-33521b", **args, trigger_timer_s=0.299999999999999)
    args.update(start_frequency_hz=1, stop_frequency_hz=1.0000000000000002)
    with pytest.raises(WaveformParameterError):
        plan("keysight-33521b", **args, trigger_timer_s=1)


def test_sine_sweep_bus_and_timer_dry_run_plans() -> None:
    bus = dry_run_sine_sweep(
        "keysight-33521b",
        1000,
        10000,
        "linear",
        1,
        0.1,
        trigger_source="BUS",
    )
    timer = dry_run_sine_sweep(
        "keysight-33521b",
        1000,
        10000,
        "linear",
        1,
        0.1,
        hold_time_s=1,
        return_time_s=1,
        trigger_source="timer",
        trigger_timer_s=3,
    )

    assert bus.trigger_source == "bus"
    assert bus.trigger_timer_s is None
    assert bus.trigger_slope is None
    assert bus.commands[-2:] == (
        "TRIGger1:SOURce BUS",
        "SOURce1:FREQuency:MODE SWEep",
    )
    assert timer.trigger_source == "timer"
    assert timer.trigger_timer_s == 3.0
    assert timer.trigger_slope is None
    assert timer.commands[-3:] == (
        "TRIGger1:TIMer 3",
        "TRIGger1:SOURce TIMer",
        "SOURce1:FREQuency:MODE SWEep",
    )


@pytest.mark.parametrize(
    ("trigger_options", "message"),
    [
        ({"trigger_slope": "positive"}, "only valid for external"),
        ({"trigger_source": "bus", "trigger_slope": "negative"}, "only valid for external"),
        (
            {"trigger_source": "timer", "trigger_timer_s": 1, "trigger_slope": "positive"},
            "only valid for external",
        ),
        ({"trigger_source": "external", "trigger_timer_s": 1}, "timer must be omitted"),
        ({"trigger_source": "external", "trigger_slope": "rising"}, "positive or negative"),
        ({"trigger_source": "external", "trigger_slope": True}, "positive or negative"),
        ({"trigger_source": "unknown"}, "trigger source"),
    ],
)
def test_sweep_rejects_invalid_external_trigger_options(trigger_options, message):
    with pytest.raises(WaveformParameterError, match=message):
        dry_run_sine_sweep(
            "keysight-33521b", 2, 8, "linear", 1, 0.1, **trigger_options
        )


@pytest.mark.parametrize(
    ("source", "timer"),
    [
        ("timer", None),
        ("bus", 1),
        ("immediate", 1),
        ("timer", 0),
        ("timer", 8001),
        ("timer", True),
        ("timer", float("nan")),
        ("timer", 2.999999),
    ],
)
def test_sine_sweep_rejects_invalid_trigger_options(source, timer) -> None:
    with pytest.raises(WaveformParameterError):
        dry_run_sine_sweep(
            "keysight-33521b",
            1000,
            10000,
            "linear",
            1,
            0.1,
            hold_time_s=1,
            return_time_s=1,
            trigger_source=source,
            trigger_timer_s=timer,
        )


def test_channel_two_sweep_timer_commands_are_channelized() -> None:
    preview = dry_run_square_sweep(
        "keysight-33512b",
        1000,
        10000,
        "linear",
        1,
        0.1,
        trigger_source="timer",
        trigger_timer_s=1,
        channel=2,
    )

    assert "TRIGger2:TIMer 1" in preview.commands
    assert "TRIGger2:SOURce TIMer" in preview.commands
    assert all("TRIGger1" not in command for command in preview.commands)


@pytest.mark.parametrize(
    ("waveform", "specific_value", "expected_commands"),
    [
        (
            "square",
            50,
            (
                "OUTPut1 OFF",
                "SOURce1:AM:STATe OFF",
                "SOURce1:FM:STATe OFF",
                "SOURce1:PM:STATe OFF",
                "SOURce1:FSKey:STATe OFF",
        "SOURce1:BPSK:STATe OFF",
        "SOURce1:PWM:STATe OFF",
        "SOURce1:BURSt:STATe OFF",
        "SOURce1:SUM:STATe OFF",
        "OUTPut1:LOAD INF",
                "SOURce1:VOLTage:UNIT VPP",
                "SOURce1:FUNCtion SQUare",
                "SOURce1:FREQuency 1000",
                "SOURce1:FUNCtion:SQUare:DCYCle 50",
                "SOURce1:VOLTage 0.2",
                "SOURce1:VOLTage:OFFSet 0.1",
                "UNIT:ANGLe DEGree",
                "SOURce1:PHASe 45",
                "SOURce1:FREQuency:STARt 1000",
                "SOURce1:FREQuency:STOP 30000",
                "SOURce1:SWEep:SPACing LINear",
                "SOURce1:SWEep:TIME 1",
                "SOURce1:SWEep:HTIMe 2",
                "SOURce1:SWEep:RTIMe 3",
                "TRIGger1:SOURce IMMediate",
                "SOURce1:FREQuency:MODE SWEep",
            ),
        ),
        (
            "ramp",
            25,
            (
                "OUTPut1 OFF",
                "SOURce1:AM:STATe OFF",
                "SOURce1:FM:STATe OFF",
                "SOURce1:PM:STATe OFF",
                "SOURce1:FSKey:STATe OFF",
        "SOURce1:BPSK:STATe OFF",
        "SOURce1:PWM:STATe OFF",
        "SOURce1:BURSt:STATe OFF",
        "SOURce1:SUM:STATe OFF",
        "OUTPut1:LOAD 50",
                "SOURce1:VOLTage:UNIT VPP",
                "SOURce1:FREQuency MINimum",
                "SOURce1:FUNCtion RAMP",
                "SOURce1:FREQuency 10000",
                "SOURce1:FUNCtion:RAMP:SYMMetry 25",
                "SOURce1:VOLTage 0.2",
                "SOURce1:VOLTage:OFFSet -0.1",
                "UNIT:ANGLe DEGree",
                "SOURce1:PHASe -45",
                "SOURce1:FREQuency:STARt 10000",
                "SOURce1:FREQuency:STOP 1000",
                "SOURce1:SWEep:SPACing LOGarithmic",
                "SOURce1:SWEep:TIME 2",
                "SOURce1:SWEep:HTIMe 1",
                "SOURce1:SWEep:RTIMe 2",
                "TRIGger1:SOURce IMMediate",
                "SOURce1:FREQuency:MODE SWEep",
            ),
        ),
        (
            "triangle",
            None,
            (
                "OUTPut1 OFF",
                "SOURce1:AM:STATe OFF",
                "SOURce1:FM:STATe OFF",
                "SOURce1:PM:STATe OFF",
                "SOURce1:FSKey:STATe OFF",
        "SOURce1:BPSK:STATe OFF",
        "SOURce1:PWM:STATe OFF",
        "SOURce1:BURSt:STATe OFF",
        "SOURce1:SUM:STATe OFF",
        "OUTPut1:LOAD 50",
                "SOURce1:VOLTage:UNIT VPP",
                "SOURce1:FREQuency MINimum",
                "SOURce1:FUNCtion TRIangle",
                "SOURce1:FREQuency 200000",
                "SOURce1:VOLTage 0.2",
                "SOURce1:VOLTage:OFFSet 0",
                "UNIT:ANGLe DEGree",
                "SOURce1:PHASe 0",
                "SOURce1:FREQuency:STARt 200000",
                "SOURce1:FREQuency:STOP 1000",
                "SOURce1:SWEep:SPACing LOGarithmic",
                "SOURce1:SWEep:TIME 2",
                "SOURce1:SWEep:HTIMe 0",
                "SOURce1:SWEep:RTIMe 1",
                "TRIGger1:SOURce IMMediate",
                "SOURce1:FREQuency:MODE SWEep",
            ),
        ),
    ],
)
def test_square_ramp_triangle_sweep_core_and_dry_run_share_ordered_write_plan(
    waveform, specific_value, expected_commands
):
    session, manager = fake_connection()
    live_common = (
        USB_RESOURCE,
        1000 if waveform == "square" else 10000 if waveform == "ramp" else 200000,
        30000 if waveform == "square" else 1000,
        "linear" if waveform == "square" else "logarithmic",
        1 if waveform == "square" else 2,
        0.2,
        0.1 if waveform == "square" else -0.1 if waveform == "ramp" else 0,
        2 if waveform == "square" else 1 if waveform == "ramp" else 0,
        3 if waveform == "square" else 2 if waveform == "ramp" else 1,
        "high-z" if waveform == "square" else "50",
        "system",
        45 if waveform == "square" else -45 if waveform == "ramp" else 0,
    )
    dry_common = live_common[1:10] + (live_common[11],)

    if waveform == "square":
        result = configure_square_sweep(
            *live_common,
            specific_value,
            resource_manager_factory=RecordingFactory(manager),
        )
        preview = dry_run_square_sweep(
            "keysight-33521b",
            *dry_common,
            specific_value,
        )
        assert result.duty_cycle_percent == 50.0
        assert preview.duty_cycle_percent == 50.0
    elif waveform == "ramp":
        result = configure_ramp_sweep(
            *live_common,
            specific_value,
            resource_manager_factory=RecordingFactory(manager),
        )
        preview = dry_run_ramp_sweep(
            "keysight-33521b",
            *dry_common,
            specific_value,
        )
        assert result.symmetry_percent == 25.0
        assert preview.symmetry_percent == 25.0
    else:
        result = configure_triangle_sweep(
            *live_common,
            resource_manager_factory=RecordingFactory(manager),
        )
        preview = dry_run_triangle_sweep("keysight-33521b", *dry_common)

    assert session.queries == [IDN_QUERY]
    assert session.writes == list(expected_commands)
    assert preview.commands == expected_commands
    assert result.start_frequency_hz == float(live_common[1])
    assert result.stop_frequency_hz == float(live_common[2])
    assert result.spacing == live_common[3]
    assert result.sweep_time_s == float(live_common[4])
    assert result.hold_time_s == float(live_common[7])
    assert result.return_time_s == float(live_common[8])
    assert result.trigger_source == "immediate"
    assert result.amplitude_vpp == 0.2
    assert result.offset_v == float(live_common[6])
    assert result.phase_deg == float(live_common[11])
    assert result.load == live_common[9]
    assert result.output_state == "off"
    assert result.channel == 1
    assert "OUTPut1 ON" not in session.writes
    assert "SOURce1:FREQuency:MODE CW" not in session.writes
    assert session.writes[-1] == "SOURce1:FREQuency:MODE SWEep"
    assert preview.executed is False
    assert preview.output_state == "off"
    assert preview.channel == 1


@pytest.mark.parametrize(
    ("configure_sweep", "dry_run_sweep"),
    [
        (configure_sine_sweep, dry_run_sine_sweep),
        (configure_square_sweep, dry_run_square_sweep),
        (configure_ramp_sweep, dry_run_ramp_sweep),
        (configure_triangle_sweep, dry_run_triangle_sweep),
    ],
)
def test_channel_two_sweeps_share_core_and_dry_run_plan(
    configure_sweep,
    dry_run_sweep,
):
    session = FakeSession(
        response="Keysight Technologies,33512B,MY00000000,1.00"
    )
    manager = FakeManager(session)

    result = configure_sweep(
        USB_RESOURCE,
        1000,
        10000,
        "linear",
        1,
        0.2,
        channel=2,
        resource_manager_factory=RecordingFactory(manager),
    )
    preview = dry_run_sweep(
        "keysight-33512b",
        1000,
        10000,
        "linear",
        1,
        0.2,
        channel=2,
    )
    delayed_preview = dry_run_sweep(
        "keysight-33512b", 1000, 10000, "linear", 1, 0.2,
        channel=2, trigger_delay_s=0.1,
    )

    assert result.channel == 2
    assert preview.channel == 2
    assert session.writes == list(preview.commands)
    assert any(command.startswith("OUTPut2") for command in preview.commands)
    assert any(command.startswith("SOURce2") for command in preview.commands)
    assert "TRIGger2:SOURce IMMediate" in preview.commands
    assert all("OUTPut1" not in command for command in preview.commands)
    assert all("SOURce1" not in command for command in preview.commands)
    assert all("TRIGger1" not in command for command in preview.commands)
    assert "SYSTem:ERRor?" not in session.queries
    delay_command = "TRIGger2:DELay 0.1"
    assert preview.trigger_delay_s is None
    assert delayed_preview.trigger_delay_s == 0.1
    assert not any(command.startswith("TRIGger2:DELay") for command in preview.commands)
    assert delayed_preview.commands.count(delay_command) == 1
    assert tuple(
        command for command in delayed_preview.commands if command != delay_command
    ) == preview.commands


def test_channel_two_sweep_dry_run_model_admission():
    result = dry_run_sine_sweep(
        "keysight-33510b",
        1000,
        10000,
        "linear",
        1,
        0.2,
        channel=2,
    )

    assert result.channel == 2
    assert result.commands[-2] == "TRIGger2:SOURce IMMediate"

    with pytest.raises(WaveformParameterError, match="Channel 2"):
        dry_run_sine_sweep(
            "keysight-33521b",
            1000,
            10000,
            "linear",
            1,
            0.2,
            channel=2,
        )


def test_sine_list_sweep_core_and_dry_run_share_ordered_plan() -> None:
    session, manager = fake_connection()
    result = configure_sine_list_sweep(
        USB_RESOURCE,
        [7000, 1000, 7000],
        0.2,
        0.1,
        "high-z",
        phase_deg=90,
        dwell_s=0.005,
        resource_manager_factory=RecordingFactory(manager),
    )
    expected_commands = (
        "OUTPut1 OFF",
        "SOURce1:FREQuency:MODE CW",
        "SOURce1:AM:STATe OFF",
        "SOURce1:FM:STATe OFF",
        "SOURce1:PM:STATe OFF",
        "SOURce1:FSKey:STATe OFF",
        "SOURce1:BPSK:STATe OFF",
        "SOURce1:PWM:STATe OFF",
        "SOURce1:BURSt:STATe OFF",
        "SOURce1:SUM:STATe OFF",
        "OUTPut1:LOAD INF",
        "SOURce1:VOLTage:UNIT VPP",
        "SOURce1:FUNCtion SIN",
        "SOURce1:FREQuency 7000",
        "SOURce1:VOLTage 0.2",
        "SOURce1:VOLTage:OFFSet 0.1",
        "UNIT:ANGLe DEGree",
        "SOURce1:PHASe 90",
        "SOURce1:LIST:FREQuency 7000,1000,7000",
        "SOURce1:LIST:DWELl 0.005",
        "TRIGger1:SOURce IMMediate",
        "SOURce1:FREQuency:MODE LIST",
    )
    preview = dry_run_sine_list_sweep(
        "keysight-33521b",
        (7000, 1000, 7000),
        0.2,
        0.1,
        "high-z",
        90,
        dwell_s=0.005,
    )

    assert session.writes == list(expected_commands)
    assert preview.commands == expected_commands
    assert result.frequencies_hz == (7000.0, 1000.0, 7000.0)
    assert preview.frequencies_hz == result.frequencies_hz
    assert result.dwell_s == preview.dwell_s == 0.005
    assert result.trigger_source == preview.trigger_source == "immediate"
    assert result.output_state == preview.output_state == "off"
    assert "OUTPut1 ON" not in expected_commands
    assert expected_commands[-2] == "TRIGger1:SOURce IMMediate"
    assert expected_commands[-1] == "SOURce1:FREQuency:MODE LIST"


def test_bus_list_sweep_plan_omits_dwell_and_does_not_trigger() -> None:
    preview = dry_run_sine_list_sweep(
        "keysight-33521b",
        [1000, 3000, 7000],
        0.1,
        trigger_source="BUS",
    )

    assert preview.dwell_s is None
    assert preview.trigger_source == "bus"
    assert preview.commands[-3:] == (
        "SOURce1:LIST:FREQuency 1000,3000,7000",
        "TRIGger1:SOURce BUS",
        "SOURce1:FREQuency:MODE LIST",
    )
    assert all("LIST:DWELl" not in command for command in preview.commands)
    assert "*TRG" not in preview.commands


@pytest.mark.parametrize(
    ("dry_run", "carrier_command"),
    [
        (dry_run_sine_list_sweep, "SOURce1:FUNCtion SIN"),
        (dry_run_square_list_sweep, "SOURce1:FUNCtion SQUare"),
        (dry_run_ramp_list_sweep, "SOURce1:FUNCtion RAMP"),
        (dry_run_triangle_list_sweep, "SOURce1:FUNCtion TRIangle"),
    ],
)
def test_all_list_sweep_plans_restore_cw_before_carrier_and_phase(
    dry_run, carrier_command
) -> None:
    preview = dry_run(
        "keysight-33521b",
        [1000, 3000],
        0.1,
        phase_deg=90,
        dwell_s=0.005,
    )

    cw_index = preview.commands.index("SOURce1:FREQuency:MODE CW")
    carrier_index = preview.commands.index(carrier_command)
    phase_index = next(
        index
        for index, command in enumerate(preview.commands)
        if command.startswith("SOURce1:PHASe ")
    )
    sum_off_index = preview.commands.index("SOURce1:SUM:STATe OFF")
    list_frequency_index = next(
        index
        for index, command in enumerate(preview.commands)
        if command.startswith("SOURce1:LIST:FREQuency ")
    )
    assert preview.commands[0] == "OUTPut1 OFF"
    assert cw_index < carrier_index
    assert cw_index < phase_index
    assert cw_index < sum_off_index < list_frequency_index
    assert preview.commands[-1] == "SOURce1:FREQuency:MODE LIST"


@pytest.mark.parametrize(
    "api",
    [
        visa_module.configure_sine_list_sweep,
        visa_module.configure_square_list_sweep,
        visa_module.configure_ramp_list_sweep,
        visa_module.configure_triangle_list_sweep,
        visa_module.dry_run_sine_list_sweep,
        visa_module.dry_run_square_list_sweep,
        visa_module.dry_run_ramp_list_sweep,
        visa_module.dry_run_triangle_list_sweep,
    ],
)
def test_list_sweep_dwell_and_trigger_parameters_are_keyword_only(api) -> None:
    parameters = signature(api).parameters

    assert parameters["dwell_s"].kind is Parameter.KEYWORD_ONLY
    assert parameters["trigger_source"].kind is Parameter.KEYWORD_ONLY


@pytest.mark.parametrize("point_count", [1, 128])
def test_sine_list_sweep_accepts_boundary_point_counts(point_count) -> None:
    frequencies = [1000] * point_count
    result = dry_run_sine_list_sweep(
        "keysight-33521b", frequencies, 0.1, dwell_s=1
    )
    assert result.frequencies_hz == tuple([1000.0] * point_count)


@pytest.mark.parametrize("frequencies", [[], [1000] * 129, "1000,2000"])
def test_sine_list_sweep_rejects_invalid_frequency_collections(frequencies) -> None:
    with pytest.raises(WaveformParameterError):
        dry_run_sine_list_sweep(
            "keysight-33521b", frequencies, 0.1, dwell_s=1
        )


def test_list_sweep_stops_reading_at_first_excess_point():
    def frequencies():
        yield from [1000] * 129
        pytest.fail("Read past the first excess frequency")

    with pytest.raises(WaveformParameterError):
        dry_run_sine_list_sweep("keysight-33521b", frequencies(), 0.1, dwell_s=1)


@pytest.mark.parametrize("dwell", [0.0000009, 1000.000001])
def test_sine_list_sweep_rejects_out_of_range_dwell(dwell) -> None:
    with pytest.raises(WaveformParameterError, match="dwell"):
        dry_run_sine_list_sweep(
            "keysight-33521b", [1000], 0.1, dwell_s=dwell
        )


@pytest.mark.parametrize(
    ("trigger_source", "dwell_s", "message"),
    [
        ("immediate", None, "dwell is required"),
        ("bus", 0.5, "dwell must be omitted"),
        ("timer", None, "immediate or bus"),
        ("external", None, "trigger source"),
    ],
)
def test_list_sweep_rejects_invalid_trigger_and_dwell_combinations(
    trigger_source, dwell_s, message
) -> None:
    with pytest.raises(WaveformParameterError, match=message):
        dry_run_sine_list_sweep(
            "keysight-33521b",
            [1000],
            0.1,
            dwell_s=dwell_s,
            trigger_source=trigger_source,
        )


@pytest.mark.parametrize(
    "dry_run",
    [dry_run_ramp_list_sweep, dry_run_triangle_list_sweep],
)
def test_ramp_and_triangle_list_sweep_reject_above_200_khz(dry_run) -> None:
    with pytest.raises(WaveformParameterError, match="200000 Hz"):
        dry_run("keysight-33521b", [1000, 200001], 0.1, dwell_s=1)


@pytest.mark.parametrize(
    "dry_run",
    [dry_run_sine_list_sweep, dry_run_square_list_sweep],
)
def test_sine_and_square_list_sweep_respect_model_frequency_limit(dry_run) -> None:
    with pytest.raises(WaveformParameterError, match="20000000 Hz"):
        dry_run("keysight-33512b", [1000, 20000001], 0.1, dwell_s=1)


def test_square_list_sweep_validates_duty_at_maximum_frequency() -> None:
    with pytest.raises(WaveformParameterError, match="30000000 Hz"):
        dry_run_square_list_sweep(
            "keysight-33521b",
            [1000, 30000000],
            0.1,
            duty_cycle_percent=25,
            dwell_s=1,
        )


def test_list_sweep_channel_two_plan_and_single_channel_rejection() -> None:
    preview = dry_run_square_list_sweep(
        "keysight-33512b",
        [1000, 3000],
        0.1,
        trigger_source="bus",
        channel=2,
    )

    assert preview.commands[-3:] == (
        "SOURce2:LIST:FREQuency 1000,3000",
        "TRIGger2:SOURce BUS",
        "SOURce2:FREQuency:MODE LIST",
    )
    assert preview.trigger_source == "bus"
    assert preview.dwell_s is None
    assert "SOURce2:FREQuency:MODE CW" in preview.commands
    assert "UNIT:ANGLe DEGree" in preview.commands
    assert all(
        all(prefix not in command for prefix in ("SOURce1", "OUTPut1", "TRIGger1"))
        for command in preview.commands
    )
    with pytest.raises(WaveformParameterError, match="Channel 2"):
        dry_run_sine_list_sweep(
            "keysight-33521b", [1000], 0.1, dwell_s=1, channel=2
        )


@pytest.mark.parametrize(
    ("field", "value", "spacing", "sweep_time", "hold_time", "return_time"),
    [
        ("stop_frequency_hz", 1000, "linear", 1, 0, 0),
        ("stop_frequency_hz", 30_000_001, "linear", 1, 0, 0),
        ("sweep_time_s", 8000.1, "linear", 8000.1, 0, 0),
        ("sweep_time_s", 500.1, "logarithmic", 500.1, 0, 0),
        ("hold_time_s", -1, "linear", 1, -1, 0),
        ("return_time_s", 3600.1, "linear", 1, 0, 3600.1),
        ("total_time_s", 7999, "linear", 7999, 2, 0),
        ("total_time_s", 499, "logarithmic", 499, 2, 0),
    ],
)
def test_invalid_sine_sweep_parameters_fail_before_visa_io(
    field, value, spacing, sweep_time, hold_time, return_time
):
    manager = FakeManager()
    factory = RecordingFactory(manager)
    arguments = {
        "start_frequency_hz": 1000,
        "stop_frequency_hz": 10000,
        "spacing": spacing,
        "sweep_time_s": sweep_time,
        "amplitude_vpp": 0.1,
        "offset_v": 0,
        "hold_time_s": hold_time,
        "return_time_s": return_time,
        "load": 50,
        "phase_deg": 0,
    }
    if field == "total_time_s":
        arguments["sweep_time_s"] = value
    else:
        arguments[field] = value

    with pytest.raises(WaveformParameterError):
        configure_sine_sweep(
            USB_RESOURCE,
            resource_manager_factory=factory,
            **arguments,
        )

    assert factory.calls == []
    assert manager.opened_resources == []
    assert manager.session.queries == []
    assert manager.session.writes == []


@pytest.mark.parametrize(
    ("waveform", "start", "stop", "spacing", "sweep", "hold", "return_time", "duty"),
    [
        ("square", 1000, 1000, "linear", 1, 0, 0, 50),
        ("square", 1000, 30_000_001, "linear", 1, 0, 0, 50),
        ("ramp", 1000, 200_001, "linear", 1, 0, 0, 50),
        ("triangle", 1000, 200_001, "linear", 1, 0, 0, 50),
        ("square", 1_000_000, 30_000_000, "linear", 1, 0, 0, 47),
        ("square", 1000, 10000, "linear", 7999, 2, 0, 50),
        ("ramp", 1000, 10000, "logarithmic", 499, 2, 0, 50),
    ],
)
def test_invalid_square_ramp_triangle_sweep_parameters_fail_before_visa_io(
    waveform, start, stop, spacing, sweep, hold, return_time, duty
):
    manager = FakeManager()
    factory = RecordingFactory(manager)
    common = {
        "resource": USB_RESOURCE,
        "start_frequency_hz": start,
        "stop_frequency_hz": stop,
        "spacing": spacing,
        "sweep_time_s": sweep,
        "amplitude_vpp": 0.1,
        "offset_v": 0,
        "hold_time_s": hold,
        "return_time_s": return_time,
        "load": 50,
        "backend": "system",
        "phase_deg": 0,
        "resource_manager_factory": factory,
    }

    with pytest.raises(WaveformParameterError):
        if waveform == "square":
            configure_square_sweep(
                **common,
                duty_cycle_percent=duty,
            )
        elif waveform == "ramp":
            configure_ramp_sweep(
                **common,
                symmetry_percent=50,
            )
        else:
            configure_triangle_sweep(**common)

    assert factory.calls == []
    assert manager.opened_resources == []
    assert manager.session.queries == []
    assert manager.session.writes == []


@pytest.mark.parametrize(
    ("prepare", "arguments"),
    [
        pytest.param(
            visa_module._prepare_sine_sweep,
            (20_000_001, 1000, "linear", 1, 0, 0, 0.1, 0, 50, 0),
            id="sine-start",
        ),
        pytest.param(
            visa_module._prepare_sine_sweep,
            (1000, 20_000_001, "linear", 1, 0, 0, 0.1, 0, 50, 0),
            id="sine-stop",
        ),
        pytest.param(
            visa_module._prepare_square_sweep,
            (20_000_001, 1000, "linear", 1, 0, 0, 0.1, 0, 50, 50, 0),
            id="square-start",
        ),
        pytest.param(
            visa_module._prepare_square_sweep,
            (1000, 20_000_001, "linear", 1, 0, 0, 0.1, 0, 50, 50, 0),
            id="square-stop",
        ),
    ],
)
def test_20_mhz_capability_limits_sine_and_square_sweep_endpoints(
    prepare,
    arguments,
):
    capabilities = capabilities_for_model_id("keysight-33510b")

    assert capabilities is not None
    with pytest.raises(WaveformParameterError, match="20000000 Hz"):
        prepare(*arguments, capabilities=capabilities)
