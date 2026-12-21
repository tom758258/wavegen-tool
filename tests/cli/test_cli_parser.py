import json
from types import SimpleNamespace

import pytest

import wavegen_tool_cli.cli as cli_module
from wavegen_tool_cli.cli import ExitCode, main

from cli_fakes import (
    TCPIP_RESOURCE,
    USB_RESOURCE,
    setup_fake_manager,
)


@pytest.mark.parametrize("missing", ["--source-channel", "--mode", "--polarity"])
def test_configure_sync_cli_requires_complete_settings(capsys, missing):
    args = ["--source-channel", "1", "--mode", "normal", "--polarity", "normal"]
    index = args.index(missing)
    del args[index:index + 2]
    with pytest.raises(SystemExit) as error:
        main(["configure-sync", "--dry-run", "--json", *args])
    assert error.value.code == 2
    output = capsys.readouterr()
    assert not output.out and missing in output.err


def test_sync_output_cli_requires_explicit_global_state(capsys):
    for extra in ([], ["--state", "invalid"], ["--state", "off", "--channel", "1"]):
        with pytest.raises(SystemExit) as error:
            main(["sync-output", "--simulate", "--json", *extra])
        assert error.value.code == 2
        assert not capsys.readouterr().out
    for state in ("on", "off"):
        assert main(["sync-output", "--simulate", "--json", "--state", state]) == ExitCode.SUCCESS
        payload = json.loads(capsys.readouterr().out)
        assert payload["sync_state"] == state and payload["readback_verified"] is True


