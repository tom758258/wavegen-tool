from inspect import signature

import pytest

import wavegen_tool_core.visa as visa_module
from wavegen_tool_core.errors import (
    UnsupportedInstrumentError,
    WaveformParameterError,
)
from wavegen_tool_core.visa import (
    AMConfig,
    BPSKConfig,
    CountedBurstConfig,
    FMConfig,
    FSKConfig,
    PMConfig,
    PWMConfig,
    SumConfig,
    IDN_QUERY,
    configure_triangle,
    dry_run_dc,
    dry_run_noise,
    dry_run_prbs,
    dry_run_pulse,
    dry_run_ramp,
    dry_run_sine,
    dry_run_square,
    dry_run_triangle,
)

from visa_fakes import (
    FakeManager,
    RecordingFactory,
    USB_RESOURCE,
    fake_connection,
)


@pytest.mark.parametrize(
    ("plan", "args", "mode", "config", "scpi"),
    [
        (dry_run_sine, (10_000, 0.1), "am", AMConfig(100, 50), "SINusoid"),
        (dry_run_sine, (10_000, 0.1), "fm", FMConfig(100, 50, "square"), "SQUare"),
        (dry_run_sine, (10_000, 0.1), "pm", PMConfig(100, 50, "up-ramp"), "RAMP"),
        (dry_run_pulse, (1_000, 0.1, 0.0001), "pwm", PWMConfig(100, 2e-5, "triangle"),
         "TRIangle"),
        (dry_run_pulse, (1_000, 0.1, 0.0001), "sum", SumConfig(100, 50, "down-ramp"),
         "NRAMp"),
    ],
)
def test_modulation_shape_scpi_plan(plan, args, mode, config, scpi):
    result = plan("keysight-33512b", *args, channel=2, **{mode: config})

    assert getattr(result, mode) == config
    assert f"SOURce2:{mode.upper()}:INTernal:FUNCtion {scpi}" in result.commands
    assert result.commands[0] == "OUTPut2 OFF"
    assert "OUTPut2 ON" not in result.commands


def test_dry_run_sine_internal_pm_returns_canonical_ordered_plan():
    result = dry_run_sine(
        "keysight-33521b",
        100_000,
        0.1,
        pm=PMConfig(1_000, 90),
    )

    assert result.commands[:10] == (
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
    )
    assert result.commands[-5:] == (
        "SOURce1:PM:SOURce INTernal",
        "SOURce1:PM:INTernal:FUNCtion SINusoid",
        "SOURce1:PM:INTernal:FREQuency 1000",
        "SOURce1:PM:DEViation 90",
        "SOURce1:PM:STATe ON",
    )
    assert result.pm == PMConfig(1_000.0, 90.0)
    assert result.output_state == "off"
    assert "OUTPut1 ON" not in result.commands


def test_dry_run_sine_internal_fsk_returns_canonical_ordered_plan():
    result = dry_run_sine(
        "keysight-33521b",
        1_000_000,
        0.1,
        fsk=FSKConfig(500_000, 80_000),
    )

    assert result.commands[:10] == (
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
    )
    assert result.commands[-4:] == (
        "SOURce1:FSKey:SOURce INTernal",
        "SOURce1:FSKey:FREQuency 500000",
        "SOURce1:FSKey:INTernal:RATE 80000",
        "SOURce1:FSKey:STATe ON",
    )
    assert result.fsk == FSKConfig(500_000.0, 80_000.0)
    assert result.output_state == "off"
    assert "OUTPut1 ON" not in result.commands


def test_dry_run_sine_internal_bpsk_returns_canonical_ordered_plan():
    result = dry_run_sine(
        "keysight-33521b",
        1_000_000,
        0.1,
        bpsk=BPSKConfig(180, 1_000),
    )

    assert result.commands[:10] == (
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
    )
    assert result.commands[-4:] == (
        "SOURce1:BPSK:SOURce INTernal",
        "SOURce1:BPSK:PHASe 180",
        "SOURce1:BPSK:INTernal:RATE 1000",
        "SOURce1:BPSK:STATe ON",
    )
    assert result.bpsk == BPSKConfig(180.0, 1_000.0)
    assert result.output_state == "off"
    assert "OUTPut1 ON" not in result.commands


