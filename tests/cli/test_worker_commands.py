from copy import deepcopy

import pytest

import wavegen_tool_cli.worker_commands as worker_commands
from wavegen_tool_cli.worker_commands import (
    ValidatedWorkerCommand,
    WorkerRequestValidationError,
    validate_worker_command_request,
)


def _payload(
    command: str,
    arguments: dict[str, object] | None = None,
    *,
    context: dict[str, object] | None = None,
) -> dict[str, object]:
    return {
        "schema_version": 3,
        "command": command,
        "arguments": {} if arguments is None else arguments,
        "job_id": "job-1",
        "context": {"mode": "live"} if context is None else context,
    }


def _sine_arguments() -> dict[str, object]:
    return {"frequency_hz": 1000, "amplitude_vpp": 0.1}


@pytest.mark.parametrize(
    ("command", "arguments"),
    [
        ("configure-sine-sweep", {"trigger_source": "external", "trigger_slope": True}),
        ("configure-sine-sweep", {"trigger_source": "external", "trigger_timer_s": 1}),
        ("configure-sine-sweep", {"trigger_source": " ExTeRnAl ", "trigger_timer_s": None}),
        ("configure-sine-list-sweep", {"frequencies_hz": [2, 8], "trigger_slope": "positive"}),
    ],
)
def test_worker_rejects_invalid_external_sweep_arguments(command, arguments):
    sweep = {
        "start_frequency_hz": 2, "stop_frequency_hz": 8, "spacing": "linear", "sweep_time_s": 1,
    } if command == "configure-sine-sweep" else {}
    with pytest.raises(WorkerRequestValidationError) as error:
        validate_worker_command_request(
            _payload(
                command,
                {"amplitude_vpp": 0.1, **sweep, **arguments},
                context={"mode": "dry_run", "planning_model_id": "keysight-33521b"},
            ),
            worker_mode="simulate",
            allow_output_writes=True,
        )
    assert error.value.code == "invalid_arguments"


