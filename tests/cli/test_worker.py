from concurrent.futures import ThreadPoolExecutor
import http.client
import json
import sys
import threading
import time

import pytest

import wavegen_tool_cli.cli as cli_module
import wavegen_tool_cli.worker as worker_module
from wavegen_tool_cli.worker import (
    JobRecord,
    WorkerConfig,
    WorkerRuntime,
    validate_worker_startup,
)
from wavegen_tool_cli.worker_commands import validate_worker_command_request
from wavegen_tool_core import Simulated33521BState, SimulatedResourceManager, WavegenError


MODEL_ID = "keysight-33521b"


def _worker_config(mode: str = "simulate") -> WorkerConfig:
    return WorkerConfig(
        mode=mode,
        resource=None if mode == "simulate" else "TCPIP0::192.0.2.10::inst0::INSTR",
        backend="system",
        control_port=0,
        allow_output_writes=True,
    )


def _request(
    runtime: WorkerRuntime,
    method: str,
    path: str,
    payload: object | None = None,
    *,
    raw_body: str | None = None,
) -> tuple[int, dict[str, object]]:
    connection = http.client.HTTPConnection(
        "127.0.0.1", runtime.control_port, timeout=1.0
    )
    body = raw_body if raw_body is not None else (None if payload is None else json.dumps(payload))
    try:
        connection.request(
            method,
            path,
            body=body,
            headers={"Content-Type": "application/json"},
        )
        response = connection.getresponse()
        return response.status, json.loads(response.read().decode("utf-8"))
    finally:
        connection.close()


def _wait_until(predicate, timeout: float = 2.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return bool(predicate())


def _payload(
    command: str,
    arguments: dict[str, object] | None = None,
    *,
    mode: str = "simulate",
    job_id: str = "job-1",
    model_id: str = MODEL_ID,
    expected_model_id: str | None = None,
) -> dict[str, object]:
    context: dict[str, object] = {"mode": mode}
    if mode in {"simulate", "dry_run"}:
        context["planning_model_id"] = model_id
    elif expected_model_id is not None:
        context["expected_model_id"] = expected_model_id
    return {
        "schema_version": 3,
        "command": command,
        "arguments": {} if arguments is None else arguments,
        "job_id": job_id,
        "context": context,
    }


def _sine_arguments() -> dict[str, object]:
    return {"frequency_hz": 1000, "amplitude_vpp": 0.1}


def _admitted_job(
    runtime: WorkerRuntime,
    command: str,
    arguments: dict[str, object],
    *,
    mode: str = "simulate",
    model_id: str = MODEL_ID,
    expected_model_id: str | None = None,
) -> JobRecord:
    validated = validate_worker_command_request(
        _payload(
            command,
            arguments,
            mode=mode,
            model_id=model_id,
            expected_model_id=expected_model_id,
        ),
        worker_mode=runtime.config.mode,
        allow_output_writes=True,
    )
    reason, job = runtime.admit(validated)
    assert reason == "accepted"
    assert isinstance(job, JobRecord)
    return job


def _wait_for_job(runtime: WorkerRuntime, worker_job_id: str, state: str) -> dict:
    latest: dict = {}

    def completed() -> bool:
        nonlocal latest
        _, status = _request(runtime, "GET", "/status")
        last_job = status.get("last_job")
        if isinstance(last_job, dict):
            latest = last_job
        return (
            isinstance(last_job, dict)
            and last_job.get("worker_job_id") == worker_job_id
            and last_job.get("state") == state
        )

    assert _wait_until(completed)
    return latest


@pytest.mark.parametrize(
    ("argv", "error_text"),
    [
        (["worker", "--mode", "live"], "resource"),
        (["worker", "--mode", "simulate", "--resource", "USB0::SIM"], "resource"),
        (["worker", "--mode", "simulate", "--backend", "@py"], "system backend"),
        (["worker", "--mode", "simulate", "--control-port", "65536"], "control port"),
        (["worker", "--mode", "simulate"], None),
    ],
)
def test_worker_cli_startup_validation(argv, error_text, monkeypatch, capsys):
    captured: dict[str, WorkerConfig] = {}

    def fake_run_worker(config):
        captured["config"] = config
        return 0

    monkeypatch.setattr(
        cli_module,
        "run_worker",
        fake_run_worker,
    )

    if error_text is not None:
        with pytest.raises(SystemExit) as error:
            cli_module.main(argv)
        assert error.value.code == 2
        assert error_text in capsys.readouterr().err
        assert "config" not in captured
    else:
        assert cli_module.main(argv) == 0
        assert captured["config"] == validate_worker_startup(
            mode="simulate",
            resource=None,
            backend="system",
            control_port=0,
            allow_output_writes=False,
        )


def test_worker_live_does_not_use_direct_cli_resource_environment(monkeypatch, capsys):
    monkeypatch.setenv("WAVEGEN_TOOL_RESOURCE", "USB0::0x0000::0x0000::MY00000000::INSTR")

    with pytest.raises(SystemExit) as error:
        cli_module.main(["worker", "--mode", "live"])

    assert error.value.code == 2
    assert "--resource" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("command", "arguments", "request_mode"),
    [
        ("identify", {}, "simulate"),
        ("status", {}, "simulate"),
        ("read-errors", {}, "simulate"),
        (
            "configure-sine",
            {"frequency_hz": 1000, "high_level_v": 3.3, "low_level_v": 0.0},
            "simulate",
        ),
        (
            "configure-sine-sweep",
            {
                "start_frequency_hz": 1000,
                "stop_frequency_hz": 10000,
                "spacing": "linear",
                "sweep_time_s": 1,
                "amplitude_vpp": 0.1,
            },
            "simulate",
        ),
        (
            "configure-square-sweep",
            {
                "start_frequency_hz": 1000,
                "stop_frequency_hz": 30000,
                "spacing": "linear",
                "sweep_time_s": 1,
                "amplitude_vpp": 0.1,
                "duty_cycle_percent": 25,
            },
            "simulate",
        ),
        (
            "configure-ramp-sweep",
            {
                "start_frequency_hz": 10000,
                "stop_frequency_hz": 1000,
                "spacing": "logarithmic",
                "sweep_time_s": 2,
                "amplitude_vpp": 0.1,
                "symmetry_percent": 40,
            },
            "simulate",
        ),
        (
            "configure-triangle-sweep",
            {
                "start_frequency_hz": 200000,
                "stop_frequency_hz": 1000,
                "spacing": "logarithmic",
                "sweep_time_s": 2,
                "amplitude_vpp": 0.1,
            },
            "simulate",
        ),
        (
            "configure-square",
            {"frequency_hz": 1000, "amplitude_vpp": 0.1},
            "simulate",
        ),
        (
            "configure-ramp",
            {"frequency_hz": 1000, "amplitude_vpp": 0.1},
            "simulate",
        ),
        (
            "configure-triangle",
            {"frequency_hz": 1000, "amplitude_vpp": 0.1, "phase_deg": 90.0},
            "simulate",
        ),
        (
            "configure-pulse",
            {
                "frequency_hz": 1000,
                "amplitude_vpp": 0.1,
                "pulse_width_s": 0.0001,
                "leading_edge_s": 1e-8,
                "trailing_edge_s": 2e-8,
            },
            "simulate",
        ),
        ("configure-dc", {"voltage_v": 1.0}, "simulate"),
        (
            "configure-noise",
            {"amplitude_vpp": 0.1, "bandwidth_hz": 1_000_000},
            "simulate",
        ),
        (
            "configure-prbs",
            {"bit_rate_bps": 1_000_000, "amplitude_vpp": 0.1},
            "simulate",
        ),
        ("output", {"enabled": True, "confirm_output": True}, "simulate"),
        ("configure-sine", _sine_arguments(), "dry_run"),
        (
            "configure-square-sweep",
            {
                "start_frequency_hz": 1000,
                "stop_frequency_hz": 30000,
                "spacing": "linear",
                "sweep_time_s": 1,
                "amplitude_vpp": 0.1,
                "duty_cycle_percent": 25,
            },
            "dry_run",
        ),
        (
            "configure-ramp-sweep",
            {
                "start_frequency_hz": 10000,
                "stop_frequency_hz": 1000,
                "spacing": "logarithmic",
                "sweep_time_s": 2,
                "amplitude_vpp": 0.1,
                "symmetry_percent": 40,
            },
            "dry_run",
        ),
        (
            "configure-triangle-sweep",
            {
                "start_frequency_hz": 200000,
                "stop_frequency_hz": 1000,
                "spacing": "logarithmic",
                "sweep_time_s": 2,
                "amplitude_vpp": 0.1,
            },
            "dry_run",
        ),
        (
            "configure-triangle",
            {"frequency_hz": 1000, "amplitude_vpp": 0.1},
            "dry_run",
        ),
        ("identify", {}, "live"),
    ],
)
def test_worker_command_execution_mapping(
    command, arguments, request_mode, monkeypatch
):
    if request_mode == "live":
        calls: list[tuple[object, object, dict[str, object]]] = []

        def fake_identify(resource, backend, **kwargs):
            calls.append((resource, backend, kwargs))
            return {"resource": resource, "backend": backend}

        monkeypatch.setattr(worker_module, "identify_instrument", fake_identify)
        runtime = WorkerRuntime(_worker_config("live"))
        result = runtime._execute_command(
            _admitted_job(runtime, command, arguments, mode="live")
        )
        assert result["resource"] == runtime.config.resource
        assert result["backend"] == "system"
        assert calls == [
            (
                runtime.config.resource,
                "system",
                {"support_policy_mode": "product"},
            )
        ]
        assert runtime.simulator_state is None
        return

    adapter_calls = []
    if command in {
        "configure-square-sweep",
        "configure-ramp-sweep",
        "configure-triangle-sweep",
    }:
        adapter_function_name = (
            command.replace("-", "_")
            if request_mode == "simulate"
            else command.replace("configure-", "dry_run_", 1).replace("-sweep", "_sweep")
        )
        real_adapter = getattr(worker_module, adapter_function_name)

        def spy_adapter(*args, **kwargs):
            adapter_calls.append((args, kwargs))
            return real_adapter(*args, **kwargs)

        monkeypatch.setattr(worker_module, adapter_function_name, spy_adapter)

    runtime = WorkerRuntime(_worker_config())
    result = runtime._execute_command(
        _admitted_job(runtime, command, arguments, mode=request_mode)
    )
    assert isinstance(result, dict) or hasattr(result, "__dataclass_fields__")
    if command == "output":
        assert runtime.simulator_state is not None
        assert runtime.simulator_state.output_enabled is True
    if command == "configure-triangle" and arguments.get("phase_deg") == 90.0:
        assert result.phase_deg == 90.0
    if command == "configure-sine" and "high_level_v" in arguments:
        assert result.amplitude_vpp == 3.3
        assert result.offset_v == 1.65
    if command in {
        "configure-square-sweep",
        "configure-ramp-sweep",
        "configure-triangle-sweep",
    }:
        assert adapter_calls
        assert result.spacing == arguments["spacing"]
        assert result.trigger_source == "immediate"
        if command == "configure-square-sweep":
            assert result.duty_cycle_percent == 25.0
            assert adapter_calls[0][1]["duty_cycle_percent"] == 25
        elif command == "configure-ramp-sweep":
            assert result.symmetry_percent == 40.0
            assert adapter_calls[0][1]["symmetry_percent"] == 40
        if request_mode == "simulate":
            assert runtime.simulator_state is not None
            assert runtime.simulator_state.frequency_mode == "SWEep"
            assert runtime.simulator_state.output_enabled is False
    if command == "configure-sine-sweep":
        assert result.spacing == "linear"
        assert result.trigger_source == "immediate"
        assert runtime.simulator_state is not None
        assert runtime.simulator_state.frequency_mode == "SWEep"
    if request_mode == "dry_run":
        assert result.commands