def test_dry_run_sine_returns_validated_hardware_free_command_preview():
    result = dry_run_sine(
        "keysight-33521b",
        1000,
        0.1,
        0,
        50,
    )

    assert tuple(signature(dry_run_sine).parameters) == (
        "model",
        "frequency_hz",
        "amplitude_vpp",
        "offset_v",
        "load",
        "phase_deg",
        "channel",
        "am",
        "fm",
        "pm",
        "fsk",
        "bpsk",
        "burst",
        "sum",
    )
    assert result.model == "33521B"
    assert result.canonical_model_id == "keysight-33521b"
    assert result.frequency_hz == 1000.0
    assert result.amplitude_vpp == 0.1
    assert result.offset_v == 0.0
    assert result.load == "50"
    assert result.commands == (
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
        "OUTPut1:LOAD 50",
        "SOURce1:VOLTage:UNIT VPP",
        "SOURce1:FUNCtion SIN",
        "SOURce1:FREQuency 1000",
        "SOURce1:VOLTage 0.1",
        "SOURce1:VOLTage:OFFSet 0",
        "UNIT:ANGLe DEGree",
        "SOURce1:PHASe 0",
    )
    assert result.executed is False
    assert result.output_state == "off"


@pytest.mark.parametrize(
    ("model_id", "frequency_hz", "canonical_model"),
    [
        ("keysight-33510b", 20_000_000, "33510B"),
        ("keysight-33512b", 20_000_000, "33512B"),
        ("keysight-33521b", 25_000_000, "33521B"),
    ],
)
def test_dry_run_sine_dispatches_registered_identity_and_capability(
    model_id,
    frequency_hz,
    canonical_model,
):
    result = dry_run_sine(model_id, frequency_hz, 0.1)

    assert result.model == canonical_model
    assert result.canonical_model_id == model_id
    assert result.frequency_hz == float(frequency_hz)


@pytest.mark.parametrize(
    ("model", "frequency", "error_type"),
    [
        ("KEYSIGHT-33510B", 1000, UnsupportedInstrumentError),
        ("keysight-33510b", 20_000_001, WaveformParameterError),
        ("keysight-33521b", 30_000_001, WaveformParameterError),
    ],
)
def test_invalid_sine_dry_run_input_raises_domain_error(
    model, frequency, error_type
):
    with pytest.raises(error_type):
        dry_run_sine(model, frequency, 0.1)


def test_dry_run_square_returns_validated_hardware_free_command_preview():
    result = dry_run_square(
        "keysight-33521b",
        1000,
        0.1,
        0,
        50,
        50,
    )

    assert tuple(signature(dry_run_square).parameters) == (
        "model",
        "frequency_hz",
        "amplitude_vpp",
        "offset_v",
        "duty_cycle_percent",
        "load",
        "phase_deg",
        "channel",
        "am",
        "fm",
        "pm",
        "fsk",
        "bpsk",
        "burst",
        "sum",
        )
    assert result.model == "33521B"
    assert result.canonical_model_id == "keysight-33521b"
    assert result.frequency_hz == 1000.0
    assert result.amplitude_vpp == 0.1
    assert result.offset_v == 0.0
    assert result.duty_cycle_percent == 50.0
    assert result.load == "50"
    assert result.commands == (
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
        "OUTPut1:LOAD 50",
        "SOURce1:VOLTage:UNIT VPP",
        "SOURce1:FUNCtion SQUare",
        "SOURce1:FREQuency 1000",
        "SOURce1:FUNCtion:SQUare:DCYCle 50",
        "SOURce1:VOLTage 0.1",
        "SOURce1:VOLTage:OFFSet 0",
        "UNIT:ANGLe DEGree",
        "SOURce1:PHASe 0",
    )
    assert result.executed is False
    assert result.output_state == "off"


def test_dry_run_square_rejects_frequency_dependent_duty_cycle():
    with pytest.raises(WaveformParameterError):
        dry_run_square("keysight-33521b", 30_000_000, 0.1, 0, 47)