@pytest.mark.parametrize(
    ("command", "arguments", "expected_arguments"),
    [
        ("identify", {}, {}),
        ("status", {}, {}),
        ("readback-advanced", {}, {}),
        ("read-errors", {}, {"max_reads": 20}),
        (
            "configure-sine",
            {"frequency_hz": 1000, "amplitude_vpp": 0.1},
            {
                "frequency_hz": 1000,
                "amplitude_vpp": 0.1,
                "offset_v": 0,
                "phase_deg": 0.0,
                "load": "50",
            },
        ),
        (
            "configure-sine",
            {"frequency_hz": 1000, "high_level_v": 3.3, "low_level_v": 0.0},
            {
                "frequency_hz": 1000,
                "amplitude_vpp": 3.3,
                "offset_v": 1.65,
                "phase_deg": 0.0,
                "load": "50",
            },
        ),
        (
            "configure-sine-sweep",
            {
                "start_frequency_hz": 1000,
                "stop_frequency_hz": 10000,
                "spacing": "linear",
                "sweep_time_s": 1,
                "high_level_v": 3.3,
                "low_level_v": 0.0,
            },
            {
                "start_frequency_hz": 1000,
                "stop_frequency_hz": 10000,
                "spacing": "linear",
                "sweep_time_s": 1,
                "hold_time_s": 0,
                "return_time_s": 0,
                "amplitude_vpp": 3.3,
                "offset_v": 1.65,
                "phase_deg": 0.0,
                "load": "50",
            },
        ),
        (
            "configure-square-sweep",
            {
                "start_frequency_hz": 1000,
                "stop_frequency_hz": 30000,
                "spacing": "linear",
                "sweep_time_s": 1,
                "high_level_v": 3.3,
                "low_level_v": 0.0,
            },
            {
                "start_frequency_hz": 1000,
                "stop_frequency_hz": 30000,
                "spacing": "linear",
                "sweep_time_s": 1,
                "hold_time_s": 0,
                "return_time_s": 0,
                "amplitude_vpp": 3.3,
                "offset_v": 1.65,
                "phase_deg": 0.0,
                "duty_cycle_percent": 50,
                "load": "50",
            },
        ),
        (
            "configure-ramp-sweep",
            {
                "start_frequency_hz": 10000,
                "stop_frequency_hz": 1000,
                "spacing": "logarithmic",
                "sweep_time_s": 2,
                "amplitude_vpp": 0.1,
            },
            {
                "start_frequency_hz": 10000,
                "stop_frequency_hz": 1000,
                "spacing": "logarithmic",
                "sweep_time_s": 2,
                "hold_time_s": 0,
                "return_time_s": 0,
                "amplitude_vpp": 0.1,
                "offset_v": 0,
                "phase_deg": 0.0,
                "symmetry_percent": 100,
                "load": "50",
            },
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
            {
                "start_frequency_hz": 200000,
                "stop_frequency_hz": 1000,
                "spacing": "logarithmic",
                "sweep_time_s": 2,
                "hold_time_s": 0,
                "return_time_s": 0,
                "amplitude_vpp": 0.1,
                "offset_v": 0,
                "phase_deg": 0.0,
                "load": "50",
            },
        ),
        (
            "configure-square",
            {"frequency_hz": 1000, "amplitude_vpp": 0.1},
            {
                "frequency_hz": 1000,
                "amplitude_vpp": 0.1,
                "offset_v": 0,
                "phase_deg": 0.0,
                "duty_cycle_percent": 50,
                "load": "50",
            },
        ),
        (
            "configure-ramp",
            {"frequency_hz": 1000, "amplitude_vpp": 0.1},
            {
                "frequency_hz": 1000,
                "amplitude_vpp": 0.1,
                "offset_v": 0,
                "phase_deg": 0.0,
                "symmetry_percent": 100,
                "load": "50",
            },
        ),
        (
            "configure-triangle",
            {"frequency_hz": 1000, "amplitude_vpp": 0.1},
            {
                "frequency_hz": 1000,
                "amplitude_vpp": 0.1,
                "offset_v": 0,
                "phase_deg": 0.0,
                "load": "50",
            },
        ),
        (
            "configure-pulse",
            {"frequency_hz": 1000, "amplitude_vpp": 0.1, "pulse_width_s": 0.0001},
            {
                "frequency_hz": 1000,
                "amplitude_vpp": 0.1,
                "pulse_width_s": 0.0001,
                "offset_v": 0,
                "edge_time_s": 1e-8,
                "phase_deg": 0.0,
                "load": "50",
            },
        ),
        (
            "configure-dc",
            {"voltage_v": 1.5},
            {"voltage_v": 1.5, "load": "50"},
        ),
        (
            "configure-noise",
            {"amplitude_vpp": 0.1, "bandwidth_hz": 1_000_000},
            {
                "amplitude_vpp": 0.1,
                "bandwidth_hz": 1_000_000,
                "offset_v": 0,
                "load": "50",
            },
        ),
        (
            "configure-prbs",
            {"bit_rate_bps": 1_000_000, "amplitude_vpp": 0.1},
            {
                "bit_rate_bps": 1_000_000,
                "amplitude_vpp": 0.1,
                "pattern": "PN7",
                "offset_v": 0,
                "edge_time_s": 8.4e-9,
                "load": "50",
            },
        ),
        ("output", {"enabled": False}, {"enabled": False}),
    ],
)
def test_supported_command_matrix_preserves_envelope_and_adds_defaults(
    command, arguments, expected_arguments
):
    result = validate_worker_command_request(
        _payload(command, arguments),
        worker_mode="live",
        allow_output_writes=True,
    )

    assert isinstance(result, ValidatedWorkerCommand)
    assert result.schema_version == 3
    assert result.command == command
    if command not in {"identify", "read-errors"}:
        expected_arguments = {**expected_arguments, "channel": 1}
    assert result.arguments == expected_arguments
    assert result.job_id == "job-1"
    assert result.context == {"mode": "live"}


@pytest.mark.parametrize(
    ("payload", "expected_code"),
    [
        (None, "invalid_request"),
        ([], "invalid_request"),
        ({"command": "status", "context": {"mode": "live"}}, "invalid_request"),
        (_payload("status") | {"schema_version": True}, "invalid_request"),
        (_payload("status") | {"schema_version": "3"}, "invalid_request"),
        (_payload("status") | {"schema_version": 3.0}, "invalid_request"),
        (_payload("status") | {"schema_version": 1}, "invalid_request"),
        (_payload("status") | {"extra": True}, "invalid_request"),
        (_payload("status") | {"arguments": []}, "invalid_request"),
        (_payload("status") | {"job_id": 7}, "invalid_request"),
        (_payload("status") | {"context": []}, "invalid_context"),
    ],
)
def test_envelope_validation_rejects_malformed_requests(payload, expected_code):
    with pytest.raises(WorkerRequestValidationError) as error:
        validate_worker_command_request(
            payload,
            worker_mode="live",
            allow_output_writes=True,
        )

    assert error.value.code == expected_code