def test_worker_status_and_invalid_request_are_memory_only(monkeypatch):
    runtime = WorkerRuntime(_worker_config())
    runtime.start()
    try:
        valid = json.dumps(_payload("status"))
        invalid_status_requests = [
            valid.replace('"schema_version": 3', '"schema_version": ' + token)
            for token in ('"3"', 'true', '3.0', '3e0', '2')
        ] + [
            json.dumps(_payload("status") | {"unknown": True}),
            json.dumps(_payload("status") | {"context": {"mode": "simulate"}}),
            json.dumps(_payload("status") | {"context": {"mode": "simulate", "planning_model_id": MODEL_ID, "extra": 1}}),
        ]
        invalid_requests = [
            (raw, "status", "async_job", "job-1") for raw in invalid_status_requests
        ] + [(raw, None, None, None) for raw in ("{", "null", "[]")] + [
            (json.dumps(_payload(command)), response_command, None, "job-1")
            for command, response_command in (
                ("", None), ("   ", None), (123, None),
                ("unsupported-command", "unsupported-command"),
                (" unsupported-command ", " unsupported-command "),
            )
        ] + [
            (json.dumps({k: v for k, v in _payload("status").items() if k != "command"}),
             None, None, "job-1"),
        ]
        executed: list[str] = []
        with monkeypatch.context() as guard:
            guard.setattr(runtime, "_execute_command", lambda job: executed.append(job.command))
            for raw, command, kind, job_id in invalid_requests:
                code, invalid = _request(runtime, "POST", "/command", raw_body=raw)
                assert code == 400
                assert invalid["schema_version"] == 3 and invalid["run_id"] == runtime.run_id
                assert invalid["status"] == "error" and invalid["worker_job_id"] is None
                assert invalid["command"] == command
                assert invalid["kind"] == kind
                assert invalid["job_id"] == job_id
                assert invalid["error"]["category"] == "validation"
                assert isinstance(invalid["error"]["code"], str) and invalid["error"]["code"]
                assert isinstance(invalid["error"]["message"], str) and invalid["error"]["message"]
                assert isinstance(invalid["error"]["details"], dict)
                status = runtime.status_payload()
                assert status["active_job"] is None and status["last_job"] is None
                assert runtime.simulator_state is None
                assert executed == []
        bind_code, bind_accepted = _request(
            runtime,
            "POST",
            "/command",
            _payload("identify", job_id="bind-state"),
        )
        assert bind_code == 202
        _wait_for_job(runtime, bind_accepted["worker_job_id"], "succeeded")
        assert runtime.simulator_state is not None
        runtime.simulator_state.error_queue.append('-100,"fixture"')
        status_code, status = _request(runtime, "GET", "/status")
        assert status_code == 200
        assert status["status"] == "ready"
        assert status["active_job"] is None
        assert status["worker_state"] == "running" and status["fatal_error"] is None

        monkeypatch.setattr(
            runtime,
            "_execute_command",
            lambda job: executed.append(job.command),
        )
        invalid_code, invalid = _request(
            runtime,
            "POST",
            "/command",
            {"schema_version": 1, "command": "status", "context": {"mode": "simulate"}},
        )
        assert invalid_code == 400
        assert invalid["error"]["code"] == "invalid_request"
        assert invalid["run_id"] == runtime.run_id
        assert executed == []
        assert runtime.simulator_state.error_queue == ['-100,"fixture"']
    finally:
        runtime.request_stop()
        assert runtime.wait(timeout=2.0)


def test_worker_background_runner_rejects_busy_jobs(monkeypatch):
    runtime = WorkerRuntime(_worker_config())
    started = threading.Event()
    release = threading.Event()

    def blocking_execute(job):
        started.set()
        assert release.wait(timeout=2.0)
        return {"command": job.command}

    monkeypatch.setattr(runtime, "_execute_command", blocking_execute)
    runtime.start()
    try:
        first_code, first = _request(
            runtime, "POST", "/command", _payload("status", job_id="first")
        )
        assert first_code == 202
        assert started.wait(timeout=1.0)
        second_code, second = _request(
            runtime, "POST", "/command", _payload("status", job_id="second")
        )
        assert second_code == 409
        assert second["command"] == "status"
        assert second["job_id"] == "second"
        assert second["run_id"] == runtime.run_id
        assert second["reason"] == "busy"
        assert second["kind"] == "async_job" and second["worker_job_id"] is None
        assert second["error"]["category"] == "admission"
        busy_status = _request(runtime, "GET", "/status")[1]
        assert busy_status["worker_state"] == "running" and busy_status["fatal_error"] is None
        assert busy_status["active_job"]["state"] == "running"
        assert busy_status["active_job"]["timestamp_utc"]
        release.set()
        last_job = _wait_for_job(runtime, first["worker_job_id"], "succeeded")
        assert last_job["job_id"] == "first"
        assert _request(runtime, "GET", "/status")[1]["status"] == "ready"
    finally:
        release.set()
        runtime.request_stop()
        assert runtime.wait(timeout=2.0)


def test_worker_shared_simulator_state_persists_across_commands():
    runtime = WorkerRuntime(_worker_config())
    runtime.start()
    try:
        for index, (command, arguments) in enumerate(
            [
                ("configure-square", {"frequency_hz": 1000, "amplitude_vpp": 0.1}),
                ("output", {"enabled": True, "confirm_output": True}),
                ("status", {}),
            ]
        ):
            code, accepted = _request(
                runtime,
                "POST",
                "/command",
                _payload(command, arguments, job_id=f"state-{index}"),
            )
            assert code == 202
            last_job = _wait_for_job(runtime, accepted["worker_job_id"], "succeeded")
            if command == "status":
                assert last_job["result"]["function"] == "SQUARE"
                assert last_job["result"]["output_state"] == "on"

        assert runtime.simulator_state.active_function == "SQUARE"
        assert runtime.simulator_state.output_enabled is True
        runtime.simulator_state.error_queue.append('-200,"fixture"')
        status_code, status_accepted = _request(
            runtime,
            "POST",
            "/command",
            _payload("status", job_id="state-status"),
        )
        assert status_code == 202
        _wait_for_job(runtime, status_accepted["worker_job_id"], "succeeded")
        assert runtime.simulator_state.error_queue == ['-200,"fixture"']
        read_code, read_accepted = _request(
            runtime,
            "POST",
            "/command",
            _payload("read-errors", job_id="state-errors"),
        )
        assert read_code == 202
        read_job = _wait_for_job(runtime, read_accepted["worker_job_id"], "succeeded")
        assert read_job["result"]["errors"][0]["message"] == "fixture"
        assert runtime.simulator_state.error_queue == []

        runtime.simulator_state.error_queue.extend(['-222,"private diagnostic"', 'bad'])
        code, accepted = _request(runtime, "POST", "/command", _payload("read-errors"))
        assert code == 202
        job = _wait_for_job(runtime, accepted["worker_job_id"], "failed")
        assert job["result"] is None and job["error"]["code"] == "error_queue_query_error"
        drain = job["error"]["details"]["domain_error"]["error_queue"]
        assert drain["errors"] == [{"code": -222}]
        assert drain["read_count"] == 2 and not drain["empty_confirmed"]
        assert "private diagnostic" not in json.dumps(job)
    finally:
        runtime.request_stop()
        assert runtime.wait(timeout=2.0)


