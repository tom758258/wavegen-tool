import json
from types import SimpleNamespace

import pytest

import wavegen_tool_cli.cli as cli_module
from wavegen_tool_cli.cli import ExitCode, main
from wavegen_tool_core import (
    ErrorQueueQueryError, Simulated33521BState, SimulatedResource,
    SimulatedResourceManager, visa,
)


USB_RESOURCE = "USB0::0x0000::0x0000::MY00000000::INSTR"
TCPIP_RESOURCE = "TCPIP0::192.0.2.10::inst0::INSTR"
VALID_IDN = "Keysight Technologies,33521B,MY00000000,1.00-0.00-0.00"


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


@pytest.mark.parametrize("execution", ["dry-run", "simulate"])
def test_configure_sync_cli_machine_result_uses_separate_sync_fields(capsys, monkeypatch, execution):
    def forbidden(*_args, **_kwargs):
        pytest.fail("Hardware-free Sync must not create a VISA resource manager")

    monkeypatch.setattr(visa, "create_resource_manager", forbidden)
    assert main([
        "configure-sync", f"--{execution}", "--model", "keysight-33512b", "--json",
        "--source-channel", "2", "--mode", "carrier", "--polarity", "inverted",
    ]) == ExitCode.SUCCESS
    result = json.loads(capsys.readouterr().out)
    assert result["mode"] == execution
    assert result["source_channel"] == 2 and result["sync_mode"] == "carrier"
    assert result["polarity"] == "inverted" and result["sync_state"] == "off"
    assert "channel" not in result and "output_state" not in result
    if execution == "dry-run":
        assert result["executed"] is False
        assert "readback_verified" not in result
    else:
        assert result["readback_verified"] is True


def test_configure_sync_cli_errors_on_unsupported_source(capsys):
    code = main([
        "configure-sync", "--dry-run", "--json",
        "--source-channel", "2", "--mode", "normal", "--polarity", "normal",
    ])
    payload = json.loads(capsys.readouterr().out)
    assert code != ExitCode.SUCCESS
    assert payload["success"] is False and payload["sync_state"] is None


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
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)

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


def test_sum_headroom_uses_resolved_cli_high_low_voltage_before_visa(
    monkeypatch, capsys
) -> None:
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)

    exit_code = main(
        [
            "configure-sine",
            "--dry-run",
            "--model",
            "keysight-33521b",
            "--frequency-hz",
            "1000",
            "--high-level-v",
            "5",
            "--low-level-v=-3",
            "--sum-frequency",
            "1000",
            "--sum-amplitude-percent",
            "20",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.CLI_USAGE
    assert manager_calls == []
    assert manager.opened_resources == []
    assert payload["success"] is False
    assert "peak limit" in payload["error"]


class FakeSession:
    def __init__(self, response=VALID_IDN, *, query_error=None, close_error=None):
        self.response = response
        self.query_error = query_error
        self.close_error = close_error
        self.timeout = None
        self.queries = []
        self.writes = []
        self.control_ren_calls = []
        self.closed = False

    def query(self, command):
        self.queries.append(command)
        if self.query_error is not None:
            raise self.query_error
        cmd_upper = command.strip().upper()
        if "COUPLE" in cmd_upper:
            return "0"
        if "TRACK?" in cmd_upper:
            return "OFF"
        if cmd_upper.endswith(":COMBINE:FEED?"):
            return "NONE"
        if cmd_upper.endswith(":STATE?"):
            return "0"
        return self.response

    def close(self):
        self.closed = True
        if self.close_error is not None:
            raise self.close_error

    def write(self, command):
        self.writes.append(command)

    def control_ren(self, mode):
        self.control_ren_calls.append(mode)


class FakeManager:
    def __init__(self, session=None, *, open_error=None):
        self.session = session or FakeSession()
        self.open_error = open_error
        self.closed = False
        self.opened_resources = []

    def open_resource(self, resource):
        self.opened_resources.append(resource)
        if self.open_error is not None:
            raise self.open_error
        return self.session

    def close(self):
        self.closed = True


def install_fake_manager(monkeypatch, manager):
    calls = []

    def factory(pyvisa_library):
        calls.append(pyvisa_library)
        return manager

    monkeypatch.setattr(visa, "create_resource_manager", factory)
    return calls


def install_simulator_manager(monkeypatch, model_id):
    """Fake VISA backed by the Core simulator state for one detected model."""
    state = Simulated33521BState(model_id=model_id)
    writes = []

    class Session:
        def __init__(self, inner):
            self._inner = inner

        def __getattr__(self, name):
            return getattr(self._inner, name)

        def write(self, command):
            writes.append(command)
            return self._inner.write(command)

        def control_ren(self, mode):
            pass

    class Manager:
        def open_resource(self, _resource, **kwargs):
            return Session(
                SimulatedResourceManager(state).open_resource(state.resource_name, **kwargs)
            )

        def list_resources(self):
            return (USB_RESOURCE,)

        def close(self):
            pass

    monkeypatch.setattr(visa, "create_resource_manager", lambda _library: Manager())
    return state, writes


def test_trigger_cli_live_sends_only_one_bus_trigger(monkeypatch, capsys) -> None:
    manager = FakeManager()
    install_fake_manager(monkeypatch, manager)

    exit_code = main(["trigger", "--resource", USB_RESOURCE, "--json"])

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert payload["action"] == "trigger"
    assert "channel" not in payload
    assert "output_state" not in payload
    assert manager.session.queries == ["*IDN?"]
    assert manager.session.writes == ["*TRG"]


def test_trigger_cli_simulator_supports_hardware_free_model(capsys) -> None:
    exit_code = main(
        ["trigger", "--simulate", "--model", "keysight-33510b", "--json"]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert payload["model"] == "33510B"
    assert payload["mode"] == "simulate"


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
    manager = FakeManager()
    calls = install_fake_manager(monkeypatch, manager)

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
    manager = FakeManager()
    calls = install_fake_manager(monkeypatch, manager)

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
    manager = FakeManager()
    calls = install_fake_manager(monkeypatch, manager)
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
    manager = FakeManager()
    calls = install_fake_manager(monkeypatch, manager)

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
    manager = FakeManager()
    calls = install_fake_manager(monkeypatch, manager)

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
    manager = FakeManager()
    calls = install_fake_manager(monkeypatch, manager)

    with pytest.raises(SystemExit) as error:
        main(["identify", "--simulate", "--resource", USB_RESOURCE])

    assert error.value.code == ExitCode.CLI_USAGE
    assert calls == []
    assert manager.opened_resources == []
    assert "cannot be used with --simulate" in capsys.readouterr().err


def test_valid_fake_identify_human_output(monkeypatch, capsys):
    manager = FakeManager()
    calls = install_fake_manager(monkeypatch, manager)

    exit_code = main(["identify", "--resource", USB_RESOURCE])

    captured = capsys.readouterr()
    assert exit_code == ExitCode.SUCCESS
    assert calls == ["@ivi"]
    assert "Instrument identified as a recognized model." in captured.out
    assert "Manufacturer: Keysight Technologies" in captured.out
    assert "Model: 33521B" in captured.out
    assert "Canonical model ID: keysight-33521b" in captured.out
    assert "Model recognized: yes" in captured.out
    assert "supported" not in captured.out.casefold()
    assert captured.err == ""
    assert manager.session.queries == ["*IDN?"]
    assert manager.session.closed is True
    assert manager.closed is True


def test_agilent_identify_human_output_preserves_reported_manufacturer(
    monkeypatch, capsys
):
    response = "Agilent Technologies,33521B,MY00000000,1.00-0.00-0.00"
    manager = FakeManager(FakeSession(response))
    install_fake_manager(monkeypatch, manager)

    exit_code = main(["identify", "--resource", USB_RESOURCE])

    captured = capsys.readouterr()
    assert exit_code == ExitCode.SUCCESS
    assert "Manufacturer: Agilent Technologies" in captured.out
    assert "Canonical model ID: keysight-33521b" in captured.out
    assert "Model recognized: yes" in captured.out
    assert captured.err == ""


def test_valid_fake_identify_json_stdout_is_one_object(monkeypatch, capsys):
    manager = FakeManager()
    calls = install_fake_manager(monkeypatch, manager)

    exit_code = main(
        ["identify", "--resource", TCPIP_RESOURCE, "--backend", "@py", "--json"]
    )

    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert exit_code == ExitCode.SUCCESS
    assert calls == ["@py"]
    assert payload == {
        "success": True,
        "backend": "@py",
        "transport": "tcpip",
        "manufacturer": "Keysight Technologies",
        "model": "33521B",
        "serial": "MY00000000",
        "firmware": "1.00-0.00-0.00",
        "canonical_model_id": "keysight-33521b",
        "model_supported": True,
        "error": None,
    }
    assert "supported" not in payload
    assert captured.out.count("\n") == 1
    assert captured.err == ""


def test_identify_validation_live_accepts_matching_33512b(monkeypatch, capsys):
    manager = FakeManager(
        FakeSession("Keysight Technologies,33512B,MY00000000,1.00")
    )
    calls = install_fake_manager(monkeypatch, manager)

    exit_code = main(
        [
            "identify",
            "--resource",
            USB_RESOURCE,
            "--validation-allow-pending-live-support",
            "--model",
            "keysight-33512b",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert calls == ["@ivi"]
    assert manager.session.queries == ["*IDN?"]
    assert manager.session.writes == []
    assert payload["model"] == "33512B"
    assert payload["canonical_model_id"] == "keysight-33512b"
    assert payload["model_supported"] is True


def test_identify_validation_live_accepts_candidate_33510b(monkeypatch, capsys):
    manager = FakeManager(
        FakeSession("Keysight Technologies,33510B,MY00000000,1.00")
    )
    calls = install_fake_manager(monkeypatch, manager)

    exit_code = main(
        [
            "identify",
            "--resource",
            USB_RESOURCE,
            "--validation-allow-pending-live-support",
            "--model",
            "keysight-33510b",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert calls == ["@ivi"]
    assert manager.session.queries == ["*IDN?"]
    assert manager.session.writes == []
    assert payload["model"] == "33510B"
    assert payload["canonical_model_id"] == "keysight-33510b"
    assert payload["model_supported"] is True


def test_invalid_backend_human_error_does_not_create_manager(monkeypatch, capsys):
    manager = FakeManager()
    calls = install_fake_manager(monkeypatch, manager)

    exit_code = main(
        ["identify", "--resource", TCPIP_RESOURCE, "--backend", "invalid-backend"]
    )

    captured = capsys.readouterr()
    assert exit_code == ExitCode.CLI_USAGE
    assert calls == []
    assert manager.opened_resources == []
    assert captured.out == ""
    assert "Error [unsupported_backend]" in captured.err
    assert "Traceback" not in captured.err
    assert "usage:" not in captured.err


def test_invalid_backend_json_is_one_object_without_fallback(monkeypatch, capsys):
    manager = FakeManager()
    calls = install_fake_manager(monkeypatch, manager)

    exit_code = main(
        [
            "identify",
            "--resource",
            TCPIP_RESOURCE,
            "--backend",
            "invalid-backend",
            "--json",
        ]
    )

    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert exit_code == ExitCode.CLI_USAGE
    assert calls == []
    assert manager.opened_resources == []
    assert payload["model_supported"] is False
    assert "supported" not in payload
    assert payload["error"].startswith("unsupported_backend:")
    assert captured.out.count("\n") == 1
    assert "usage:" not in captured.out
    assert captured.err == ""


def test_pyvisa_py_usb_human_error_is_fail_closed(monkeypatch, capsys):
    manager = FakeManager()
    calls = install_fake_manager(monkeypatch, manager)

    exit_code = main(
        ["identify", "--resource", USB_RESOURCE, "--backend", "@py"]
    )

    captured = capsys.readouterr()
    assert exit_code == ExitCode.UNSUPPORTED_CONNECTION_SCOPE
    assert calls == []
    assert manager.opened_resources == []
    assert manager.session.queries == []
    assert captured.out == ""
    assert "Error [unsupported_connection_scope]" in captured.err
    assert "USB resources are supported with the 'system' backend" in captured.err
    assert "Traceback" not in captured.err


def test_pyvisa_py_usb_json_error_is_one_object(monkeypatch, capsys):
    manager = FakeManager()
    calls = install_fake_manager(monkeypatch, manager)

    exit_code = main(
        ["identify", "--resource", USB_RESOURCE, "--backend", "@py", "--json"]
    )

    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert exit_code == ExitCode.UNSUPPORTED_CONNECTION_SCOPE
    assert calls == []
    assert manager.opened_resources == []
    assert payload["backend"] == "@py"
    assert payload["transport"] == "usb"
    assert payload["model_supported"] is False
    assert "supported" not in payload
    assert payload["error"].startswith("unsupported_connection_scope:")
    assert captured.out.count("\n") == 1
    assert "usage:" not in captured.out
    assert captured.err == ""


def test_unsupported_transport_has_stable_exit_and_json(monkeypatch, capsys):
    manager = FakeManager()
    calls = install_fake_manager(monkeypatch, manager)

    exit_code = main(
        ["identify", "--resource", "GPIB0::10::INSTR", "--json"]
    )

    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert exit_code == ExitCode.UNSUPPORTED_TRANSPORT
    assert calls == []
    assert payload["success"] is False
    assert payload["transport"] == "gpib"
    assert payload["model_supported"] is False
    assert "supported" not in payload
    assert payload["error"].startswith("unsupported_transport:")
    assert captured.err == ""


def test_resource_manager_error_has_stable_exit(monkeypatch, capsys):
    def failing_factory(pyvisa_library):
        raise RuntimeError(f"private manager detail for {pyvisa_library!r}")

    monkeypatch.setattr(visa, "create_resource_manager", failing_factory)

    exit_code = main(["identify", "--resource", USB_RESOURCE, "--json"])

    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert exit_code == ExitCode.RESOURCE_MANAGER_ERROR
    assert payload["error"].startswith("resource_manager_error:")
    assert "private manager detail" not in captured.out
    assert captured.err == ""


def test_malformed_idn_has_stable_exit(monkeypatch, capsys):
    install_fake_manager(monkeypatch, FakeManager(FakeSession("too,few,fields")))

    exit_code = main(["identify", "--resource", USB_RESOURCE, "--json"])

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.MALFORMED_IDN
    assert payload["error"].startswith("malformed_idn:")
    assert payload["manufacturer"] is None


def test_unsupported_model_has_stable_exit(monkeypatch, capsys):
    response = "Keysight Technologies,33522B,MY00000000,1.00"
    install_fake_manager(monkeypatch, FakeManager(FakeSession(response)))

    exit_code = main(["identify", "--resource", USB_RESOURCE, "--json"])

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.UNSUPPORTED_INSTRUMENT
    assert payload["model"] == "33522B"
    assert payload["serial"] is None
    assert payload["firmware"] is None
    assert payload["canonical_model_id"] is None
    assert payload["model_supported"] is False
    assert "supported" not in payload
    assert payload["error"].startswith("unsupported_instrument:")


def test_internal_error_json_uses_model_supported(monkeypatch, capsys):
    def unexpected_failure(resource, backend):
        raise RuntimeError("private internal detail")

    monkeypatch.setattr(cli_module, "identify_instrument", unexpected_failure)

    exit_code = main(["identify", "--resource", USB_RESOURCE, "--json"])

    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert exit_code == ExitCode.INTERNAL_ERROR
    assert payload["model_supported"] is False
    assert "supported" not in payload
    assert payload["error"] == "internal_error: unexpected internal failure"
    assert "private internal detail" not in captured.out
    assert captured.out.count("\n") == 1
    assert captured.err == ""


def test_visa_open_error_has_stable_exit_without_traceback(monkeypatch, capsys):
    manager = FakeManager(open_error=RuntimeError("private backend detail"))
    install_fake_manager(monkeypatch, manager)

    exit_code = main(["identify", "--resource", USB_RESOURCE])

    captured = capsys.readouterr()
    assert exit_code == ExitCode.RESOURCE_OPEN_ERROR
    assert "Error [resource_open_error]" in captured.err
    assert "private backend detail" not in captured.err
    assert "Traceback" not in captured.err
    assert captured.out == ""
    assert manager.closed is True


def test_query_error_has_stable_exit_without_traceback(monkeypatch, capsys):
    manager = FakeManager(FakeSession(query_error=TimeoutError("private timeout detail")))
    install_fake_manager(monkeypatch, manager)

    exit_code = main(["identify", "--resource", USB_RESOURCE])

    captured = capsys.readouterr()
    assert exit_code == ExitCode.IDN_QUERY_ERROR
    assert "Error [idn_query_error]" in captured.err
    assert "private timeout detail" not in captured.err
    assert "Traceback" not in captured.err
    assert manager.session.closed is True
    assert manager.closed is True


def test_exit_code_contract_is_centralized():
    assert ExitCode.SUCCESS == 0
    assert ExitCode.CLI_USAGE == 2
    assert ExitCode.UNSUPPORTED_TRANSPORT == 10
    assert ExitCode.UNSUPPORTED_CONNECTION_SCOPE == 11
    assert ExitCode.RESOURCE_MANAGER_ERROR == 20
    assert ExitCode.RESOURCE_OPEN_ERROR == 21
    assert ExitCode.IDN_QUERY_ERROR == 22
    assert ExitCode.MALFORMED_IDN == 23
    assert ExitCode.UNSUPPORTED_INSTRUMENT == 24
    assert ExitCode.VISA_CLEANUP_ERROR == 25
    assert ExitCode.RESOURCE_DISCOVERY_ERROR == 26
    assert ExitCode.VISA_WRITE_ERROR == 27
    assert ExitCode.STATUS_QUERY_ERROR == 28
    assert ExitCode.WAVEFORM_VERIFICATION_ERROR == 29


def test_configure_sine_cli_parses_arguments_calls_core_and_emits_json(
    monkeypatch, capsys
):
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
            amplitude_vpp=3.3,
            offset_v=1.65,
            load="50",
            phase_deg=45.0,
            output_state="off",
        )

    monkeypatch.setattr(cli_module, "configure_sine", fake_configure_sine)

    exit_code = main(
        [
            "configure-sine",
            "--resource",
            USB_RESOURCE,
            "--frequency-hz",
            "1000",
            "--high-level-v",
            "3.3",
            "--low-level-v",
            "0",
            "--phase-deg",
            "45",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert calls == [
        (USB_RESOURCE, "1000", 3.3, 1.65, "50", "system", 45.0)
    ]
    assert payload == {
        "success": True,
        "action": "configure-sine",
        "channel": 1,
        "backend": "system",
        "transport": "usb",
        "manufacturer": "Keysight Technologies",
        "model": "33521B",
        "frequency_hz": 1000.0,
        "amplitude_vpp": 3.3,
        "offset_v": 1.65,
        "phase_deg": 45.0,
        "load": "50",
        "output_state": "off",
        "error": None,
    }


def test_configure_sine_dry_run_cli_forwards_registered_model(
    monkeypatch, capsys
):
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)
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
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)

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
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)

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


def test_configure_sine_internal_fm_dry_run_emits_ordered_json_without_visa(
    monkeypatch,
    capsys,
):
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)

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


def test_incomplete_fm_cli_group_fails_closed_without_visa(monkeypatch, capsys):
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)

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


def test_configure_sine_internal_pm_dry_run_emits_ordered_json_without_visa(
    monkeypatch,
    capsys,
):
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)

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


def test_incomplete_pm_cli_group_fails_closed_without_visa(monkeypatch, capsys):
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)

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


def test_configure_sine_internal_fsk_dry_run_emits_channelized_output_without_visa(
    monkeypatch,
    capsys,
):
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)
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
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)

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