@pytest.mark.parametrize(
    ("context", "worker_mode"),
    [
        ({"mode": "live", "planning_model_id": "keysight-33521b"}, "live"),
        ({"mode": "simulate"}, "simulate"),
        (
            {
                "mode": "simulate",
                "expected_model_id": "keysight-33521b",
                "planning_model_id": "keysight-33521b",
            },
            "simulate",
        ),
        ({"mode": "dry_run"}, "live"),
        ({"mode": "live", "expected_model_id": "keysight-33522b"}, "live"),
        ({"mode": "simulate", "planning_model_id": "keysight-33521b"}, "live"),
        ({"mode": "live"}, "simulate"),
        ({"mode": "live", "unknown": True}, "live"),
    ],
    ids=[
        "live-planning-model",
        "simulate-missing-planning-model",
        "simulate-expected-model",
        "dry-run-missing-planning-model",
        "wrong-model-id",
        "simulate-worker-live-request",
        "live-worker-valid-request",
        "unknown-context-field",
    ],
)
def test_context_validation_rejects_invalid_contexts(context, worker_mode):
    with pytest.raises(WorkerRequestValidationError) as error:
        validate_worker_command_request(
            _payload("status", context=context),
            worker_mode=worker_mode,
            allow_output_writes=True,
        )

    assert error.value.code == "invalid_context"


@pytest.mark.parametrize(
    ("command", "arguments", "expected_code"),
    [
        ("list-resources", {}, "unsupported_command"),
        ("configure_sine_sweep", {}, "unsupported_command"),
        ("configure_square_sweep", {}, "unsupported_command"),
        ("configure_ramp_sweep", {}, "unsupported_command"),
        ("configure_triangle_sweep", {}, "unsupported_command"),
        ("status", {"extra": True}, "invalid_arguments"),
        ("configure-sine", {"frequency_hz": 1000}, "invalid_arguments"),
        ("configure-arbitrary", {
            "name": "SINC", "sample_rate_hz": 1e6, "amplitude_vpp": 1, "load_builtin": "true",
        }, "invalid_arguments"),
        (
            "configure-sine-sweep",
            {
                "start_frequency_hz": 1000,
                "stop_frequency_hz": 10000,
                "spacing": "linear",
                "sweep_time_s": 1,
                "high_level_v": 1.0,
            },
            "invalid_arguments",
        ),
        (
            "configure-square-sweep",
            {
                "start_frequency_hz": 1000,
                "spacing": "linear",
                "sweep_time_s": 1,
                "amplitude_vpp": 0.1,
            },
            "invalid_arguments",
        ),
        (
            "configure-ramp-sweep",
            {
                "start_frequency_hz": 1000,
                "stop_frequency_hz": 10000,
                "spacing": "linear",
                "sweep_time_s": 1,
                "high_level_v": 1.0,
            },
            "invalid_arguments",
        ),
        (
            "configure-triangle-sweep",
            {
                "start_frequency_hz": 1000,
                "stop_frequency_hz": 10000,
                "spacing": "linear",
                "sweep_time_s": 1,
                "amplitude_vpp": 0.1,
                "offset_v": 0,
                "high_level_v": 1.0,
                "low_level_v": 0.0,
            },
            "invalid_arguments",
        ),
        (
            "configure-triangle-sweep",
            {
                "start_frequency_hz": 1000,
                "stop_frequency_hz": 10000,
                "spacing": "linear",
                "sweep_time_s": 1,
                "amplitude_vpp": 0.1,
                "symmetry_percent": 50,
            },
            "invalid_arguments",
        ),
        ("read-errors", {"max_reads": 0}, "invalid_arguments"),
        ("read-errors", {"max_reads": 101}, "invalid_arguments"),
        ("read-errors", {"max_reads": True}, "invalid_arguments"),
        ("output", {"enabled": "true"}, "invalid_arguments"),
        ("output", {"enabled": False, "confirm_output": "yes"}, "invalid_arguments"),
        (
            "configure-pulse",
            {
                "frequency_hz": 1000,
                "amplitude_vpp": 0.1,
                "pulse_width_s": 0.0001,
                "leading_edge_s": 1e-8,
            },
            "invalid_arguments",
        ),
        (
            "configure-sine",
            {"frequency_hz": 1000, "high_level_v": 1.0},
            "invalid_arguments",
        ),
        (
            "configure-sine",
            {
                "frequency_hz": 1000,
                "amplitude_vpp": 0.1,
                "high_level_v": 1.0,
                "low_level_v": 0.0,
            },
            "invalid_arguments",
        ),
        (
            "configure-sine",
            {
                "frequency_hz": 1000,
                "high_level_v": None,
                "low_level_v": 0.0,
            },
            "invalid_arguments",
        ),
        (
            "configure-pulse",
            {
                "frequency_hz": 1000,
                "amplitude_vpp": 0.1,
                "pulse_width_s": 0.0001,
                "edge_time_s": 1e-8,
                "leading_edge_s": 1e-8,
                "trailing_edge_s": 1e-8,
            },
            "invalid_arguments",
        ),
    ],
)
def test_command_arguments_validation_rejects_invalid_arguments(
    command, arguments, expected_code
):
    with pytest.raises(WorkerRequestValidationError) as error:
        validate_worker_command_request(
            _payload(command, arguments),
            worker_mode="live",
            allow_output_writes=True,
        )

    assert error.value.code == expected_code