def test_worker_33512b_channel_two_output_and_status_are_independent():
    runtime = WorkerRuntime(_worker_config())
    runtime.start()
    try:
        requests = [
            (
                "configure-square",
                {"frequency_hz": 2000, "amplitude_vpp": 0.2, "channel": 2},
            ),
            (
                "output",
                {"enabled": True, "confirm_output": True, "channel": 2},
            ),
            ("status", {"channel": 2}),
        ]
        results: list[dict[str, object]] = []
        for index, (command, arguments) in enumerate(requests):
            code, accepted = _request(
                runtime,
                "POST",
                "/command",
                _payload(
                    command,
                    arguments,
                    job_id=f"channel-two-{index}",
                    model_id="keysight-33512b",
                ),
            )
            assert code == 202
            completed = _wait_for_job(
                runtime, accepted["worker_job_id"], "succeeded"
            )
            results.append(completed["result"])
            assert runtime.simulator_state is not None
            assert runtime.simulator_state.model_id == "keysight-33512b"

        configuration, output, status = results
        assert configuration["channel"] == 2
        assert output["channel"] == 2
        assert output["output_state"] == "on"
        assert status["channel"] == 2
        assert status["function"] == "SQUARE"
        assert status["output_state"] == "on"

        assert runtime.simulator_state is not None
        assert runtime.simulator_state.ch1.active_function == "SIN"
        assert runtime.simulator_state.ch1.output_enabled is False
        assert runtime.simulator_state.ch2.active_function == "SQUARE"
        assert runtime.simulator_state.ch2.output_enabled is True
    finally:
        runtime.request_stop()
        assert runtime.wait(timeout=2.0)


@pytest.mark.parametrize(
    ("model_id", "channel"),
    [
        ("keysight-33510b", 1),
        ("keysight-33510b", 2),
        ("keysight-33512b", 1),
        ("keysight-33512b", 2),
        ("keysight-33521b", 1),
    ],
)
def test_worker_simulator_uses_registered_model_capabilities(model_id, channel):
    runtime = WorkerRuntime(_worker_config())
    job = _admitted_job(
        runtime,
        "configure-sine",
        {**_sine_arguments(), "channel": channel},
        model_id=model_id,
    )

    result = runtime._execute_command(job)

    assert result.identity.canonical_model_id == model_id
    assert result.channel == channel
    assert runtime.simulator_state is not None
    assert result.resource == runtime.simulator_state.resource_name


def test_worker_simulator_channel_two_fails_closed_for_33521b():
    runtime = WorkerRuntime(_worker_config())
    with pytest.raises(worker_module.WorkerRequestValidationError):
        _admitted_job(
            runtime,
            "configure-sine",
            {**_sine_arguments(), "channel": 2},
            model_id="keysight-33521b",
        )

    assert runtime.simulator_state is None


@pytest.mark.parametrize("model_id", ["keysight-33510b", "keysight-33512b"])
@pytest.mark.parametrize("channel", [1, 2])
def test_worker_dry_run_uses_registered_two_channel_capabilities(model_id, channel):
    runtime = WorkerRuntime(_worker_config("live"))
    job = _admitted_job(
        runtime,
        "configure-sine",
        {**_sine_arguments(), "channel": channel},
        mode="dry_run",
        model_id=model_id,
    )

    result = runtime._execute_command(job)

    assert result.canonical_model_id == model_id
    assert result.channel == channel
    assert runtime.simulator_state is None


@pytest.mark.parametrize(
    ("model_id", "channel"),
    [
        ("keysight-33510b", 1),
        ("keysight-33510b", 2),
        ("keysight-33512b", 1),
        ("keysight-33512b", 2),
        ("keysight-33521b", 1),
    ],
)
def test_worker_live_uses_core_product_model_admission(
    model_id, channel, monkeypatch
):
    state = Simulated33521BState(model_id=model_id)
    config = WorkerConfig(
        mode="live",
        resource=state.resource_name,
        backend="system",
        control_port=0,
        allow_output_writes=True,
    )
    runtime = WorkerRuntime(config)
    monkeypatch.setattr(
        runtime,
        "_factory_kwargs",
        lambda: {
            "resource_manager_factory": lambda _library: SimulatedResourceManager(
                state
            )
        },
    )
    job = _admitted_job(
        runtime,
        "configure-sine",
        {**_sine_arguments(), "channel": channel},
        mode="live",
    )

    result = runtime._execute_command(job)

    assert result.identity.canonical_model_id == model_id
    assert result.channel == channel


@pytest.mark.parametrize(
    ("model_id", "channel"),
    [("keysight-33521b", 2)],
)
def test_worker_live_core_rejects_unsupported_channel(
    model_id, channel, monkeypatch
):
    state = Simulated33521BState(model_id=model_id)
    runtime = WorkerRuntime(
        WorkerConfig(
            mode="live",
            resource=state.resource_name,
            backend="system",
            control_port=0,
            allow_output_writes=True,
        )
    )
    monkeypatch.setattr(
        runtime,
        "_factory_kwargs",
        lambda: {
            "resource_manager_factory": lambda _library: SimulatedResourceManager(
                state
            )
        },
    )
    job = _admitted_job(
        runtime,
        "configure-sine",
        {**_sine_arguments(), "channel": channel},
        mode="live",
    )

    with pytest.raises(WavegenError):
        runtime._execute_command(job)


def test_worker_live_expected_model_is_only_a_mismatch_guard(monkeypatch):
    state = Simulated33521BState(model_id="keysight-33512b")
    runtime = WorkerRuntime(
        WorkerConfig(
            mode="live",
            resource=state.resource_name,
            backend="system",
            control_port=0,
            allow_output_writes=True,
        )
    )
    monkeypatch.setattr(
        runtime,
        "_factory_kwargs",
        lambda: {
            "resource_manager_factory": lambda _library: SimulatedResourceManager(
                state
            )
        },
    )

    matching = _admitted_job(
        runtime,
        "configure-sine",
        {"frequency_hz": 2000, "amplitude_vpp": 0.1},
        mode="live",
        expected_model_id="keysight-33512b",
    )
    assert runtime._execute_command(matching).identity.canonical_model_id == (
        "keysight-33512b"
    )
    runtime._finish_job(matching, result={}, error=None)

    mismatching = _admitted_job(
        runtime,
        "configure-sine",
        {"frequency_hz": 3000, "amplitude_vpp": 0.1},
        mode="live",
        expected_model_id="keysight-33521b",
    )
    with pytest.raises(WavegenError):
        runtime._execute_command(mismatching)
    assert state.frequency_hz == 2000


def test_worker_live_33510b_product_live_succeeds(
    monkeypatch,
):
    state = Simulated33521BState(model_id="keysight-33510b")
    runtime = WorkerRuntime(
        WorkerConfig(
            mode="live",
            resource=state.resource_name,
            backend="system",
            control_port=0,
            allow_output_writes=True,
        )
    )
    monkeypatch.setattr(
        runtime,
        "_factory_kwargs",
        lambda: {
            "resource_manager_factory": lambda _library: SimulatedResourceManager(
                state
            )
        },
    )
    runtime.start()
    try:
        code, accepted = _request(
            runtime,
            "POST",
            "/command",
            _payload(
                "configure-sine",
                _sine_arguments(),
                mode="live",
                expected_model_id="keysight-33510b",
            ),
        )
        assert code == 202
        succeeded = _wait_for_job(runtime, accepted["worker_job_id"], "succeeded")
        assert succeeded["context"]["expected_model_id"] == "keysight-33510b"
        assert succeeded["result"]["identity"]["model"] == "33510B"
        assert succeeded["result"]["identity"]["model_supported"] is True
    finally:
        runtime.request_stop()
        assert runtime.wait(timeout=2.0)


@pytest.mark.parametrize(
    ("model_id", "channel", "error_code"),
    [
        ("keysight-33521b", 2, "waveform_parameter_error"),
    ],
)
def test_live_without_expected_model_defers_model_rejection_to_job(
    model_id, channel, error_code, monkeypatch
):
    state = Simulated33521BState(model_id=model_id)
    runtime = WorkerRuntime(
        WorkerConfig(
            mode="live",
            resource=state.resource_name,
            backend="system",
            control_port=0,
            allow_output_writes=True,
        )
    )
    monkeypatch.setattr(
        runtime,
        "_factory_kwargs",
        lambda: {
            "resource_manager_factory": lambda _library: SimulatedResourceManager(
                state
            )
        },
    )
    runtime.start()
    try:
        code, accepted = _request(
            runtime,
            "POST",
            "/command",
            _payload(
                "configure-sine",
                {**_sine_arguments(), "channel": channel},
                mode="live",
            ),
        )
        assert code == 202
        failed = _wait_for_job(runtime, accepted["worker_job_id"], "failed")
        assert failed["error"]["code"] == error_code
    finally:
        runtime.request_stop()
        assert runtime.wait(timeout=2.0)


def test_simulator_binding_is_atomic_with_job_admission():
    runtime = WorkerRuntime(_worker_config())
    first = validate_worker_command_request(
        _payload("status", model_id="keysight-33512b"),
        worker_mode="simulate",
        allow_output_writes=True,
    )
    reason, job = runtime.admit(first)
    assert reason == "accepted"
    assert job is not None
    assert runtime.simulator_state is not None
    assert runtime.simulator_state.model_id == "keysight-33512b"

    busy = validate_worker_command_request(
        _payload("status", model_id="keysight-33521b"),
        worker_mode="simulate",
        allow_output_writes=True,
    )
    assert runtime.admit(busy) == ("busy", None)
    assert runtime.simulator_state.model_id == "keysight-33512b"

    runtime._finish_job(job, result={}, error=None)
    assert runtime.admit(busy) == ("simulator_model_mismatch", None)
    assert runtime.simulator_state.model_id == "keysight-33512b"

    dry_run = validate_worker_command_request(
        _payload(
            "configure-sine",
            _sine_arguments(),
            mode="dry_run",
            model_id="keysight-33521b",
        ),
        worker_mode="simulate",
        allow_output_writes=True,
    )
    reason, dry_job = runtime.admit(dry_run)
    assert reason == "accepted"
    assert dry_job is not None
    assert runtime.simulator_state.model_id == "keysight-33512b"

    fresh_dry = WorkerRuntime(_worker_config())
    reason, fresh_dry_job = fresh_dry.admit(dry_run)
    assert reason == "accepted"
    assert fresh_dry_job is not None
    assert fresh_dry.simulator_state is None

    fresh = WorkerRuntime(_worker_config())
    fresh.request_stop()
    assert fresh.admit(first) == ("stopping", None)
    assert fresh.simulator_state is None


