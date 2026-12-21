import json
from types import SimpleNamespace

import pytest

import wavegen_tool_cli.cli as cli_module
from wavegen_tool_cli.cli import ExitCode, main
from wavegen_tool_core import (
    visa,
)

from cli_fakes import (
    FakeManager,
    FakeSession,
    TCPIP_RESOURCE,
    USB_RESOURCE,
    install_fake_manager,
    setup_fake_manager,
)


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


def test_valid_fake_identify_human_output(monkeypatch, capsys):
    manager, calls = setup_fake_manager(monkeypatch)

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
    manager, calls = setup_fake_manager(monkeypatch)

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


def test_invalid_backend_human_error_does_not_create_manager(monkeypatch, capsys):
    manager, calls = setup_fake_manager(monkeypatch)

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
    manager, calls = setup_fake_manager(monkeypatch)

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
    manager, calls = setup_fake_manager(monkeypatch)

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
    manager, calls = setup_fake_manager(monkeypatch)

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
    manager, calls = setup_fake_manager(monkeypatch)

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