@pytest.mark.parametrize(
    ("worker_mode", "context", "command", "arguments", "allow_output_writes", "expected_code"),
    [
        (
            "live",
            {"mode": "live"},
            "configure-sine",
            _sine_arguments(),
            False,
            "live_write_not_allowed",
        ),
        (
            "live",
            {"mode": "live"},
            "configure-sine",
            _sine_arguments(),
            "false",
            "invalid_request",
        ),
        (
            "live",
            {"mode": "live"},
            "configure-sine",
            _sine_arguments(),
            True,
            None,
        ),
        (
            "live",
            {"mode": "live"},
            "output",
            {"enabled": True},
            False,
            "live_write_not_allowed",
        ),
        (
            "live",
            {"mode": "live"},
            "output",
            {"enabled": True},
            True,
            "output_confirmation_required",
        ),
        (
            "live",
            {"mode": "live"},
            "output",
            {"enabled": True, "confirm_output": True},
            True,
            None,
        ),
        (
            "live",
            {"mode": "live"},
            "output",
            {"enabled": False},
            False,
            None,
        ),
        (
            "simulate",
            {"mode": "simulate", "planning_model_id": "keysight-33521b"},
            "output",
            {"enabled": True},
            False,
            None,
        ),
        (
            "live",
            {"mode": "dry_run", "planning_model_id": "keysight-33521b"},
            "configure-sine",
            _sine_arguments(),
            False,
            None,
        ),
        (
            "live",
            {"mode": "dry_run", "planning_model_id": "keysight-33521b"},
            "identify",
            {},
            False,
            "unsupported_command",
        ),
    ],
)
def test_live_write_safety_and_dry_run_scope(
    worker_mode,
    context,
    command,
    arguments,
    allow_output_writes,
    expected_code,
):
    if expected_code is None:
        result = validate_worker_command_request(
            _payload(command, arguments, context=context),
            worker_mode=worker_mode,
            allow_output_writes=allow_output_writes,
        )
        assert isinstance(result, ValidatedWorkerCommand)
    else:
        with pytest.raises(WorkerRequestValidationError) as error:
            validate_worker_command_request(
                _payload(command, arguments, context=context),
                worker_mode=worker_mode,
                allow_output_writes=allow_output_writes,
            )
        assert error.value.code == expected_code
        if allow_output_writes == "false":
            assert str(error.value) == "allow_output_writes must be a boolean."


def test_configure_sine_delegates_to_core_and_converts_parameter_errors(monkeypatch):
    real_dry_run_sine = worker_commands.dry_run_sine
    calls = []

    def spy(*args, **kwargs):
        calls.append((args, kwargs))
        return real_dry_run_sine(*args, **kwargs)

    monkeypatch.setattr(worker_commands, "dry_run_sine", spy)

    result = validate_worker_command_request(
        _payload(
            "configure-sine",
            {**_sine_arguments(), "phase_deg": 90.0},
            context={
                "mode": "live",
                "expected_model_id": "keysight-33521b",
            },
        ),
        worker_mode="live",
        allow_output_writes=True,
    )
    assert isinstance(result, ValidatedWorkerCommand)
    assert calls[0][0] == ("keysight-33521b", 1000, 0.1, 0, "50", 90.0)
    assert calls[0][1] == {"channel": 1}

    with pytest.raises(WorkerRequestValidationError) as error:
        validate_worker_command_request(
            _payload(
                "configure-sine",
                {"frequency_hz": 0, "amplitude_vpp": 0.1},
                context={
                    "mode": "live",
                    "expected_model_id": "keysight-33521b",
                },
            ),
            worker_mode="live",
            allow_output_writes=True,
        )

    assert error.value.code == "invalid_arguments"
    assert str(error.value) == (
        "Sine frequency must be between 0.000001 Hz and 30000000 Hz."
    )


def test_validation_does_not_mutate_arguments_or_add_live_identity_guard():
    payload = _payload("configure-sine", _sine_arguments())
    original_payload = deepcopy(payload)

    result = validate_worker_command_request(
        payload,
        worker_mode="live",
        allow_output_writes=True,
    )

    assert payload == original_payload
    assert result.arguments == {
        "frequency_hz": 1000,
        "amplitude_vpp": 0.1,
        "offset_v": 0,
        "phase_deg": 0.0,
        "load": "50",
        "channel": 1,
    }
    assert result.arguments is not payload["arguments"]
    assert result.context == {"mode": "live"}
    assert "expected_model_id" not in result.context


@pytest.mark.parametrize(
    "model_id",
    ["keysight-33510b", "keysight-33512b", "keysight-33521b"],
)
@pytest.mark.parametrize("mode", ["simulate", "dry_run"])
def test_hardware_free_context_accepts_registered_planning_models(model_id, mode):
    result = validate_worker_command_request(
        _payload(
            "configure-sine",
            _sine_arguments(),
            context={"mode": mode, "planning_model_id": model_id},
        ),
        worker_mode="simulate" if mode == "simulate" else "live",
        allow_output_writes=False,
    )

    assert result.context["planning_model_id"] == model_id