def test_bound_simulator_rejects_model_switch_as_invalid_context():
    runtime = WorkerRuntime(_worker_config())
    runtime.start()
    try:
        first_code, first = _request(
            runtime,
            "POST",
            "/command",
            _payload("identify", model_id="keysight-33512b"),
        )
        assert first_code == 202
        _wait_for_job(runtime, first["worker_job_id"], "succeeded")

        switch_code, switch = _request(
            runtime,
            "POST",
            "/command",
            _payload("status", model_id="keysight-33521b"),
        )
        assert switch_code == 400
        assert switch["error"]["code"] == "invalid_context"
        assert runtime.simulator_state is not None
        assert runtime.simulator_state.model_id == "keysight-33512b"
    finally:
        runtime.request_stop()
        assert runtime.wait(timeout=2.0)


@pytest.mark.parametrize("failure", [WavegenError("representative failure"), RuntimeError("fixture")])
def test_worker_job_failure_returns_ready_and_recovers(monkeypatch, capsys, failure):
    runtime = WorkerRuntime(_worker_config())
    calls = 0

    def fail_once(job):
        nonlocal calls
        calls += 1
        if calls == 1:
            if isinstance(failure, WavegenError):
                failure.cleanup_errors = ("fixture cleanup failure",)
            raise failure
        return {"ok": True}

    monkeypatch.setattr(runtime, "_execute_command", fail_once)
    runtime.start()
    try:
        failed_code, failed = _request(
            runtime, "POST", "/command", _payload("status", job_id="failed")
        )
        assert failed_code == 202
        failed_job = _wait_for_job(runtime, failed["worker_job_id"], "failed")
        assert failed_job["ok"] is False
        assert failed_job["result"] is None
        error = failed_job["error"]
        assert error["category"] == ("execution" if isinstance(failure, WavegenError) else "worker")
        assert error["code"] == ("wavegen_error" if isinstance(failure, WavegenError) else "internal_error")
        if isinstance(failure, WavegenError):
            assert error["details"]["domain_error"] == {
                "code": "wavegen_error", "message": "representative failure",
                "cleanup_errors": ["fixture cleanup failure"],
            }
        status = _request(runtime, "GET", "/status")[1]
        assert status["status"] == "ready"
        assert status["fatal_error"] is None

        succeeded_code, succeeded = _request(
            runtime, "POST", "/command", _payload("status", job_id="succeeded")
        )
        assert succeeded_code == 202
        succeeded_job = _wait_for_job(runtime, succeeded["worker_job_id"], "succeeded")
        assert succeeded_job["result"] == {"ok": True}
        assert succeeded_job["ok"] is True and succeeded_job["error"] is None
    finally:
        runtime.request_stop()
        assert runtime.wait(timeout=2.0)
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    terminals = [event for event in events if event["event"] == "job_finished"]
    assert len(terminals) == 2
    for terminal, snapshot in zip(terminals, (failed_job, succeeded_job)):
        for key in ("worker_job_id", "job_id", "command", "timestamp_utc", "state", "ok", "result", "error"):
            assert terminal[key] == snapshot[key]
    summary = events[-1]
    assert summary["ok"] is True and summary["fatal_error"] is None
    assert (summary["accepted_jobs"], summary["succeeded_jobs"], summary["failed_jobs"]) == (2, 1, 1)


def test_worker_cooperative_stop_emits_lifecycle_events(capsys, monkeypatch):
    runtime = WorkerRuntime(_worker_config())
    started = threading.Event()
    release = threading.Event()
    calls: list[str] = []

    def blocking_execute(job):
        calls.append(job.command)
        started.set()
        assert release.wait(timeout=2.0)
        return {"ok": True}

    monkeypatch.setattr(runtime, "_execute_command", blocking_execute)
    runtime.start()
    try:
        command_code, accepted = _request(
            runtime, "POST", "/command", _payload("status", job_id="stop-job")
        )
        assert command_code == 202
        assert started.wait(timeout=1.0)
        for raw in ('null', '{', '{"schema_version":3e0}'):
            code, invalid = _request(runtime, "POST", "/stop", raw_body=raw)
            assert code == 400 and invalid["error"]["category"] == "validation"
            assert runtime.status_payload()["worker_state"] == "running"
        for body in ([], True, {"schema_version": 2}, {"schema_version": True}, {"schema_version": "3"}, {"schema_version": 3.0}, {"reason": None}, {"extra": 1}):
            code, invalid = _request(runtime, "POST", "/stop", body)
            assert code == 400
            assert invalid["run_id"] == runtime.run_id
            assert invalid["error"]["category"] == "validation"
            assert runtime.status_payload()["worker_state"] == "running"
        for body in (None, {}, {"schema_version": 3}, {"reason": "test"}, {"schema_version": 3, "reason": "test"}):
            stop_code, stop = _request(runtime, "POST", "/stop", body)
            assert stop_code == 202
            assert stop == {"schema_version": 3, "run_id": runtime.run_id, "status": "accepted", "error": None}
        assert stop_code == 202
        assert stop["run_id"] == runtime.run_id
        assert _request(runtime, "GET", "/status")[1]["status"] == "stopping"
        rejected_code, rejected = _request(
            runtime, "POST", "/command", _payload("status", job_id="late")
        )
        assert rejected_code == 409
        assert rejected["command"] == "status"
        assert rejected["job_id"] == "late"
        assert rejected["run_id"] == runtime.run_id
        assert rejected["reason"] == "stopping"
        assert calls == ["status"]
        release.set()
        assert runtime.wait(timeout=2.0)
    finally:
        release.set()
        runtime.request_stop()
        assert runtime.wait(timeout=2.0)

    events = [
        json.loads(line)
        for line in capsys.readouterr().out.splitlines()
        if line.strip()
    ]
    event_names = [event["event"] for event in events]
    for required in (
        "ready",
        "job_accepted",
        "job_started",
        "job_finished",
        "stop_requested",
        "summary",
    ):
        assert required in event_names
    assert event_names.index("ready") < event_names.index("job_accepted")
    assert event_names.index("job_started") < event_names.index("job_finished")
    assert event_names[-1] == "summary"
    assert {event["run_id"] for event in events} == {runtime.run_id}
    assert events[-1]["exit_code"] == 0
    assert events[-1]["ok"] is True and events[-1]["fatal_error"] is None
    assert event_names.count("stop_requested") == 1
    assert event_names.count("job_finished") == 1


@pytest.mark.parametrize("disconnect", [False, True])
def test_idle_worker_waits_for_http_stop_acknowledgment(monkeypatch, disconnect):
    runtime = WorkerRuntime(_worker_config())
    sending_response = threading.Event()
    release_response = threading.Event()
    send_json = worker_module._WorkerRequestHandler._send_json

    def delay_stop_response(handler, status, payload):
        if handler.path == "/stop" and status == 202:
            assert handler.connection.gettimeout() is not None
            sending_response.set()
            assert release_response.wait(timeout=2.0)
            if disconnect:
                raise BrokenPipeError("client disconnected during stop acknowledgement")
        send_json(handler, status, payload)

    monkeypatch.setattr(worker_module._WorkerRequestHandler, "_send_json", delay_stop_response)
    runtime.start()
    try:
        with ThreadPoolExecutor(max_workers=1) as executor:
            response = executor.submit(_request, runtime, "POST", "/stop", {})
            try:
                assert sending_response.wait(timeout=1.0)
                assert not runtime.wait(timeout=0.3)
                assert _request(runtime, "GET", "/status")[1]["status"] == "stopping"
                code, rejected = _request(runtime, "POST", "/command", _payload("status"))
                assert (code, rejected["reason"]) == (409, "stopping")
            finally:
                release_response.set()
            if disconnect:
                with pytest.raises(http.client.RemoteDisconnected):
                    response.result(timeout=1.0)
            else:
                assert response.result(timeout=1.0) == (
                    202, {"schema_version": 3, "run_id": runtime.run_id, "status": "accepted", "error": None}
                )
            assert runtime.wait(timeout=2.0)
    finally:
        runtime.request_stop()
        assert runtime.wait(timeout=2.0)


def test_worker_serialization_keeps_core_channel_field_in_worker_results():
    result = worker_module._json_safe(
        cli_module.dry_run_sine(
            MODEL_ID,
            1000,
            0.1,
            channel=1,
        )
    )

    assert isinstance(result, dict)
    assert result["channel"] == 1


