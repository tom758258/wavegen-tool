import json
from types import SimpleNamespace

import pytest

import wavegen_tool_cli.cli as cli_module
from wavegen_tool_cli.cli import ExitCode, main
from wavegen_tool_core import (
    ErrorQueueQueryError, Simulated33521BState, SimulatedResource,
    SimulatedResourceManager, visa,
)

from cli_fakes import (
    FakeManager,
    FakeSession,
    TCPIP_RESOURCE,
    USB_RESOURCE,
    install_fake_manager,
    setup_fake_manager,
)


def test_configure_sync_cli_errors_on_unsupported_source(capsys):
    code = main([
        "configure-sync", "--dry-run", "--json",
        "--source-channel", "2", "--mode", "normal", "--polarity", "normal",
    ])
    payload = json.loads(capsys.readouterr().out)
    assert code != ExitCode.SUCCESS
    assert payload["success"] is False and payload["sync_state"] is None


def test_sum_headroom_uses_resolved_cli_high_low_voltage_before_visa(
    monkeypatch, capsys
) -> None:
    manager, manager_calls = setup_fake_manager(monkeypatch)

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
    manager, manager_calls = setup_fake_manager(monkeypatch)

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


@pytest.mark.parametrize("failure,count,code", [("timeout", 1, 30), ("malformed", 2, 30), ("close", 2, 25)])
def test_read_errors_failure_preserves_consumed_codes(monkeypatch, capsys, failure, count, code):
    session = FakeSession(close_error=RuntimeError("close"))
    query = session.query
    replies = iter(['-222,"private diagnostic"', "bad" if failure == "malformed" else '+0,"No error"'])

    def read(command):
        if command != "SYSTem:ERRor?":
            return query(command)
        session.queries.append(command)
        if failure == "timeout" and session.queries.count(command) == 2:
            raise TimeoutError()
        return next(replies)

    monkeypatch.setattr(session, "query", read)
    install_fake_manager(monkeypatch, FakeManager(session))
    assert main(["read-errors", "--resource", USB_RESOURCE, "--json"]) == code
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert not payload["success"] and payload["has_errors"]
    assert [entry["code"] for entry in payload["errors"]] == [-222]
    assert payload["read_count"] == count and not payload["limit_reached"]
    assert payload["empty_confirmed"] is (failure == "close")
    assert "session close failed" in payload["error"]
    assert "private diagnostic" not in captured.out and not captured.err
    assert session.queries.count("SYSTem:ERRor?") == 2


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
    manager, manager_calls = setup_fake_manager(monkeypatch)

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
    manager, manager_calls = setup_fake_manager(monkeypatch)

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
    manager, manager_calls = setup_fake_manager(monkeypatch)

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
    manager, manager_calls = setup_fake_manager(monkeypatch)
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


def test_pyvisa_bt_human_error_is_fail_closed(monkeypatch, capsys):
    manager, calls = setup_fake_manager(monkeypatch)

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
    manager, calls = setup_fake_manager(monkeypatch)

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


def test_configure_output_interrupted_limit_update_keeps_json_warning(monkeypatch, capsys):
    write = SimulatedResource.write

    def interrupt(session, command):
        if command == "SOURce2:VOLTage:LIMit:HIGH 1":
            raise KeyboardInterrupt
        return write(session, command)

    monkeypatch.setattr(SimulatedResource, "write", interrupt)
    code = main([
        "configure-output", "--simulate", "--model", "keysight-33512b", "--channel", "2",
        "--load", "1000", "--voltage-limit-low", "-1", "--voltage-limit-high", "1",
        "--voltage-limits", "on", "--json",
    ])
    payload = json.loads(capsys.readouterr().out)
    assert code == ExitCode.INTERRUPTED
    assert not payload["success"] and payload["error"].startswith("interrupted:")
    assert "voltage limits" in payload["error"]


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


@pytest.mark.parametrize("interrupted_session", [1, 2])
def test_software_sequence_preflight_interrupt_reports_cleanup(tmp_path, monkeypatch, capsys, interrupted_session):
    closed = 0

    def close_session(session):
        nonlocal closed
        closed += 1
        if closed == interrupted_session:
            raise KeyboardInterrupt

    def close_manager(manager):
        if closed == interrupted_session:
            raise OSError

    monkeypatch.setattr(SimulatedResource, "close", close_session)
    monkeypatch.setattr(SimulatedResourceManager, "close", close_manager)
    path = tmp_path / "sequence.json"
    path.write_text(json.dumps({"version": 1, "steps": [{"action": "configure-pulse", "arguments": {
        "frequency_hz": 1000, "amplitude_vpp": 0.1, "pulse_width_s": 0.0001,
    }}]}), encoding="utf-8")
    assert main(["run-software-sequence", "--file", str(path), "--simulate", "--json"]) == 130
    payload = json.loads(capsys.readouterr().out)
    assert payload["error"].startswith("interrupted:")
    assert "session close interrupted" in payload["error"]
    assert "ResourceManager close failed" in payload["error"]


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
    manager, calls = setup_fake_manager(monkeypatch)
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