def test_dry_run_ramp_returns_validated_hardware_free_command_preview():
    result = dry_run_ramp(
        "keysight-33521b",
        1000,
        0.1,
        0,
        25,
        50,
    )

    assert tuple(signature(dry_run_ramp).parameters) == (
        "model",
        "frequency_hz",
        "amplitude_vpp",
        "offset_v",
        "symmetry_percent",
        "load",
        "phase_deg",
        "channel",
        "am",
        "fm",
        "pm",
        "fsk",
        "bpsk",
        "burst",
        "sum",
        )
    assert result.model == "33521B"
    assert result.canonical_model_id == "keysight-33521b"
    assert result.frequency_hz == 1000.0
    assert result.amplitude_vpp == 0.1
    assert result.offset_v == 0.0
    assert result.symmetry_percent == 25.0
    assert result.load == "50"
    assert result.commands == (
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
        "OUTPut1:LOAD 50",
        "SOURce1:VOLTage:UNIT VPP",
        "SOURce1:FREQuency MINimum",
        "SOURce1:FUNCtion RAMP",
        "SOURce1:FREQuency 1000",
        "SOURce1:FUNCtion:RAMP:SYMMetry 25",
        "SOURce1:VOLTage 0.1",
        "SOURce1:VOLTage:OFFSet 0",
        "UNIT:ANGLe DEGree",
        "SOURce1:PHASe 0",
    )
    assert result.executed is False
    assert result.output_state == "off"


def test_triangle_configuration_and_dry_run_use_safe_direct_function_plan(
    monkeypatch,
):
    session, manager = fake_connection()

    result = configure_triangle(
        USB_RESOURCE,
        "1000",
        "0.1",
        "0.2",
        "high-z",
        resource_manager_factory=RecordingFactory(manager),
    )

    assert session.queries == [IDN_QUERY]
    assert session.writes == [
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
        "OUTPut1:LOAD INF",
        "SOURce1:VOLTage:UNIT VPP",
        "SOURce1:FREQuency MINimum",
        "SOURce1:FUNCtion TRIangle",
        "SOURce1:FREQuency 1000",
        "SOURce1:VOLTage 0.1",
        "SOURce1:VOLTage:OFFSet 0.2",
        "UNIT:ANGLe DEGree",
        "SOURce1:PHASe 0",
    ]
    assert "OUTPut1 ON" not in session.writes
    assert not any("RAMP" in command for command in session.writes)
    assert result.frequency_hz == 1000.0
    assert result.amplitude_vpp == 0.1
    assert result.offset_v == 0.2
    assert result.load == "high-z"
    assert result.output_state == "off"

    def fail_resource_manager(_library):
        raise AssertionError("dry-run must not create a ResourceManager")

    monkeypatch.setattr(visa_module, "create_resource_manager", fail_resource_manager)
    dry_run = dry_run_triangle("keysight-33521b", 1000, 0.1, 0.2, "high-z")

    assert dry_run.model == "33521B"
    assert dry_run.canonical_model_id == "keysight-33521b"
    assert dry_run.frequency_hz == 1000.0
    assert dry_run.amplitude_vpp == 0.1
    assert dry_run.offset_v == 0.2
    assert dry_run.load == "high-z"
    assert dry_run.commands == tuple(session.writes)
    assert dry_run.executed is False
    assert dry_run.output_state == "off"

    with pytest.raises(WaveformParameterError, match="Triangle frequency"):
        configure_triangle(
            USB_RESOURCE,
            200_001,
            0.1,
            resource_manager_factory=RecordingFactory(FakeManager()),
        )


def test_dry_run_ramp_rejects_invalid_symmetry():
    with pytest.raises(WaveformParameterError):
        dry_run_ramp("keysight-33521b", 1000, 0.1, 0, 101)