@pytest.mark.parametrize(
    "sum_arguments",
    [
        ["--sum-frequency", "1000"],
        ["--sum-amplitude-percent", "20"],
    ],
)
def test_incomplete_sum_cli_group_fails_closed_without_visa(
    monkeypatch, capsys, sum_arguments
) -> None:
    manager, manager_calls = setup_fake_manager(monkeypatch)

    exit_code = main(
        [
            "configure-sine",
            "--dry-run",
            "--frequency-hz",
            "1000",
            "--amplitude-vpp",
            "0.1",
            *sum_arguments,
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.CLI_USAGE
    assert manager_calls == []
    assert manager.opened_resources == []
    assert payload["success"] is False
    assert payload["error"].startswith("waveform_parameter_error:")


def test_trigger_cli_has_no_channel_option(capsys) -> None:
    with pytest.raises(SystemExit) as error:
        main(["trigger", "--help"])

    assert error.value.code == ExitCode.SUCCESS
    assert "--channel" not in capsys.readouterr().out


def test_root_help(capsys):
    with pytest.raises(SystemExit) as error:
        main(["--help"])

    assert error.value.code == ExitCode.SUCCESS
    assert "identify" in capsys.readouterr().out


def test_configure_sine_help_hides_validation_live_switch(capsys):
    with pytest.raises(SystemExit) as error:
        main(["configure-sine", "--help"])

    assert error.value.code == ExitCode.SUCCESS
    assert (
        "--validation-allow-pending-live-support"
        not in capsys.readouterr().out
    )


def test_identify_help(capsys):
    with pytest.raises(SystemExit) as error:
        main(["identify", "--help"])

    assert error.value.code == ExitCode.SUCCESS
    output = capsys.readouterr().out
    assert "--resource" in output
    assert "--backend" in output
    assert "--json" in output
    assert "--serial-baud-rate" not in output
    assert "--serial-read-termination" not in output
    assert "--serial-write-termination" not in output
    assert "{system,@py}" not in output
    assert "--validation-allow-pending-live-support" not in output
    assert "--model" not in output


def test_missing_resource_is_usage_error_without_traceback(monkeypatch, capsys):
    monkeypatch.delenv("WAVEGEN_TOOL_RESOURCE", raising=False)
    manager, calls = setup_fake_manager(monkeypatch)

    with pytest.raises(SystemExit) as error:
        main(["identify"])

    captured = capsys.readouterr()
    assert error.value.code == ExitCode.CLI_USAGE
    assert calls == []
    assert manager.opened_resources == []
    assert "required" in captured.err
    assert "Traceback" not in captured.err


@pytest.mark.parametrize(
    "arguments",
    [
        [
            "--resource",
            USB_RESOURCE,
            "--validation-allow-pending-live-support",
        ],
        [
            "--simulate",
            "--validation-allow-pending-live-support",
            "--model",
            "keysight-33512b",
        ],
    ],
)
def test_identify_contributor_argument_guards_fail_before_visa_io(
    monkeypatch,
    capsys,
    arguments,
):
    manager, calls = setup_fake_manager(monkeypatch)

    with pytest.raises(SystemExit) as error:
        main(["identify", *arguments])

    assert error.value.code == ExitCode.CLI_USAGE
    assert calls == []
    assert manager.opened_resources == []
    assert "usage:" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("environment_resource", "explicit_resource", "expected_resource"),
    [
        (USB_RESOURCE, None, USB_RESOURCE),
        (USB_RESOURCE, TCPIP_RESOURCE, TCPIP_RESOURCE),
        (None, USB_RESOURCE, USB_RESOURCE),
    ],
)
def test_direct_live_resource_precedence(
    environment_resource, explicit_resource, expected_resource, monkeypatch, capsys
):
    monkeypatch.delenv("WAVEGEN_TOOL_RESOURCE", raising=False)
    if environment_resource is not None:
        monkeypatch.setenv("WAVEGEN_TOOL_RESOURCE", environment_resource)
    manager, calls = setup_fake_manager(monkeypatch)
    argv = ["identify", "--json"]
    if explicit_resource is not None:
        argv.extend(["--resource", explicit_resource])
    if expected_resource == TCPIP_RESOURCE:
        argv.extend(["--backend", "@py"])

    exit_code = main(argv)

    assert exit_code == ExitCode.SUCCESS
    assert json.loads(capsys.readouterr().out)["success"] is True
    assert manager.opened_resources == [expected_resource]
    assert calls == (["@py"] if expected_resource == TCPIP_RESOURCE else ["@ivi"])


@pytest.mark.parametrize("environment_resource", ["", " ", "\t"])
def test_direct_live_empty_resource_environment_fails_closed(
    environment_resource, monkeypatch, capsys
):
    monkeypatch.setenv("WAVEGEN_TOOL_RESOURCE", environment_resource)
    manager, calls = setup_fake_manager(monkeypatch)

    with pytest.raises(SystemExit) as error:
        main(["identify"])

    assert error.value.code == ExitCode.CLI_USAGE
    assert calls == []
    assert manager.opened_resources == []
    assert "WAVEGEN_TOOL_RESOURCE" in capsys.readouterr().err


def test_direct_live_waveform_uses_resource_environment(monkeypatch, capsys):
    monkeypatch.setenv("WAVEGEN_TOOL_RESOURCE", USB_RESOURCE)
    calls = []

    def fake_configure_sine(*args, **kwargs):
        calls.append(args)
        return SimpleNamespace(
            backend="system",
            transport="usb",
            identity=SimpleNamespace(
                manufacturer="Keysight Technologies",
                model="33521B",
            ),
            frequency_hz=1000.0,
            amplitude_vpp=0.1,
            offset_v=0.0,
            load="50",
            phase_deg=0.0,
            output_state="off",
        )

    monkeypatch.setattr(cli_module, "configure_sine", fake_configure_sine)
    exit_code = main([
        "configure-sine", "--frequency-hz", "1000",
        "--amplitude-vpp", "0.1", "--json",
    ])

    assert exit_code == ExitCode.SUCCESS
    assert json.loads(capsys.readouterr().out)["success"] is True
    assert calls[0][0] == USB_RESOURCE


@pytest.mark.parametrize("mode_flag", ["--dry-run", "--simulate"])
def test_resource_environment_does_not_turn_offline_modes_live(
    mode_flag, monkeypatch, capsys
):
    monkeypatch.setenv("WAVEGEN_TOOL_RESOURCE", USB_RESOURCE)
    manager, calls = setup_fake_manager(monkeypatch)

    exit_code = main([
        "configure-sine", mode_flag, "--frequency-hz", "1000",
        "--amplitude-vpp", "0.1", "--json",
    ])

    assert exit_code == ExitCode.SUCCESS
    assert json.loads(capsys.readouterr().out)["success"] is True
    assert calls == []
    assert manager.opened_resources == []


def test_explicit_resource_remains_forbidden_with_simulation_and_resource_environment(
    monkeypatch, capsys
):
    monkeypatch.setenv("WAVEGEN_TOOL_RESOURCE", USB_RESOURCE)
    manager, calls = setup_fake_manager(monkeypatch)

    with pytest.raises(SystemExit) as error:
        main(["identify", "--simulate", "--resource", USB_RESOURCE])

    assert error.value.code == ExitCode.CLI_USAGE
    assert calls == []
    assert manager.opened_resources == []
    assert "cannot be used with --simulate" in capsys.readouterr().err


@pytest.mark.parametrize(
    "am_arguments",
    [
        ["--am-frequency", "100"],
        ["--am-depth", "50"],
        ["--am-type", "dssc"],
        ["--am-shape", "square"],
    ],
)
def test_incomplete_am_cli_group_fails_closed_without_visa(
    monkeypatch,
    capsys,
    am_arguments,
):
    manager, manager_calls = setup_fake_manager(monkeypatch)

    exit_code = main(
        [
            "configure-sine",
            "--dry-run",
            "--frequency-hz",
            "1000",
            "--amplitude-vpp",
            "0.1",
            *am_arguments,
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.CLI_USAGE
    assert manager_calls == []
    assert manager.opened_resources == []
    assert payload["success"] is False
    assert payload["error"].startswith("waveform_parameter_error:")


def test_cli_rejects_unknown_modulation_shape(capsys):
    with pytest.raises(SystemExit) as error:
        main([
            "configure-sine", "--dry-run", "--json", "--frequency-hz", "1000",
            "--amplitude-vpp", "0.1", "--am-frequency", "10", "--am-depth", "50",
            "--am-shape", "down_ramp",
        ])
    assert error.value.code == ExitCode.CLI_USAGE
    output = capsys.readouterr()
    assert output.out == ""
    assert "--am-shape" in output.err


def test_incomplete_fm_cli_group_fails_closed_without_visa(monkeypatch, capsys):
    manager, manager_calls = setup_fake_manager(monkeypatch)

    exit_code = main(
        [
            "configure-sine",
            "--dry-run",
            "--frequency-hz",
            "1000",
            "--amplitude-vpp",
            "0.1",
            "--fm-frequency",
            "100",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.CLI_USAGE
    assert manager_calls == []
    assert manager.opened_resources == []
    assert payload["success"] is False
    assert payload["error"].startswith("waveform_parameter_error:")


def test_incomplete_pm_cli_group_fails_closed_without_visa(monkeypatch, capsys):
    manager, manager_calls = setup_fake_manager(monkeypatch)

    exit_code = main(
        [
            "configure-sine",
            "--dry-run",
            "--frequency-hz",
            "100000",
            "--amplitude-vpp",
            "0.1",
            "--pm-frequency",
            "1000",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.CLI_USAGE
    assert manager_calls == []
    assert manager.opened_resources == []
    assert payload["success"] is False
    assert payload["error"].startswith("waveform_parameter_error:")


@pytest.mark.parametrize(
    "fsk_arguments",
    [
        ["--fsk-hop-frequency", "500000"],
        ["--fsk-rate", "80000"],
    ],
)
def test_incomplete_fsk_cli_group_fails_closed_without_visa(
    monkeypatch,
    capsys,
    fsk_arguments,
):
    manager, manager_calls = setup_fake_manager(monkeypatch)

    exit_code = main(
        [
            "configure-sine",
            "--resource",
            USB_RESOURCE,
            "--frequency-hz",
            "1000000",
            "--amplitude-vpp",
            "0.1",
            *fsk_arguments,
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.CLI_USAGE
    assert manager_calls == []
    assert manager.opened_resources == []
    assert payload["success"] is False
    assert payload["error"].startswith("waveform_parameter_error:")


@pytest.mark.parametrize(
    "bpsk_arguments",
    [
        ["--bpsk-phase-shift-deg", "180"],
        ["--bpsk-rate", "1000"],
    ],
)
def test_incomplete_bpsk_cli_group_fails_closed_without_visa(
    monkeypatch,
    capsys,
    bpsk_arguments,
):
    manager, manager_calls = setup_fake_manager(monkeypatch)

    exit_code = main(
        [
            "configure-sine",
            "--resource",
            USB_RESOURCE,
            "--frequency-hz",
            "1000000",
            "--amplitude-vpp",
            "0.1",
            *bpsk_arguments,
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.CLI_USAGE
    assert manager_calls == []
    assert manager.opened_resources == []
    assert payload["success"] is False
    assert payload["error"].startswith("waveform_parameter_error:")


def test_configure_sine_live_missing_resource_is_usage_error(
    monkeypatch, capsys
):
    monkeypatch.delenv("WAVEGEN_TOOL_RESOURCE", raising=False)
    manager, manager_calls = setup_fake_manager(monkeypatch)

    with pytest.raises(SystemExit) as error:
        main(
            [
                "configure-sine",
                "--frequency-hz",
                "1000",
                "--amplitude-vpp",
                "0.1",
            ]
        )

    captured = capsys.readouterr()
    assert error.value.code == ExitCode.CLI_USAGE
    assert manager_calls == []
    assert manager.opened_resources == []
    assert "usage:" in captured.err
    assert "--resource" in captured.err
    assert "Traceback" not in captured.err


def test_configure_square_live_missing_resource_is_usage_error(
    monkeypatch, capsys
):
    monkeypatch.delenv("WAVEGEN_TOOL_RESOURCE", raising=False)
    manager, manager_calls = setup_fake_manager(monkeypatch)

    with pytest.raises(SystemExit) as error:
        main(
            [
                "configure-square",
                "--frequency-hz",
                "1000",
                "--amplitude-vpp",
                "0.1",
            ]
        )

    captured = capsys.readouterr()
    assert error.value.code == ExitCode.CLI_USAGE
    assert manager_calls == []
    assert manager.opened_resources == []
    assert "usage:" in captured.err
    assert "--resource" in captured.err
    assert "Traceback" not in captured.err


def test_configure_ramp_live_missing_resource_is_usage_error(
    monkeypatch, capsys
):
    monkeypatch.delenv("WAVEGEN_TOOL_RESOURCE", raising=False)
    manager, manager_calls = setup_fake_manager(monkeypatch)

    with pytest.raises(SystemExit) as error:
        main(
            [
                "configure-ramp",
                "--frequency-hz",
                "1000",
                "--amplitude-vpp",
                "0.1",
            ]
        )

    captured = capsys.readouterr()
    assert error.value.code == ExitCode.CLI_USAGE
    assert manager_calls == []
    assert manager.opened_resources == []
    assert "usage:" in captured.err
    assert "--resource" in captured.err
    assert "Traceback" not in captured.err


def test_incomplete_pwm_cli_group_fails_closed_without_visa(monkeypatch, capsys):
    manager, manager_calls = setup_fake_manager(monkeypatch)

    exit_code = main(
        [
            "configure-pulse",
            "--resource",
            USB_RESOURCE,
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
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.CLI_USAGE
    assert payload["success"] is False
    assert payload["error"].startswith("waveform_parameter_error:")
    assert manager_calls == []
    assert manager.opened_resources == []


@pytest.mark.parametrize(
    "extra",
    [
        ["--trigger-source", "timer"],
        ["--trigger-source", "bus", "--trigger-timer-s", "1"],
        ["--trigger-slope", "positive"],
        ["--trigger-source", "external", "--trigger-timer-s", "1"],
    ],
)
def test_sweep_cli_rejects_incomplete_trigger_options(capsys, extra) -> None:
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
            "--json",
            *extra,
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.CLI_USAGE
    assert payload["success"] is False


def test_dry_run_and_simulate_conflict_is_usage_error_without_visa(
    monkeypatch,
    capsys,
):
    manager, manager_calls = setup_fake_manager(monkeypatch)

    with pytest.raises(SystemExit) as error:
        main(
            [
                "configure-sine",
                "--dry-run",
                "--simulate",
                "--frequency-hz",
                "1000",
                "--amplitude-vpp",
                "0.1",
            ]
        )

    captured = capsys.readouterr()
    assert error.value.code == ExitCode.CLI_USAGE
    assert manager_calls == []
    assert manager.opened_resources == []
    assert "--dry-run and --simulate cannot be used together" in captured.err
    assert "Traceback" not in captured.err


def test_simulate_and_explicit_resource_conflict_is_usage_error_without_visa(
    monkeypatch,
    capsys,
):
    manager, manager_calls = setup_fake_manager(monkeypatch)

    with pytest.raises(SystemExit) as error:
        main(["identify", "--simulate", "--resource", USB_RESOURCE])

    captured = capsys.readouterr()
    assert error.value.code == ExitCode.CLI_USAGE
    assert manager_calls == []
    assert manager.opened_resources == []
    assert "--resource cannot be used with --simulate" in captured.err
    assert "Traceback" not in captured.err


@pytest.mark.parametrize("burst_options", [[], ["--gated-burst"]])
def test_cli_burst_trigger_delay_requires_counted_burst(burst_options, capsys):
    code = main([
        "configure-sine", "--dry-run", "--json", "--frequency-hz", "1000",
        "--amplitude-vpp", "0.1", "--burst-trigger-delay-s", "0", *burst_options,
    ])
    payload = json.loads(capsys.readouterr().out)
    assert code == ExitCode.CLI_USAGE
    assert payload["success"] is False
    assert payload["error"].startswith("waveform_parameter_error:")