@pytest.mark.parametrize("model_id", ["keysight-33510b", "keysight-33512b"])
def test_two_channel_registered_models_admit_hardware_free_channel_two(model_id):
    result = validate_worker_command_request(
        _payload(
            "configure-sine",
            {**_sine_arguments(), "channel": 2},
            context={"mode": "dry_run", "planning_model_id": model_id},
        ),
        worker_mode="live",
        allow_output_writes=False,
    )

    assert result.arguments["channel"] == 2


def test_single_channel_model_rejects_channel_two_through_core_validation():
    with pytest.raises(WorkerRequestValidationError) as error:
        validate_worker_command_request(
            _payload(
                "configure-sine",
                {**_sine_arguments(), "channel": 2},
                context={
                    "mode": "dry_run",
                    "planning_model_id": "keysight-33521b",
                },
            ),
            worker_mode="live",
            allow_output_writes=False,
        )

    assert error.value.code == "invalid_arguments"


@pytest.mark.parametrize("channel", [True, 1.0, "1", 0, -1])
def test_channel_requires_a_positive_integer(channel):
    with pytest.raises(WorkerRequestValidationError) as error:
        validate_worker_command_request(
            _payload("status", {"channel": channel}),
            worker_mode="live",
            allow_output_writes=False,
        )

    assert error.value.code == "invalid_arguments"


@pytest.mark.parametrize("command", ["identify", "read-errors"])
def test_non_channel_commands_reject_channel(command):
    with pytest.raises(WorkerRequestValidationError) as error:
        validate_worker_command_request(
            _payload(command, {"channel": 1}),
            worker_mode="live",
            allow_output_writes=False,
        )

    assert error.value.code == "invalid_arguments"


def test_live_without_expected_model_defers_model_dependent_validation():
    result = validate_worker_command_request(
        _payload(
            "configure-sine",
            {"frequency_hz": 0, "amplitude_vpp": 0.1, "channel": 99},
        ),
        worker_mode="live",
        allow_output_writes=True,
    )

    assert result.context == {"mode": "live"}
    assert result.arguments["channel"] == 99


def test_worker_publishes_expected_domain_commands():
    assert worker_commands.SUPPORTED_WORKER_COMMANDS == {
        "identify",
        "status",
        "read-errors",
        "readback-advanced",
        "readback-waveform",
        "readback-output",
        "readback-sync",
        "configure-sine",
        "configure-sine-sweep",
        "configure-square-sweep",
        "configure-ramp-sweep",
        "configure-triangle-sweep",
        "configure-square",
        "configure-ramp",
        "configure-triangle",
        "configure-pulse",
        "configure-dc",
        "configure-noise",
        "configure-prbs",
        "configure-sine-list-sweep",
        "configure-square-list-sweep",
        "configure-ramp-list-sweep",
        "configure-triangle-list-sweep",
        "configure-output",
        "configure-sync",
        "sync-output",
        "trigger",
        "upload-arbitrary",
        "configure-arbitrary",
        "configure-arbitrary-sequence",
        "list-arbitrary-memory",
        "clear-arbitrary-memory",
        "output",
        "run-software-sequence",
        "run-timed-output",
        "run-amplitude-ramp",
        "run-output-cycle",
        "run-waveform-sequence",
        "run-frequency-step",
        "apply-quick-output-preset",
        "phase-sync", "configure-frequency-coupling", "configure-voltage-coupling",
        "configure-tracking", "configure-combine", "update-coupled-frequency",
        "update-coupled-voltage", "configure-tracked-waveform", "dual-channel-status",
    }

def test_worker_advanced_readback_is_readonly_and_has_no_dry_run():
    validated = validate_worker_command_request(
        _payload("readback-advanced", {"channel": 2}),
        worker_mode="live",
        allow_output_writes=False,
    )
    assert validated.arguments["channel"] == 2
    with pytest.raises(WorkerRequestValidationError) as raised:
        validate_worker_command_request(
            _payload("readback-advanced", context={
                "mode": "dry_run", "planning_model_id": "keysight-33512b",
            }),
            worker_mode="live", allow_output_writes=False,
        )
    assert raised.value.code == "unsupported_command"


