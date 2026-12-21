import json
from types import SimpleNamespace

import pytest

import wavegen_tool_cli.cli as cli_module
from wavegen_tool_cli.cli import ExitCode, main

from cli_fakes import (
    FakeManager,
    install_fake_manager,
    setup_fake_manager,
)


def test_configure_sine_counted_burst_dry_run_json(capsys) -> None:
    exit_code = main(
        [
            "configure-sine",
            "--frequency-hz",
            "1000",
            "--amplitude-vpp",
            "0.1",
            "--burst-count",
            "2",
            "--burst-period-s",
            "0.01",
            "--dry-run",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert payload["burst_enabled"] is True
    assert payload["burst_count"] == 2
    assert payload["burst_period_s"] == 0.01
    assert payload["burst_trigger_source"] == "immediate"
    assert payload["burst_trigger_timer_s"] is None
    assert payload["burst_mode"] == "counted"
    assert payload["burst_start_phase_deg"] == 0.0
    assert payload["commands"][0] == "OUTPut1 OFF"
    assert payload["commands"][-1] == "SOURce1:BURSt:STATe ON"
    assert "OUTPut1 ON" not in payload["commands"]


def test_configure_sine_external_counted_burst_dry_run_json(capsys) -> None:
    exit_code = main(
        [
            "configure-sine",
            "--frequency-hz",
            "1000",
            "--amplitude-vpp",
            "0.1",
            "--burst-count",
            "5",
            "--burst-trigger-source",
            "external",
            "--burst-start-phase-deg",
            "90",
            "--burst-trigger-delay-s",
            "0",
            "--dry-run",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert payload["burst_mode"] == "counted"
    assert payload["burst_count"] == 5
    assert payload["burst_trigger_source"] == "external"
    assert payload["burst_trigger_slope"] == "positive"
    assert payload["burst_period_s"] is None
    assert payload["burst_trigger_timer_s"] is None
    assert payload["burst_start_phase_deg"] == 90
    assert payload["burst_trigger_delay_s"] == 0
    assert payload["commands"][-7:] == [
        "SOURce1:BURSt:MODE TRIGgered",
        "SOURce1:BURSt:NCYCles 5",
        "SOURce1:BURSt:PHASe 90",
        "TRIGger1:DELay 0",
        "TRIGger1:SOURce EXTernal",
        "TRIGger1:SLOPe POSitive",
        "SOURce1:BURSt:STATe ON",
    ]
    assert not any(
        "BURSt:INTernal:PERiod" in command or "TRIGger1:TIMer" in command
        for command in payload["commands"]
    )
    assert payload["output_state"] == "off"
    assert "OUTPut1 ON" not in payload["commands"]


def test_configure_sine_gated_burst_dry_run_json(capsys) -> None:
    exit_code = main(
        [
            "configure-sine",
            "--frequency-hz",
            "1000",
            "--amplitude-vpp",
            "0.1",
            "--gated-burst",
            "--gate-polarity",
            "inverted",
            "--burst-start-phase-deg",
            "-45.1",
            "--dry-run",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert payload["burst_enabled"] is True
    assert payload["burst_mode"] == "gated"
    assert payload["burst_gate_polarity"] == "inverted"
    assert payload["burst_start_phase_deg"] == -45.1
    assert "burst_count" not in payload
    assert payload["commands"][-4:] == [
        "SOURce1:BURSt:MODE GATed",
        "SOURce1:BURSt:GATE:POLarity INVerted",
        "SOURce1:BURSt:PHASe -45.1",
        "SOURce1:BURSt:STATe ON",
    ]
    assert not any(
        any(
            token in command
            for token in (
                "BURSt:NCYCles",
                "BURSt:INTernal:PERiod",
                "TRIGger1:SOURce",
                "TRIGger1:SLOPe",
                "TRIGger1:TIMer",
            )
        )
        for command in payload["commands"]
    )
    assert payload["output_state"] == "off"
    assert "OUTPut1 ON" not in payload["commands"]


def test_configure_sine_internal_sum_dry_run_json(capsys) -> None:
    exit_code = main(
        [
            "configure-sine",
            "--dry-run",
            "--model",
            "keysight-33521b",
            "--frequency-hz",
            "1000",
            "--amplitude-vpp",
            "0.1",
            "--sum-frequency",
            "1234",
            "--sum-amplitude-percent",
            "20",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert payload["sum_enabled"] is True
    assert payload["sum_frequency_hz"] == 1234.0
    assert payload["sum_amplitude_percent"] == 20.0
    assert payload["commands"][-5:] == [
        "SOURce1:SUM:SOURce INTernal",
        "SOURce1:SUM:INTernal:FUNCtion SINusoid",
        "SOURce1:SUM:INTernal:FREQuency 1234",
        "SOURce1:SUM:AMPLitude 20",
        "SOURce1:SUM:STATe ON",
    ]
    assert payload["output_state"] == "off"
    assert "OUTPut1 ON" not in payload["commands"]


def test_configure_sine_dry_run_cli_forwards_registered_model(
    monkeypatch, capsys
):
    manager, manager_calls = setup_fake_manager(monkeypatch)
    dry_run_calls = []

    def fake_dry_run_sine(*args, **kwargs):
        dry_run_calls.append(args)
        return SimpleNamespace(
            model="33510B",
            canonical_model_id="keysight-33510b",
            frequency_hz=1000.0,
            amplitude_vpp=0.1,
            offset_v=0.0,
            load="50",
            phase_deg=0.0,
            commands=(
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
            ),
            executed=False,
            output_state="off",
        )

    def fail_live_configure_sine(*args, **kwargs):
        raise AssertionError(f"live configure_sine must not be called: {args}")

    monkeypatch.setattr(cli_module, "dry_run_sine", fake_dry_run_sine)
    monkeypatch.setattr(
        cli_module,
        "configure_sine",
        fail_live_configure_sine,
    )

    exit_code = main(
        [
            "configure-sine",
            "--dry-run",
            "--model",
            "keysight-33510b",
            "--frequency-hz",
            "1000",
            "--amplitude-vpp",
            "0.1",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert dry_run_calls == [
        ("keysight-33510b", "1000", 0.1, 0.0, "50", 0.0)
    ]
    assert manager_calls == []
    assert manager.opened_resources == []
    assert payload == {
        "success": True,
        "action": "configure-sine",
        "mode": "dry-run",
        "channel": 1,
        "model": "33510B",
        "canonical_model_id": "keysight-33510b",
        "frequency_hz": 1000.0,
        "amplitude_vpp": 0.1,
        "offset_v": 0.0,
        "phase_deg": 0.0,
        "load": "50",
        "commands": [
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
        ],
        "executed": False,
        "output_state": "off",
        "error": None,
    }


def test_configure_sine_internal_am_dry_run_emits_ordered_json_without_visa(
    monkeypatch,
    capsys,
):
    manager, manager_calls = setup_fake_manager(monkeypatch)

    exit_code = main(
        [
            "configure-sine",
            "--dry-run",
            "--model",
            "keysight-33512b",
            "--channel",
            "2",
            "--frequency-hz",
            "1000000",
            "--amplitude-vpp",
            "0.1",
            "--am-frequency",
            "1000",
            "--am-depth",
            "50",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert manager_calls == []
    assert manager.opened_resources == []
    assert payload["am_enabled"] is True
    assert payload["am_frequency_hz"] == 1000.0
    assert payload["am_shape"] == "sine"
    assert payload["am_depth_percent"] == 50.0
    assert payload["am_type"] == "normal"
    assert payload["output_state"] == "off"
    assert payload["commands"][:10] == [
        "OUTPut2 OFF",
        "SOURce2:AM:STATe OFF",
        "SOURce2:FM:STATe OFF",
        "SOURce2:PM:STATe OFF",
        "SOURce2:FSKey:STATe OFF",
        "SOURce2:BPSK:STATe OFF",
        "SOURce2:PWM:STATe OFF",
        "SOURce2:BURSt:STATe OFF",
        "SOURce2:SUM:STATe OFF",
        "SOURce2:FREQuency:MODE CW",
    ]
    assert payload["commands"][-6:] == [
        "SOURce2:AM:SOURce INTernal",
        "SOURce2:AM:DSSC OFF",
        "SOURce2:AM:INTernal:FUNCtion SINusoid",
        "SOURce2:AM:INTernal:FREQuency 1000",
        "SOURce2:AM:DEPTh 50",
        "SOURce2:AM:STATe ON",
    ]
    assert "OUTPut2 ON" not in payload["commands"]


@pytest.mark.parametrize(
    ("carrier", "mode", "shape", "settings"),
    [
        ("sine", "am", "square", ["--am-depth", "50"]),
        ("sine", "fm", "up-ramp", ["--fm-deviation", "50"]),
        ("sine", "pm", "triangle", ["--pm-deviation-deg", "50"]),
        ("pulse", "pwm", "down-ramp", ["--pulse-width-s", "0.0001", "--pwm-deviation-s", "0.00002"]),
        ("sine", "sum", "square", ["--sum-amplitude-percent", "20"]),
    ],
)
def test_cli_modulation_shape_options_and_outputs(carrier, mode, shape, settings, capsys):
    arguments = [
        f"configure-{carrier}", "--frequency-hz", "1000", "--amplitude-vpp", "0.1",
        f"--{mode}-frequency", "10", f"--{mode}-shape", shape, *settings,
    ]

    assert main([*arguments, "--dry-run", "--json"]) == ExitCode.SUCCESS
    plan = json.loads(capsys.readouterr().out)
    assert plan[f"{mode}_shape"] == shape
    assert plan["executed"] is False

    assert main([*arguments, "--simulate", "--verify-readback", "--json"]) == ExitCode.SUCCESS
    result = json.loads(capsys.readouterr().out)
    assert result[f"{mode}_shape"] == shape
    assert result["readback_verified"] is True
    assert result["output_state"] == "off"


def test_configure_sine_internal_fm_dry_run_emits_ordered_json_without_visa(
    monkeypatch,
    capsys,
):
    manager, manager_calls = setup_fake_manager(monkeypatch)

    exit_code = main(
        [
            "configure-sine",
            "--dry-run",
            "--model",
            "keysight-33512b",
            "--channel",
            "2",
            "--frequency-hz",
            "1000000",
            "--amplitude-vpp",
            "0.1",
            "--fm-frequency",
            "1000",
            "--fm-deviation",
            "100000",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert manager_calls == []
    assert manager.opened_resources == []
    assert payload["fm_enabled"] is True
    assert payload["fm_frequency_hz"] == 1000.0
    assert payload["fm_deviation_hz"] == 100000.0
    assert payload["output_state"] == "off"
    assert payload["commands"][:10] == [
        "OUTPut2 OFF",
        "SOURce2:AM:STATe OFF",
        "SOURce2:FM:STATe OFF",
        "SOURce2:PM:STATe OFF",
        "SOURce2:FSKey:STATe OFF",
        "SOURce2:BPSK:STATe OFF",
        "SOURce2:PWM:STATe OFF",
        "SOURce2:BURSt:STATe OFF",
        "SOURce2:SUM:STATe OFF",
        "SOURce2:FREQuency:MODE CW",
    ]
    assert payload["commands"][-5:] == [
        "SOURce2:FM:SOURce INTernal",
        "SOURce2:FM:INTernal:FUNCtion SINusoid",
        "SOURce2:FM:INTernal:FREQuency 1000",
        "SOURce2:FM:DEViation 100000",
        "SOURce2:FM:STATe ON",
    ]
    assert "OUTPut2 ON" not in payload["commands"]


def test_configure_sine_internal_pm_dry_run_emits_ordered_json_without_visa(
    monkeypatch,
    capsys,
):
    manager, manager_calls = setup_fake_manager(monkeypatch)

    exit_code = main(
        [
            "configure-sine",
            "--dry-run",
            "--model",
            "keysight-33512b",
            "--channel",
            "2",
            "--frequency-hz",
            "100000",
            "--amplitude-vpp",
            "0.1",
            "--pm-frequency",
            "1000",
            "--pm-deviation-deg",
            "90",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert manager_calls == []
    assert manager.opened_resources == []
    assert payload["pm_enabled"] is True
    assert payload["pm_frequency_hz"] == 1000.0
    assert payload["pm_deviation_deg"] == 90.0
    assert payload["output_state"] == "off"
    assert payload["commands"][:10] == [
        "OUTPut2 OFF",
        "SOURce2:AM:STATe OFF",
        "SOURce2:FM:STATe OFF",
        "SOURce2:PM:STATe OFF",
        "SOURce2:FSKey:STATe OFF",
        "SOURce2:BPSK:STATe OFF",
        "SOURce2:PWM:STATe OFF",
        "SOURce2:BURSt:STATe OFF",
        "SOURce2:SUM:STATe OFF",
        "SOURce2:FREQuency:MODE CW",
    ]
    assert payload["commands"][-5:] == [
        "SOURce2:PM:SOURce INTernal",
        "SOURce2:PM:INTernal:FUNCtion SINusoid",
        "SOURce2:PM:INTernal:FREQuency 1000",
        "SOURce2:PM:DEViation 90",
        "SOURce2:PM:STATe ON",
    ]
    assert "OUTPut2 ON" not in payload["commands"]


def test_configure_sine_internal_fsk_dry_run_emits_channelized_output_without_visa(
    monkeypatch,
    capsys,
):
    manager, manager_calls = setup_fake_manager(monkeypatch)
    arguments = [
        "configure-sine",
        "--dry-run",
        "--model",
        "keysight-33512b",
        "--channel",
        "2",
        "--frequency-hz",
        "1000000",
        "--amplitude-vpp",
        "0.1",
        "--fsk-hop-frequency",
        "500000",
        "--fsk-rate",
        "80000",
    ]

    exit_code = main([*arguments, "--json"])

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert manager_calls == []
    assert manager.opened_resources == []
    assert payload["fsk_enabled"] is True
    assert payload["fsk_hop_frequency_hz"] == 500000.0
    assert payload["fsk_rate_hz"] == 80000.0
    assert payload["output_state"] == "off"
    assert payload["commands"][:10] == [
        "OUTPut2 OFF",
        "SOURce2:AM:STATe OFF",
        "SOURce2:FM:STATe OFF",
        "SOURce2:PM:STATe OFF",
        "SOURce2:FSKey:STATe OFF",
        "SOURce2:BPSK:STATe OFF",
        "SOURce2:PWM:STATe OFF",
        "SOURce2:BURSt:STATe OFF",
        "SOURce2:SUM:STATe OFF",
        "SOURce2:FREQuency:MODE CW",
    ]
    assert payload["commands"][-4:] == [
        "SOURce2:FSKey:SOURce INTernal",
        "SOURce2:FSKey:FREQuency 500000",
        "SOURce2:FSKey:INTernal:RATE 80000",
        "SOURce2:FSKey:STATe ON",
    ]
    assert "OUTPut2 ON" not in payload["commands"]

    assert main(arguments) == ExitCode.SUCCESS
    human_output = capsys.readouterr().out
    assert "FSK hop frequency (Hz): 500000.0" in human_output
    assert "FSK rate (Hz): 80000.0" in human_output
    assert manager_calls == []


def test_configure_sine_internal_bpsk_dry_run_emits_channelized_output_without_visa(
    monkeypatch,
    capsys,
):
    manager, manager_calls = setup_fake_manager(monkeypatch)
    arguments = [
        "configure-sine",
        "--dry-run",
        "--model",
        "keysight-33512b",
        "--channel",
        "2",
        "--frequency-hz",
        "1000000",
        "--amplitude-vpp",
        "0.1",
        "--bpsk-phase-shift-deg",
        "180",
        "--bpsk-rate",
        "1000",
    ]

    exit_code = main([*arguments, "--json"])

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert manager_calls == []
    assert manager.opened_resources == []
    assert payload["bpsk_enabled"] is True
    assert payload["bpsk_phase_shift_deg"] == 180.0
    assert payload["bpsk_rate_hz"] == 1000.0
    assert payload["output_state"] == "off"
    assert payload["commands"][:10] == [
        "OUTPut2 OFF",
        "SOURce2:AM:STATe OFF",
        "SOURce2:FM:STATe OFF",
        "SOURce2:PM:STATe OFF",
        "SOURce2:FSKey:STATe OFF",
        "SOURce2:BPSK:STATe OFF",
        "SOURce2:PWM:STATe OFF",
        "SOURce2:BURSt:STATe OFF",
        "SOURce2:SUM:STATe OFF",
        "SOURce2:FREQuency:MODE CW",
    ]
    assert payload["commands"][-4:] == [
        "SOURce2:BPSK:SOURce INTernal",
        "SOURce2:BPSK:PHASe 180",
        "SOURce2:BPSK:INTernal:RATE 1000",
        "SOURce2:BPSK:STATe ON",
    ]
    assert "OUTPut2 ON" not in payload["commands"]

    assert main(arguments) == ExitCode.SUCCESS
    human_output = capsys.readouterr().out
    assert "BPSK phase shift (degrees): 180.0" in human_output
    assert "BPSK rate (Hz): 1000.0" in human_output
    assert manager_calls == []


def test_internal_fm_dry_run_human_output_reports_frequency_and_deviation(
    monkeypatch,
    capsys,
):
    manager, manager_calls = setup_fake_manager(monkeypatch)

    exit_code = main(
        [
            "configure-sine",
            "--dry-run",
            "--frequency-hz",
            "1000000",
            "--amplitude-vpp",
            "0.1",
            "--fm-frequency",
            "1000",
            "--fm-deviation",
            "100000",
        ]
    )

    output = capsys.readouterr().out
    assert exit_code == ExitCode.SUCCESS
    assert manager_calls == []
    assert "FM modulation frequency (Hz): 1000.0" in output
    assert "FM deviation (Hz): 100000.0" in output


def test_configure_square_dry_run_cli_emits_hardware_free_json(
    monkeypatch, capsys
):
    manager, manager_calls = setup_fake_manager(monkeypatch)
    dry_run_calls = []

    def fake_dry_run_square(*args, **kwargs):
        dry_run_calls.append(args)
        return SimpleNamespace(
            model="33521B",
            canonical_model_id="keysight-33521b",
            frequency_hz=1000.0,
            amplitude_vpp=0.1,
            offset_v=0.0,
            duty_cycle_percent=50.0,
            load="50",
            phase_deg=0.0,
            commands=(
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
            ),
            executed=False,
            output_state="off",
        )

    def fail_live_configure_square(*args, **kwargs):
        raise AssertionError(f"live configure_square must not be called: {args}")

    monkeypatch.setattr(cli_module, "dry_run_square", fake_dry_run_square)
    monkeypatch.setattr(
        cli_module,
        "configure_square",
        fail_live_configure_square,
    )

    exit_code = main(
        [
            "configure-square",
            "--dry-run",
            "--model",
            "keysight-33521b",
            "--frequency-hz",
            "1000",
            "--amplitude-vpp",
            "0.1",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert dry_run_calls == [
        ("keysight-33521b", "1000", 0.1, 0.0, "50", "50", 0.0)
    ]
    assert manager_calls == []
    assert manager.opened_resources == []
    assert payload == {
        "success": True,
        "action": "configure-square",
        "mode": "dry-run",
        "channel": 1,
        "model": "33521B",
        "canonical_model_id": "keysight-33521b",
        "frequency_hz": 1000.0,
        "amplitude_vpp": 0.1,
        "offset_v": 0.0,
        "phase_deg": 0.0,
        "duty_cycle_percent": 50.0,
        "load": "50",
        "commands": [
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
        ],
        "executed": False,
        "output_state": "off",
        "error": None,
    }


def test_configure_ramp_dry_run_cli_emits_hardware_free_json(
    monkeypatch, capsys
):
    manager, manager_calls = setup_fake_manager(monkeypatch)
    dry_run_calls = []

    def fake_dry_run_ramp(*args, **kwargs):
        dry_run_calls.append(args)
        return SimpleNamespace(
            model="33521B",
            canonical_model_id="keysight-33521b",
            frequency_hz=1000.0,
            amplitude_vpp=0.1,
            offset_v=0.0,
            symmetry_percent=25.0,
            load="50",
            phase_deg=0.0,
            commands=(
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
            ),
            executed=False,
            output_state="off",
        )

    def fail_live_configure_ramp(*args, **kwargs):
        raise AssertionError(f"live configure_ramp must not be called: {args}")

    monkeypatch.setattr(cli_module, "dry_run_ramp", fake_dry_run_ramp)
    monkeypatch.setattr(
        cli_module,
        "configure_ramp",
        fail_live_configure_ramp,
    )

    exit_code = main(
        [
            "configure-ramp",
            "--dry-run",
            "--model",
            "keysight-33521b",
            "--frequency-hz",
            "1000",
            "--amplitude-vpp",
            "0.1",
            "--symmetry-percent",
            "25",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert dry_run_calls == [
        ("keysight-33521b", "1000", 0.1, 0.0, "25", "50", 0.0)
    ]
    assert manager_calls == []
    assert manager.opened_resources == []
    assert payload == {
        "success": True,
        "action": "configure-ramp",
        "mode": "dry-run",
        "channel": 1,
        "model": "33521B",
        "canonical_model_id": "keysight-33521b",
        "frequency_hz": 1000.0,
        "amplitude_vpp": 0.1,
        "offset_v": 0.0,
        "phase_deg": 0.0,
        "symmetry_percent": 25.0,
        "load": "50",
        "commands": [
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
        ],
        "executed": False,
        "output_state": "off",
        "error": None,
    }


def test_configure_triangle_dry_run_cli_emits_hardware_free_json(
    monkeypatch, capsys
):
    manager, manager_calls = setup_fake_manager(monkeypatch)

    exit_code = main(
        [
            "configure-triangle",
            "--dry-run",
            "--model",
            "keysight-33521b",
            "--frequency-hz",
            "1000",
            "--amplitude-vpp",
            "0.1",
            "--offset-v",
            "0.2",
            "--load",
            "high-z",
            "--json",
        ]
    )

    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert exit_code == ExitCode.SUCCESS
    assert manager_calls == []
    assert manager.opened_resources == []
    assert payload == {
        "success": True,
        "action": "configure-triangle",
        "mode": "dry-run",
        "channel": 1,
        "model": "33521B",
        "canonical_model_id": "keysight-33521b",
        "frequency_hz": 1000.0,
        "amplitude_vpp": 0.1,
        "offset_v": 0.2,
        "phase_deg": 0.0,
        "load": "high-z",
        "commands": [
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
        ],
        "executed": False,
        "output_state": "off",
        "error": None,
    }


def test_configure_pulse_dry_run_cli_emits_hardware_free_json(
    monkeypatch, capsys
):
    manager, manager_calls = setup_fake_manager(monkeypatch)
    dry_run_calls = []

    def fake_dry_run_pulse(*args, **kwargs):
        dry_run_calls.append(args)
        return SimpleNamespace(
            model="33521B",
            canonical_model_id="keysight-33521b",
            frequency_hz=1000.0,
            amplitude_vpp=0.1,
            offset_v=0.0,
            pulse_width_s=0.0001,
            edge_time_s=1e-8,
            leading_edge_s=1e-8,
            trailing_edge_s=1e-8,
            load="50",
            phase_deg=0.0,
            commands=(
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
                "SOURce1:FUNCtion PULSe",
                "SOURce1:FREQuency 1000",
                "SOURce1:FUNCtion:PULSe:WIDTh 0.0001",
                "SOURce1:FUNCtion:PULSe:TRANsition:BOTH 1e-08",
                "SOURce1:VOLTage 0.1",
                "SOURce1:VOLTage:OFFSet 0",
                "UNIT:ANGLe DEGree",
                "SOURce1:PHASe 0",
            ),
            executed=False,
            output_state="off",
        )

    def fail_live_configure_pulse(*args, **kwargs):
        raise AssertionError(f"live configure_pulse must not be called: {args}")

    monkeypatch.setattr(cli_module, "dry_run_pulse", fake_dry_run_pulse)
    monkeypatch.setattr(
        cli_module,
        "configure_pulse",
        fail_live_configure_pulse,
    )

    exit_code = main(
        [
            "configure-pulse",
            "--dry-run",
            "--model",
            "keysight-33521b",
            "--frequency-hz",
            "1000",
            "--amplitude-vpp",
            "0.1",
            "--pulse-width-s",
            "0.0001",
            "--edge-time-s",
            "0.00000001",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert dry_run_calls == [
        (
            "keysight-33521b",
            "1000",
            0.1,
            "0.0001",
            0.0,
            "0.00000001",
            "50",
            0.0,
            None,
            None,
        )
    ]
    assert manager_calls == []
    assert manager.opened_resources == []
    assert payload == {
        "success": True,
        "action": "configure-pulse",
        "mode": "dry-run",
        "channel": 1,
        "model": "33521B",
        "canonical_model_id": "keysight-33521b",
        "frequency_hz": 1000.0,
        "amplitude_vpp": 0.1,
        "offset_v": 0.0,
        "phase_deg": 0.0,
        "pulse_width_s": 0.0001,
        "edge_time_s": 1e-8,
        "leading_edge_s": 1e-8,
        "trailing_edge_s": 1e-8,
        "load": "50",
        "commands": [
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
            "SOURce1:FUNCtion PULSe",
            "SOURce1:FREQuency 1000",
            "SOURce1:FUNCtion:PULSe:WIDTh 0.0001",
            "SOURce1:FUNCtion:PULSe:TRANsition:BOTH 1e-08",
            "SOURce1:VOLTage 0.1",
            "SOURce1:VOLTage:OFFSet 0",
            "UNIT:ANGLe DEGree",
            "SOURce1:PHASe 0",
        ],
        "executed": False,
        "output_state": "off",
        "error": None,
    }


def test_configure_pulse_internal_pwm_dry_run_emits_json_and_human_output(
    monkeypatch,
    capsys,
):
    manager, manager_calls = setup_fake_manager(monkeypatch)
    arguments = [
        "configure-pulse",
        "--dry-run",
        "--model",
        "keysight-33521b",
        "--frequency-hz",
        "1000",
        "--pulse-width-s",
        "0.0001",
        "--amplitude-vpp",
        "1",
        "--edge-time-s",
        "0.00000005",
        "--pwm-frequency",
        "5",
        "--pwm-deviation-s",
        "0.00002",
        "--pwm-shape",
        "down-ramp",
    ]

    assert main([*arguments, "--json"]) == ExitCode.SUCCESS
    payload = json.loads(capsys.readouterr().out)
    assert payload["pwm_enabled"] is True
    assert payload["pwm_shape"] == "down-ramp"
    assert payload["pwm_frequency_hz"] == 5.0
    assert payload["pwm_deviation_s"] == 0.00002
    assert payload["commands"][-5:] == [
        "SOURce1:PWM:SOURce INTernal",
        "SOURce1:PWM:INTernal:FUNCtion NRAMp",
        "SOURce1:PWM:INTernal:FREQuency 5",
        "SOURce1:PWM:DEViation 2e-05",
        "SOURce1:PWM:STATe ON",
    ]
    assert payload["output_state"] == "off"
    assert "OUTPut1 ON" not in payload["commands"]

    assert main(arguments) == ExitCode.SUCCESS
    human_output = capsys.readouterr().out
    assert "PWM modulation shape: down-ramp" in human_output
    assert "PWM modulation frequency (Hz): 5.0" in human_output
    assert "PWM width deviation (seconds): 2e-05" in human_output
    assert manager_calls == []
    assert manager.opened_resources == []


def test_configure_dc_dry_run_cli_emits_hardware_free_json(
    monkeypatch, capsys
):
    manager, manager_calls = setup_fake_manager(monkeypatch)
    dry_run_calls = []

    def fake_dry_run_dc(*args, **kwargs):
        dry_run_calls.append(args)
        return SimpleNamespace(
            model="33521B",
            canonical_model_id="keysight-33521b",
            voltage_v=1.5,
            load="50",
            commands=(
                "OUTPut1 OFF",
                "SOURce1:AM:STATe OFF",
                "SOURce1:FM:STATe OFF",
                "SOURce1:PM:STATe OFF",
                "SOURce1:FSKey:STATe OFF",
        "SOURce1:BPSK:STATe OFF",
        "SOURce1:PWM:STATe OFF",
        "OUTPut1:LOAD 50",
                "SOURce1:FUNCtion DC",
                "SOURce1:VOLTage:OFFSet 1.5",
            ),
            executed=False,
            output_state="off",
        )

    def fail_live_configure_dc(*args, **kwargs):
        raise AssertionError(f"live configure_dc must not be called: {args}")

    monkeypatch.setattr(cli_module, "dry_run_dc", fake_dry_run_dc)
    monkeypatch.setattr(cli_module, "configure_dc", fail_live_configure_dc)

    exit_code = main(
        [
            "configure-dc",
            "--dry-run",
            "--model",
            "keysight-33521b",
            "--voltage-v",
            "1.5",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert dry_run_calls == [("keysight-33521b", "1.5", "50")]
    assert manager_calls == []
    assert manager.opened_resources == []
    assert payload == {
        "success": True,
        "action": "configure-dc",
        "mode": "dry-run",
        "channel": 1,
        "model": "33521B",
        "canonical_model_id": "keysight-33521b",
        "voltage_v": 1.5,
        "load": "50",
        "commands": [
            "OUTPut1 OFF",
            "SOURce1:AM:STATe OFF",
            "SOURce1:FM:STATe OFF",
            "SOURce1:PM:STATe OFF",
            "SOURce1:FSKey:STATe OFF",
        "SOURce1:BPSK:STATe OFF",
        "SOURce1:PWM:STATe OFF",
        "OUTPut1:LOAD 50",
            "SOURce1:FUNCtion DC",
            "SOURce1:VOLTage:OFFSet 1.5",
        ],
        "executed": False,
        "output_state": "off",
        "error": None,
    }


def test_configure_noise_dry_run_cli_emits_hardware_free_json(
    monkeypatch, capsys
):
    manager, manager_calls = setup_fake_manager(monkeypatch)
    dry_run_calls = []

    def fake_dry_run_noise(*args, **kwargs):
        dry_run_calls.append(args)
        return SimpleNamespace(
            model="33521B",
            canonical_model_id="keysight-33521b",
            amplitude_vpp=0.1,
            offset_v=0.0,
            bandwidth_hz=1_000_000.0,
            load="50",
            commands=(
                "OUTPut1 OFF",
                "SOURce1:AM:STATe OFF",
                "SOURce1:FM:STATe OFF",
                "SOURce1:PM:STATe OFF",
                "SOURce1:FSKey:STATe OFF",
        "SOURce1:BPSK:STATe OFF",
        "SOURce1:PWM:STATe OFF",
        "OUTPut1:LOAD 50",
                "SOURce1:VOLTage:UNIT VPP",
                "SOURce1:FUNCtion NOISe",
                "SOURce1:FUNCtion:NOISe:BANDwidth 1000000",
                "SOURce1:VOLTage 0.1",
                "SOURce1:VOLTage:OFFSet 0",
            ),
            executed=False,
            output_state="off",
        )

    def fail_live_configure_noise(*args, **kwargs):
        raise AssertionError(f"live configure_noise must not be called: {args}")

    monkeypatch.setattr(cli_module, "dry_run_noise", fake_dry_run_noise)
    monkeypatch.setattr(
        cli_module,
        "configure_noise",
        fail_live_configure_noise,
    )

    exit_code = main(
        [
            "configure-noise",
            "--dry-run",
            "--model",
            "keysight-33521b",
            "--amplitude-vpp",
            "0.1",
            "--bandwidth-hz",
            "1000000",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert dry_run_calls == [
        ("keysight-33521b", 0.1, "1000000", 0.0, "50")
    ]
    assert manager_calls == []
    assert manager.opened_resources == []
    assert payload == {
        "success": True,
        "action": "configure-noise",
        "mode": "dry-run",
        "channel": 1,
        "model": "33521B",
        "canonical_model_id": "keysight-33521b",
        "amplitude_vpp": 0.1,
        "offset_v": 0.0,
        "bandwidth_hz": 1_000_000.0,
        "load": "50",
        "commands": [
            "OUTPut1 OFF",
            "SOURce1:AM:STATe OFF",
            "SOURce1:FM:STATe OFF",
            "SOURce1:PM:STATe OFF",
            "SOURce1:FSKey:STATe OFF",
        "SOURce1:BPSK:STATe OFF",
        "SOURce1:PWM:STATe OFF",
        "OUTPut1:LOAD 50",
            "SOURce1:VOLTage:UNIT VPP",
            "SOURce1:FUNCtion NOISe",
            "SOURce1:FUNCtion:NOISe:BANDwidth 1000000",
            "SOURce1:VOLTage 0.1",
            "SOURce1:VOLTage:OFFSet 0",
        ],
        "executed": False,
        "output_state": "off",
        "error": None,
    }


def test_configure_prbs_dry_run_cli_emits_hardware_free_json(
    monkeypatch, capsys
):
    manager, manager_calls = setup_fake_manager(monkeypatch)
    dry_run_calls = []

    def fake_dry_run_prbs(*args, **kwargs):
        dry_run_calls.append(args)
        return SimpleNamespace(
            model="33521B",
            canonical_model_id="keysight-33521b",
            bit_rate_bps=1_000_000.0,
            amplitude_vpp=0.1,
            pattern="PN9",
            offset_v=0.0,
            edge_time_s=8.4e-9,
            load="50",
            commands=(
                "OUTPut1 OFF",
                "SOURce1:AM:STATe OFF",
                "SOURce1:FM:STATe OFF",
                "SOURce1:PM:STATe OFF",
                "SOURce1:FSKey:STATe OFF",
        "SOURce1:BPSK:STATe OFF",
        "SOURce1:PWM:STATe OFF",
        "OUTPut1:LOAD 50",
                "SOURce1:VOLTage:UNIT VPP",
                "SOURce1:FUNCtion PRBS",
                "SOURce1:FUNCtion:PRBS:BRATe 1000000",
                "SOURce1:FUNCtion:PRBS:DATA PN9",
                "SOURce1:FUNCtion:PRBS:TRANsition:BOTH 8.4e-09",
                "SOURce1:VOLTage 0.1",
                "SOURce1:VOLTage:OFFSet 0",
            ),
            executed=False,
            output_state="off",
        )

    def fail_live_configure_prbs(*args, **kwargs):
        raise AssertionError(f"live configure_prbs must not be called: {args}")

    monkeypatch.setattr(cli_module, "dry_run_prbs", fake_dry_run_prbs)
    monkeypatch.setattr(
        cli_module,
        "configure_prbs",
        fail_live_configure_prbs,
    )

    exit_code = main(
        [
            "configure-prbs",
            "--dry-run",
            "--model",
            "keysight-33521b",
            "--bit-rate-bps",
            "1000000",
            "--amplitude-vpp",
            "0.1",
            "--pattern",
            "pn9",
            "--edge-time-s",
            "0.0000000084",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert dry_run_calls == [
        (
            "keysight-33521b",
            "1000000",
            0.1,
            "PN9",
            0.0,
            "0.0000000084",
            "50",
        )
    ]
    assert manager_calls == []
    assert manager.opened_resources == []
    assert payload == {
        "success": True,
        "action": "configure-prbs",
        "mode": "dry-run",
        "channel": 1,
        "model": "33521B",
        "canonical_model_id": "keysight-33521b",
        "bit_rate_bps": 1_000_000.0,
        "amplitude_vpp": 0.1,
        "pattern": "PN9",
        "offset_v": 0.0,
        "edge_time_s": 8.4e-9,
        "load": "50",
        "commands": [
            "OUTPut1 OFF",
            "SOURce1:AM:STATe OFF",
            "SOURce1:FM:STATe OFF",
            "SOURce1:PM:STATe OFF",
            "SOURce1:FSKey:STATe OFF",
        "SOURce1:BPSK:STATe OFF",
        "SOURce1:PWM:STATe OFF",
        "OUTPut1:LOAD 50",
            "SOURce1:VOLTage:UNIT VPP",
            "SOURce1:FUNCtion PRBS",
            "SOURce1:FUNCtion:PRBS:BRATe 1000000",
            "SOURce1:FUNCtion:PRBS:DATA PN9",
            "SOURce1:FUNCtion:PRBS:TRANsition:BOTH 8.4e-09",
            "SOURce1:VOLTage 0.1",
            "SOURce1:VOLTage:OFFSet 0",
        ],
        "executed": False,
        "output_state": "off",
        "error": None,
    }


@pytest.mark.parametrize(
    ("argv", "expected_action", "specific_field", "specific_value"),
    [
        (
            [
                "configure-square-sweep",
                "--dry-run",
                "--model",
                "keysight-33521b",
                "--start-frequency-hz",
                "1000",
                "--stop-frequency-hz",
                "30000",
                "--spacing",
                "linear",
                "--sweep-time-s",
                "1",
                "--amplitude-vpp",
                "0.1",
                "--duty-cycle-percent",
                "25",
                "--json",
            ],
            "configure-square-sweep",
            "duty_cycle_percent",
            25.0,
        ),
        (
            [
                "configure-ramp-sweep",
                "--dry-run",
                "--model",
                "keysight-33521b",
                "--start-frequency-hz",
                "10000",
                "--stop-frequency-hz",
                "1000",
                "--spacing",
                "logarithmic",
                "--sweep-time-s",
                "2",
                "--amplitude-vpp",
                "0.1",
                "--symmetry-percent",
                "25",
                "--json",
            ],
            "configure-ramp-sweep",
            "symmetry_percent",
            25.0,
        ),
        (
            [
                "configure-triangle-sweep",
                "--dry-run",
                "--model",
                "keysight-33521b",
                "--start-frequency-hz",
                "200000",
                "--stop-frequency-hz",
                "1000",
                "--spacing",
                "logarithmic",
                "--sweep-time-s",
                "2",
                "--amplitude-vpp",
                "0.1",
                "--json",
            ],
            "configure-triangle-sweep",
            "spacing",
            "logarithmic",
        ),
    ],
)
def test_frequency_sweep_dry_run_cli_json_matrix(
    monkeypatch,
    capsys,
    argv,
    expected_action,
    specific_field,
    specific_value,
):
    manager, manager_calls = setup_fake_manager(monkeypatch)

    exit_code = main(argv)

    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert exit_code == ExitCode.SUCCESS
    assert manager_calls == []
    assert manager.opened_resources == []
    assert payload["success"] is True
    assert payload["action"] == expected_action
    assert payload["mode"] == "dry-run"
    assert payload["model"] == "33521B"
    assert payload["canonical_model_id"] == "keysight-33521b"
    assert payload["channel"] == 1
    assert payload["trigger_source"] == "immediate"
    assert payload["output_state"] == "off"
    assert payload[specific_field] == specific_value
    assert payload["commands"][0] == "OUTPut1 OFF"
    assert payload["commands"][-1] == "SOURce1:FREQuency:MODE SWEep"
    assert "SOURce1:FREQuency:MODE CW" not in payload["commands"]
    assert payload["executed"] is False
    assert captured.err == ""


@pytest.mark.parametrize(
    ("command", "extra", "carrier_command", "specific_field", "specific_value"),
    [
        (
            "configure-sine-list-sweep",
            [],
            "SOURce1:FUNCtion SIN",
            None,
            None,
        ),
        (
            "configure-square-list-sweep",
            ["--duty-cycle-percent", "25"],
            "SOURce1:FUNCtion SQUare",
            "duty_cycle_percent",
            25.0,
        ),
        (
            "configure-ramp-list-sweep",
            ["--symmetry-percent", "40"],
            "SOURce1:FUNCtion RAMP",
            "symmetry_percent",
            40.0,
        ),
        (
            "configure-triangle-list-sweep",
            [],
            "SOURce1:FUNCtion TRIangle",
            None,
            None,
        ),
    ],
)
def test_frequency_list_sweep_cli_dry_run_commands(
    capsys,
    command,
    extra,
    carrier_command,
    specific_field,
    specific_value,
) -> None:
    exit_code = main(
        [
            command,
            "--dry-run",
            "--frequencies-hz",
            "7000, 1000, 7000",
            "--dwell-s",
            "0.005",
            "--amplitude-vpp",
            "0.1",
            "--json",
            *extra,
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert payload["action"] == command
    assert payload["frequencies_hz"] == [7000.0, 1000.0, 7000.0]
    assert payload["dwell_s"] == 0.005
    assert payload["trigger_source"] == "immediate"
    assert payload["output_state"] == "off"
    assert carrier_command in payload["commands"]
    assert payload["commands"][-2:] == [
        "TRIGger1:SOURce IMMediate",
        "SOURce1:FREQuency:MODE LIST",
    ]
    if specific_field is not None:
        assert payload[specific_field] == specific_value


def test_frequency_list_sweep_cli_bus_without_dwell(capsys) -> None:
    exit_code = main(
        [
            "configure-sine-list-sweep",
            "--dry-run",
            "--frequencies-hz",
            "1000,3000,7000",
            "--amplitude-vpp",
            "0.1",
            "--trigger-source",
            "bus",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert payload["trigger_source"] == "bus"
    assert payload["dwell_s"] is None
    assert payload["commands"][-3:] == [
        "SOURce1:LIST:FREQuency 1000,3000,7000",
        "TRIGger1:SOURce BUS",
        "SOURce1:FREQuency:MODE LIST",
    ]
    assert all("LIST:DWELl" not in command for command in payload["commands"])


@pytest.mark.parametrize(
    "trigger_options",
    [
        [],
        ["--trigger-source", "bus", "--dwell-s", "0.5"],
    ],
)
def test_frequency_list_sweep_cli_enforces_trigger_dwell_contract(
    capsys,
    trigger_options,
) -> None:
    exit_code = main(
        [
            "configure-sine-list-sweep",
            "--dry-run",
            "--frequencies-hz",
            "1000,3000,7000",
            "--amplitude-vpp",
            "0.1",
            "--json",
            *trigger_options,
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.CLI_USAGE
    assert payload["success"] is False
    assert "dwell" in payload["error"]


def test_frequency_list_sweep_cli_rejects_timer_trigger(capsys) -> None:
    with pytest.raises(SystemExit) as error:
        main(
            [
                "configure-sine-list-sweep",
                "--dry-run",
                "--frequencies-hz",
                "1000,3000,7000",
                "--amplitude-vpp",
                "0.1",
                "--trigger-source",
                "timer",
            ]
        )

    captured = capsys.readouterr()
    assert error.value.code == ExitCode.CLI_USAGE
    assert "invalid choice" in captured.err
    assert "timer" in captured.err
    assert captured.out == ""


@pytest.mark.parametrize("frequencies", ["", "1000,,3000", "1000,nope"])
def test_frequency_list_sweep_cli_rejects_malformed_comma_list(
    capsys,
    frequencies,
) -> None:
    with pytest.raises(SystemExit) as error:
        main(
            [
                "configure-sine-list-sweep",
                "--dry-run",
                "--frequencies-hz",
                frequencies,
                "--dwell-s",
                "0.005",
                "--amplitude-vpp",
                "0.1",
            ]
        )

    captured = capsys.readouterr()
    assert error.value.code == ExitCode.CLI_USAGE
    assert "non-empty comma-separated list of numbers" in captured.err
    assert captured.out == ""


def test_sweep_timer_cli_json_reports_timer_and_ordered_commands(capsys) -> None:
    exit_code = main(
        [
            "configure-sine-sweep",
            "--dry-run",
            "--start-frequency-hz",
            "1000",
            "--stop-frequency-hz",
            "10000",
            "--spacing",
            "linear",
            "--sweep-time-s",
            "1",
            "--amplitude-vpp",
            "0.1",
            "--trigger-source",
            "timer",
            "--trigger-timer-s",
            "1",
            "--trigger-delay-s",
            "0.1",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert payload["trigger_source"] == "timer"
    assert payload["trigger_timer_s"] == 1.0
    assert payload["trigger_slope"] is None
    assert payload["trigger_delay_s"] == 0.1
    assert payload["commands"][-4:] == [
        "TRIGger1:DELay 0.1",
        "TRIGger1:TIMer 1",
        "TRIGger1:SOURce TIMer",
        "SOURce1:FREQuency:MODE SWEep",
    ]


@pytest.mark.parametrize("carrier", ["sine", "square", "ramp", "triangle"])
def test_external_sweep_cli_dry_run_passes_slope(capsys, carrier):
    exit_code = main([
        f"configure-{carrier}-sweep", "--dry-run", "--json",
        "--start-frequency-hz", "2", "--stop-frequency-hz", "8",
        "--spacing", "linear", "--sweep-time-s", "1", "--amplitude-vpp", "0.1",
        "--trigger-source", "external", "--trigger-slope", "negative",
    ])

    assert exit_code == ExitCode.SUCCESS
    payload = json.loads(capsys.readouterr().out)
    assert payload["executed"] is False
    assert payload["trigger_source"] == "external"
    assert payload["trigger_slope"] == "negative"
    assert "TRIGger1:SLOPe NEGative" in payload["commands"]


@pytest.mark.parametrize(
    ("source_args", "expected_source", "timer"),
    [
        (["--burst-trigger-source", "bus"], "bus", None),
        (
            ["--burst-trigger-source", "timer", "--burst-trigger-timer-s", "0.01"],
            "timer",
            0.01,
        ),
    ],
)
def test_counted_burst_trigger_cli_json(capsys, source_args, expected_source, timer) -> None:
    exit_code = main(
        [
            "configure-sine",
            "--dry-run",
            "--frequency-hz",
            "1000",
            "--amplitude-vpp",
            "0.1",
            "--burst-count",
            "2",
            "--json",
            *source_args,
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert payload["burst_trigger_source"] == expected_source
    assert payload["burst_trigger_timer_s"] == timer
    assert not any("BURSt:INTernal:PERiod" in command for command in payload["commands"])


def test_configure_sine_sweep_cli_channel_two_json(capsys):
    exit_code = main(
        [
            "configure-sine-sweep",
            "--simulate",
            "--model",
            "keysight-33512b",
            "--channel",
            "2",
            "--start-frequency-hz",
            "1000",
            "--stop-frequency-hz",
            "10000",
            "--spacing",
            "linear",
            "--sweep-time-s",
            "1",
            "--amplitude-vpp",
            "0.1",
            "--trigger-source",
            "external",
            "--verify-readback",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert payload["success"] is True
    assert payload["mode"] == "simulate"
    assert payload["model"] == "33512B"
    assert payload["channel"] == 2
    assert payload["start_frequency_hz"] == 1000.0
    assert payload["stop_frequency_hz"] == 10000.0
    assert payload["output_state"] == "off"
    assert payload["trigger_source"] == "external"
    assert payload["trigger_slope"] == "positive"
    assert payload["readback_verified"] is True


def test_configure_sine_cli_channel_two_dry_run_emits_channel_two_scpi(capsys):
    exit_code = main(
        [
            "configure-sine",
            "--dry-run",
            "--model",
            "keysight-33512b",
            "--channel",
            "2",
            "--frequency-hz",
            "1000",
            "--amplitude-vpp",
            "0.1",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert payload["channel"] == 2
    assert "OUTPut2 OFF" in payload["commands"]
    assert all("SOURce1" not in command for command in payload["commands"])


def test_configure_output_dry_run_json_happy_path(capsys):
    exit_code = main(
        [
            "configure-output",
            "--dry-run",
            "--model",
            "keysight-33512b",
            "--channel",
            "2",
            "--load",
            "1000",
            "--polarity",
            "inverted",
            "--voltage-limit-low",
            "-1",
            "--voltage-limit-high",
            "1",
            "--voltage-limits",
            "on",
            "--autorange",
            "off",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert payload["load"] == "1000"
    assert payload["polarity"] == "inverted"
    assert payload["voltage_limit_low"] == -1.0
    assert payload["voltage_limit_high"] == 1.0
    assert payload["voltage_limits_enabled"] is True
    assert payload["autorange_enabled"] is False
    assert payload["output_state"] == "off"
    assert payload["channel"] == 2
    assert payload["commands"][0] == "OUTPut2 OFF"
    assert payload["commands"][-1] == "OUTPut2 OFF"
    assert "OUTPut2 ON" not in payload["commands"]


def test_configure_output_dry_run_rejects_less_than_1mv_gap(monkeypatch, capsys):
    manager = FakeManager()
    install_fake_manager(monkeypatch, manager)

    exit_code = main(
        [
            "configure-output",
            "--dry-run",
            "--model",
            "keysight-33512b",
            "--voltage-limit-low",
            "0",
            "--voltage-limit-high",
            "0.0005",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.CLI_USAGE
    assert manager.opened_resources == []
    assert "at least 0.001" in payload["error"]


def test_cli_advanced_readback_dry_run_does_not_claim_verification(capsys):
    status = main([
        "configure-sine", "--dry-run", "--verify-readback", "--json",
        "--frequency-hz", "1000", "--amplitude-vpp", "0.1",
        "--am-frequency", "10", "--am-depth", "20",
    ])
    payload = json.loads(capsys.readouterr().out)

    assert status == ExitCode.SUCCESS
    assert payload["executed"] is False
    assert "readback_verified" not in payload