def test_configure_sine_internal_bpsk_dry_run_emits_channelized_output_without_visa(
    monkeypatch,
    capsys,
):
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)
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
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)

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


def test_internal_fm_dry_run_human_output_reports_frequency_and_deviation(
    monkeypatch,
    capsys,
):
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)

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


def test_configure_sine_live_missing_resource_is_usage_error(
    monkeypatch, capsys
):
    monkeypatch.delenv("WAVEGEN_TOOL_RESOURCE", raising=False)
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)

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


def test_configure_square_cli_parses_arguments_calls_core_and_emits_json(
    monkeypatch, capsys
):
    calls = []

    def fake_configure_square(*args, **kwargs):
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
            duty_cycle_percent=50.0,
            load="50",
            phase_deg=0.0,
            output_state="off",
        )

    monkeypatch.setattr(cli_module, "configure_square", fake_configure_square)

    exit_code = main(
        [
            "configure-square",
            "--resource",
            USB_RESOURCE,
            "--frequency-hz",
            "1000",
            "--amplitude-vpp",
            "0.1",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert calls == [
        (USB_RESOURCE, "1000", 0.1, 0.0, "50", "50", "system", 0.0)
    ]
    assert payload == {
        "success": True,
        "action": "configure-square",
        "channel": 1,
        "backend": "system",
        "transport": "usb",
        "manufacturer": "Keysight Technologies",
        "model": "33521B",
        "frequency_hz": 1000.0,
        "amplitude_vpp": 0.1,
        "offset_v": 0.0,
        "phase_deg": 0.0,
        "duty_cycle_percent": 50.0,
        "load": "50",
        "output_state": "off",
        "error": None,
    }


def test_configure_square_dry_run_cli_emits_hardware_free_json(
    monkeypatch, capsys
):
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)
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


def test_configure_square_live_missing_resource_is_usage_error(
    monkeypatch, capsys
):
    monkeypatch.delenv("WAVEGEN_TOOL_RESOURCE", raising=False)
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)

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