def test_dry_run_pulse_returns_validated_hardware_free_command_preview():
    result = dry_run_pulse(
        "keysight-33521b",
        1000,
        0.1,
        0.0001,
        0,
        1e-8,
        50,
    )

    assert tuple(signature(dry_run_pulse).parameters) == (
        "model",
        "frequency_hz",
        "amplitude_vpp",
        "pulse_width_s",
        "offset_v",
        "edge_time_s",
        "load",
        "phase_deg",
        "leading_edge_s",
        "trailing_edge_s",
        "channel",
        "am",
        "pwm",
        "burst",
        "sum",
        )
    assert result.model == "33521B"
    assert result.canonical_model_id == "keysight-33521b"
    assert result.frequency_hz == 1000.0
    assert result.amplitude_vpp == 0.1
    assert result.offset_v == 0.0
    assert result.pulse_width_s == 0.0001
    assert result.edge_time_s == 1e-8
    assert result.leading_edge_s == 1e-8
    assert result.trailing_edge_s == 1e-8
    assert result.load == "50"
    assert result.commands == (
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
        "OUTPut1:LOAD 50",
        "SOURce1:VOLTage:UNIT VPP",
        "SOURce1:FUNCtion:PULSe:HOLD WIDTh",
        "SOURce1:FUNCtion:PULSe:TRANsition:BOTH MINimum",
        "SOURce1:FUNCtion:PULSe:WIDTh MINimum",
        "SOURce1:FUNCtion PULSe",
        "SOURce1:FREQuency 1000",
        "SOURce1:FUNCtion:PULSe:WIDTh 0.0001",
        "SOURce1:FUNCtion:PULSe:TRANsition:BOTH 1e-08",
        "SOURce1:VOLTage 0.1",
        "SOURce1:VOLTage:OFFSet 0",
        "UNIT:ANGLe DEGree",
        "SOURce1:PHASe 0",
    )
    assert result.executed is False
    assert result.output_state == "off"


def test_dry_run_pulse_internal_pwm_returns_ordered_output_off_plan():
    result = dry_run_pulse(
        "keysight-33521b",
        1000,
        1,
        0.0001,
        edge_time_s=50e-9,
        pwm=PWMConfig(5, 0.00002),
    )

    assert result.pwm == PWMConfig(5.0, 0.00002)
    assert result.commands[-5:] == (
        "SOURce1:PWM:SOURce INTernal",
        "SOURce1:PWM:INTernal:FUNCtion SINusoid",
        "SOURce1:PWM:INTernal:FREQuency 5",
        "SOURce1:PWM:DEViation 2e-05",
        "SOURce1:PWM:STATe ON",
    )
    assert result.commands[0] == "OUTPut1 OFF"
    assert "SOURce1:PWM:STATe OFF" in result.commands
    assert "OUTPut1 ON" not in result.commands
    assert result.output_state == "off"


def test_dry_run_pulse_rejects_am_and_pwm_together():
    with pytest.raises(WaveformParameterError, match="cannot be configured"):
        dry_run_pulse(
            "keysight-33521b",
            1000,
            1,
            0.0001,
            edge_time_s=50e-9,
            am=AMConfig(10, 50),
            pwm=PWMConfig(5, 0.00002),
        )


def test_dry_run_pulse_rejects_invalid_timing_relationship():
    with pytest.raises(WaveformParameterError):
        dry_run_pulse(
            "keysight-33521b",
            30_000_000,
            0.1,
            100e-9,
            0,
            1e-6,
        )


def test_dry_run_dc_returns_validated_hardware_free_command_preview():
    result = dry_run_dc("keysight-33521b", 1.5, 50)

    assert tuple(signature(dry_run_dc).parameters) == (
        "model",
        "voltage_v",
        "load",
        "channel",
    )
    assert result.model == "33521B"
    assert result.canonical_model_id == "keysight-33521b"
    assert result.voltage_v == 1.5
    assert result.load == "50"
    assert result.commands == (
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
        "SOURce1:FUNCtion DC",
        "SOURce1:VOLTage:OFFSet 1.5",
    )
    assert result.executed is False
    assert result.output_state == "off"