def test_worker_successful_job_is_memory_first_without_filesystem_artifacts(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.chdir(tmp_path)
    runtime = WorkerRuntime(_worker_config())
    terminal_emitted = threading.Event()
    emit = runtime._emit_event
    send = worker_module._WorkerRequestHandler._send_json

    def observe_terminal(event, **fields):
        emitted = emit(event, **fields)
        if emitted and event == "job_finished":
            terminal_emitted.set()
        return emitted

    def delay_acceptance(handler, status, payload):
        if handler.path == "/command" and status == 202:
            assert terminal_emitted.wait(timeout=2.0)
        send(handler, status, payload)

    monkeypatch.setattr(runtime, "_emit_event", observe_terminal)
    monkeypatch.setattr(worker_module._WorkerRequestHandler, "_send_json", delay_acceptance)
    runtime.start()
    try:
        code, accepted = _request(runtime, "POST", "/command", _payload("status"))
        assert code == 202
        assert terminal_emitted.is_set()  # terminal precedes the HTTP accepted response
        assert "artifact_path" not in accepted

        last_job = _wait_for_job(runtime, accepted["worker_job_id"], "succeeded")
        assert isinstance(last_job["result"], dict)

        status = _request(runtime, "GET", "/status")[1]
        assert status["last_job"]["result"] == last_job["result"]
        assert status["last_job"]["timestamp_utc"] == last_job["timestamp_utc"]
        assert "artifact_path" not in status["last_job"]
    finally:
        runtime.request_stop()
        assert runtime.wait(timeout=2.0)

    events = [
        json.loads(line)
        for line in capsys.readouterr().out.splitlines()
        if line.strip()
    ]
    finished = next(
        event
        for event in events
        if event["event"] == "job_finished"
        and event["worker_job_id"] == accepted["worker_job_id"]
    )
    assert isinstance(finished["result"], dict)
    assert finished["state"] == "succeeded" and finished["ok"] is True
    assert finished["error"] is None
    for key in ("worker_job_id", "job_id", "command", "timestamp_utc", "state", "ok", "result", "error"):
        assert finished[key] == last_job[key]

    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    ("endpoint", "method_name", "error_code"),
    [("/status", "status_payload", "status_failed"),
     ("/command", "admit", "command_failed"),
     ("/stop", "request_stop", "stop_failed")],
)
def test_worker_handler_failure_uses_common_error(monkeypatch, endpoint, method_name, error_code):
    runtime = WorkerRuntime(_worker_config())
    runtime.start()

    def fail(*args):
        raise RuntimeError("fixture handler failure")

    try:
        with monkeypatch.context() as patch:
            patch.setattr(runtime, method_name, fail)
            code, payload = _request(
                runtime, "GET" if endpoint == "/status" else "POST", endpoint,
                _payload("status") if endpoint == "/command" else {},
            )
        assert code == 500
        assert payload["schema_version"] == 3 and payload["run_id"] == runtime.run_id
        assert payload["status"] == "error"
        assert payload["error"]["category"] == "worker"
        assert payload["error"]["code"] == error_code
        assert payload["error"]["message"] and payload["error"]["details"] == {}
        assert runtime.status_payload()["active_job"] is None
        assert runtime.simulator_state is None
        if endpoint == "/command":
            assert payload["kind"] == "async_job" and payload["worker_job_id"] is None
    finally:
        runtime.request_stop()
        assert runtime.wait(timeout=2.0)


class _BrokenOutput:
    def write(self, text):
        raise BrokenPipeError()


def test_worker_failed_acceptance_never_runs_after_stdout_recovers(monkeypatch):
    runtime = WorkerRuntime(_worker_config())
    calls = []
    monkeypatch.setattr(runtime, "_execute_command", lambda job: calls.append(job.command))
    runtime.start()
    try:
        with monkeypatch.context() as patch:
            patch.setattr(sys, "stdout", _BrokenOutput())
            code, reply = _request(
                runtime, "POST", "/command", _payload("configure-sine", _sine_arguments())
            )
        assert code == 500 and reply["worker_job_id"] is None
    finally:
        runtime.request_stop()
        assert runtime.wait(3)
    status = runtime.status_payload()
    assert status["worker_state"] == "failed" and runtime.exit_code == 3
    assert status["active_job"] is None and status["last_job"] is None
    assert runtime.simulator_state is None and not calls


def test_worker_fatal_startup_preserves_error_summary_and_exit(monkeypatch, capsys):
    def fail_bind(*args):
        raise OSError("fixture bind failure")

    monkeypatch.setattr(worker_module, "_WorkerHTTPServer", fail_bind)
    assert worker_module.run_worker(_worker_config()) == 3
    captured = capsys.readouterr()
    assert "fixture bind failure" in captured.err
    error, summary = [json.loads(line) for line in captured.out.splitlines()]
    assert error["event"] == "error" and error["scope"] == "worker" and error["fatal"] is True
    assert error["error"]["category"] == "worker"
    assert summary["event"] == "summary" and summary["ok"] is False
    assert summary["exit_code"] == 3 and summary["fatal_error"] == error["error"]
    assert error["run_id"] == summary["run_id"]
    assert error["schema_version"] == summary["schema_version"] == 3

def test_worker_independent_readback_preserves_simulated_sweep():
    runtime = WorkerRuntime(_worker_config())
    runtime.start()
    try:
        settings = {
            "start_frequency_hz": 1000, "stop_frequency_hz": 2000,
            "spacing": "linear", "sweep_time_s": 1, "amplitude_vpp": 0.1,
            "trigger_source": "external", "trigger_slope": " Negative ",
            "verify_readback": True,
        }
        sequence = [
            ("configure-sine-sweep", settings, "dry_run"),
            ("configure-sine-sweep", settings, "simulate"),
            ("readback-advanced", {}, "simulate"),
        ]
        for index, (command, arguments, mode) in enumerate(sequence):
            code, accepted = _request(
                runtime, "POST", "/command",
                _payload(command, arguments, mode=mode, job_id=f"readback-{index}"),
            )
            assert code == 202
            result = _wait_for_job(runtime, accepted["worker_job_id"], "succeeded")["result"]
            if command == "readback-advanced":
                assert result["advanced_mode"] == "SWEEP"
                assert result["settings"]["start_frequency_hz"] == 1000
                assert result["settings"]["stop_frequency_hz"] == 2000
                assert result["settings"]["trigger_slope"] == "negative"
                assert "readback_verified" not in result
            elif mode == "dry_run":
                assert result["executed"] is False
                assert result["trigger_slope"] == "negative"
            else:
                assert result["trigger_slope"] == "negative"
                assert result["readback_verified"] is True
        assert runtime.simulator_state.ch1.output_enabled is False
    finally:
        runtime.request_stop()
        assert runtime.wait(timeout=2.0)


def test_worker_live_executes_external_sweep_with_write_permission(monkeypatch):
    state = Simulated33521BState(model_id=MODEL_ID)
    runtime = WorkerRuntime(WorkerConfig(
        mode="live", resource=state.resource_name, backend="system",
        control_port=0, allow_output_writes=True,
    ))
    monkeypatch.setattr(
        runtime, "_factory_kwargs",
        lambda: {"resource_manager_factory": lambda _library: SimulatedResourceManager(state)},
    )
    job = _admitted_job(
        runtime, "configure-square-sweep",
        {"start_frequency_hz": 2, "stop_frequency_hz": 8, "spacing": "linear",
         "sweep_time_s": 1, "amplitude_vpp": 0.1, "trigger_source": "external"},
        mode="live",
        expected_model_id=MODEL_ID,
    )

    result = runtime._execute_command(job)
    assert result.identity.canonical_model_id == MODEL_ID
    assert result.trigger_source == "external"


def test_worker_arbitrary_http_workflow_validates_files_in_accepted_jobs(tmp_path):
    runtime = WorkerRuntime(_worker_config())
    runtime.start()
    try:
        csv_file = tmp_path / "wave.csv"
        arguments = {"name": "WAVE", "path": str(csv_file), "channel": 2}
        model = "keysight-33512b"

        def submit(command, args, mode="simulate", state="succeeded"):
            code, accepted = _request(
                runtime, "POST", "/command", _payload(command, args, model_id=model, mode=mode),
            )
            assert code == 202
            assert accepted["schema_version"] == 3 and accepted["status"] == "accepted"
            return _wait_for_job(runtime, accepted["worker_job_id"], state)

        missing = submit("upload-arbitrary", arguments, state="failed")
        assert missing["error"]["category"] == "execution"
        assert str(csv_file) not in json.dumps(missing)
        csv_file.write_text("0\n" * 8, encoding="utf-8")
        planned = submit("upload-arbitrary", arguments, mode="dry_run")["result"]
        assert planned["executed"] is False and planned["sample_count"] == 8
        assert submit("list-arbitrary-memory", {"channel": 2})["result"]["names"] == [
            r"INT:\BUILTIN\EXP_RISE.ARB"
        ]
        uploaded = submit("upload-arbitrary", arguments)["result"]
        assert uploaded["executed"] is True and uploaded["sample_count"] == 8
        assert str(csv_file) not in json.dumps(uploaded)
        builtin = {"name": "SINC", "load_builtin": True, "channel": 2,
                   "sample_rate_hz": 1e6, "amplitude_vpp": 1}
        planned_builtin = submit("configure-arbitrary", builtin, mode="dry_run")["result"]
        assert planned_builtin["executed"] is False
        assert r'MMEMory:LOAD:DATA2 "INT:\BUILTIN\SINC.ARB"' in planned_builtin["commands"]
        for loaded in (True, False):
            configured = submit("configure-arbitrary", builtin)["result"]
            assert configured["builtin_loaded"] is loaded and configured["output_state"] == "off"
        document = {
            "version": 1, "name": "SEQ", "trigger_source": "bus", "sample_rate_hz": 1e6,
            "amplitude_vpp": 1, "steps": [{"waveform": "WAVE", "play_control": "onceWaitTrig"}],
        }
        result = submit("configure-arbitrary-sequence", {"document": document, "channel": 2})["result"]
        assert result["name"] == "SEQ" and result["output_state"] == "off"
        assert submit("status", {"channel": 2})["result"]["sample_rate_hz"] == 1e6
        submit("output", {"enabled": True, "channel": 2})
        submit("trigger", {})
        assert runtime.simulator_state.ch2.arbitrary_bus_triggers == 1
        submit("clear-arbitrary-memory", {"channel": 2, "confirm_clear": True})
        assert submit("list-arbitrary-memory", {"channel": 2})["result"]["names"] == [
            r"INT:\BUILTIN\EXP_RISE.ARB"
        ]
    finally:
        runtime.request_stop()
        assert runtime.wait(timeout=2.0)