def test_configure_ramp_cli_parses_arguments_calls_core_and_emits_json(
    monkeypatch, capsys
):
    calls = []

    def fake_configure_ramp(*args, **kwargs):
        calls.append(args)
        return SimpleNamespace(
            backend="system",
            transport="usb",
            identity=SimpleNamespace(
                manufacturer="Agilent Technologies",
                model="33521B",
            ),
            frequency_hz=1000.0,
            amplitude_vpp=0.1,
            offset_v=0.0,
            symmetry_percent=100.0,
            load="50",
            phase_deg=0.0,
            output_state="off",
        )

    monkeypatch.setattr(cli_module, "configure_ramp", fake_configure_ramp)

    exit_code = main(
        [
            "configure-ramp",
            "--resource",
            USB_RESOURCE,
            "--frequency-hz",
            "1000",
            "--amplitude-vpp",
            "0.1",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert calls == [
        (USB_RESOURCE, "1000", 0.1, 0.0, "100", "50", "system", 0.0)
    ]
    assert payload == {
        "success": True,
        "action": "configure-ramp",
        "channel": 1,
        "backend": "system",
        "transport": "usb",
        "manufacturer": "Agilent Technologies",
        "model": "33521B",
        "frequency_hz": 1000.0,
        "amplitude_vpp": 0.1,
        "offset_v": 0.0,
        "phase_deg": 0.0,
        "symmetry_percent": 100.0,
        "load": "50",
        "output_state": "off",
        "error": None,
    }


def test_configure_ramp_dry_run_cli_emits_hardware_free_json(
    monkeypatch, capsys
):
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)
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


def test_configure_ramp_live_missing_resource_is_usage_error(
    monkeypatch, capsys
):
    monkeypatch.delenv("WAVEGEN_TOOL_RESOURCE", raising=False)
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)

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


def test_configure_triangle_dry_run_cli_emits_hardware_free_json(
    monkeypatch, capsys
):
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)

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


def test_configure_pulse_cli_parses_arguments_calls_core_and_emits_json(
    monkeypatch, capsys
):
    calls = []

    def fake_configure_pulse(*args, **kwargs):
        calls.append(args)
        return SimpleNamespace(
            backend="system",
            transport="usb",
            identity=SimpleNamespace(
                manufacturer="Agilent Technologies",
                model="33521B",
            ),
            frequency_hz=1000.0,
            amplitude_vpp=0.1,
            pulse_width_s=0.0001,
            offset_v=0.0,
            edge_time_s=None,
            leading_edge_s=1e-8,
            trailing_edge_s=2e-8,
            load="50",
            phase_deg=0.0,
            output_state="off",
        )

    monkeypatch.setattr(cli_module, "configure_pulse", fake_configure_pulse)

    exit_code = main(
        [
            "configure-pulse",
            "--resource",
            USB_RESOURCE,
            "--frequency-hz",
            "1000",
            "--amplitude-vpp",
            "0.1",
            "--pulse-width-s",
            "0.0001",
            "--leading-edge-s",
            "0.00000001",
            "--trailing-edge-s",
            "0.00000002",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert calls == [
        (
            USB_RESOURCE,
            "1000",
            0.1,
            "0.0001",
            0.0,
            None,
            "50",
            "system",
            0.0,
            "0.00000001",
            "0.00000002",
        )
    ]
    assert payload == {
        "success": True,
        "action": "configure-pulse",
        "channel": 1,
        "backend": "system",
        "transport": "usb",
        "manufacturer": "Agilent Technologies",
        "model": "33521B",
        "frequency_hz": 1000.0,
        "amplitude_vpp": 0.1,
        "offset_v": 0.0,
        "phase_deg": 0.0,
        "pulse_width_s": 0.0001,
        "edge_time_s": None,
        "leading_edge_s": 1e-8,
        "trailing_edge_s": 2e-8,
        "load": "50",
        "output_state": "off",
        "error": None,
    }


def test_configure_dc_cli_parses_arguments_calls_core_and_emits_json(
    monkeypatch, capsys
):
    calls = []

    def fake_configure_dc(*args, **kwargs):
        calls.append(args)
        return SimpleNamespace(
            backend="system",
            transport="usb",
            identity=SimpleNamespace(
                manufacturer="Agilent Technologies",
                model="33521B",
            ),
            voltage_v=1.5,
            load="50",
            output_state="off",
        )

    monkeypatch.setattr(cli_module, "configure_dc", fake_configure_dc)

    exit_code = main(
        [
            "configure-dc",
            "--resource",
            USB_RESOURCE,
            "--voltage-v",
            "1.5",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert calls == [(USB_RESOURCE, "1.5", "50", "system")]
    assert payload == {
        "success": True,
        "action": "configure-dc",
        "channel": 1,
        "backend": "system",
        "transport": "usb",
        "manufacturer": "Agilent Technologies",
        "model": "33521B",
        "voltage_v": 1.5,
        "load": "50",
        "output_state": "off",
        "error": None,
    }


def test_configure_noise_cli_parses_arguments_calls_core_and_emits_json(
    monkeypatch, capsys
):
    calls = []

    def fake_configure_noise(*args, **kwargs):
        calls.append(args)
        return SimpleNamespace(
            backend="system",
            transport="usb",
            identity=SimpleNamespace(
                manufacturer="Agilent Technologies",
                model="33521B",
            ),
            amplitude_vpp=0.1,
            offset_v=0.0,
            bandwidth_hz=100_000.0,
            load="50",
            output_state="off",
        )

    monkeypatch.setattr(cli_module, "configure_noise", fake_configure_noise)

    exit_code = main(
        [
            "configure-noise",
            "--resource",
            USB_RESOURCE,
            "--amplitude-vpp",
            "0.1",
            "--bandwidth-hz",
            "100000",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert calls == [
        (USB_RESOURCE, 0.1, "100000", 0.0, "50", "system")
    ]
    assert payload == {
        "success": True,
        "action": "configure-noise",
        "channel": 1,
        "backend": "system",
        "transport": "usb",
        "manufacturer": "Agilent Technologies",
        "model": "33521B",
        "amplitude_vpp": 0.1,
        "offset_v": 0.0,
        "bandwidth_hz": 100_000.0,
        "load": "50",
        "output_state": "off",
        "error": None,
    }
    assert "frequency_hz" not in payload


def test_configure_prbs_cli_parses_arguments_calls_core_and_emits_json(
    monkeypatch, capsys
):
    calls = []

    def fake_configure_prbs(*args, **kwargs):
        calls.append(args)
        return SimpleNamespace(
            backend="system",
            transport="usb",
            identity=SimpleNamespace(
                manufacturer="Agilent Technologies",
                model="33521B",
            ),
            bit_rate_bps=1_000_000.0,
            amplitude_vpp=0.1,
            pattern="PN9",
            offset_v=0.0,
            edge_time_s=1e-8,
            load="50",
            output_state="off",
        )

    monkeypatch.setattr(cli_module, "configure_prbs", fake_configure_prbs)

    exit_code = main(
        [
            "configure-prbs",
            "--resource",
            USB_RESOURCE,
            "--bit-rate-bps",
            "1000000",
            "--amplitude-vpp",
            "0.1",
            "--pattern",
            "PN9",
            "--edge-time-s",
            "0.00000001",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert calls == [
        (
            USB_RESOURCE,
            "1000000",
            0.1,
            "PN9",
            0.0,
            "0.00000001",
            "50",
            "system",
        )
    ]
    assert payload == {
        "success": True,
        "action": "configure-prbs",
        "channel": 1,
        "backend": "system",
        "transport": "usb",
        "manufacturer": "Agilent Technologies",
        "model": "33521B",
        "bit_rate_bps": 1_000_000.0,
        "amplitude_vpp": 0.1,
        "pattern": "PN9",
        "offset_v": 0.0,
        "edge_time_s": 1e-8,
        "load": "50",
        "output_state": "off",
        "error": None,
    }


def test_configure_pulse_dry_run_cli_emits_hardware_free_json(
    monkeypatch, capsys
):
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)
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
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)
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


def test_incomplete_pwm_cli_group_fails_closed_without_visa(monkeypatch, capsys):
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)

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


def test_configure_dc_dry_run_cli_emits_hardware_free_json(
    monkeypatch, capsys
):
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)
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
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)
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
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)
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
    "argv",
    [
        [
            "configure-pulse",
            "--frequency-hz",
            "1000",
            "--amplitude-vpp",
            "0.1",
            "--pulse-width-s",
            "0.0001",
        ],
        ["configure-dc", "--voltage-v", "1.5"],
        [
            "configure-noise",
            "--amplitude-vpp",
            "0.1",
            "--bandwidth-hz",
            "1000000",
        ],
        [
            "configure-prbs",
            "--bit-rate-bps",
            "1000000",
            "--amplitude-vpp",
            "0.1",
        ],
    ],
)
def test_remaining_live_waveforms_require_resource(
    monkeypatch, capsys, argv
):
    monkeypatch.delenv("WAVEGEN_TOOL_RESOURCE", raising=False)
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)

    with pytest.raises(SystemExit) as error:
        main(argv)

    captured = capsys.readouterr()
    assert error.value.code == ExitCode.CLI_USAGE
    assert manager_calls == []
    assert manager.opened_resources == []
    assert "usage:" in captured.err
    assert "--resource" in captured.err
    assert "Traceback" not in captured.err