@pytest.mark.parametrize(("command", "arguments"), [
    ("trigger", {}),
    ("configure-output", {"polarity": "inverted"}),
    ("configure-sync", {"source_channel": 1, "mode": "normal", "polarity": "normal"}),
    ("configure-sine-list-sweep", {"frequencies_hz": [2, 5], "amplitude_vpp": 1}),
    ("upload-arbitrary", {"name": "WAVE", "path": None}),
    ("configure-arbitrary", {"name": "WAVE", "sample_rate_hz": 1000, "amplitude_vpp": 1}),
    ("configure-arbitrary-sequence", {"document": {}}),
    ("clear-arbitrary-memory", {"confirm_clear": True}),
])
def test_new_worker_write_commands_require_live_authorization(command, arguments, tmp_path):
    if command == "upload-arbitrary":
        arguments = dict(arguments, path=str(tmp_path / "wave.csv"))
    with pytest.raises(WorkerRequestValidationError) as error:
        validate_worker_command_request(
            _payload(command, arguments), worker_mode="live", allow_output_writes=False,
        )
    assert error.value.code == "live_write_not_allowed"


@pytest.mark.parametrize("arguments,allowed,error_code", [
    ({"state": "on", "confirm_output": True}, False, "live_write_not_allowed"),
    ({"state": "on"}, True, "output_confirmation_required"),
    ({"state": "on", "confirm_output": 1}, True, "invalid_arguments"),
    ({"state": "on", "confirm_output": True}, True, None),
    ({"state": "off"}, False, None),
    ({"state": "off", "channel": 1}, False, "invalid_arguments"),
    ({"state": True}, True, "invalid_arguments"),
    ({}, True, "invalid_arguments"),
])
def test_worker_sync_output_admission(arguments, allowed, error_code):
    request = _payload("sync-output", arguments)
    if error_code:
        with pytest.raises(WorkerRequestValidationError) as error:
            validate_worker_command_request(request, worker_mode="live", allow_output_writes=allowed)
        assert error.value.code == error_code
    else:
        admitted = validate_worker_command_request(
            request, worker_mode="live", allow_output_writes=allowed,
        )
        assert admitted.arguments == arguments


def test_worker_sync_configuration_admission_has_required_global_fields():
    arguments = {"source_channel": 2, "mode": "carrier", "polarity": "inverted"}
    context = {"mode": "dry_run", "planning_model_id": "keysight-33512b"}
    request = _payload("configure-sync", arguments, context=context)
    admitted = validate_worker_command_request(
        request, worker_mode="simulate", allow_output_writes=False,
    )
    assert admitted.arguments == arguments
    for invalid in (
        {key: value for key, value in arguments.items() if key != "polarity"},
        dict(arguments, channel=1),
    ):
        with pytest.raises(WorkerRequestValidationError) as error:
            validate_worker_command_request(
                _payload("configure-sync", invalid, context=context), worker_mode="simulate",
                allow_output_writes=False,
            )
        assert error.value.code == "invalid_arguments"


@pytest.mark.parametrize(("command", "arguments"), [
    ("trigger", {"channel": 1}),
    ("upload-arbitrary", {"name": "WAVE", "path": "relative.csv"}),
    ("upload-arbitrary", {"name": "WAVE", "path": "relative.csv", "samples": [0] * 8}),
    ("configure-arbitrary", {"name": "WAVE", "sample_rate_hz": {}, "amplitude_vpp": 1}),
    ("configure-arbitrary", {"name": "WAVE", "sample_rate_hz": 1000, "amplitude_vpp": []}),
    ("configure-arbitrary", {"name": "WAVE", "sample_rate_hz": 1000, "amplitude_vpp": 1, "offset_v": False}),
    ("configure-arbitrary", {"name": "WAVE", "sample_rate_hz": 1000, "amplitude_vpp": 1, "load": {}}),
    ("configure-arbitrary-sequence", {"document": "sequence.json"}),
    ("clear-arbitrary-memory", {"confirm_clear": 1}),
    ("configure-dc", {"voltage_v": 1, "verify_readback": True}),
    ("configure-sine", {"frequency_hz": 100, "amplitude_vpp": 1, "verify_readback": True}),
    ("configure-sine", {"frequency_hz": 100, "amplitude_vpp": 1, "am": {"unknown": True}}),
])
def test_new_worker_fields_reject_unsupported_shapes(command, arguments):
    with pytest.raises(WorkerRequestValidationError) as error:
        validate_worker_command_request(
            _payload(command, arguments), worker_mode="live", allow_output_writes=True,
        )
    assert error.value.code == "invalid_arguments"


def test_memory_listing_worker_live_admission_is_read_only():
    request = validate_worker_command_request(
        _payload("list-arbitrary-memory", {"channel": 2}),
        worker_mode="live", allow_output_writes=False,
    )
    assert request.arguments == {"channel": 2}


@pytest.mark.parametrize("am", [
    {"shape": "square"},
    {"modulation_frequency_hz": 100, "depth_percent": 50, "shape": "up_ramp"},
    {"modulation_frequency_hz": 100, "depth_percent": 50, "shape": None},
])
def test_worker_rejects_invalid_nested_modulation_shape(am):
    with pytest.raises(WorkerRequestValidationError) as error:
        validate_worker_command_request(
            _payload(
                "configure-sine",
                {**_sine_arguments(), "am": am},
                context={"mode": "dry_run", "planning_model_id": "keysight-33521b"},
            ),
            worker_mode="simulate",
            allow_output_writes=False,
        )
    assert error.value.code == "invalid_arguments"