@pytest.mark.parametrize(("command", "arguments", "state_field", "expected"), [
    (
        "configure-sine",
        {**_sine_arguments(), "am": {
            "modulation_frequency_hz": 100, "depth_percent": 50, "am_type": "dssc",
        }, "verify_readback": True},
        "am_type", "dssc",
    ),
    (
        "configure-sine",
        {**_sine_arguments(), "burst": {
            "mode": "counted", "count": 3, "trigger_source": "external", "trigger_slope": "negative",
        }, "verify_readback": True},
        "burst_trigger_slope", "negative",
    ),
    (
        "configure-square",
        {**_sine_arguments(), "burst": {"mode": "gated", "polarity": "inverted"}},
        "burst_gate_polarity", "inverted",
    ),
    (
        "configure-ramp-sweep",
        {"start_frequency_hz": 2, "stop_frequency_hz": 8, "spacing": "linear",
         "sweep_time_s": 1, "amplitude_vpp": 1, "trigger_source": "timer", "trigger_timer_s": 2},
        "trigger_timer_s", 2.0,
    ),
    (
        "configure-triangle-list-sweep",
        {"frequencies_hz": [2, 5, 8], "amplitude_vpp": 1, "trigger_source": "bus",
         "verify_readback": True},
        "list_frequencies_hz", (2.0, 5.0, 8.0),
    ),
    ("configure-output", {"polarity": "inverted", "autorange_enabled": False},
     "output_polarity", "inverted"),
])
def test_worker_parity_forwards_advanced_operations(command, arguments, state_field, expected):
    runtime = WorkerRuntime(_worker_config())
    runtime._execute_command(_admitted_job(runtime, command, arguments))
    assert getattr(runtime.simulator_state.ch1, state_field) == expected
    assert runtime.simulator_state.ch1.output_enabled is False


def _burst_phase_request(phase_token: str, *, mode: str) -> str:
    payload = _payload(
        "configure-sine",
        {**_sine_arguments(), "burst": {"mode": "gated", "start_phase_deg": "PHASE_TOKEN"}},
        mode=mode,
    )
    return json.dumps(payload).replace('"PHASE_TOKEN"', phase_token)


def test_worker_rejects_overflowing_output_load_before_starting_job():
    runtime = WorkerRuntime(_worker_config())
    runtime.start()
    try:
        code, rejected = _request(
            runtime, "POST", "/command", _payload("configure-output", {"load": 10**400}),
        )
        assert code == 400
        assert rejected["error"]["code"] == "invalid_arguments"
        assert rejected["worker_job_id"] is None and runtime.simulator_state is None
        code, accepted = _request(
            runtime, "POST", "/command", _payload("configure-output", {"load": 50}),
        )
        assert code == 202
        _wait_for_job(runtime, accepted["worker_job_id"], "succeeded")
    finally:
        runtime.request_stop()
        assert runtime.wait(timeout=2.0)


def test_worker_simulate_validates_burst_start_phase_from_http_numbers():
    runtime = WorkerRuntime(_worker_config())
    runtime.start()
    try:
        code, accepted = _request(
            runtime, "POST", "/command", raw_body=_burst_phase_request("45.1", mode="simulate"),
        )
        assert code == 202
        result = _wait_for_job(runtime, accepted["worker_job_id"], "succeeded")["result"]
        assert result["burst"]["start_phase_deg"] == 45.1

        code, rejected = _request(
            runtime, "POST", "/command",
            raw_body=_burst_phase_request("45.100000000000001", mode="simulate"),
        )
        assert code == 400
        assert rejected["error"]["code"] == "invalid_arguments"
    finally:
        runtime.request_stop()
        assert runtime.wait(timeout=2.0)


def test_worker_product_live_rejects_burst_phase_underflow_before_visa(monkeypatch):
    import wavegen_tool_core.visa as visa

    state = Simulated33521BState(model_id=MODEL_ID)
    manager_requests = []

    def fake_create_resource_manager(library):
        manager_requests.append(library)
        return SimulatedResourceManager(state)

    monkeypatch.setattr(visa, "create_resource_manager", fake_create_resource_manager)
    runtime = WorkerRuntime(WorkerConfig("live", state.resource_name, "system", 0, True))
    runtime.start()
    try:
        code, accepted = _request(
            runtime, "POST", "/command", raw_body=_burst_phase_request("1e-325", mode="live"),
        )
        assert code == 202
        failed = _wait_for_job(runtime, accepted["worker_job_id"], "failed")
        assert failed["error"]["code"] == "waveform_parameter_error"
        assert manager_requests == []
    finally:
        runtime.request_stop()
        assert runtime.wait(timeout=2.0)


def test_worker_sync_dispatch_uses_shared_core_for_plan_and_simulator():
    runtime = WorkerRuntime(_worker_config())
    arguments = {"source_channel": 1, "mode": "normal", "polarity": "inverted"}
    runtime.start()
    try:
        def submit(command, args, mode="simulate"):
            code, response = _request(
                runtime, "POST", "/command", _payload(command, args, mode=mode),
            )
            assert code == 202
            return _wait_for_job(runtime, response["worker_job_id"], "succeeded")["result"]

        plan = submit("configure-sync", arguments, mode="dry_run")
        assert plan["executed"] is False
        assert runtime.simulator_state is None
        configured = submit("configure-sync", arguments)
        assert configured["sync_state"] == "off"
        assert configured["commands"] == plan["commands"]
        for state in ("on", "off"):
            result = submit("sync-output", {"state": state})
            assert result["sync_state"] == state and result["readback_verified"]
            assert runtime.simulator_state.sync_enabled is (state == "on")
            assert runtime.simulator_state.ch1.output_enabled is False
    finally:
        runtime.request_stop()
        assert runtime.wait(timeout=2.0)


def test_worker_modulation_shape_in_plan_and_simulated_job_results():
    runtime = WorkerRuntime(_worker_config())
    arguments = {
        **_sine_arguments(),
        "am": {"modulation_frequency_hz": 100, "depth_percent": 50, "shape": "up-ramp"},
        "verify_readback": True,
    }
    runtime.start()
    try:
        def submit(command, args, mode):
            code, response = _request(
                runtime, "POST", "/command", _payload(command, args, mode=mode),
            )
            assert code == 202
            return _wait_for_job(runtime, response["worker_job_id"], "succeeded")["result"]

        plan = submit("configure-sine", arguments, "dry_run")
        assert plan["am"]["shape"] == "up-ramp"
        assert plan["executed"] is False

        configured = submit("configure-sine", arguments, "simulate")
        assert configured["am"]["shape"] == "up-ramp"
        assert configured["readback_verified"] is True
        assert configured["output_state"] == "off"

        observed = submit("readback-advanced", {}, "simulate")
        assert observed["settings"]["shape"] == "up-ramp"
    finally:
        runtime.request_stop()
        assert runtime.wait(timeout=2.0)


def test_worker_parity_dry_run_plans_list_trigger():
    runtime = WorkerRuntime(_worker_config())
    job = _admitted_job(
        runtime, "configure-square-list-sweep",
        {"frequencies_hz": [2, 5, 8], "amplitude_vpp": 1, "trigger_source": "bus"},
        mode="dry_run",
    )
    result = runtime._execute_command(job)
    assert result.executed is False
    assert result.trigger_source == "bus"
    assert runtime.simulator_state is None


def test_worker_trigger_delay_preserves_http_precision_and_forwards_both_fields():
    runtime = WorkerRuntime(_worker_config())
    runtime.start()
    try:
        counted = {**_sine_arguments(), "burst": {
            "mode": "counted", "count": 3, "trigger_source": "bus", "trigger_delay_s": 0.1,
        }}
        code, accepted = _request(runtime, "POST", "/command", _payload("configure-sine", counted))
        assert code == 202
        result = _wait_for_job(runtime, accepted["worker_job_id"], "succeeded")["result"]
        assert result["burst"]["trigger_delay_s"] == 0.1

        sweep = {
            "start_frequency_hz": 2, "stop_frequency_hz": 8, "spacing": "linear",
            "sweep_time_s": 1, "amplitude_vpp": 1, "trigger_delay_s": 0, "verify_readback": True,
        }
        request = _payload("configure-square-sweep", sweep, job_id="sweep-delay")
        code, accepted = _request(runtime, "POST", "/command", request)
        assert code == 202
        result = _wait_for_job(runtime, accepted["worker_job_id"], "succeeded")["result"]
        assert result["trigger_delay_s"] == 0
        assert result["readback_verified"] is True

        raw = json.dumps(request).replace('"trigger_delay_s": 0,', '"trigger_delay_s": 1e-325,')
        code, rejected = _request(runtime, "POST", "/command", raw_body=raw)
        assert code == 400
        assert rejected["error"]["code"] == "invalid_arguments"
    finally:
        runtime.request_stop()
        assert runtime.wait(timeout=2.0)


def test_worker_live_trigger_delay_executes(monkeypatch):
    state = Simulated33521BState(model_id=MODEL_ID)
    runtime = WorkerRuntime(WorkerConfig(
        mode="live", resource=state.resource_name, backend="system",
        control_port=0, allow_output_writes=True,
    ))
    monkeypatch.setattr(
        runtime, "_factory_kwargs",
        lambda: {"resource_manager_factory": lambda _library: SimulatedResourceManager(state)},
    )
    runtime.start()
    try:
        arguments = {**_sine_arguments(), "burst": {
            "mode": "counted", "count": 3, "trigger_source": "bus", "trigger_delay_s": 0,
        }}
        code, accepted = _request(
            runtime, "POST", "/command", _payload("configure-sine", arguments, mode="live"),
        )
        assert code == 202
        result = _wait_for_job(runtime, accepted["worker_job_id"], "succeeded")
        assert result["result"]["burst"]["trigger_delay_s"] == 0
    finally:
        runtime.request_stop()
        assert runtime.wait(timeout=2.0)