@pytest.mark.parametrize("state", ["on", "off"])
def test_output_cli_parses_state_and_calls_core(monkeypatch, capsys, state):
    calls = []

    def fake_set_output(*args, **kwargs):
        calls.append(args)
        return SimpleNamespace(
            backend="system",
            transport="usb",
            identity=SimpleNamespace(
                manufacturer="Agilent Technologies",
                model="33521B",
            ),
            output_state=state,
        )

    monkeypatch.setattr(cli_module, "set_output", fake_set_output)

    exit_code = main(
        ["output", "--resource", USB_RESOURCE, "--state", state, "--json"]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert calls == [(USB_RESOURCE, state, "system")]
    assert payload["action"] == "output"
    assert payload["manufacturer"] == "Agilent Technologies"
    assert payload["output_state"] == state
    assert payload["error"] is None


def test_output_on_cleanup_failure_json_preserves_possible_output_state(
    monkeypatch, capsys
):
    session = FakeSession(close_error=RuntimeError("private close detail"))
    manager = FakeManager(session)
    install_fake_manager(monkeypatch, manager)

    exit_code = main(
        [
            "output",
            "--resource",
            USB_RESOURCE,
            "--state",
            "on",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.VISA_CLEANUP_ERROR
    assert payload["success"] is False
    assert payload["output_state"] == "on"
    assert "selected output may remain on" in payload["error"]
    assert session.writes == ["OUTPut1 ON"]


def test_status_cli_parses_arguments_calls_core_and_emits_json(monkeypatch, capsys):
    calls = []

    def fake_query_status(*args, **kwargs):
        calls.append(args)
        return SimpleNamespace(
            backend="system",
            transport="usb",
            identity=SimpleNamespace(
                manufacturer="Agilent Technologies",
                model="33521B",
            ),
            output_state="off",
            function="SIN",
            frequency_hz=1000.0,
            bit_rate_bps=None,
            amplitude=0.1,
            amplitude_unit="VPP",
            bandwidth_hz=None,
            offset_v=0.0,
            load="50",
        )

    monkeypatch.setattr(cli_module, "query_status", fake_query_status)

    exit_code = main(
        ["status", "--resource", USB_RESOURCE, "--json"]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert calls == [(USB_RESOURCE, "system")]
    assert payload == {
        "success": True,
        "action": "status",
        "channel": 1,
        "backend": "system",
        "transport": "usb",
        "manufacturer": "Agilent Technologies",
        "model": "33521B",
        "output_state": "off",
        "function": "SIN",
        "frequency_hz": 1000.0,
        "bit_rate_bps": None,
        "amplitude": 0.1,
        "amplitude_unit": "VPP",
        "bandwidth_hz": None,
        "offset_v": 0.0,
        "load": "50",
        "error": None,
    }


def test_prbs_status_cli_reports_bit_rate(monkeypatch, capsys):
    calls = []
    result = SimpleNamespace(
        backend="system",
        transport="usb",
        identity=SimpleNamespace(
            manufacturer="Keysight Technologies",
            model="33512B",
        ),
        channel=2,
        output_state="off",
        function="PRBS",
        frequency_hz=None,
        bit_rate_bps=1_000_000.0,
        amplitude=0.1,
        amplitude_unit="VPP",
        bandwidth_hz=None,
        offset_v=0.0,
        load="50",
    )

    def fake_query_status(*args, **kwargs):
        calls.append((args, kwargs))
        return result

    monkeypatch.setattr(cli_module, "query_status", fake_query_status)
    argv = [
        "status",
        "--resource",
        USB_RESOURCE,
        "--channel",
        "2",
    ]

    json_exit_code = main([*argv, "--json"])
    payload = json.loads(capsys.readouterr().out)

    assert json_exit_code == ExitCode.SUCCESS
    assert payload["channel"] == 2
    assert payload["function"] == "PRBS"
    assert payload["frequency_hz"] is None
    assert payload["bit_rate_bps"] == 1_000_000.0

    human_exit_code = main(argv)
    human_output = capsys.readouterr().out

    assert human_exit_code == ExitCode.SUCCESS
    assert "Bit rate: 1e+06 bit/s" in human_output
    assert "Frequency:" not in human_output
    assert len(calls) == 2
    assert all(call[1]["channel"] == 2 for call in calls)


def test_read_errors_cli_json_success_with_instrument_error(monkeypatch, capsys):
    calls = []

    def fake_read_error_queue(resource, backend, *, max_reads, **kwargs):
        calls.append((resource, backend, max_reads, kwargs))
        return SimpleNamespace(
            backend=backend,
            transport="tcpip",
            identity=SimpleNamespace(
                manufacturer="Keysight Technologies",
                model="33521B",
            ),
            errors=(
                SimpleNamespace(
                    code=-113,
                    message="Undefined header",
                    raw_response='-113,"Undefined header"',
                ),
            ),
            read_count=2,
            max_reads=max_reads,
            empty_confirmed=True,
            limit_reached=False,
        )

    monkeypatch.setattr(cli_module, "read_error_queue", fake_read_error_queue)

    exit_code = main(
        [
            "read-errors",
            "--resource",
            TCPIP_RESOURCE,
            "--backend",
            "@py",
            "--max-reads",
            "7",
            "--json",
        ]
    )

    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert exit_code == ExitCode.SUCCESS
    assert calls == [(TCPIP_RESOURCE, "@py", 7, {})]
    assert payload == {
        "success": True,
        "action": "read-errors",
        "backend": "@py",
        "transport": "tcpip",
        "manufacturer": "Keysight Technologies",
        "model": "33521B",
        "errors": [
            {
                "code": -113,
                "message": "Undefined header",
                "raw_response": '-113,"Undefined header"',
            }
        ],
        "read_count": 2,
        "max_reads": 7,
        "has_errors": True,
        "empty_confirmed": True,
        "limit_reached": False,
        "error": None,
    }
    assert captured.out.count("\n") == 1
    assert captured.err == ""


@pytest.mark.parametrize(
    ("command", "core_function", "extra_args"),
    [
        ("identify", "identify_instrument", []),
        ("status", "query_status", []),
        ("read-errors", "read_error_queue", []),
        ("output", "set_output", ["--state", "off"]),
    ],
)
def test_validation_direct_routes_forward_policy_and_expected_model(
    monkeypatch,
    capsys,
    command,
    core_function,
    extra_args,
):
    identity = SimpleNamespace(
        manufacturer="Keysight Technologies",
        model="33512B",
        serial="MY00000000",
        firmware="1.00",
        canonical_model_id="keysight-33512b",
        model_supported=True,
    )
    values = {
        "backend": "system",
        "transport": "usb",
        "identity": identity,
    }
    if command == "status":
        values.update(
            output_state="off",
            function="SIN",
            frequency_hz=1000.0,
            bit_rate_bps=None,
            amplitude=0.1,
            amplitude_unit="VPP",
            bandwidth_hz=None,
            offset_v=0.0,
            load="50",
        )
    elif command == "read-errors":
        values.update(
            errors=(),
            read_count=1,
            max_reads=20,
            empty_confirmed=True,
            limit_reached=False,
        )
    elif command == "output":
        values["output_state"] = "off"
    result = SimpleNamespace(**values)
    calls = []

    def fake_core(*args, **kwargs):
        calls.append((args, kwargs))
        return result

    monkeypatch.setattr(cli_module, core_function, fake_core)

    exit_code = main(
        [
            command,
            "--resource",
            USB_RESOURCE,
            "--validation-allow-pending-live-support",
            "--model",
            "keysight-33512b",
            *extra_args,
            "--json",
        ]
    )

    assert exit_code == ExitCode.SUCCESS
    assert len(calls) == 1
    assert calls[0][1]["support_policy_mode"] == "validation"
    assert calls[0][1]["expected_model_id"] == "keysight-33512b"
    assert json.loads(capsys.readouterr().out)["success"] is True


def test_read_errors_cli_human_empty_queue_output(monkeypatch, capsys):
    def fake_read_error_queue(*args, **kwargs):
        return SimpleNamespace(
            backend="system",
            transport="usb",
            identity=SimpleNamespace(
                manufacturer="Keysight Technologies",
                model="33521B",
            ),
            errors=(),
            read_count=1,
            max_reads=20,
            empty_confirmed=True,
            limit_reached=False,
        )

    monkeypatch.setattr(cli_module, "read_error_queue", fake_read_error_queue)

    exit_code = main(["read-errors", "--resource", USB_RESOURCE])

    captured = capsys.readouterr()
    assert exit_code == ExitCode.SUCCESS
    assert "Instrument: Keysight Technologies 33521B" in captured.out
    assert "System error queue: no errors" in captured.out
    assert "Reads: 1/20" in captured.out
    assert "Queue empty confirmed: yes" in captured.out
    assert "Read limit reached: no" in captured.out
    assert captured.err == ""


def test_read_errors_cli_query_error_returns_exit_code_30(monkeypatch, capsys):
    def fake_read_error_queue(*args, **kwargs):
        raise ErrorQueueQueryError(
            "SYSTem:ERRor? query failed",
            backend="system",
            transport="usb",
            identity=SimpleNamespace(
                manufacturer="Keysight Technologies",
                model="33521B",
            ),
        )

    monkeypatch.setattr(cli_module, "read_error_queue", fake_read_error_queue)

    exit_code = main(
        [
            "read-errors",
            "--resource",
            USB_RESOURCE,
            "--max-reads",
            "4",
            "--json",
        ]
    )

    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert exit_code == ExitCode.ERROR_QUEUE_QUERY_ERROR
    assert payload["success"] is False
    assert payload["action"] == "read-errors"
    assert payload["backend"] == "system"
    assert payload["transport"] == "usb"
    assert payload["manufacturer"] == "Keysight Technologies"
    assert payload["model"] == "33521B"
    assert payload["errors"] == []
    assert payload["read_count"] == 0
    assert payload["max_reads"] == 4
    assert payload["has_errors"] is False
    assert payload["empty_confirmed"] is False
    assert payload["limit_reached"] is False
    assert payload["error"] == (
        "error_queue_query_error: SYSTem:ERRor? query failed"
    )
    assert captured.err == ""


@pytest.mark.parametrize("max_reads", [0, 101])
def test_read_errors_rejects_invalid_max_reads_before_core(
    monkeypatch,
    capsys,
    max_reads,
):
    calls = []

    def fail_read_error_queue(*args, **kwargs):
        calls.append((args, kwargs))

    monkeypatch.setattr(cli_module, "read_error_queue", fail_read_error_queue)

    with pytest.raises(SystemExit) as error:
        main(
            [
                "read-errors",
                "--resource",
                USB_RESOURCE,
                "--max-reads",
                str(max_reads),
            ]
        )

    captured = capsys.readouterr()
    assert error.value.code == ExitCode.CLI_USAGE
    assert calls == []
    assert "max_reads must be an integer between 1 and 100" in captured.err
    assert captured.out == ""


def test_read_errors_cli_simulation_json_smoke(capsys):
    exit_code = main(["read-errors", "--simulate", "--json"])

    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert exit_code == ExitCode.SUCCESS
    assert payload["success"] is True
    assert payload["action"] == "read-errors"
    assert payload["errors"] == []
    assert payload["read_count"] == 1
    assert payload["empty_confirmed"] is True
    assert payload["mode"] == "simulate"
    assert payload["simulated"] is True
    assert captured.err == ""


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
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)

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


@pytest.mark.parametrize(
    "burst_args",
    [
        ["--burst-count", "2"],
        ["--burst-trigger-source", "immediate"],
        [
            "--burst-count",
            "2",
            "--burst-period-s",
            "0.01",
            "--burst-trigger-source",
            "bus",
        ],
        ["--burst-count", "2", "--burst-trigger-source", "timer"],
    ],
)
def test_counted_burst_cli_rejects_incompatible_options(
    monkeypatch, capsys, burst_args
) -> None:
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)

    exit_code = main(
        [
            "configure-sine",
            "--resource",
            USB_RESOURCE,
            "--frequency-hz",
            "1000",
            "--amplitude-vpp",
            "0.1",
            "--json",
            *burst_args,
        ]
    )

    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert exit_code == ExitCode.CLI_USAGE
    assert payload["success"] is False
    assert payload["error"].startswith("waveform_parameter_error:")
    assert "Traceback" not in captured.err
    assert manager_calls == []
    assert manager.opened_resources == []


@pytest.mark.parametrize(
    "burst_args",
    [
        [
            "--burst-count",
            "2",
            "--burst-period-s",
            "0.01",
            "--burst-trigger-source",
            "external",
        ],
        [
            "--burst-count",
            "2",
            "--burst-trigger-source",
            "external",
            "--burst-trigger-timer-s",
            "0.01",
        ],
        [
            "--burst-count",
            "2",
            "--burst-period-s",
            "0.01",
            "--burst-trigger-slope",
            "positive",
        ],
        ["--gated-burst", "--burst-count", "2"],
        ["--gate-polarity", "inverted"],
        ["--burst-start-phase-deg", "0"],
    ],
)
def test_new_burst_cli_invalid_combinations_fail_before_visa(
    monkeypatch, capsys, burst_args
) -> None:
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)

    exit_code = main(
        [
            "configure-sine",
            "--resource",
            USB_RESOURCE,
            "--frequency-hz",
            "1000",
            "--amplitude-vpp",
            "0.1",
            "--json",
            *burst_args,
        ]
    )

    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert exit_code == ExitCode.CLI_USAGE
    assert payload["success"] is False
    assert payload["error"].startswith("waveform_parameter_error:")
    assert captured.err == ""
    assert manager_calls == []
    assert manager.opened_resources == []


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


@pytest.mark.parametrize(
    ("argv", "expected_action", "field", "expected"),
    [
        (
            ["list-resources", "--simulate", "--json"],
            None,
            "resources",
            [
                {
                    "resource": "USB0::SIM::33521B::INSTR",
                    "manufacturer": None,
                    "model": None,
                    "model_id": None,
                    "model_support_status": None,
                }
            ],
        ),
        (
            ["identify", "--simulate", "--json"],
            None,
            "canonical_model_id",
            "keysight-33521b",
        ),
        (
            ["status", "--simulate", "--json"],
            "status",
            "function",
            "SIN",
        ),
        (
            [
                "configure-sine",
                "--simulate",
                "--frequency-hz",
                "1000",
                "--high-level-v",
                "3.3",
                "--low-level-v",
                "0",
                "--json",
            ],
            "configure-sine",
            "amplitude_vpp",
            3.3,
        ),
        (
            [
                "configure-sine-sweep",
                "--simulate",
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
            ],
            "configure-sine-sweep",
            "spacing",
            "linear",
        ),
        (
            [
                "configure-square-sweep",
                "--simulate",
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
                "--simulate",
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
                "--simulate",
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
        (
            [
                "configure-square",
                "--simulate",
                "--frequency-hz",
                "1000",
                "--amplitude-vpp",
                "0.1",
                "--duty-cycle-percent",
                "25",
                "--json",
            ],
            "configure-square",
            "duty_cycle_percent",
            25.0,
        ),
        (
            [
                "configure-ramp",
                "--simulate",
                "--frequency-hz",
                "1000",
                "--amplitude-vpp",
                "0.1",
                "--symmetry-percent",
                "25",
                "--json",
            ],
            "configure-ramp",
            "symmetry_percent",
            25.0,
        ),
        (
            [
                "configure-triangle",
                "--simulate",
                "--frequency-hz",
                "1000",
                "--amplitude-vpp",
                "0.1",
                "--offset-v",
                "0.2",
                "--json",
            ],
            "configure-triangle",
            "frequency_hz",
            1000.0,
        ),
        (
            [
                "configure-pulse",
                "--simulate",
                "--frequency-hz",
                "1000",
                "--amplitude-vpp",
                "0.1",
                "--pulse-width-s",
                "0.0001",
                "--json",
            ],
            "configure-pulse",
            "pulse_width_s",
            0.0001,
        ),
        (
            [
                "configure-dc",
                "--simulate",
                "--voltage-v",
                "1.5",
                "--json",
            ],
            "configure-dc",
            "voltage_v",
            1.5,
        ),
        (
            [
                "configure-noise",
                "--simulate",
                "--amplitude-vpp",
                "0.1",
                "--bandwidth-hz",
                "100000",
                "--json",
            ],
            "configure-noise",
            "bandwidth_hz",
            100000.0,
        ),
        (
            [
                "configure-prbs",
                "--simulate",
                "--bit-rate-bps",
                "1000000",
                "--amplitude-vpp",
                "0.1",
                "--pattern",
                "pn9",
                "--json",
            ],
            "configure-prbs",
            "pattern",
            "PN9",
        ),
        (
            ["output", "--simulate", "--state", "on", "--json"],
            "output",
            "output_state",
            "on",
        ),
    ],
)
def test_all_public_cli_routes_support_simulation_without_real_visa(
    monkeypatch,
    capsys,
    argv,
    expected_action,
    field,
    expected,
):
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)

    exit_code = main(argv)

    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert exit_code == ExitCode.SUCCESS
    assert manager_calls == []
    assert manager.opened_resources == []
    assert payload["mode"] == "simulate"
    assert payload["simulated"] is True
    assert payload.get("action") == expected_action
    assert payload[field] == expected
    assert captured.err == ""


def test_output_simulator_dispatches_33512b_channel_two(capsys):
    exit_code = main(
        [
            "output",
            "--simulate",
            "--model",
            "keysight-33512b",
            "--channel",
            "2",
            "--state",
            "on",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert payload["model"] == "33512B"
    assert payload["channel"] == 2
    assert payload["output_state"] == "on"
    assert payload["mode"] == "simulate"


def test_status_simulator_dispatches_33512b_channel_two(capsys):
    exit_code = main(
        [
            "status",
            "--simulate",
            "--model",
            "keysight-33512b",
            "--channel",
            "2",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert payload["model"] == "33512B"
    assert payload["channel"] == 2
    assert payload["output_state"] == "off"
    assert payload["mode"] == "simulate"


def test_configure_sine_simulator_dispatches_33510b_identity_and_capability(
    monkeypatch,
    capsys,
):
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)
    common_args = [
        "configure-sine",
        "--simulate",
        "--model",
        "keysight-33510b",
        "--amplitude-vpp",
        "0.1",
        "--json",
    ]

    exit_code = main([*common_args, "--frequency-hz", "20000000"])

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert payload["model"] == "33510B"
    assert payload["frequency_hz"] == 20_000_000.0
    assert payload["mode"] == "simulate"

    exit_code = main([*common_args, "--frequency-hz", "25000000"])

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.CLI_USAGE
    assert payload["success"] is False
    assert "20000000 Hz" in payload["error"]
    assert manager_calls == []
    assert manager.opened_resources == []


def test_configure_sine_product_live_accepts_matching_33512b(
    monkeypatch,
    capsys,
):
    session = FakeSession(
        response="Keysight Technologies,33512B,MY00000000,1.00"
    )
    manager = FakeManager(session)
    manager_calls = install_fake_manager(monkeypatch, manager)

    exit_code = main(
        [
            "configure-sine",
            "--resource",
            USB_RESOURCE,
            "--frequency-hz",
            "20000000",
            "--amplitude-vpp",
            "0.1",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert manager_calls == ["@ivi"]
    assert session.queries == [
        "*IDN?",
        "SOURce1:FREQuency:COUPle:STATe?",
        "SOURce1:VOLTage:COUPle:STATe?",
        "SOURce1:TRACk?",
        "SOURce2:TRACk?",
        *[query for ch in (1, 2) for query in (f"SOURce{ch}:COMBine:FEED?",
            *(f"SOURce{ch}:{mode}:STATe?" for mode in ("AM", "FM", "PM", "PWM", "SUM")))],
    ]
    assert session.writes[0] == "OUTPut1 OFF"
    assert "OUTPut1 ON" not in session.writes
    assert payload["model"] == "33512B"
    assert payload["frequency_hz"] == 20_000_000.0


def test_configure_sine_validation_live_rejects_expected_model_mismatch(
    monkeypatch,
    capsys,
):
    session = FakeSession()
    manager = FakeManager(session)
    install_fake_manager(monkeypatch, manager)

    exit_code = main(
        [
            "configure-sine",
            "--resource",
            USB_RESOURCE,
            "--model",
            "keysight-33512b",
            "--validation-allow-pending-live-support",
            "--frequency-hz",
            "1000",
            "--amplitude-vpp",
            "0.1",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.UNSUPPORTED_INSTRUMENT
    assert "expected exact model ID" in payload["error"]
    assert session.queries == ["*IDN?"]
    assert session.writes == []


def test_configure_sine_validation_live_uses_detected_33512b_capability(
    monkeypatch,
    capsys,
):
    session = FakeSession(
        response="Keysight Technologies,33512B,MY00000000,1.00"
    )
    manager = FakeManager(session)
    install_fake_manager(monkeypatch, manager)

    exit_code = main(
        [
            "configure-sine",
            "--resource",
            USB_RESOURCE,
            "--model",
            "keysight-33512b",
            "--validation-allow-pending-live-support",
            "--frequency-hz",
            "25000000",
            "--amplitude-vpp",
            "0.1",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.CLI_USAGE
    assert "20000000 Hz" in payload["error"]
    assert session.queries == [
        "*IDN?",
        "SOURce1:FREQuency:COUPle:STATe?",
        "SOURce1:VOLTage:COUPle:STATe?",
        "SOURce1:TRACk?",
        "SOURce2:TRACk?",
        *[query for ch in (1, 2) for query in (f"SOURce{ch}:COMBine:FEED?",
            *(f"SOURce{ch}:{mode}:STATe?" for mode in ("AM", "FM", "PM", "PWM", "SUM")))],
    ]
    assert session.writes == []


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


def test_configure_sine_cli_rejects_33521b_channel_two_in_simulator(capsys):
    exit_code = main(
        [
            "configure-sine",
            "--simulate",
            "--model",
            "keysight-33521b",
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
    assert exit_code == ExitCode.CLI_USAGE
    assert payload["channel"] == 2
    assert "Channel 2" in payload["error"]


def test_live_model_acceptance_boundary_contributor_model_is_expected_guard(
    monkeypatch, capsys,
):
    # Waveform commands keep their historical plain-live --model boundary:
    # omission and the explicit former default follow the detected model,
    # while a non-default selection is a usage error before VISA access.
    # Only the contributor route turns --model into the expected-model
    # guard.
    canonical = {
        "keysight-33510b": "33510B",
        "keysight-33512b": "33512B",
        "keysight-33521b": "33521B",
    }
    for detected, name in canonical.items():
        state, writes = install_simulator_manager(monkeypatch, detected)
        for model_arg in (None, "keysight-33521b"):
            before = len(writes)
            argv = [
                "configure-sine", "--resource", USB_RESOURCE,
                "--frequency-hz", "1000", "--amplitude-vpp", "0.1", "--json",
            ]
            if model_arg is not None:
                argv += ["--model", model_arg]
            assert main(argv) == ExitCode.SUCCESS, (detected, model_arg)
            payload = json.loads(capsys.readouterr().out)
            assert payload["model"] == name
            assert len(writes) > before
            assert not state.output_enabled
        for model_arg in ("keysight-33512b", "keysight-33510b"):
            before = len(writes)
            with pytest.raises(SystemExit) as error:
                main([
                    "configure-sine", "--resource", USB_RESOURCE,
                    "--frequency-hz", "1000", "--amplitude-vpp", "0.1",
                    "--json", "--model", model_arg,
                ])
            assert error.value.code == 2, (detected, model_arg)
            assert "non-default --model" in capsys.readouterr().err
            assert len(writes) == before
        # Contributor validation still asserts the expected model.
        base = [
            "configure-sine", "--resource", USB_RESOURCE,
            "--frequency-hz", "1000", "--amplitude-vpp", "0.1", "--json",
            "--validation-allow-pending-live-support",
        ]
        assert main([*base, "--model", detected]) == ExitCode.SUCCESS
        assert json.loads(capsys.readouterr().out)["model"] == name
        mismatch = next(m for m in canonical if m != detected)
        before = len(writes)
        assert main([*base, "--model", mismatch]) == ExitCode.UNSUPPORTED_INSTRUMENT
        payload = json.loads(capsys.readouterr().out)
        assert payload["success"] is False
        assert "expected exact model ID" in payload["error"]
        assert len(writes) == before
        # Dry-run and Simulate still use --model as the planning model.
        for mode in ("--dry-run", "--simulate"):
            assert main([
                "configure-sine", mode, "--model", detected,
                "--frequency-hz", "1000", "--amplitude-vpp", "0.1", "--json",
            ]) == ExitCode.SUCCESS
            assert json.loads(capsys.readouterr().out)["model"] == name


def test_live_model_acceptance_boundary_across_command_families(monkeypatch, capsys):
    # Direct, dual-channel, workflow, and group-output commands reject any
    # explicit --model in plain Live before VISA access (including output
    # on); waveform-family commands accept only omission or the former
    # default. Contributor validation keeps its expected-model guard.
    _state, writes = install_simulator_manager(monkeypatch, "keysight-33512b")
    for argv in (
        ["identify"],
        ["status", "--channel", "1"],
        ["readback-waveform", "--channel", "1"],
        ["read-errors"],
        ["output", "--channel", "1", "--state", "on"],
        ["output", "--channel", "1", "--state", "off"],
        ["output", "--channel", "all", "--state", "on"],
        ["sync-output", "--state", "off"],
        ["trigger"],
        ["dual-channel-status"],
        ["phase-sync"],
        ["run-amplitude-ramp", "--start-vpp", ".1", "--stop-vpp", ".2",
         "--step-vpp", ".1", "--dwell-s", "0"],
    ):
        for model_arg in ("keysight-33521b", "keysight-33512b"):
            with pytest.raises(SystemExit) as error:
                main([
                    *argv, "--resource", USB_RESOURCE,
                    "--model", model_arg, "--json",
                ])
            assert error.value.code == 2, (argv, model_arg)
            capsys.readouterr()
    assert writes == []
    # Waveform family: explicit former default accepted, non-default not.
    assert main([
        "list-arbitrary-memory", "--channel", "1", "--resource", USB_RESOURCE,
        "--model", "keysight-33521b", "--json",
    ]) == ExitCode.SUCCESS
    assert json.loads(capsys.readouterr().out)["success"] is True
    for argv in (
        ["list-arbitrary-memory", "--channel", "1"],
        ["configure-sync", "--source-channel", "1", "--mode", "normal",
         "--polarity", "normal"],
    ):
        with pytest.raises(SystemExit) as error:
            main([
                *argv, "--resource", USB_RESOURCE,
                "--model", "keysight-33512b", "--json",
            ])
        assert error.value.code == 2, argv
        capsys.readouterr()
    before = len(writes)
    assert main([
        "status", "--channel", "1", "--resource", USB_RESOURCE, "--json",
        "--validation-allow-pending-live-support", "--model", "keysight-33521b",
    ]) == ExitCode.UNSUPPORTED_INSTRUMENT
    assert json.loads(capsys.readouterr().out)["success"] is False
    assert len(writes) == before
    assert main([
        "status", "--channel", "1", "--resource", USB_RESOURCE, "--json",
        "--validation-allow-pending-live-support", "--model", "keysight-33512b",
    ]) == ExitCode.SUCCESS
    assert json.loads(capsys.readouterr().out)["success"] is True


def test_live_model_cannot_bypass_33512b_py_rejection(monkeypatch, capsys):
    # Naming another model in plain Live must not bypass the detected
    # 33512B + @py rejection; contributor validation with the matching
    # model remains the diagnostic route, and a mismatching contributor
    # model is still rejected before writes.
    _state, writes = install_simulator_manager(monkeypatch, "keysight-33512b")
    base = [
        "configure-sine", "--resource", TCPIP_RESOURCE, "--backend", "@py",
        "--frequency-hz", "1000", "--amplitude-vpp", "0.1", "--json",
    ]
    # The explicit former default reaches detected-identity policy and is
    # rejected for 33512B + @py; non-default selections are usage errors
    # before VISA access. Neither can bypass the rejection.
    assert main([*base, "--model", "keysight-33521b"]) == (
        ExitCode.UNSUPPORTED_CONNECTION_SCOPE
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["success"] is False
    assert "33512B" in payload["error"] and "@py" in payload["error"]
    for model_arg in ("keysight-33510b", "keysight-33512b"):
        with pytest.raises(SystemExit) as error:
            main([*base, "--model", model_arg])
        assert error.value.code == 2, model_arg
        capsys.readouterr()
    assert writes == []
    assert main([
        *base, "--validation-allow-pending-live-support",
        "--model", "keysight-33512b",
    ]) == ExitCode.SUCCESS
    assert json.loads(capsys.readouterr().out)["model"] == "33512B"
    assert writes
    before = len(writes)
    assert main([
        *base, "--validation-allow-pending-live-support",
        "--model", "keysight-33521b",
    ]) == ExitCode.UNSUPPORTED_INSTRUMENT
    assert json.loads(capsys.readouterr().out)["success"] is False
    assert len(writes) == before

def test_dry_run_and_simulate_conflict_is_usage_error_without_visa(
    monkeypatch,
    capsys,
):
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)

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
    manager = FakeManager()
    manager_calls = install_fake_manager(monkeypatch, manager)

    with pytest.raises(SystemExit) as error:
        main(["identify", "--simulate", "--resource", USB_RESOURCE])

    captured = capsys.readouterr()
    assert error.value.code == ExitCode.CLI_USAGE
    assert manager_calls == []
    assert manager.opened_resources == []
    assert "--resource cannot be used with --simulate" in captured.err
    assert "Traceback" not in captured.err


def test_pyvisa_bt_human_error_is_fail_closed(monkeypatch, capsys):
    manager = FakeManager()
    calls = install_fake_manager(monkeypatch, manager)

    exit_code = main(["identify", "--resource", TCPIP_RESOURCE, "--backend", "@bt"])

    captured = capsys.readouterr()
    assert exit_code == ExitCode.UNSUPPORTED_CONNECTION_SCOPE
    assert calls == []
    assert manager.opened_resources == []
    assert captured.out == ""
    assert "Error [unsupported_connection_scope]" in captured.err
    assert "The '@bt' backend is recognized as 'pyvisa_bt'" in captured.err
    assert "no Product-open live connection scope" in captured.err


def test_pyvisa_bt_json_error_is_one_object(monkeypatch, capsys):
    manager = FakeManager()
    calls = install_fake_manager(monkeypatch, manager)

    exit_code = main(
        ["identify", "--resource", TCPIP_RESOURCE, "--backend", "@bt", "--json"]
    )

    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert exit_code == ExitCode.UNSUPPORTED_CONNECTION_SCOPE
    assert calls == []
    assert manager.opened_resources == []
    assert payload["backend"] == "@bt"
    assert payload["transport"] == "tcpip"
    assert payload["model_supported"] is False
    assert payload["error"].startswith("unsupported_connection_scope:")
    assert captured.out.count("\n") == 1
    assert captured.err == ""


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


def test_configure_output_simulator_high_z_representative(capsys):
    exit_code = main(
        [
            "configure-output",
            "--simulate",
            "--model",
            "keysight-33512b",
            "--channel",
            "2",
            "--load",
            "high-z",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == ExitCode.SUCCESS
    assert payload["load"] == "high-z"
    assert payload["channel"] == 2
    assert payload["output_state"] == "off"



@pytest.mark.parametrize(
    ("command", "options"),
    [
        ("configure-sine", ["--frequency-hz", "1000", "--amplitude-vpp", "0.1",
                            "--am-frequency", "10", "--am-depth", "20"]),
        ("configure-sine-sweep", ["--start-frequency-hz", "1000",
                                  "--stop-frequency-hz", "2000", "--spacing", "linear",
                                  "--sweep-time-s", "1", "--amplitude-vpp", "0.1"]),
        ("configure-sine-list-sweep", ["--frequencies-hz", "1000,2000,1000",
                                       "--dwell-s", "0.01", "--amplitude-vpp", "0.1"]),
        ("configure-prbs", ["--bit-rate-bps", "10000", "--amplitude-vpp", "0.1",
                            "--burst-count", "3", "--burst-trigger-source", "bus"]),
    ],
)
def test_cli_advanced_readback_simulation_pass(command, options, capsys):
    status = main([command, "--simulate", "--verify-readback", "--json", *options])
    payload = json.loads(capsys.readouterr().out)

    assert status == ExitCode.SUCCESS
    assert payload["success"] is True
    assert payload["readback_verified"] is True
    assert payload["output_state"] == "off"
    assert payload["simulated"] is True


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


def test_cli_advanced_readback_rejects_ordinary_waveform_before_io(capsys):
    with pytest.raises(SystemExit) as raised:
        main([
            "configure-sine", "--verify-readback", "--simulate",
            "--frequency-hz", "1000", "--amplitude-vpp", "0.1",
        ])

    assert raised.value.code == ExitCode.CLI_USAGE
    assert "requires an Advanced Mode" in capsys.readouterr().err


def test_cli_advanced_readback_failure_uses_existing_exit_code(monkeypatch, capsys):
    def reject_readback(*args, **kwargs):
        assert kwargs["verify_readback"] is True
        raise visa.WaveformVerificationError(
            "Advanced Mode readback mismatch: expected 80, actual 50."
        )

    monkeypatch.setattr(cli_module, "configure_sine", reject_readback)
    status = main([
        "configure-sine", "--resource", USB_RESOURCE, "--verify-readback",
        "--frequency-hz", "1000", "--amplitude-vpp", "0.1",
        "--am-frequency", "10", "--am-depth", "80", "--json",
    ])
    payload = json.loads(capsys.readouterr().out)

    assert status == ExitCode.WAVEFORM_VERIFICATION_ERROR
    assert payload["success"] is False
    assert "expected 80, actual 50" in payload["error"]

def test_cli_independent_readback_cw_simulated_json(capsys):
    status = main([
        "readback-advanced", "--simulate", "--model", "keysight-33512b",
        "--channel", "2", "--json",
    ])
    payload = json.loads(capsys.readouterr().out)
    assert status == ExitCode.SUCCESS
    assert payload["success"] is True
    assert payload["advanced_mode"] == "CW"
    assert payload["settings"] == {}
    assert payload["mode"] == "simulate"
    assert payload["channel"] == 2
    assert "readback_verified" not in payload


def test_cli_independent_readback_rejects_ch2_on_33521b(capsys):
    status = main(["readback-advanced", "--simulate", "--channel", "2", "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert status == ExitCode.CLI_USAGE
    assert payload["success"] is False
    assert payload["advanced_mode"] is None


def test_arbitrary_cli_local_files_and_confirmation(tmp_path, capsys):
    csv_path = tmp_path / "wave.csv"
    csv_path.write_bytes(("0\r\n" * 8).encode("utf-8-sig"))
    assert main(["upload-arbitrary", "--name", "WAVE", "--file", str(csv_path), "--dry-run", "--json"]) == 0
    uploaded = json.loads(capsys.readouterr().out)
    assert uploaded["action"] == "upload-arbitrary" and uploaded["mode"] == "dry-run"
    assert uploaded["sample_count"] == 8 and uploaded["executed"] is False
    assert "path" not in uploaded

    sequence_path = tmp_path / "sequence.json"
    sequence_path.write_text(json.dumps({
        "version": 1, "name": "SEQ", "sample_rate_hz": 1e6, "amplitude_vpp": 1,
        "trigger_source": "external", "trigger_slope": "negative",
        "steps": [{"waveform": "WAVE", "play_control": "onceWaitTrig"}],
    }), encoding="utf-8")
    assert main(["configure-arbitrary-sequence", "--file", str(sequence_path), "--dry-run", "--json"]) == 0
    planned = json.loads(capsys.readouterr().out)
    assert planned["trigger_source"] == "external"
    assert planned["trigger_slope"] == "negative"
    assert planned["step_count"] == 1 and planned["output_state"] == "off"

    assert main(["clear-arbitrary-memory", "--simulate", "--json"]) == ExitCode.CLI_USAGE
    rejected = json.loads(capsys.readouterr().out)
    assert rejected["success"] is False
    assert "explicit confirmation" in rejected["error"]
    assert main(["clear-arbitrary-memory", "--simulate", "--confirm-clear", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["output_state"] == "off"


@pytest.mark.parametrize("command,arguments", [
    ("list-arbitrary-memory", []),
    ("configure-arbitrary", ["--name", "WAVE_A", "--sample-rate-hz", "1000000", "--amplitude-vpp", "0.1"]),
    ("clear-arbitrary-memory", ["--confirm-clear"]),
])
def test_arbitrary_cli_contributor_injection_is_explicit(monkeypatch, capsys, command, arguments):
    """The existing validation gate reaches Core only when explicitly requested."""
    calls = []
    def fake_arbitrary(action, data, **kwargs):
        calls.append((action, data, kwargs))
        return {"status": "completed", "channel": data["channel"], "model": "33521B",
                "canonical_model_id": "keysight-33521b", "executed": True,
                "backend": "system", "transport": "usb"}
    monkeypatch.setattr(cli_module, "run_arbitrary", fake_arbitrary)
    base = [command, *arguments, "--resource", USB_RESOURCE, "--json"]
    assert main(base) == ExitCode.SUCCESS
    capsys.readouterr()
    assert calls[-1][2].get("support_policy_mode") is None
    assert main(base + ["--validation-allow-pending-live-support", "--model", "keysight-33521b"]) == ExitCode.SUCCESS
    capsys.readouterr()
    assert calls[-1][2]["support_policy_mode"] == "validation"
    assert calls[-1][2]["expected_model_id"] == "keysight-33521b"
    assert calls[-1][2]["resource"] == USB_RESOURCE


@pytest.mark.parametrize("mode", ["--dry-run", "--simulate"])
def test_configure_builtin_arbitrary_cli(mode, capsys):
    assert main([
        "configure-arbitrary", "--name", "SINC", "--load-builtin", "--sample-rate-hz", "1000000",
        "--amplitude-vpp", "1", mode, "--json",
    ]) == ExitCode.SUCCESS
    result = json.loads(capsys.readouterr().out)
    assert result["name"] == "SINC" and result["output_state"] == "off"
    if mode == "--dry-run":
        assert result["executed"] is False and "builtin_loaded" not in result
        assert r'MMEMory:LOAD:DATA1 "INT:\BUILTIN\SINC.ARB"' in result["commands"]
    else:
        assert result["executed"] is True and result["builtin_loaded"] is True


def test_arbitrary_product_live_without_contributor_flag(monkeypatch, capsys):
    state, writes = install_simulator_manager(monkeypatch, "keysight-33512b")
    for command, additional in (
        ("list-arbitrary-memory", []),
        ("configure-arbitrary", ["--name", "SINC", "--load-builtin", "--sample-rate-hz", "1000000", "--amplitude-vpp", "1"]),
        ("clear-arbitrary-memory", ["--confirm-clear"]),
    ):
        result = main([command, *additional, "--resource", USB_RESOURCE, "--json"])
        payload = json.loads(capsys.readouterr().out)
        assert result == ExitCode.SUCCESS, payload
        assert payload["success"] is True
        assert payload["error"] is None
    assert not state.output_enabled
    # Clear without explicit confirmation is still refused before clearing.
    writes.clear()
    result = main(["clear-arbitrary-memory", "--resource", USB_RESOURCE, "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert result != ExitCode.SUCCESS
    assert payload["success"] is False
    assert not any("CLEar" in command for command in writes)


def test_product_live_representative_commands_without_contributor_flag(monkeypatch, capsys):
    state, writes = install_simulator_manager(monkeypatch, "keysight-33512b")
    resource = ["--resource", USB_RESOURCE, "--json"]
    commands = [
        ["identify", *resource],
        ["status", "--channel", "2", *resource],
        ["readback-waveform", "--channel", "1", *resource],
        ["readback-output", "--channel", "1", *resource],
        ["readback-sync", *resource],
        ["readback-advanced", "--channel", "1", *resource],
        ["read-errors", *resource],
        ["dual-channel-status", *resource],
        ["configure-sine", "--frequency-hz", "1000", "--amplitude-vpp", "0.1",
         "--am-frequency", "100", "--am-depth", "50", "--am-shape", "square", *resource],
        ["configure-sine", "--frequency-hz", "1000", "--amplitude-vpp", "0.1",
         "--burst-count", "3", "--burst-trigger-source", "bus",
         "--burst-trigger-delay-s", "0.001", "--burst-start-phase-deg", "45", *resource],
        ["configure-sync", "--source-channel", "1", "--mode", "normal",
         "--polarity", "normal", *resource],
        ["sync-output", "--state", "on", *resource],
        ["sync-output", "--state", "off", *resource],
        ["configure-tracking", "--mode", "on", "--reference-channel", "1", *resource],
        ["configure-tracking", "--mode", "off", *resource],
        ["phase-sync", *resource],
        ["output", "--channel", "all", "--state", "off", *resource],
        ["trigger", *resource],
        # Other-channel modulation last: it changes topology for later
        # independent operations until the receiver is reconfigured.
        ["configure-sine", "--channel", "1", "--frequency-hz", "1000",
         "--amplitude-vpp", "0.1", "--am-depth", "50", "--am-source", "ch2", *resource],
        ["configure-sine", "--channel", "1", "--frequency-hz", "1000",
         "--amplitude-vpp", "0.1", *resource],
    ]
    for argv in commands:
        assert main(argv) == ExitCode.SUCCESS, argv
        payload = json.loads(capsys.readouterr().out)
        assert payload["success"] is True, (argv, payload)
    assert writes
    assert not state.output_enabled


@pytest.mark.parametrize(
    ("model_id", "argv"),
    [
        # 33510B has no Arbitrary; 33521B has no second channel.
        ("keysight-33510b", ["list-arbitrary-memory"]),
        ("keysight-33521b", ["dual-channel-status"]),
        ("keysight-33521b", ["configure-tracking", "--mode", "on"]),
    ],
)
def test_product_live_capability_limits_still_fail_closed(
    monkeypatch, capsys, model_id, argv,
):
    _state, writes = install_simulator_manager(monkeypatch, model_id)
    result = main([*argv, "--resource", USB_RESOURCE, "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert result != ExitCode.SUCCESS
    assert payload["success"] is False
    assert writes == []


def test_33512b_py_product_live_rejected_contributor_still_admitted(monkeypatch, capsys):
    _state, writes = install_simulator_manager(monkeypatch, "keysight-33512b")
    base = ["--resource", TCPIP_RESOURCE, "--backend", "@py", "--json"]
    for argv in (
        ["identify", *base],
        ["status", "--channel", "1", *base],
        ["readback-waveform", "--channel", "1", *base],
        ["dual-channel-status", *base],
        ["list-arbitrary-memory", "--channel", "1", *base],
        ["configure-sine", "--frequency-hz", "1000", "--amplitude-vpp", "0.1", *base],
        ["output", "--channel", "1", "--state", "off", *base],
    ):
        assert main(argv) == ExitCode.UNSUPPORTED_CONNECTION_SCOPE, argv
        payload = json.loads(capsys.readouterr().out)
        assert payload["success"] is False
        assert "33512B" in payload["error"] and "@py" in payload["error"]
    assert writes == []
    # The contributor route remains available for diagnosis.
    assert main([
        "identify", *base,
        "--validation-allow-pending-live-support", "--model", "keysight-33512b",
    ]) == ExitCode.SUCCESS
    assert json.loads(capsys.readouterr().out)["model"] == "33512B"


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


def test_software_sequence_file_has_single_json_result_and_uses_working_directory(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "wave.csv").write_text("0\n" * 8, encoding="utf-8")
    documents = tmp_path / "documents"
    documents.mkdir()
    path = documents / "sequence.json"
    path.write_text(json.dumps({
        "version": 1,
        "steps": [{"action": "upload-arbitrary", "arguments": {"name": "WAVE", "path": "wave.csv"}}],
    }), encoding="utf-8")
    for mode in ("--dry-run", "--simulate"):
        assert main(["run-software-sequence", "--file", str(path), mode, "--json"]) == 0
        capture = capsys.readouterr()
        data = json.loads(capture.out)
        assert capture.err == ""
        assert data["success"] is True
        assert data["executed"] is (mode == "--simulate")
        assert "wave.csv" not in capture.out


def test_software_sequence_json_error_includes_invalid_step_location(tmp_path, capsys):
    path = tmp_path / "sequence.json"
    path.write_text(json.dumps({
        "version": 1,
        "steps": [{"action": "status"}, {"action": "unknown-command"}],
    }), encoding="utf-8")

    assert main(["run-software-sequence", "--file", str(path), "--dry-run", "--json"]) == ExitCode.CLI_USAGE
    capture = capsys.readouterr()
    assert capture.err == ""
    payload = json.loads(capture.out)
    assert payload["success"] is False
    failed = payload["sequence"]["failed_step"]
    assert (failed["loop"], failed["step"], failed["action"]) == (1, 2, "unknown-command")


def test_software_sequence_ctrl_c_during_wait_returns_failure_and_confirms_off(tmp_path, monkeypatch, capsys):
    from wavegen_tool_core.software_sequence import time as sequence_time

    def interrupt(seconds):
        raise KeyboardInterrupt

    monkeypatch.setattr(sequence_time, "sleep", interrupt)
    path = tmp_path / "sequence.json"
    path.write_text(json.dumps({
        "version": 1,
        "steps": [
            {"action": "output", "arguments": {"enabled": True}},
            {"action": "wait", "arguments": {"seconds": 1}},
            {"action": "status"},
        ],
    }), encoding="utf-8")
    assert main(["run-software-sequence", "--file", str(path), "--simulate", "--json"]) == 130
    payload = json.loads(capsys.readouterr().out)
    assert payload["success"] is False
    assert payload["sequence"]["completed_step_executions"] == 1
    assert payload["sequence"]["failed_step"]["error"]["code"] == "interrupted"
    assert payload["sequence"]["cleanup"]["confirmed_off_channels"] == [1]


def test_timed_output_cli_reads_waveform_file_and_returns_json(tmp_path, capsys):
    path = tmp_path / "waveform.json"
    path.write_text(json.dumps({
        "action": "configure-sine",
        "arguments": {"frequency_hz": 2000, "amplitude_vpp": 0.2},
    }), encoding="utf-8")
    assert main(["run-timed-output", "--file", str(path), "--duration-s", ".01", "--dry-run", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["action"] == "run-timed-output" and result["executed"] is False
    assert [step["action"] for step in result["steps"]] == ["configure-sine", "output", "wait", "output"]
    assert result["steps"][0]["frequency_hz"] == 2000


def test_amplitude_ramp_cli_validates_parameters_and_interrupts_safely(monkeypatch, capsys):
    arguments = [
        "run-amplitude-ramp", "--start-vpp", ".1", "--stop-vpp", ".2",
        "--step-vpp", ".1", "--simulate", "--json",
    ]
    assert main(arguments + ["--dwell-s", "400"]) == 2
    assert json.loads(capsys.readouterr().out)["success"] is False

    def interrupt(_seconds):
        raise KeyboardInterrupt

    monkeypatch.setattr("wavegen_tool_core.software_sequence.time.sleep", interrupt)
    assert main(arguments + ["--dwell-s", "1"]) == 130
    result = json.loads(capsys.readouterr().out)
    assert result["sequence"]["failed_step"]["error"]["code"] == "interrupted"
    assert result["sequence"]["cleanup"]["confirmed_off_channels"] == [1]


@pytest.mark.parametrize("when", ["before", "after"])
def test_frequency_step_ctrl_c_during_cleanup_preserves_already_read_error(when, monkeypatch, capsys):
    query, write = SimulatedResource.query, SimulatedResource.write
    expected_error = "-211" if when == "before" else "-222"
    state = None
    interrupted = False

    def query_error_queue(session, command):
        nonlocal state, interrupted
        channel = session.state.ch1
        if command != "SYSTem:ERRor?" or not channel.list_runs:
            return query(session, command)
        if state is not None and not interrupted:
            assert not channel.output_enabled
            interrupted = True
            raise KeyboardInterrupt
        reply = query(session, command)
        if channel.output_enabled and when == "before":
            session.state.error_queue.append('-211,"Trigger ignored"')
        if reply.startswith(f"{expected_error},"):
            assert not channel.output_enabled
            state = session.state
        return reply

    def restore_mode(session, command):
        if when == "after" and command == "SOURce1:FREQuency:MODE CW" and session.state.ch1.list_runs:
            assert not session.state.ch1.output_enabled
            session.state.error_queue.append('-222,"Data out of range"')
            return len(command)
        return write(session, command)

    monkeypatch.setattr(SimulatedResource, "query", query_error_queue)
    monkeypatch.setattr(SimulatedResource, "write", restore_mode)
    assert main([
        "run-frequency-step", "--start-frequency-hz", "1000", "--stop-frequency-hz", "3000",
        "--frequency-step-hz", "1000", "--dwell-s", "0.001", "--simulate", "--json",
    ]) == 130
    assert interrupted and state is not None and not state.error_queue
    capture = capsys.readouterr()
    assert not capture.err
    sequence = json.loads(capture.out)["sequence"]
    assert sequence["cleanup"]["confirmed_off_channels"] == [1]
    assert not state.ch1.output_enabled
    error = sequence["failed_step"]["error"]
    assert error["code"] == "interrupted"
    if when == "before":
        assert expected_error in error["message"]
        assert state.ch1.frequency_mode == "CW" and state.ch1.continuous_trigger
    else:
        assert any(expected_error in message for message in error["cleanup_errors"])
        assert state.ch1.frequency_mode == "LIST"
    assert any(
        "interrupted" in message and f"{when} trigger restoration" in message
        for message in error["cleanup_errors"]
    )


@pytest.mark.parametrize("interrupt_at", ["write", "readback"])
def test_frequency_step_ctrl_c_during_final_off_reports_interruption(interrupt_at, monkeypatch, capsys):
    query, write = SimulatedResource.query, SimulatedResource.write
    state = None
    interrupted = False

    def final_off(session, command):
        nonlocal state, interrupted
        channel = session.state.ch1
        if command == "OUTPut1 OFF" and channel.list_runs and channel.frequency_mode == "CW":
            state = session.state
            if interrupt_at == "write" and not interrupted:
                interrupted = True
                raise KeyboardInterrupt
        return write(session, command)

    def final_readback(session, command):
        nonlocal interrupted
        if state is not None and command == "OUTPut1?" and interrupt_at == "readback" and not interrupted:
            interrupted = True
            raise KeyboardInterrupt
        return query(session, command)

    monkeypatch.setattr(SimulatedResource, "write", final_off)
    monkeypatch.setattr(SimulatedResource, "query", final_readback)
    assert main([
        "run-frequency-step", "--start-frequency-hz", "1000", "--stop-frequency-hz", "3000",
        "--frequency-step-hz", "1000", "--dwell-s", "0.001", "--simulate", "--json",
    ]) == ExitCode.INTERRUPTED
    assert interrupted and state is not None and not state.ch1.output_enabled
    capture = capsys.readouterr()
    assert not capture.err
    result = json.loads(capture.out)
    assert result["success"] is False and result["error"].startswith("interrupted:")
    sequence = result["sequence"]
    assert sequence["completed_step_executions"] == sequence["completed_loops"] == 1
    assert "failed_step" not in sequence
    cleanup = sequence["cleanup"]
    assert cleanup["attempted_channels"] == [1]
    assert cleanup["confirmed_off_channels"] == ([1] if interrupt_at == "write" else [])
    error, = cleanup["errors"]
    assert error["channel"] == 1 and error["code"] == "visa_cleanup_error"


@pytest.mark.parametrize(
    ("environment_resource", "explicit_resource", "expected_resource"),
    [
        (USB_RESOURCE, None, USB_RESOURCE),
        (USB_RESOURCE, TCPIP_RESOURCE, TCPIP_RESOURCE),
        (None, USB_RESOURCE, USB_RESOURCE),
        (USB_RESOURCE, "", None),
        (USB_RESOURCE, " ", None),
        (" ", None, None),
        (None, None, None),
    ],
)
def test_dual_channel_live_resource_precedence(
    environment_resource, explicit_resource, expected_resource, monkeypatch, capsys
):
    monkeypatch.delenv("WAVEGEN_TOOL_RESOURCE", raising=False)
    if environment_resource is not None:
        monkeypatch.setenv("WAVEGEN_TOOL_RESOURCE", environment_resource)
    manager = FakeManager()
    calls = install_fake_manager(monkeypatch, manager)
    dispatched = []

    def fake_run(action, arguments, **kwargs):
        dispatched.append(kwargs["resource"])
        return {"executed": True, "identity": {"manufacturer": "Keysight Technologies"}}

    monkeypatch.setattr(cli_module, "run_dual_channel", fake_run)
    argv = [
        "phase-sync", "--model", "keysight-33512b",
        "--validation-allow-pending-live-support", "--json",
    ]
    if explicit_resource is not None:
        argv.extend(["--resource", explicit_resource])
    if expected_resource is None:
        with pytest.raises(SystemExit) as error:
            main(argv)
        assert error.value.code == ExitCode.CLI_USAGE
        assert dispatched == []
        assert not capsys.readouterr().out
    else:
        assert main(argv) == ExitCode.SUCCESS
        assert dispatched == [expected_resource]
        assert json.loads(capsys.readouterr().out)["success"] is True
    assert calls == []
    assert manager.opened_resources == []


def test_dual_channel_direct_cli_plans_and_simulates(capsys):
    assert main(["phase-sync", "--dry-run", "--model", "keysight-33521b", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["channels"] == [1] and payload["commands"] == ["PHASe:SYNChronize"]
    assert main(["output", "--channel", "all", "--state", "off", "--simulate",
                 "--model", "keysight-33512b", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["output_states"] == {"1": "off", "2": "off"}
    assert main(["configure-sine", "--channel", "2", "--frequency-hz", "10000",
                 "--amplitude-vpp", "0.1", "--am-source", "ch1", "--am-depth", "40",
                 "--dry-run", "--model", "keysight-33512b", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert "SOURce2:AM:SOURce CH1" in payload["commands"]
    assert payload["am_source"] == "ch1"
    assert "am_shape" not in payload and "am_frequency_hz" not in payload
    assert main(["configure-sine", "--channel", "2", "--frequency-hz", "10000",
                 "--amplitude-vpp", "0.1", "--am-source", "ch1", "--am-depth", "40",
                 "--dry-run", "--model", "keysight-33512b"]) == 0
    output = capsys.readouterr().out
    assert "AM modulation source: CH1" in output
    assert "AM modulation frequency" not in output and "AM modulation shape" not in output


@pytest.mark.parametrize(("field", "token", "accepted"), [
    ("start_phase_deg", "45.1", True),
    ("start_phase_deg", "45.10000000000000001", False),
    ("trigger_delay_s", "0.000000004", True),
    ("trigger_delay_s", "0.00000000400000000000000001", False),
    ("trigger_delay_s", "0", True),
    ("trigger_delay_s", "1e-400", False),
])
def test_tracked_waveform_preserves_exact_burst_json(field, token, accepted, monkeypatch, capsys):
    monkeypatch.setattr(visa, "create_resource_manager", lambda _: pytest.fail("Dry-run opened VISA"))
    arguments = (
        '{"frequency_hz":1000,"amplitude_vpp":0.1,'
        '"burst":{"mode":"counted","count":3,"trigger_source":"bus",'
        f'"{field}":{token}' + '}}'
    )
    code = main([
        "configure-tracked-waveform", "--waveform", "sine", "--arguments-json", arguments,
        "--model", "keysight-33512b", "--dry-run", "--json",
    ])
    payload = json.loads(capsys.readouterr().out)
    if accepted:
        assert code == ExitCode.SUCCESS
        assert payload["executed"] is False
        header = "SOURce1:BURSt:PHASe " if field == "start_phase_deg" else "TRIGger1:DELay "
        assert any(command.startswith(header) and float(command[len(header):]) == float(token)
                   for command in payload["commands"])
    else:
        assert code == ExitCode.CLI_USAGE
        assert payload["success"] is False
        assert payload["error"].startswith("waveform_parameter_error:")
        increment = "0.1-degree increments" if field == "start_phase_deg" else "4 ns increments"
        assert increment in payload["error"]


@pytest.mark.parametrize("command", ["readback-waveform", "readback-output", "readback-sync"])
def test_independent_settings_cli_json(command, capsys):
    args = [command, "--simulate", "--model", "keysight-33512b", "--json"]
    if command != "readback-sync":
        args += ["--channel", "2"]
    assert main(args) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["success"] is True
    assert payload["action"] == command
    assert payload["model"] == "33512B"
    assert payload["mode"] == "simulate"
    assert isinstance(payload["settings"], dict)
    if command == "readback-sync":
        assert payload["source_channel"] == 1
    else:
        assert payload["channel"] == 2
    with pytest.raises(SystemExit) as error:
        main([command, "--dry-run", "--json"])
    assert error.value.code == 2


def test_user_guide_opens_bundled_language_without_hardware(monkeypatch):
    from wavegen_tool_cli import cli

    def forbidden(*_args, **_kwargs):
        pytest.fail("Opening offline Help must not create a VISA resource manager")

    monkeypatch.setattr(visa, "create_resource_manager", forbidden)
    opened = []
    monkeypatch.setattr(cli.webbrowser, "open", lambda url: opened.append(url) or True)
    assert cli.main(["user-guide"]) == 0
    assert cli.main(["user-guide", "--lang", "en"]) == 0
    assert cli.main(["user-guide", "--lang", "zh-TW"]) == 0
    assert [url.rsplit("/", 1)[-1] for url in opened] == [
        "cli.html", "cli.html", "cli.zh-TW.html",
    ]
    assert all(url.startswith("file:") for url in opened)


def test_user_guide_reports_browser_failure(monkeypatch, capsys):
    from wavegen_tool_cli import cli

    monkeypatch.setattr(cli.webbrowser, "open", lambda url: False)
    assert cli.main(["user-guide"]) == cli.ExitCode.INTERNAL_ERROR
    assert "User Guide:" in capsys.readouterr().err


def test_user_guide_missing_file_and_invalid_language(monkeypatch, tmp_path, capsys):
    from wavegen_tool_cli import cli

    monkeypatch.setattr(cli, "__file__", str(tmp_path / "cli.py"))
    monkeypatch.setattr(cli.webbrowser, "open", lambda url: pytest.fail("Missing page was opened"))
    assert cli.main(["user-guide"]) == cli.ExitCode.INTERNAL_ERROR
    assert "missing" in capsys.readouterr().err
    with pytest.raises(SystemExit) as error:
        cli.main(["user-guide", "--lang", "invalid"])
    assert error.value.code == 2