def test_worker_reuses_core_for_incompatible_advanced_groups():
    with pytest.raises(WorkerRequestValidationError) as error:
        validate_worker_command_request(
            _payload(
                "configure-sine",
                {
                    **_sine_arguments(),
                    "am": {"modulation_frequency_hz": 200, "depth_percent": 10},
                    "burst": {"mode": "gated"},
                },
                context={"mode": "simulate", "planning_model_id": "keysight-33521b"},
            ),
            worker_mode="simulate", allow_output_writes=False,
        )
    assert error.value.code == "invalid_arguments"


@pytest.mark.parametrize(("command", "arguments"), [
    ("configure-sine", {"burst": {"mode": "counted", "count": 3, "trigger_delay_s": None}}),
    ("configure-sine", {"burst": {"mode": "gated", "trigger_delay_s": 0}}),
    ("configure-sine-sweep", {"trigger_delay_s": True}),
    ("configure-sine-sweep", {"trigger_delay_s": "0.1"}),
    ("configure-sine-list-sweep", {"trigger_delay_s": 0}),
])
def test_worker_rejects_invalid_trigger_delay_arguments(command, arguments):
    if command == "configure-sine-sweep":
        arguments = {
            "start_frequency_hz": 2, "stop_frequency_hz": 8, "spacing": "linear",
            "sweep_time_s": 1, "amplitude_vpp": 0.1, **arguments,
        }
    elif command == "configure-sine-list-sweep":
        arguments = {"frequencies_hz": [2, 8], "amplitude_vpp": 0.1, **arguments}
    else:
        arguments = {**_sine_arguments(), **arguments}

    with pytest.raises(WorkerRequestValidationError, match="trigger_delay_s|Invalid burst object"):
        validate_worker_command_request(
            _payload(
                command, arguments,
                context={"mode": "dry_run", "planning_model_id": "keysight-33521b"},
            ),
            worker_mode="simulate", allow_output_writes=True,
        )


@pytest.mark.parametrize(("mode", "action", "values", "allow_writes", "expected"), [
    ("live", "output", {"enabled": False}, False, "live_write_not_allowed"),
    ("live", "output", {"enabled": True}, True, "output_confirmation_required"),
    ("live", "upload-arbitrary", {"name": "WAVE", "path": "wave.csv"}, True, "invalid_arguments"),
    ("simulate", "upload-arbitrary", {"name": "WAVE", "path": "wave.csv"}, True, "invalid_arguments"),
    ("simulate", "wait", {"seconds": True}, True, "invalid_arguments"),
])
def test_software_sequence_admission_applies_nested_safety(mode, action, values, allow_writes, expected):
    context = {"mode": mode}
    if mode == "simulate":
        context["planning_model_id"] = "keysight-33521b"
    payload = _payload("run-software-sequence", {"document": {
        "version": 1, "steps": [{"action": action, "arguments": values}],
    }}, context=context)
    with pytest.raises(WorkerRequestValidationError) as caught:
        validate_worker_command_request(payload, worker_mode=mode, allow_output_writes=allow_writes)
    assert caught.value.code == expected


def test_software_sequence_admits_explicit_live_output_confirmation():
    payload = _payload("run-software-sequence", {
        "document": {"version": 1, "steps": [{"action": "output", "arguments": {"enabled": True}}]},
        "confirm_output": True,
    })
    validated = validate_worker_command_request(payload, worker_mode="live", allow_output_writes=True)
    assert validated.arguments == payload["arguments"]


def test_frequency_step_requires_explicit_live_output_confirmation():
    arguments = {"start_frequency_hz": 1000, "stop_frequency_hz": 3000, "frequency_step_hz": 1000, "dwell_s": 1}
    payload = _payload("run-frequency-step", arguments)
    with pytest.raises(WorkerRequestValidationError) as caught:
        validate_worker_command_request(payload, worker_mode="live", allow_output_writes=True)
    assert caught.value.code == "output_confirmation_required"
    arguments["confirm_output"] = True
    validated = validate_worker_command_request(payload, worker_mode="live", allow_output_writes=True)
    assert validated.arguments == arguments