@pytest.mark.parametrize("broken_stdout", [False, True])
def test_software_sequence_worker_drains_busy_job_before_stopping(monkeypatch, capsys, broken_stdout):
    waiting = threading.Event()
    release = threading.Event()
    original_wait = threading.Event.wait

    def wait(event, timeout=None):
        if timeout == 10:
            waiting.set()
            assert release.wait(5)
            return event.is_set()
        return original_wait(event, timeout)

    monkeypatch.setattr(threading.Event, "wait", wait)
    runtime = WorkerRuntime(_worker_config())
    runtime.start()
    try:
        document = {"version": 1, "steps": [
            {"action": "output", "arguments": {"enabled": True}},
            {"action": "wait", "arguments": {"seconds": 10}},
            {"action": "status"},
        ]}
        assert _request(runtime, "POST", "/command", _payload("run-software-sequence", {"document": document}))[0] == 202
        assert waiting.wait(2)
        assert _request(runtime, "POST", "/command", _payload("status"))[1]["reason"] == "busy"
        if broken_stdout:
            monkeypatch.setattr(sys, "stdout", _BrokenOutput())
        assert _request(runtime, "POST", "/stop", {})[0] == (500 if broken_stdout else 202)
        assert runtime.simulator_state.ch1.output_enabled
    finally:
        release.set()
        runtime.request_stop()
        assert runtime.wait(5)
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    if broken_stdout:
        assert runtime.exit_code == 3 and runtime.status_payload()["status"] == "error"
        terminal = runtime.status_payload()["last_job"]
    else:
        terminal, = [event for event in events if event["event"] == "job_finished"]
    assert terminal["state"] == "succeeded"
    assert terminal["result"]["completed_step_executions"] == 3
    assert terminal["result"]["cleanup"]["confirmed_off_channels"] == [1]


def test_software_sequence_admission_error_includes_invalid_step_location():
    runtime = WorkerRuntime(_worker_config())
    runtime.start()
    try:
        document = {
            "version": 1,
            "steps": [{"action": "status"}, {"action": "status", "arguments": []}],
        }
        code, response = _request(
            runtime, "POST", "/command", _payload("run-software-sequence", {"document": document})
        )
        assert code == 400
        assert response["error"]["code"] == "invalid_arguments"
        failed = response["error"]["details"]["domain_error"]["sequence"]["failed_step"]
        assert (failed["loop"], failed["step"], failed["action"]) == (1, 2, "status")
    finally:
        runtime.request_stop()
        assert runtime.wait(5)


def test_software_sequence_worker_preserves_nested_exact_decimal(capsys):
    runtime = WorkerRuntime(_worker_config())
    runtime.start()
    try:
        payload = _payload("run-software-sequence", {"document": {"version": 1, "steps": [{
            "action": "configure-sine", "arguments": {
                "frequency_hz": 1000, "amplitude_vpp": 0.1,
                "burst": {"mode": "gated", "start_phase_deg": 0.1},
            },
        }]}}, mode="dry_run")
        data = json.dumps(payload).replace('"start_phase_deg": 0.1', '"start_phase_deg": 0.10000000000000001')
        code, accepted = _request(runtime, "POST", "/command", raw_body=data)
        assert code == 202
        failed = _wait_for_job(runtime, accepted["worker_job_id"], "failed")
        domain_error = failed["error"]["details"]["domain_error"]
        assert domain_error["sequence"]["failed_step"]["step"] == 1
        assert "0.1-degree increments" in domain_error["message"]
    finally:
        runtime.request_stop()
        assert runtime.wait(5)
    terminal, = [
        e for e in map(json.loads, capsys.readouterr().out.splitlines()) if e["event"] == "job_finished"
    ]
    assert terminal["error"] == failed["error"]


@pytest.mark.parametrize(("command", "arguments"), [
    ("run-amplitude-ramp", {"start_vpp": 0.1, "stop_vpp": 0.2, "step_vpp": 0.1, "dwell_s": 5}),
    ("run-frequency-step", {
        "start_frequency_hz": 1000, "stop_frequency_hz": 3000, "frequency_step_hz": 1000, "dwell_s": 5,
    }),
])
def test_basic_workflow_cancel_targets_the_job_and_leaves_worker_running(capsys, command, arguments):
    runtime = WorkerRuntime(_worker_config())
    runtime.start()
    try:
        status, reply = _request(runtime, "POST", "/command", _payload(command, arguments))
        assert status == 202
        job_id = reply["worker_job_id"]
        assert _wait_until(lambda: runtime.simulator_state.ch1.output_enabled)
        if command == "run-frequency-step":
            assert _wait_until(lambda: runtime.simulator_state.ch1.list_runs == 1)

        def cancel(worker_job_id, version=3):
            return _request(runtime, "POST", "/cancel", {
                "schema_version": version, "worker_job_id": worker_job_id,
            })

        invalid_status, invalid = cancel(job_id, True)
        assert invalid_status == 400 and invalid["worker_job_id"] == job_id
        wrong_status, wrong = cancel("another-job")
        assert wrong_status == 409 and wrong["status"] == "rejected"
        assert runtime.simulator_state.ch1.output_enabled

        accepted_status, accepted = cancel(job_id)
        assert accepted_status == 202
        assert accepted == {
            "schema_version": 3, "run_id": runtime.run_id, "status": "accepted",
            "worker_job_id": job_id, "error": None,
        }
        finished = _wait_for_job(runtime, job_id, "cancelled")
        assert finished["ok"] is False
        details = finished["error"]["details"]["domain_error"]["sequence"]
        assert details["cleanup"]["confirmed_off_channels"] == [1]
        assert not runtime.simulator_state.ch1.output_enabled
        if command == "run-frequency-step":
            assert runtime.simulator_state.ch1.frequency_mode == "CW"
        assert cancel(job_id)[0] == 409

        status, reply = _request(runtime, "POST", "/command", _payload(
            "apply-quick-output-preset", {"preset": "square"}
        ))
        assert status == 202
        preset = _wait_for_job(runtime, reply["worker_job_id"], "succeeded")["result"]
        assert preset["results"][0]["load"] == "high-z"
    finally:
        runtime.request_stop()
        assert runtime.wait(3)

    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    finished = [event for event in events if event["event"] == "job_finished"]
    assert [(event["state"], event["ok"]) for event in finished] == [("cancelled", False), ("succeeded", True)]
    assert events[-1]["cancelled_jobs"] == 1


def test_software_sequence_cancel_reports_cleanup_failure(monkeypatch):
    from wavegen_tool_core import visa

    runtime = WorkerRuntime(_worker_config())
    runtime.start()
    set_output = visa.set_output

    def fail_off(resource, state, *args, **kwargs):
        if state == "off":
            raise visa.VisaWriteError("Output OFF write failed.")
        return set_output(resource, state, *args, **kwargs)

    monkeypatch.setattr(visa, "set_output", fail_off)
    try:
        document = {"version": 1, "steps": [
            {"action": "output", "arguments": {"enabled": True}},
            {"action": "wait", "arguments": {"seconds": 5}},
        ]}
        status, job = _request(runtime, "POST", "/command", _payload(
            "run-software-sequence", {"document": document},
        ))
        assert status == 202
        job_id = job["worker_job_id"]
        assert _wait_until(lambda: runtime.simulator_state.ch1.output_enabled)
        assert _request(runtime, "POST", "/cancel", {
            "schema_version": 3, "worker_job_id": job_id,
        })[0] == 202
        finished = _wait_for_job(runtime, job_id, "failed")
        cleanup = finished["error"]["details"]["domain_error"]["sequence"]["cleanup"]
        assert cleanup["confirmed_off_channels"] == []
        assert [error["code"] for error in cleanup["errors"]] == [
            visa.VisaWriteError.code, visa.WaveformVerificationError.code,
        ]
    finally:
        runtime.request_stop()
        assert runtime.wait(3)


@pytest.mark.parametrize("malformed_reply", [False, True], ids=["instrument-error", "unverified-restoration"])
def test_frequency_step_cancel_reports_instrument_and_cleanup_failures(monkeypatch, capsys, malformed_reply):
    from wavegen_tool_core import SimulatedResource

    query, write = SimulatedResource.query, SimulatedResource.write
    malformed_reply_sent = False

    def query_error_queue(session, command):
        nonlocal malformed_reply_sent
        channel = session.state.ch1
        if command != "SYSTem:ERRor?" or not channel.list_runs:
            return query(session, command)
        if malformed_reply and not channel.output_enabled and not malformed_reply_sent:
            malformed_reply_sent = True
            return "malformed response"
        reply = query(session, command)
        if not malformed_reply and channel.output_enabled:
            session.state.error_queue.append('-211,"Trigger ignored"')
        return reply

    def reject_restoration(session, command):
        if malformed_reply_sent and command == "SOURce1:FREQuency:MODE CW":
            session.state.error_queue.append('-222,"Data out of range"')
            return len(command)
        return write(session, command)

    monkeypatch.setattr(SimulatedResource, "query", query_error_queue)
    monkeypatch.setattr(SimulatedResource, "write", reject_restoration)
    runtime = WorkerRuntime(_worker_config())
    runtime.start()
    try:
        status, job = _request(runtime, "POST", "/command", _payload("run-frequency-step", {
            "start_frequency_hz": 1000, "stop_frequency_hz": 3000, "frequency_step_hz": 1000, "dwell_s": 5,
        }))
        assert status == 202
        job_id = job["worker_job_id"]
        assert _wait_until(lambda: runtime.simulator_state.ch1.list_runs == 1)
        assert _request(runtime, "POST", "/cancel", {"schema_version": 3, "worker_job_id": job_id})[0] == 202
        finished = _wait_for_job(runtime, job_id, "failed")
        sequence = finished["error"]["details"]["domain_error"]["sequence"]
        assert sequence["cleanup"]["confirmed_off_channels"] == [1]
        failure = sequence["failed_step"]["error"]
        if malformed_reply:
            assert finished["error"]["code"] == "visa_cleanup_error"
            read_failure, pending = failure["cleanup_errors"]
            assert "error queue" in read_failure
            assert "-222" in pending and "source unconfirmed" in pending
        else:
            assert finished["error"]["code"] == failure["code"] == "visa_write_error"
            assert "-211" in failure["message"]
            assert "cleanup_errors" not in failure and sequence["cleanup"]["errors"] == []
            assert runtime.simulator_state.ch1.frequency_mode == "CW"
    finally:
        runtime.request_stop()
        assert runtime.wait(3)

    events = map(json.loads, capsys.readouterr().out.splitlines())
    terminal, = [event for event in events if event["event"] == "job_finished"]
    assert terminal["state"] == finished["state"]
    assert terminal["error"] == finished["error"]