def test_dry_run_noise_returns_validated_hardware_free_command_preview():
    result = dry_run_noise(
        "keysight-33521b",
        0.1,
        1_000_000,
        0,
        50,
    )

    assert tuple(signature(dry_run_noise).parameters) == (
        "model",
        "amplitude_vpp",
        "bandwidth_hz",
        "offset_v",
        "load",
        "channel",
    )
    assert result.model == "33521B"
    assert result.canonical_model_id == "keysight-33521b"
    assert result.amplitude_vpp == 0.1
    assert result.offset_v == 0.0
    assert result.bandwidth_hz == 1_000_000.0
    assert result.load == "50"
    assert result.commands == (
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
        "SOURce1:FUNCtion NOISe",
        "SOURce1:FUNCtion:NOISe:BANDwidth 1000000",
        "SOURce1:VOLTage 0.1",
        "SOURce1:VOLTage:OFFSet 0",
    )
    assert result.executed is False
    assert result.output_state == "off"


def test_dry_run_prbs_returns_validated_hardware_free_command_preview():
    result = dry_run_prbs(
        "keysight-33521b",
        1_000_000,
        0.1,
        "pn9",
        0,
        8.4e-9,
        50,
    )

    assert tuple(signature(dry_run_prbs).parameters) == (
        "model",
        "bit_rate_bps",
        "amplitude_vpp",
        "pattern",
        "offset_v",
        "edge_time_s",
        "load",
        "channel",
        "burst",
    )
    assert result.model == "33521B"
    assert result.canonical_model_id == "keysight-33521b"
    assert result.bit_rate_bps == 1_000_000.0
    assert result.amplitude_vpp == 0.1
    assert result.pattern == "PN9"
    assert result.offset_v == 0.0
    assert result.edge_time_s == 8.4e-9
    assert result.load == "50"
    assert result.commands == (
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
        "SOURce1:FUNCtion PRBS",
        "SOURce1:FUNCtion:PRBS:BRATe 1000000",
        "SOURce1:FUNCtion:PRBS:DATA PN9",
        "SOURce1:FUNCtion:PRBS:TRANsition:BOTH 8.4e-09",
        "SOURce1:VOLTage 0.1",
        "SOURce1:VOLTage:OFFSet 0",
    )
    assert result.executed is False
    assert result.output_state == "off"


def test_counted_burst_sine_returns_canonical_ordered_plan() -> None:
    result = dry_run_sine(
        "keysight-33521b",
        1000,
        0.1,
        burst=CountedBurstConfig(2, 0.01),
    )

    assert result.burst == CountedBurstConfig(2, 0.01)
    assert result.commands[0] == "OUTPut1 OFF"
    assert result.commands[7] == "SOURce1:BURSt:STATe OFF"
    assert result.commands[-6:] == (
        "SOURce1:BURSt:MODE TRIGgered",
        "SOURce1:BURSt:NCYCles 2",
        "SOURce1:BURSt:INTernal:PERiod 0.01",
        "SOURce1:BURSt:PHASe 0",
        "TRIGger1:SOURce IMMediate",
        "SOURce1:BURSt:STATe ON",
    )
    assert "OUTPut1 ON" not in result.commands


def test_dry_run_prbs_rejects_edge_time_longer_than_bit_period():
    with pytest.raises(WaveformParameterError):
        dry_run_prbs(
            "keysight-33521b",
            50_000_000,
            0.1,
            "PN7",
            0,
            21e-9,
        )


@pytest.mark.parametrize(
    ("runner", "arguments"),
    [
        (dry_run_sine, (1000, 0.1)),
        (dry_run_square, (1000, 0.1, 0, 50, 50)),
        (dry_run_ramp, (1000, 0.1, 0, 25, 50)),
        (dry_run_triangle, (1000, 0.1, 0, 50)),
        (dry_run_pulse, (1000, 0.1, 0.0001, 0, 1e-8, 50)),
        (dry_run_dc, (1.5, 50)),
        (dry_run_noise, (0.1, 100000, 0, 50)),
        (dry_run_prbs, (1_000_000, 0.1, "PN9", 0, 8.4e-9, 50)),
    ],
)
def test_basic_waveform_dry_runs_target_only_channel_two(runner, arguments):
    result = runner("keysight-33512b", *arguments, channel=2)

    assert result.channel == 2
    assert all("SOURce1" not in command for command in result.commands)
    assert all("OUTPut1" not in command for command in result.commands)
    assert any("SOURce2" in command or "OUTPut2" in command for command in result.commands)