def test_worker_dual_channel_scope_and_group_output():
    arguments = {"channel": "all", "enabled": False}
    request = validate_worker_command_request(
        _payload("output", arguments, context={"mode": "dry_run", "planning_model_id": "keysight-33512b"}),
        worker_mode="simulate", allow_output_writes=False,
    )
    assert request.arguments == arguments
    # A one-channel planning model still cannot plan a group operation.
    with pytest.raises(WorkerRequestValidationError):
        validate_worker_command_request(
            _payload("output", arguments, context={
                "mode": "dry_run", "planning_model_id": "keysight-33521b",
            }),
            worker_mode="simulate", allow_output_writes=True,
        )
    # Product Live group OFF is admitted without write authorization;
    # group ON keeps both authorization and explicit confirmation.
    live_off = validate_worker_command_request(
        _payload("output", arguments), worker_mode="live", allow_output_writes=False,
    )
    assert live_off.arguments == arguments
    for allow, on_arguments, code in (
        (False, {"channel": "all", "enabled": True, "confirm_output": True},
         "live_write_not_allowed"),
        (True, {"channel": "all", "enabled": True}, "output_confirmation_required"),
    ):
        with pytest.raises(WorkerRequestValidationError) as error:
            validate_worker_command_request(
                _payload("output", on_arguments), worker_mode="live",
                allow_output_writes=allow,
            )
        assert error.value.code == code
    admitted = validate_worker_command_request(
        _payload("output", {"channel": "all", "enabled": True, "confirm_output": True}),
        worker_mode="live", allow_output_writes=True,
    )
    assert admitted.arguments["enabled"] is True


@pytest.mark.parametrize("command", ["readback-waveform", "readback-output", "readback-sync"])
def test_settings_readback_commands_are_product_live_in_worker(command):
    for context, worker_mode in (
        ({"mode": "simulate", "planning_model_id": "keysight-33521b"}, "simulate"),
        ({"mode": "live"}, "live"),
    ):
        validated = validate_worker_command_request(
            _payload(command, context=context),
            worker_mode=worker_mode, allow_output_writes=False,
        )
        assert validated.command == command
    with pytest.raises(WorkerRequestValidationError) as error:
        validate_worker_command_request(
            _payload(command, context={
                "mode": "dry_run", "planning_model_id": "keysight-33521b",
            }),
            worker_mode="simulate", allow_output_writes=True,
        )
    assert error.value.code == "unsupported_command"


def test_worker_product_live_dual_arbitrary_and_other_channel_admission():
    # Dual writes and other-channel modulation are Product Live, but stay
    # behind allow_output_writes; reads need no authorization.
    dual_write = ("configure-tracking", {"mode": "on", "reference_channel": 1})
    other_channel = ("configure-sine", {
        **_sine_arguments(),
        "am": {"source": "ch2", "depth_percent": 50},
    })
    for command, arguments in (dual_write, other_channel):
        with pytest.raises(WorkerRequestValidationError) as error:
            validate_worker_command_request(
                _payload(command, arguments), worker_mode="live",
                allow_output_writes=False,
            )
        assert error.value.code == "live_write_not_allowed"
        admitted = validate_worker_command_request(
            _payload(command, arguments), worker_mode="live",
            allow_output_writes=True,
        )
        assert admitted.command == command
    for command, arguments in (
        ("dual-channel-status", {}),
        ("list-arbitrary-memory", {"channel": 1}),
    ):
        admitted = validate_worker_command_request(
            _payload(command, arguments), worker_mode="live",
            allow_output_writes=False,
        )
        assert admitted.command == command
    # Arbitrary Clear keeps its explicit confirmation in Product Live.
    with pytest.raises(WorkerRequestValidationError) as error:
        validate_worker_command_request(
            _payload("clear-arbitrary-memory", {"confirm_clear": False}),
            worker_mode="live", allow_output_writes=True,
        )
    assert error.value.code == "invalid_arguments"
    # An expected model that cannot do the operation is rejected at
    # admission; the detected identity remains authoritative at execution.
    with pytest.raises(WorkerRequestValidationError) as error:
        validate_worker_command_request(
            _payload("configure-tracking", {"mode": "on"}, context={
                "mode": "live", "expected_model_id": "keysight-33521b",
            }),
            worker_mode="live", allow_output_writes=True,
        )
    assert error.value.code == "invalid_arguments"


def test_worker_live_software_sequence_joint_step_requires_write_authorization():
    payload = _payload("run-software-sequence", {"document": {
        "version": 1,
        "steps": [{"action": "configure-tracking", "arguments": {"mode": "on"}}],
    }})
    with pytest.raises(WorkerRequestValidationError) as error:
        validate_worker_command_request(
            payload, worker_mode="live", allow_output_writes=False,
        )
    assert error.value.code == "live_write_not_allowed"
    validated = validate_worker_command_request(
        payload, worker_mode="live", allow_output_writes=True,
    )
    assert validated.command == "run-software-sequence"


def test_worker_live_software_sequence_admits_read_only_arbitrary_step():
    payload = _payload("run-software-sequence", {"document": {
        "version": 1,
        "steps": [{"action": "list-arbitrary-memory", "arguments": {"channel": 1}}],
    }})
    validated = validate_worker_command_request(
        payload, worker_mode="live", allow_output_writes=False,
    )
    assert validated.command == "run-software-sequence"