@pytest.mark.parametrize("command", ["status", "run-software-sequence"])
def test_cancel_racing_job_completion_preserves_actual_outcome(monkeypatch, command):
    runtime = WorkerRuntime(_worker_config())
    executed = threading.Event()
    release = threading.Event()
    operation = runtime._execute_command

    def complete_before_reply(job):
        result = operation(job)
        executed.set()
        assert release.wait(3)
        return result

    monkeypatch.setattr(runtime, "_execute_command", complete_before_reply)
    runtime.start()
    try:
        arguments = {} if command == "status" else {"document": {"version": 1, "steps": [{"action": "status"}]}}
        status, reply = _request(runtime, "POST", "/command", _payload(command, arguments))
        assert status == 202 and executed.wait(2)
        job_id = reply["worker_job_id"]
        status, reply = _request(runtime, "POST", "/cancel", {"schema_version": 3, "worker_job_id": job_id})
        assert status == (409 if command == "status" else 202)
        release.set()
        assert _wait_for_job(runtime, job_id, "succeeded")["ok"] is True
    finally:
        release.set()
        runtime.request_stop()
        assert runtime.wait(3)


def test_worker_live_amplitude_ramp_admitted_and_executes(monkeypatch):
    request = _payload("run-amplitude-ramp", {
        "start_vpp": 0.1, "stop_vpp": 0.1, "step_vpp": 0.1, "dwell_s": 0.01,
        "confirm_output": True,
    }, mode="live")
    state = Simulated33521BState(model_id=MODEL_ID)
    runtime = WorkerRuntime(WorkerConfig(
        mode="live", resource=state.resource_name, backend="system",
        control_port=0, allow_output_writes=True,
    ))
    monkeypatch.setattr(
        runtime, "_factory_kwargs",
        lambda: {"resource_manager_factory": lambda _library: SimulatedResourceManager(state)},
    )
    runtime.start()
    try:
        status, accepted = _request(runtime, "POST", "/command", request)
        assert status == 202
        finished = _wait_for_job(runtime, accepted["worker_job_id"], "succeeded")
        assert finished["result"]["status"] == "completed"
        assert not state.output_enabled
    finally:
        runtime.request_stop()
        assert runtime.wait(3)


def test_worker_live_33512b_py_backend_rejected_before_writes(monkeypatch):
    state = Simulated33521BState(model_id="keysight-33512b")

    class MappingManager:
        def __init__(self):
            self.inner = SimulatedResourceManager(state)

        def open_resource(self, _address, **kwargs):
            return self.inner.open_resource(state.resource_name, **kwargs)

        def list_resources(self):
            return ("TCPIP0::192.0.2.10::inst0::INSTR",)

        def close(self):
            self.inner.close()

    runtime = WorkerRuntime(WorkerConfig(
        mode="live", resource="TCPIP0::192.0.2.10::inst0::INSTR", backend="@py",
        control_port=0, allow_output_writes=True,
    ))
    monkeypatch.setattr(
        runtime, "_factory_kwargs",
        lambda: {"resource_manager_factory": lambda _library: MappingManager()},
    )
    for command, arguments in (
        ("identify", {}),
        ("configure-sine", _sine_arguments()),
        ("dual-channel-status", {}),
        ("list-arbitrary-memory", {"channel": 1}),
        ("readback-waveform", {"channel": 1}),
    ):
        job = _admitted_job(runtime, command, arguments, mode="live")
        with pytest.raises(WavegenError) as error:
            runtime._execute_command(job)
        assert error.value.code == "unsupported_connection_scope"
        runtime._finish_job(job, result={}, error=None)
    assert not state.output_enabled


def test_worker_dual_channel_simulated_state_round_trip():
    runtime = WorkerRuntime(_worker_config())
    runtime.start()
    try:
        def submit(command, arguments):
            payload = _payload(command, arguments, mode="simulate")
            payload["context"]["planning_model_id"] = "keysight-33512b"
            code, response = _request(runtime, "POST", "/command", payload)
            assert code == 202
            return _wait_for_job(runtime, response["worker_job_id"], "succeeded")["result"]
        submit("configure-frequency-coupling", {"state": "on", "mode": "ratio", "ratio": 2})
        submit("update-coupled-frequency", {"channel": 1, "frequency_hz": 1000})
        observed = submit("dual-channel-status", {})
        assert observed["channel_status"]["2"]["frequency_hz"] == 2000
        assert submit("output", {"channel": "all", "enabled": False})["output_states"] == {
            "1": "off", "2": "off",
        }
    finally:
        runtime.request_stop()
        assert runtime.wait(timeout=2.0)


def test_worker_tracked_waveform_preserves_nested_burst_precision(monkeypatch, capsys):
    monkeypatch.setattr("wavegen_tool_core.visa.create_resource_manager",
                        lambda _: pytest.fail("Hardware-free request opened VISA"))
    runtime = WorkerRuntime(_worker_config())
    runtime.start()
    try:
        model = "keysight-33512b"
        arguments = {
            "waveform": "sine",
            "arguments": {**_sine_arguments(), "burst": {
                "mode": "counted", "count": 3, "trigger_source": "bus",
                "start_phase_deg": 45.1, "trigger_delay_s": 4e-9,
            }},
        }
        payload = _payload("configure-tracked-waveform", arguments, mode="dry_run", model_id=model)
        code, accepted = _request(runtime, "POST", "/command", payload)
        assert code == 202
        result = _wait_for_job(runtime, accepted["worker_job_id"], "succeeded")["result"]
        assert result["executed"] is False
        assert "SOURce1:BURSt:PHASe 45.1" in result["commands"]
        assert any(command.startswith("TRIGger1:DELay ") and float(command.split()[-1]) == 4e-9
                   for command in result["commands"])

        payload["context"]["mode"] = "simulate"
        raw = json.dumps(payload)
        for invalid in (
            raw.replace('"start_phase_deg": 45.1', '"start_phase_deg": 45.10000000000000001'),
            raw.replace('"trigger_delay_s": 4e-09', '"trigger_delay_s": 1e-400'),
        ):
            assert invalid != raw
            code, rejected = _request(runtime, "POST", "/command", raw_body=invalid)
            assert code == 400
            assert rejected["error"]["code"] == "invalid_arguments"
            assert runtime.simulator_state is None

        # The lifecycle client must forward the original nested numeric tokens.
        raw_arguments = json.dumps(arguments).replace('"trigger_delay_s": 4e-09',
                                                      '"trigger_delay_s": 4.00000000000000001e-9')
        assert raw_arguments != json.dumps(arguments)
        exit_code = cli_module.main([
            "send-command", "--port", str(runtime.control_port),
            "--command", "configure-tracked-waveform", "--arguments-json", raw_arguments,
            "--context-json", json.dumps({"mode": "dry_run", "planning_model_id": model}), "--json",
        ])
        response = json.loads(capsys.readouterr().out.splitlines()[-1])
        assert exit_code == 2
        assert response["http_status"] == 400
        assert response["worker_response"]["error"]["code"] == "invalid_arguments"

        # The already-exact Software Sequence path must still reject the same
        # nested tracked-waveform request with its step location.
        sequence = _payload("run-software-sequence", {"document": {"version": 1, "steps": [
            {"action": "configure-tracked-waveform", "arguments": arguments},
        ]}}, mode="dry_run", model_id=model)
        raw_sequence = json.dumps(sequence).replace('"start_phase_deg": 45.1',
                                                    '"start_phase_deg": 45.10000000000000001')
        code, rejected = _request(runtime, "POST", "/command", raw_body=raw_sequence)
        assert code == 400
        assert rejected["error"]["code"] == "invalid_arguments"
        assert rejected["error"]["details"]["domain_error"]["sequence"]["failed_step"]["step"] == 1
        assert runtime.simulator_state is None
    finally:
        runtime.request_stop()
        assert runtime.wait(5)


def test_worker_independent_settings_readback_preserves_simulator():
    runtime = WorkerRuntime(_worker_config())
    runtime.start()
    try:
        sequence = [
            ("configure-square", {"frequency_hz": 1234, "amplitude_vpp": 0.1,
                                  "duty_cycle_percent": 30, "phase_deg": 45}),
            ("readback-waveform", {}),
            ("readback-output", {}),
            ("readback-sync", {}),
        ]
        for index, (command, arguments) in enumerate(sequence):
            code, accepted = _request(
                runtime, "POST", "/command",
                _payload(command, arguments, job_id=f"settings-{index}"),
            )
            assert code == 202
            result = _wait_for_job(runtime, accepted["worker_job_id"], "succeeded")["result"]
            if command == "readback-waveform":
                assert result["function"] == "SQU"
                assert result["settings"]["frequency_hz"] == 1234
                assert result["settings"]["duty_cycle_percent"] == 30
                assert result["settings"]["phase_deg"] == 45
            elif command == "readback-output":
                assert result["settings"]["output_state"] == "off"
            elif command == "readback-sync":
                assert result["source_channel"] == 1
                assert result["settings"]["sync_state"] == "off"
        assert runtime.simulator_state.ch1.output_enabled is False
    finally:
        runtime.request_stop()
        assert runtime.wait(timeout=2.0)
