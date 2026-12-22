import json
from threading import Event, Thread

import pytest

from wavegen_tool_core import (
    Simulated33521BState,
    SimulatedResource,
    SimulatedResourceManager,
    WorkflowProgress,
    run_software_sequence,
    set_output,
)
from wavegen_tool_core import visa
from wavegen_tool_core.errors import SoftwareSequenceCancelled, WavegenError
from wavegen_tool_core.identity import SUPPORT_POLICY_MODE_PRODUCT, SUPPORT_POLICY_MODE_VALIDATION
from wavegen_tool_core.simulator import SimulatedResourceManagerFactory
from wavegen_tool_core.software_sequence import SoftwareSequenceError

MODEL = "keysight-33512b"


def _step(action, **arguments):
    return {"action": action, "arguments": arguments}


def _document(*steps, loops=1):
    return {"version": 1, "loop_count": loops, "steps": list(steps)}


SINE = _step("configure-sine", frequency_hz=1000, amplitude_vpp=0.1)
ON = _step("output", enabled=True)
WAIT = _step("wait", seconds=0)


@pytest.fixture
def fake_instrument(monkeypatch, request):
    state = Simulated33521BState(model_id=getattr(request, "param", MODEL))
    writes = []
    queries = []

    class Session(SimulatedResource):
        def write(self, command):
            writes.append(command)
            super().write(command)

        def query(self, command):
            queries.append(command)
            return super().query(command)

    class Manager(SimulatedResourceManager):
        def open_resource(self, name):
            return Session(state)

    monkeypatch.setattr(visa, "create_resource_manager", lambda backend: Manager(state))
    return state, writes, queries


def test_plan_validates_the_maximum_without_expanding_or_touching_visa(monkeypatch):
    def forbidden(backend):
        pytest.fail("Dry-run opened VISA")

    monkeypatch.setattr(visa, "create_resource_manager", forbidden)
    events = []
    outputs = []
    result = run_software_sequence(
        _document(*([WAIT] * 100), loops=10_000), model=MODEL,
        progress_callback=events.append, output_observer=lambda *event: outputs.append(event),
    )
    assert events == []
    assert outputs == []
    assert result["status"] == "planned"
    assert result["execution_units"] == 1_000_000
    assert len(result["steps"]) == 100
    assert result["cleanup"] is None

    result = run_software_sequence(_document(SINE, ON, _step("status")), model=MODEL)
    assert result["steps"][1]["enabled"] is True
    assert "output_state" not in result["steps"][2]


@pytest.mark.parametrize(
    "document",
    [
        {"version": True, "steps": [WAIT]},
        _document(WAIT, loops=1.0),
        _document(WAIT, loops=10_001),
        _document(*([WAIT] * 251)),
        _document(*([WAIT] * 101), loops=10_000),
        _document(_step("run-software-sequence")),
        _document(_step("run-sine-list-sweep-once", frequencies_hz=[1000], dwell_s=1, amplitude_vpp=0.1)),
        _document(_step("configure-sync")),
        _document(_step("clear-arbitrary-memory", confirm_clear=True)),
        _document(_step("wait", seconds=True)),
        _document(_step("wait", seconds=float("inf"))),
        _document(_step("wait", seconds=10**20)),
        _document(_step("configure-sine", frequency_hz="1000", amplitude_vpp=0.1)),
        _document(_step("output", enabled="on")),
        _document(_step("output", enabled=True, confirm_output=True)),
        _document(_step("upload-arbitrary", channel=1, name="WAVE", path="wave.csv"), loops=2),
        _document(
            _step("upload-arbitrary", channel=1, name="WAVE", path="wave.csv"),
            _step("upload-arbitrary", channel=1, name="wave", path="wave.csv"),
        ),
    ],
)
def test_rejects_invalid_document(document):
    with pytest.raises(WavegenError):
        run_software_sequence(document, model=MODEL)


@pytest.mark.parametrize(
    ("entry", "action"),
    [
        ([], None),
        ({"action": "status", "unknown": True}, "status"),
        ({"action": "unknown-command"}, "unknown-command"),
        ({"action": "private/sequence.json"}, None),
        ({"action": "status", "arguments": []}, "status"),
    ],
)
def test_malformed_step_reports_location_without_execution(entry, action):
    with pytest.raises(SoftwareSequenceError) as caught:
        run_software_sequence(_document(ON, entry, loops=2), model=MODEL)
    details = caught.value.details
    assert details["completed_loops"] == details["completed_step_executions"] == 0
    assert details["cleanup"] is None
    failed = details["failed_step"]
    assert (failed["loop"], failed["step"], failed["action"]) == (1, 2, action)
    assert failed["error"]["code"] == "waveform_parameter_error"


@pytest.mark.parametrize(
    ("action", "arguments", "mode", "field", "expected"),
    [
        (
            "configure-sine",
            {"frequency_hz": 1000, "am": {"modulation_frequency_hz": 100, "depth_percent": 50}},
            "AM", "depth_percent", 50,
        ),
        (
            "configure-sine-sweep",
            {"start_frequency_hz": 2, "stop_frequency_hz": 8, "spacing": "linear", "sweep_time_s": 1},
            "SWEEP", "stop_frequency_hz", 8,
        ),
        (
            "configure-sine-list-sweep",
            {"frequencies_hz": [2, 4, 8], "dwell_s": 1},
            "LIST", "frequencies_hz", [2, 4, 8],
        ),
    ],
)
def test_channel_two_advanced_readback_is_planned_and_executed(
    action, arguments, mode, field, expected
):
    document = _document(
        _step(action, channel=2, amplitude_vpp=0.1, verify_readback=True, **arguments),
        _step("readback-advanced", channel=2),
    )
    plan = run_software_sequence(document, model=MODEL)
    assert plan["status"] == "planned"
    assert plan["channels"] == [2]

    factory = SimulatedResourceManagerFactory(Simulated33521BState(model_id=MODEL))
    result = run_software_sequence(
        document, resource=factory.resource_name, resource_manager_factory=factory
    )
    assert result["completed_step_executions"] == 2
    readback = result["results"][1]
    assert readback["channel"] == 2
    assert readback["advanced_mode"] == mode
    assert readback["settings"][field] == expected


def test_simulator_keeps_arbitrary_memory_and_channel_context(tmp_path):
    path = tmp_path / "wave.csv"
    path.write_text("0\n" * 8, encoding="utf-8")
    playback = {"name": "WAVE", "sample_rate_hz": 1e6, "amplitude_vpp": 0.1}
    native = {
        **playback,
        "version": 1,
        "name": "NATIVE",
        "trigger_source": "bus",
        "steps": [{"waveform": "WAVE", "play_control": "once"}],
    }
    document = _document(
        _step("upload-arbitrary", channel=2, name="WAVE", path=str(path)),
        _step("configure-arbitrary", channel=2, **playback),
        _step("configure-arbitrary-sequence", channel=2, document=native),
        _step("list-arbitrary-memory", channel=2),
        _step("list-arbitrary-memory", channel=1),
    )
    factory = SimulatedResourceManagerFactory(Simulated33521BState(model_id=MODEL))
    result = run_software_sequence(
        document, resource=factory.resource_name, resource_manager_factory=factory
    )
    assert result["completed_step_executions"] == 5
    assert {"WAVE", "NATIVE.seq"} <= set(result["results"][3]["names"])
    assert {"WAVE", "NATIVE.seq"}.isdisjoint(result["results"][4]["names"])
    assert str(path) not in json.dumps(result)
    with pytest.raises(SoftwareSequenceError, match="Arbitrary"):
        run_software_sequence(_document(_step("list-arbitrary-memory")), model="keysight-33510b")
    with pytest.raises(SoftwareSequenceError, match="Channel 2"):
        run_software_sequence(document, model="keysight-33521b")


def test_loop_order_and_bounded_results():
    factory = SimulatedResourceManagerFactory(Simulated33521BState(model_id=MODEL))
    result = run_software_sequence(
        _document(WAIT, _step("status"), loops=101),
        resource=factory.resource_name,
        resource_manager_factory=factory,
    )
    assert result["completed_loops"] == 101
    assert result["completed_step_executions"] == 202
    assert len(result["results"]) == 200
    assert [(row["loop"], row["step"], row["action"]) for row in result["results"][:4]] == [
        (1, 1, "wait"),
        (1, 2, "status"),
        (2, 1, "wait"),
        (2, 2, "status"),
    ]


@pytest.mark.parametrize(
    ("later", "message"),
    [
        (_step("configure-sine", frequency_hz=25e6, amplitude_vpp=0.1), "frequency"),
        (
            _step(
                "configure-sine",
                frequency_hz=1000,
                amplitude_vpp=0.1,
                am={"modulation_frequency_hz": 100, "depth_percent": 50, "shape": "noise"},
            ),
            "shape",
        ),
        (
            _step(
                "configure-sine",
                frequency_hz=1000,
                amplitude_vpp=0.1,
                burst={"mode": "counted", "count": 2, "period_s": 0.02, "trigger_delay_s": 1e-9},
            ),
            "trigger delay",
        ),
        (_step("upload-arbitrary", name="WAVE", path="missing.csv"), "UTF-8"),
    ],
)
def test_later_live_rejection_precedes_all_writes(fake_instrument, later, message):
    state, writes, _ = fake_instrument
    with pytest.raises(SoftwareSequenceError, match=message) as caught:
        run_software_sequence(_document(SINE, ON, later), resource=state.resource_name)
    assert caught.value.details["failed_step"]["step"] == 3
    assert writes == []


def test_global_trigger_checks_the_other_active_channel(fake_instrument):
    state, writes, _ = fake_instrument
    set_output(state.resource_name, "on", channel=2)
    writes.clear()
    outputs = {}

    def observe(_identity, channel, value):
        outputs[channel] = value

    with pytest.raises(WavegenError, match="Channel 2.*OFF"):
        run_software_sequence(
            _document(SINE, _step("trigger")), resource=state.resource_name,
            output_observer=observe,
        )
    assert outputs[1] == "off" and outputs[2] == "on"
    assert writes == []
    result = run_software_sequence(_document(SINE, ON), resource=state.resource_name)
    assert result["cleanup"]["confirmed_off_channels"] == [1]
    assert not any(command.startswith("OUTPut2 ") for command in writes)


def test_live_coupling_guard_precedes_writes(fake_instrument, monkeypatch):
    state, writes, _ = fake_instrument
    original = SimulatedResource.query
    monkeypatch.setattr(
        SimulatedResource,
        "query",
        lambda session, command: (
            "1" if command == "SOURce1:FREQuency:COUPle:STATe?" else original(session, command)
        ),
    )
    with pytest.raises(WavegenError, match="coupling"):
        run_software_sequence(_document(SINE, _step("status")), resource=state.resource_name)
    assert writes == []


@pytest.mark.parametrize("interrupt_after_cleanup", [False, True])
def test_failed_on_is_cleaned_up_and_original_and_cleanup_errors_survive(
    fake_instrument, monkeypatch, interrupt_after_cleanup,
):
    state, writes, _ = fake_instrument
    original = SimulatedResource.write

    def fail_after_on(session, command):
        if command == "OUTPut1 OFF":
            raise OSError("OFF failed")
        original(session, command)
        if command == "OUTPut1 ON":
            raise OSError("ON reply lost")

    monkeypatch.setattr(SimulatedResource, "write", fail_after_on)
    events = []

    def observer(progress):
        events.append(progress)
        if interrupt_after_cleanup and (progress.phase, progress.checkpoint) == ("cleanup", "completed"):
            raise KeyboardInterrupt

    with pytest.raises(SoftwareSequenceError) as caught:
        run_software_sequence(
            _document(ON, SINE), resource=state.resource_name, progress_callback=observer,
        )
    if interrupt_after_cleanup:
        assert caught.value.code == "interrupted"
        original_error = caught.value.__cause__
        assert isinstance(original_error, SoftwareSequenceError)
        assert original_error.code == "visa_write_error"
        assert original_error.details == caught.value.details
        assert original_error.cleanup_errors == caught.value.cleanup_errors
    else:
        assert caught.value.code == "visa_write_error"
    assert [(e.phase, e.checkpoint) for e in events] == [
        ("preflight", "started"), ("preflight", "completed"),
        ("execution", "started"), ("cleanup", "started"), ("cleanup", "completed"),
    ]
    assert all(e.completed_step_executions == 0 for e in events)
    details = caught.value.details
    assert writes == ["OUTPut1 ON", "OUTPut1 OFF"]
    assert details["completed_step_executions"] == 0
    assert details["failed_step"]["error"]["code"] == "visa_write_error"
    assert details["cleanup"]["confirmed_off_channels"] == []
    assert len(details["cleanup"]["errors"]) == 2


@pytest.mark.parametrize("step,failed_query,expected_state", [
    (_step("configure-pulse", frequency_hz=1000, amplitude_vpp=0.1, pulse_width_s=100e-6),
     "SOURce1:FUNCtion?", "on"),
    (_step("configure-sine-sweep", start_frequency_hz=100, stop_frequency_hz=5000, spacing="linear",
           sweep_time_s=0.1, amplitude_vpp=0.1, verify_readback=True),
     "SOURce1:FREQuency:STARt?", None),
    (_step("configure-ramp-list-sweep", frequencies_hz=[100, 200], dwell_s=0.1,
           amplitude_vpp=0.1, verify_readback=True), "SOURce1:LIST:FREQuency?", None),
])
def test_failed_configuration_before_on_attempts_and_confirms_cleanup(
    fake_instrument, monkeypatch, step, failed_query, expected_state,
):
    state, writes, _ = fake_instrument
    write = SimulatedResource.write

    def unexpected_on(session, command):
        write(session, command)
        if writes == ["OUTPut1 OFF"]:
            state.ch1.output_enabled = True

    query = SimulatedResource.query

    def fail_readback(session, command):
        if command == failed_query and state.ch1.output_enabled:
            raise TimeoutError()
        return query(session, command)

    monkeypatch.setattr(SimulatedResource, "write", unexpected_on)
    monkeypatch.setattr(SimulatedResource, "query", fail_readback)
    with pytest.raises(SoftwareSequenceError) as error:
        run_software_sequence(_document(step), resource=state.resource_name)
    assert isinstance(error.value.cause, visa.WaveformVerificationError)
    assert error.value.cause.output_state == expected_state
    assert error.value.details["cleanup"]["attempted_channels"] == [1]
    assert error.value.details["cleanup"]["confirmed_off_channels"] == [1]
    assert writes.count("OUTPut1 OFF") == 2 and not state.ch1.output_enabled


def test_cleanup_failure_alone_fails_the_run_and_checks_other_channel(fake_instrument, monkeypatch):
    state, writes, _ = fake_instrument
    original = SimulatedResource.write

    def lose_off(session, command):
        if command != "OUTPut1 OFF":
            original(session, command)

    monkeypatch.setattr(SimulatedResource, "write", lose_off)
    with pytest.raises(SoftwareSequenceError) as caught:
        run_software_sequence(
            _document(ON, _step("output", channel=2, enabled=True)), resource=state.resource_name
        )
    assert caught.value.code == "visa_cleanup_error"
    assert caught.value.details["cleanup"]["confirmed_off_channels"] == [2]
    assert writes == ["OUTPut1 ON", "OUTPut2 ON", "OUTPut1 OFF", "OUTPut2 OFF"]


def test_contributor_arbitrary_still_requires_exact_live_identity(fake_instrument):
    state, writes, _ = fake_instrument
    document = _document(_step("list-arbitrary-memory"))
    options = {
        "resource": state.resource_name,
        "support_policy_mode": SUPPORT_POLICY_MODE_VALIDATION,
    }
    with pytest.raises(WavegenError, match="exact expected model"):
        run_software_sequence(document, **options)
    with pytest.raises(WavegenError, match="expected"):
        run_software_sequence(document, expected_model_id="keysight-33521b", **options)
    result = run_software_sequence(document, expected_model_id=MODEL, **options)
    assert result["results"][0]["names"]
    assert writes == []


@pytest.mark.parametrize("start,stop,expected", [
    (0.1, 0.25, [0.1, 0.2, 0.25]),
    (0.25, 0.1, [0.25, 0.15, 0.1]),
    (0.1, 0.1, [0.1]),
])
def test_amplitude_ramp_keeps_output_on_through_each_update(
    fake_instrument, monkeypatch, start, stop, expected,
):
    from wavegen_tool_core import run_basic_workflow

    state, writes, _ = fake_instrument
    state.ch1.autorange_enabled = False
    held = []

    def dwell(seconds):
        assert seconds == 2
        assert state.ch1.output_enabled
        held.append(state.ch1.amplitude_vpp)

    monkeypatch.setattr("wavegen_tool_core.software_sequence.time.sleep", dwell)
    result = run_basic_workflow(
        "run-amplitude-ramp",
        {"start_vpp": start, "stop_vpp": stop, "step_vpp": 0.1, "dwell_s": 2},
        resource=state.resource_name, support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
        expected_model_id=MODEL,
    )

    assert held == expected
    assert writes.count("OUTPut1 ON") == 1
    effects = writes[writes.index("OUTPut1 ON") + 1:writes.index("OUTPut1 OFF", 1)]
    assert effects == [f"SOURce1:VOLTage {point:g}" for point in expected[1:]]
    assert all("RANGe:AUTO" not in command for command in writes)
    assert state.ch1.autorange_enabled is False
    assert result["cleanup"]["confirmed_off_channels"] == [1]


def test_amplitude_ramp_bounds_and_product_live(fake_instrument):
    from wavegen_tool_core import run_basic_workflow

    state, writes, queries = fake_instrument
    action = "run-amplitude-ramp"
    arguments = {"start_vpp": 0.01, "stop_vpp": 1.24, "step_vpp": 0.01, "dwell_s": 1}
    result = run_basic_workflow(action, arguments, model=MODEL)
    assert result["step_count"] == 250
    assert result["total_wait_seconds"] == 124
    assert result["steps"][-3]["amplitude_vpp"] == 1.24
    at_limit = arguments | {"stop_vpp": 0.02, "dwell_s": 300}
    assert run_basic_workflow(action, at_limit, model=MODEL)["total_wait_seconds"] == 600

    for overrides in (
        {"stop_vpp": 1.25}, {"dwell_s": 5}, {"step_vpp": 0},
        {"stop_vpp": 11, "step_vpp": 10},
    ):
        with pytest.raises(WavegenError):
            run_basic_workflow(action, arguments | overrides, model=MODEL)

    # Product Live admits Amplitude Ramp without Contributor Validation.
    result = run_basic_workflow(
        action, arguments | {"stop_vpp": 0.01, "dwell_s": 0.01},
        resource=state.resource_name,
    )
    assert result["status"] == "completed"
    assert result["cleanup"]["confirmed_off_channels"] == [1]
    assert writes.count("OUTPut1 ON") == 1
    assert writes[-1] == "OUTPut1 OFF"
    assert not state.ch1.output_enabled


def test_amplitude_ramp_error_attempts_safe_off(fake_instrument, monkeypatch):
    from wavegen_tool_core import run_basic_workflow

    state, writes, _ = fake_instrument

    def fail_update(*args, **kwargs):
        assert state.ch1.output_enabled
        raise visa.VisaWriteError("Amplitude write failed.")

    monkeypatch.setattr(visa, "update_sine_amplitude", fail_update)
    monkeypatch.setattr("wavegen_tool_core.software_sequence.time.sleep", lambda _: None)
    with pytest.raises(SoftwareSequenceError) as failure:
        run_basic_workflow(
            "run-amplitude-ramp",
            {"start_vpp": 0.1, "stop_vpp": 0.2, "step_vpp": 0.1, "dwell_s": 1},
            resource=state.resource_name, support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
            expected_model_id=MODEL,
        )
    assert failure.value.details["cleanup"]["confirmed_off_channels"] == [1]
    assert writes[-1] == "OUTPut1 OFF"
    assert not state.ch1.output_enabled


@pytest.mark.parametrize("policy", [SUPPORT_POLICY_MODE_PRODUCT, SUPPORT_POLICY_MODE_VALIDATION])
def test_basic_workflows_schedule_existing_operations(fake_instrument, monkeypatch, policy):
    from wavegen_tool_core import run_basic_workflow

    state, writes, _ = fake_instrument
    observed = []
    monkeypatch.setattr(
        "wavegen_tool_core.software_sequence.time.sleep",
        lambda seconds: observed.append((seconds, state.ch1.output_enabled, state.ch1.active_function)),
    )
    sine = {"action": "configure-sine", "arguments": {"frequency_hz": 1000, "amplitude_vpp": 0.1}}
    square = {"action": "configure-square", "arguments": sine["arguments"]}
    options = dict(resource=state.resource_name, support_policy_mode=policy, expected_model_id=MODEL)
    run_basic_workflow("run-timed-output", {"waveform": sine, "duration_s": 2}, **options)
    run_basic_workflow("run-output-cycle", {"on_s": 3, "off_s": 4, "cycles": 2}, **options)
    switch = run_basic_workflow("run-waveform-sequence", {"waveforms": [
        {"waveform": sine, "duration_s": 5}, {"waveform": square, "duration_s": 6},
    ]}, **options)
    assert observed == [
        (2, True, "SIN"), (3, True, "SIN"), (4, False, "SIN"),
        (3, True, "SIN"), (4, False, "SIN"), (5, True, "SIN"), (6, True, "SQUARE"),
    ]
    assert [step["output_state"] for step in switch["results"] if step["action"] == "output"] == [
        "on", "off", "on", "off",
    ]
    assert switch["cleanup"]["confirmed_off_channels"] == [1]
    assert writes[-1] == "OUTPut1 OFF"
    on_count = writes.count("OUTPut1 ON")
    state.ch1.square_duty_cycle_percent = 35
    preset = run_basic_workflow("apply-quick-output-preset", {"preset": "square"}, **options)
    assert preset["cleanup"]["confirmed_off_channels"] == [1]
    assert state.ch1.square_duty_cycle_percent == 50
    assert writes.count("OUTPut1 ON") == on_count


@pytest.mark.parametrize(("action", "query_header", "reply", "policy"), [
    ("run-timed-output", "SOURce1:FREQuency?", "500", SUPPORT_POLICY_MODE_VALIDATION),
    ("run-timed-output", "SOURce1:FREQuency?", "500", SUPPORT_POLICY_MODE_PRODUCT),
    ("run-waveform-sequence", "SOURce1:FREQuency?", "500", SUPPORT_POLICY_MODE_VALIDATION),
    ("run-amplitude-ramp", "SOURce1:VOLTage?", "0.08", SUPPORT_POLICY_MODE_VALIDATION),
    ("run-amplitude-ramp-descending", "SOURce1:VOLTage?", "0.20", SUPPORT_POLICY_MODE_VALIDATION),
    ("run-software-sequence", "SOURce1:FREQuency?", "500", SUPPORT_POLICY_MODE_VALIDATION),
    ("run-software-sequence", "SOURce1:FREQuency?", "500", SUPPORT_POLICY_MODE_PRODUCT),
])
def test_sequence_rejects_first_waveform_mismatch_before_enabling_output(
    fake_instrument, monkeypatch, action, query_header, reply, policy,
):
    from wavegen_tool_core import run_basic_workflow

    state, writes, _ = fake_instrument
    query = SimulatedResource.query

    def bad_first_readback(self, command):
        if command == query_header and "OUTPut1 ON" not in writes:
            return reply
        return query(self, command)

    monkeypatch.setattr(SimulatedResource, "query", bad_first_readback)
    monkeypatch.setattr("wavegen_tool_core.software_sequence.time.sleep", lambda _: None)
    options = dict(resource=state.resource_name, support_policy_mode=policy,
                   expected_model_id=MODEL)
    with pytest.raises(SoftwareSequenceError, match="Waveform setting readback mismatch") as failure:
        if action == "run-software-sequence":
            run_software_sequence(_document(SINE, ON, WAIT), **options)
        elif action == "run-timed-output":
            run_basic_workflow(action, {"waveform": SINE, "duration_s": 1}, **options)
        elif action == "run-waveform-sequence":
            square = _step("configure-square", frequency_hz=2000, amplitude_vpp=0.1)
            run_basic_workflow(action, {"waveforms": [
                {"waveform": SINE, "duration_s": 1}, {"waveform": square, "duration_s": 1},
            ]}, **options)
        else:
            start, stop = (0.25, 0.1) if action.endswith("descending") else (0.1, 0.25)
            run_basic_workflow("run-amplitude-ramp", {
                "start_vpp": start, "stop_vpp": stop, "step_vpp": 0.1, "dwell_s": 1,
            }, **options)
    assert failure.value.details["completed_step_executions"] == 0
    assert "OUTPut1 ON" not in writes
    assert not state.ch1.output_enabled


@pytest.mark.parametrize("policy", [SUPPORT_POLICY_MODE_PRODUCT, SUPPORT_POLICY_MODE_VALIDATION])
@pytest.mark.parametrize(("channel", "action", "fault", "error_code"), [
    (1, "configure-sine", "unexpected-on", "waveform_verification_error"),
    (2, "configure-triangle", "status-timeout", "status_query_error"),
    (2, "configure-square", "duty-cycle", "waveform_verification_error"),
    (2, "configure-sine", "off-ignored", "waveform_verification_error"),
])
def test_failed_static_configuration_attempts_safe_off(
    fake_instrument, monkeypatch, policy, channel, action, fault, error_code,
):
    state, writes, _ = fake_instrument
    output = state.channels[channel]
    off_command = f"OUTPut{channel} OFF"
    output_query = f"OUTPut{channel}?"
    frequency = f"SOURce{channel}:FREQuency"
    duty_command = f"SOURce{channel}:FUNCtion:SQUare:DCYCle 50"
    observed_outputs = []
    reported_outputs = []
    write, query = SimulatedResource.write, SimulatedResource.query

    def faulty_write(session, command):
        if fault == "off-ignored" and command == off_command and output.output_enabled:
            return
        if fault == "duty-cycle" and command == duty_command:
            command = duty_command.replace(" 50", " 35")
        write(session, command)
        if command == f"{frequency} 1000":
            output.output_enabled = True

    def faulty_query(session, command):
        if fault == "status-timeout" and command == f"{frequency}?":
            raise TimeoutError
        result = query(session, command)
        if command == output_query:
            observed_outputs.append((result, writes.count(off_command)))
        return result

    monkeypatch.setattr(SimulatedResource, "write", faulty_write)
    monkeypatch.setattr(SimulatedResource, "query", faulty_query)
    configure = _step(action, channel=channel, frequency_hz=1000, amplitude_vpp=0.1)
    with pytest.raises(SoftwareSequenceError) as failure:
        run_software_sequence(
            _document(configure, _step("output", channel=channel, enabled=True)),
            resource=state.resource_name, support_policy_mode=policy, expected_model_id=MODEL,
            output_observer=lambda identity, ch, value: reported_outputs.append((ch, value)),
        )

    details = failure.value.details
    assert failure.value.code == error_code
    assert details["failed_step"]["action"] == action
    assert details["completed_step_executions"] == 0
    assert details["cleanup"]["attempted_channels"] == [channel]
    assert writes.count(off_command) == 2
    assert f"OUTPut{channel} ON" not in writes
    assert not any(command.startswith(f"OUTPut{3 - channel} ") for command in writes)
    confirmed = fault != "off-ignored"
    assert details["cleanup"]["confirmed_off_channels"] == ([channel] if confirmed else [])
    assert bool(details["cleanup"]["errors"]) is not confirmed
    assert observed_outputs[0] == ("0", 0)
    if fault in {"unexpected-on", "off-ignored"}:
        assert ("1", 1) in observed_outputs
    if fault in {"unexpected-on", "status-timeout"}:
        # An independent verification saw ON even if a later field timed out.
        assert (channel, "on") in reported_outputs
        assert reported_outputs[-1] == (channel, "off")
    assert observed_outputs[-1] == ("0" if confirmed else "1", 2)
    assert output.output_enabled is not confirmed


@pytest.mark.parametrize("policy", [SUPPORT_POLICY_MODE_PRODUCT, SUPPORT_POLICY_MODE_VALIDATION])
@pytest.mark.parametrize("preset", [False, True], ids=["waveform-sequence", "quick-preset"])
def test_square_workflow_requires_duty_cycle_readback(fake_instrument, monkeypatch, policy, preset):
    from wavegen_tool_core import run_basic_workflow

    state, writes, _ = fake_instrument
    write = SimulatedResource.write

    def wrong_duty_cycle(session, command):
        if command == "SOURce1:FUNCtion:SQUare:DCYCle 50":
            command = "SOURce1:FUNCtion:SQUare:DCYCle 35"
        return write(session, command)

    monkeypatch.setattr(SimulatedResource, "write", wrong_duty_cycle)
    monkeypatch.setattr("wavegen_tool_core.software_sequence.time.sleep", lambda _: None)
    square = _step("configure-square", frequency_hz=2000, amplitude_vpp=0.1)
    action, arguments = ("apply-quick-output-preset", {"preset": "square"}) if preset else (
        "run-waveform-sequence", {"waveforms": [
            {"waveform": SINE, "duration_s": 1}, {"waveform": square, "duration_s": 1},
        ]},
    )
    with pytest.raises(SoftwareSequenceError, match="Waveform setting readback mismatch") as failure:
        run_basic_workflow(action, arguments, resource=state.resource_name,
                           support_policy_mode=policy, expected_model_id=MODEL)

    assert failure.value.details["failed_step"]["action"] == "configure-square"
    assert failure.value.details["completed_step_executions"] == (0 if preset else 4)
    assert failure.value.details["cleanup"]["confirmed_off_channels"] == [1]
    assert writes.count("OUTPut1 ON") == (0 if preset else 1)
    assert state.ch1.square_duty_cycle_percent == 35
    assert not state.ch1.output_enabled


@pytest.mark.parametrize("failure", ["malformed", "interrupt", "close-interrupt"])
def test_failed_error_queue_step_retains_consumed_codes(fake_instrument, monkeypatch, failure):
    state, _, queries = fake_instrument
    second = "bad" if failure == "malformed" else '+0,"empty"'
    state.error_queue = ['-222,"private diagnostic"', second, '-100,"remaining"']
    query, close = SimulatedResource.query, SimulatedResource.close

    def read(session, command):
        if failure == "interrupt" and command == "SYSTem:ERRor?" and queries.count(command) == 2:
            raise KeyboardInterrupt
        return query(session, command)

    def finish(session):
        if failure == "close-interrupt" and "SYSTem:ERRor?" in queries:
            raise KeyboardInterrupt
        return close(session)

    monkeypatch.setattr(SimulatedResource, "query", read)
    monkeypatch.setattr(SimulatedResource, "close", finish)
    with pytest.raises(SoftwareSequenceError) as error:
        run_software_sequence(_document(WAIT, _step("read-errors")), resource=state.resource_name)
    details = error.value.details
    assert details["completed_step_executions"] == 1
    assert details["failed_step"]["step"] == 2
    if failure != "malformed":
        assert error.value.code == "interrupted"
    assert details["failed_step"]["error_codes"] == [-222]
    assert details["failed_step"]["read_count"] == (1 if failure == "interrupt" else 2)
    assert details["failed_step"]["empty_confirmed"] is (failure == "close-interrupt")
    assert bool(error.value.cleanup_errors) is (failure == "close-interrupt")
    assert "private diagnostic" not in json.dumps(details)
    assert queries.count("SYSTem:ERRor?") == 2
    assert state.error_queue == ([second] if failure == "interrupt" else []) + ['-100,"remaining"']


def test_frequency_step_uses_list_sweep_limits_and_dwell(fake_instrument, monkeypatch):
    from wavegen_tool_core import run_basic_workflow

    state, writes, _ = fake_instrument
    state.ch1.trigger_count = 19
    state.ch1.trigger_delay_s = 0.01
    traffic = []
    write, query = SimulatedResource.write, SimulatedResource.query
    completion = iter(("8", "0"))
    clock = 0.0

    def record_write(session, command):
        traffic.append(command)
        return write(session, command)

    def record_query(session, command):
        nonlocal clock
        traffic.append(command)
        if command == "STATus:OPERation:CONDition?":
            return next(completion)
        if command == "SYSTem:ERRor?" and state.ch1.output_enabled:
            clock += 0.25
        return query(session, command)

    monkeypatch.setattr(SimulatedResource, "write", record_write)
    monkeypatch.setattr(SimulatedResource, "query", record_query)
    monkeypatch.setattr(visa, "monotonic", lambda: clock)
    monkeypatch.setattr("wavegen_tool_core.software_sequence.time.sleep", traffic.append)
    arguments = {"start_frequency_hz": 800, "stop_frequency_hz": 250, "frequency_step_hz": 200, "dwell_s": 1.25}
    dry_run = run_basic_workflow("run-frequency-step", arguments, model=MODEL)
    assert traffic == []
    commands = dry_run["steps"][0]["commands"]
    assert dry_run["total_wait_seconds"] == 5
    setup_to_start = (
        "SOURce1:FREQuency 800", "SOURce1:LIST:FREQuency 800,600,400,250", "SOURce1:LIST:DWELl 1.25",
        "TRIGger1:SOURce IMMediate", "INITiate1:CONTinuous OFF", "TRIGger1:COUNt 4",
        "SOURce1:FREQuency?", "SOURce1:LIST:FREQuency?", "SOURce1:LIST:DWELl?",
        "TRIGger1:SOURce?", "OUTPut1 ON", "SOURce1:FREQuency:MODE LIST", "INITiate1:IMMediate",
    )
    assert [entry for entry in commands if entry in setup_to_start] == list(setup_to_start)
    start = commands.index("INITiate1:IMMediate")
    assert commands[start + 1 : start + 3] == ("SYSTem:ERRor?", "STATus:OPERation:CONDition?")
    off = commands.index("OUTPut1 OFF", start)
    assert commands[off + 1 : off + 4] == ("OUTPut1?", "SYSTem:ERRor?", "SOURce1:FREQuency:MODE CW")
    events = []
    result = run_basic_workflow(
        "run-frequency-step", arguments, resource=state.resource_name,
        progress_callback=events.append,
    )
    execution = [event for event in events if event.phase == "execution"]
    assert [(e.current_action, e.completed_step_executions) for e in execution] == [
        ("run-sine-list-sweep-once", 0), ("run-sine-list-sweep-once", 1),
    ]
    assert all(e.execution_units == 1 for e in events)
    assert result["results"][0]["frequencies_hz"] == (800, 600, 400, 250)
    assert result["results"][0]["dwell_s"] == 1.25
    assert [entry for entry in traffic if entry in setup_to_start] == list(setup_to_start)
    start = traffic.index("INITiate1:IMMediate")
    assert traffic[start + 1 : start + 7] == [
        "SYSTem:ERRor?", 4.75, "STATus:OPERation:CONDition?", 0.02, "STATus:OPERation:CONDition?", "OUTPut1 OFF",
    ]
    assert writes.count("OUTPut1 ON") == state.ch1.list_runs == result["completed_loops"] == 1
    assert state.ch1.frequency_mode == "CW" and not state.ch1.output_enabled
    assert state.ch1.continuous_trigger and state.ch1.trigger_count == 19 and state.ch1.trigger_delay_s == 0.01
    assert result["cleanup"]["confirmed_off_channels"] == [1]
    for stop, valid in [(128, True), (129, False)]:
        request = arguments | {"start_frequency_hz": 1, "stop_frequency_hz": stop, "frequency_step_hz": 1}
        if valid:
            preview = run_basic_workflow("run-frequency-step", request, model=MODEL)
            assert len(preview["steps"][0]["frequencies_hz"]) == stop
        else:
            with pytest.raises(WavegenError):
                run_basic_workflow("run-frequency-step", request, model=MODEL)


@pytest.mark.parametrize("reply,expected", [("1", "on"), ("?", None)])
def test_frequency_step_preserves_output_evidence_when_both_off_writes_fail(
    fake_instrument, monkeypatch, reply, expected,
):
    from wavegen_tool_core import run_basic_workflow

    state, writes, _ = fake_instrument
    write, query = SimulatedResource.write, SimulatedResource.query

    def fail_off(session, command):
        if command == "OUTPut1 OFF" and state.ch1.output_enabled:
            raise OSError("OFF failed")
        write(session, command)

    def unexpected_output(session, command):
        if command == "OUTPut1?" and writes:
            state.ch1.output_enabled = True
            return reply
        return query(session, command)

    monkeypatch.setattr(SimulatedResource, "write", fail_off)
    monkeypatch.setattr(SimulatedResource, "query", unexpected_output)
    arguments = {"start_frequency_hz": 10, "stop_frequency_hz": 20, "frequency_step_hz": 10, "dwell_s": 0.1}
    with pytest.raises(SoftwareSequenceError) as error:
        run_basic_workflow("run-frequency-step", arguments, resource=state.resource_name)
    assert error.value.cause.output_state == expected
    assert error.value.cleanup_errors and error.value.details["cleanup"]["errors"]
    assert not error.value.details["cleanup"]["confirmed_off_channels"]
    assert writes.count("OUTPut1 OFF") == 3 and "OUTPut1 ON" not in writes


@pytest.mark.parametrize("channel,start,stop,field,reply", [
    (2, 100, 200, "LIST:DWELl", "9.9999e-7"),
    (1, 100, 20e6, "LIST:FREQuency", "100,20000001"),
    (1, 20e6, 100, "FREQuency", "20000001"),
    (1, 10e6, 10000100, "LIST:FREQuency", "10000000,10000000"),
    (2, 10000100, 10e6, "LIST:FREQuency", "10000000,10000100"),
])
def test_frequency_step_rejects_unsafe_readback_before_start(
    fake_instrument, monkeypatch, channel, start, stop, field, reply,
):
    from wavegen_tool_core import run_basic_workflow

    state, writes, _ = fake_instrument
    query = SimulatedResource.query

    def drift(session, command):
        return reply if command == f"SOURce{channel}:{field}?" else query(session, command)

    monkeypatch.setattr(SimulatedResource, "query", drift)
    arguments = dict(channel=channel, start_frequency_hz=start, stop_frequency_hz=stop,
                     frequency_step_hz=abs(stop - start), dwell_s=1e-6)
    with pytest.raises(SoftwareSequenceError) as error:
        run_basic_workflow("run-frequency-step", arguments, resource=state.resource_name)
    assert isinstance(error.value.cause, visa.WaveformVerificationError)
    assert f"OUTPut{channel} ON" not in writes
    assert f"SOURce{channel}:FREQuency:MODE LIST" not in writes
    assert f"INITiate{channel}:IMMediate" not in writes
    assert error.value.details["cleanup"]["confirmed_off_channels"] == [channel]


@pytest.mark.parametrize("reply", ["0_0", "０", "0.0", "65536"])
def test_frequency_step_rejects_invalid_completion_register(fake_instrument, monkeypatch, reply):
    from wavegen_tool_core import run_basic_workflow

    state, writes, _ = fake_instrument
    query = SimulatedResource.query

    def invalid_condition(session, command):
        return reply if command == "STATus:OPERation:CONDition?" else query(session, command)

    monkeypatch.setattr(SimulatedResource, "query", invalid_condition)
    arguments = {"start_frequency_hz": 10, "stop_frequency_hz": 20, "frequency_step_hz": 10, "dwell_s": 0.001}
    with pytest.raises(SoftwareSequenceError) as error:
        run_basic_workflow("run-frequency-step", arguments, resource=state.resource_name)
    assert isinstance(error.value.cause, visa.StatusQueryError)
    assert "OUTPut1 ON" in writes and not state.ch1.output_enabled
    assert error.value.details["cleanup"]["confirmed_off_channels"] == [1]


@pytest.mark.parametrize("failure", [
    "start_readback", "initiation", "startup_queue", "startup_queue_and_cleanup",
    "two_startup_errors", "two_startup_errors_and_restore", "two_startup_errors_and_queue_read",
])
def test_frequency_step_failure_keeps_output_safe_and_retains_cleanup_error(fake_instrument, monkeypatch, failure):
    from wavegen_tool_core import run_basic_workflow

    state, writes, _ = fake_instrument
    state.ch1.trigger_count = 19
    write, query = SimulatedResource.write, SimulatedResource.query
    two_errors = failure.startswith("two_startup_errors")
    traffic = []
    malformed_reply_sent = False

    def fail_write(session, command):
        traffic.append(command)
        if command == "SOURce1:FREQuency:MODE LIST" and two_errors:
            state.error_queue.append('-221,"Settings conflict"')
            return
        if command == "INITiate1:IMMediate":
            if failure == "initiation":
                raise OSError("LIST initiation failed")
            assert state.ch1.output_enabled
            entry = '-211,"Trigger ignored"' if two_errors else '-221,"Settings conflict"'
            state.error_queue.append(entry)
            return
        if failure == "startup_queue_and_cleanup" and command == "OUTPut1 OFF" and state.ch1.output_enabled:
            raise OSError("Output OFF failed")
        if failure == "two_startup_errors_and_restore" and command == "TRIGger1:COUNt 19":
            state.error_queue.append('-222,"Data out of range"')
            return
        return write(session, command)

    def fail_query(session, command):
        nonlocal malformed_reply_sent
        traffic.append(command)
        if failure == "start_readback" and command == "SOURce1:FREQuency?":
            return "3000"
        if (
            failure == "two_startup_errors_and_queue_read"
            and command == "SYSTem:ERRor?"
            and "INITiate1:IMMediate" in traffic
            and not state.ch1.output_enabled
            and not malformed_reply_sent
        ):
            malformed_reply_sent = True
            return "malformed response"
        return query(session, command)

    monkeypatch.setattr(SimulatedResource, "write", fail_write)
    monkeypatch.setattr(SimulatedResource, "query", fail_query)
    waits = []
    monkeypatch.setattr("wavegen_tool_core.software_sequence.time.sleep", waits.append)
    arguments = {"start_frequency_hz": 1000, "stop_frequency_hz": 3000, "frequency_step_hz": 1000, "dwell_s": 1000}
    with pytest.raises(SoftwareSequenceError) as error:
        run_basic_workflow("run-frequency-step", arguments, resource=state.resource_name)
    assert waits == []
    assert writes[-1] == "OUTPut1 OFF"
    cleanup = error.value.details["cleanup"]
    if failure == "start_readback":
        assert "FREQuency?" in str(error.value)
        assert "OUTPut1 ON" not in writes
    else:
        assert "OUTPut1 ON" in writes
        assert error.value.code == "visa_write_error"
    if failure.startswith("startup_queue"):
        assert "-221" in str(error.value)
        assert "Settings conflict" in str(error.value)
        assert not state.error_queue
    if two_errors:
        start = traffic.index("INITiate1:IMMediate")
        assert traffic[start + 1 : start + 4] == ["SYSTem:ERRor?", "OUTPut1 OFF", "OUTPut1?"]
        report = error.value.details["failed_step"]["error"]
        assert "-221" in report["message"]
        if failure == "two_startup_errors_and_queue_read":
            assert state.ch1.trigger_count == 19
            assert not state.error_queue
            read_failure, pending = report["cleanup_errors"]
            assert "error queue" in read_failure
            assert "-211" in pending and "source unconfirmed" in pending
        else:
            assert "-211" in report["message"] and "Trigger ignored" in report["message"]
            assert not state.error_queue
            if failure == "two_startup_errors_and_restore":
                assert "-222" not in report["message"]
                diagnostic, = report["cleanup_errors"]
                assert "-222" in diagnostic and "-211" not in diagnostic
            else:
                assert not error.value.cleanup_errors
                assert state.ch1.trigger_count == 19
    if failure == "startup_queue_and_cleanup":
        assert cleanup["errors"] and not cleanup["confirmed_off_channels"]
        assert error.value.cleanup_errors
    else:
        assert cleanup["confirmed_off_channels"] == [1] and not state.ch1.output_enabled


@pytest.mark.parametrize("preset,function", [("sine", "SIN"), ("square", "SQUARE"), ("triangle", "TRIANGLE")])
def test_quick_output_presets_apply_fixed_settings_with_output_off(fake_instrument, preset, function):
    from wavegen_tool_core import run_basic_workflow

    state, writes, _ = fake_instrument
    result = run_basic_workflow("apply-quick-output-preset", {"preset": preset}, resource=state.resource_name)
    assert state.ch1.active_function == function
    assert state.ch1.frequency_hz == 1000
    assert state.ch1.amplitude_vpp == 0.1
    assert state.ch1.offset_v == 0
    assert result["results"][0]["load"] == "high-z"
    if preset == "square":
        assert result["results"][0]["duty_cycle_percent"] == 50
    assert "OUTPut1 ON" not in writes
    assert result["cleanup"]["confirmed_off_channels"] == [1]


def test_software_sequence_cancellation_between_steps_cleans_up(fake_instrument, monkeypatch):
    from threading import Event

    state, _, _ = fake_instrument
    event = Event()
    set_output = visa.set_output

    def cancel_after_on(resource, output_state, *args, **kwargs):
        result = set_output(resource, output_state, *args, **kwargs)
        if output_state == "on":
            event.set()
        return result

    monkeypatch.setattr(visa, "set_output", cancel_after_on)
    with pytest.raises(SoftwareSequenceError) as failure:
        run_software_sequence(
            _document(ON, _step("status")), resource=state.resource_name, cancel_event=event,
        )
    details = failure.value.details
    assert details["failed_step"]["action"] == "status"
    assert details["completed_step_executions"] == 1
    assert details["cleanup"]["confirmed_off_channels"] == [1]
    assert not state.ch1.output_enabled



@pytest.mark.parametrize("failure", ["step", "cancel", "cleanup", "interrupt"])
def test_dual_sequence_failure_or_cancel_preserves_topology_and_reports_off(
    fake_instrument, monkeypatch, failure,
):
    from threading import Event

    from wavegen_tool_core import software_sequence

    state, _, _ = fake_instrument
    event = Event()
    original = software_sequence.run_dual_channel

    def operation(action, arguments, **options):
        result = original(action, arguments, **options)
        if failure == "cancel" and options.get("resource") and action == "output" and arguments["enabled"]:
            event.set()
        return result

    monkeypatch.setattr(software_sequence, "run_dual_channel", operation)
    if failure in {"cleanup", "interrupt"}:
        write = SimulatedResource.write

        def fail_off(self, command):
            if command == "OUTPut2 OFF" and state.ch2.output_enabled:
                if failure == "interrupt":
                    raise KeyboardInterrupt
                raise OSError("injected cleanup failure")
            return write(self, command)

        monkeypatch.setattr(SimulatedResource, "write", fail_off)
    last = (_step("configure-frequency-coupling", state="off") if failure == "step"
            else _step("dual-channel-status"))
    with pytest.raises(SoftwareSequenceError) as caught:
        run_software_sequence(
            _document(_step("configure-frequency-coupling", state="on", mode="ratio", ratio=2),
                      _step("output", channel="all", enabled=True), last),
            resource=state.resource_name, expected_model_id=MODEL,
            support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION, cancel_event=event,
        )
    cleanup = caught.value.details["cleanup"]
    assert cleanup["attempted_channels"] == [1, 2]
    off_failed = failure in {"cleanup", "interrupt"}
    assert cleanup["confirmed_off_channels"] == ([1] if off_failed else [1, 2])
    assert bool(cleanup["errors"]) == off_failed
    if failure == "interrupt":
        assert caught.value.code == "interrupted"
        assert any(error.get("cleanup_errors") for error in cleanup["errors"])
    assert state.frequency_coupling and not state.ch1.output_enabled
    assert state.ch2.output_enabled == off_failed



@pytest.mark.parametrize(
    ("fake_instrument", "step", "trigger_command", "affected_channels"),
    [
        (
            MODEL,
            _step("configure-frequency-coupling", state="on", mode="ratio", ratio=2),
            "SOURce1:FREQuency:COUPle:STATe ON",
            [1, 2],
        ),
        (
            "keysight-33521b",
            _step("phase-sync"),
            "PHASe:SYNChronize",
            [1],
        ),
    ],
    indirect=["fake_instrument"],
)
def test_failed_joint_configuration_without_output_on_cleans_affected_channels(
    fake_instrument, monkeypatch, step, trigger_command, affected_channels,
):
    state, writes, _ = fake_instrument
    original_write = SimulatedResource.write

    def unexpected_output(self, command):
        result = original_write(self, command)
        if command == trigger_command:
            state.channels[affected_channels[-1]].output_enabled = True
        return result

    monkeypatch.setattr(SimulatedResource, "write", unexpected_output)
    with pytest.raises(SoftwareSequenceError) as caught:
        run_software_sequence(
            _document(step),
            resource=state.resource_name, expected_model_id=state.model_id,
            support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
        )
    cleanup = caught.value.details["cleanup"]
    assert cleanup["attempted_channels"] == cleanup["confirmed_off_channels"] == affected_channels
    assert not cleanup["errors"]
    assert {command for command in writes if command in {"OUTPut1 OFF", "OUTPut2 OFF"}} == {
        f"OUTPut{channel} OFF" for channel in affected_channels
    }
    assert all(not state.channels[channel].output_enabled for channel in affected_channels)
    assert state.frequency_coupling == (len(affected_channels) == 2)
    assert state.phase_sync_count == (1 if len(affected_channels) == 1 else 0)


@pytest.mark.parametrize("observer_fails", [False, True])
def test_workflow_progress_reports_completed_steps_and_loops(fake_instrument, monkeypatch, observer_fails):
    from wavegen_tool_core import run_basic_workflow

    state, writes, queries = fake_instrument
    monkeypatch.setattr("wavegen_tool_core.software_sequence.time.sleep", lambda _: None)
    events = []
    outputs = []

    def observer(progress):
        events.append(progress)
        if observer_fails:
            raise RuntimeError("observer failed")

    def output_observer(identity, channel, output_state):
        outputs.append((identity.canonical_model_id, identity.serial, channel, output_state))
        if observer_fails:
            raise RuntimeError("output observer failed")

    request = {"on_s": 1, "off_s": 1, "cycles": 2}
    baseline = run_basic_workflow("run-output-cycle", request, resource=state.resource_name)
    baseline_writes = writes.copy()
    baseline_queries = queries.copy()
    writes.clear()
    queries.clear()
    result = run_basic_workflow(
        "run-output-cycle", request, resource=state.resource_name,
        progress_callback=observer, output_observer=output_observer,
    )
    assert result == baseline
    assert writes == baseline_writes
    assert queries == baseline_queries
    assert outputs
    assert all(model == MODEL and serial for model, serial, _, _ in outputs)
    assert len({serial for _, serial, _, _ in outputs}) == 1
    assert outputs[0][2:] == (None, "seen")
    channel_outputs = [output for output in outputs if output[2] is not None]
    assert all(output[2] == 1 for output in channel_outputs)
    assert channel_outputs[0][-1] == channel_outputs[-1][-1] == "off"
    assert any(output[-1] is None for output in channel_outputs)
    assert all(isinstance(e, WorkflowProgress) and e.execution_units == 8 for e in events)
    assert [(e.phase, e.checkpoint) for e in events[:2]] == [
        ("preflight", "started"), ("preflight", "completed"),
    ]
    assert [(e.phase, e.checkpoint) for e in events[-2:]] == [
        ("cleanup", "started"), ("cleanup", "completed"),
    ]
    execution = events[2:-2]
    assert [(e.current_loop, e.current_step, e.current_action, e.checkpoint)
            for e in execution] == [
        (loop, step, action, checkpoint)
        for loop in (1, 2)
        for step, action in enumerate(("output", "wait", "output", "wait"), 1)
        for checkpoint in ("started", "completed")
    ]
    assert [e.completed_step_executions for e in execution] == [
        count for i in range(8) for count in (i, i + 1)
    ]
    assert [e.completed_loops for e in execution] == [
        count // 4 for i in range(8) for count in (i, i + 1)
    ]
    assert all(e.current_step is None and e.current_action is None
               and e.current_loop is None for e in events[:2] + events[-2:])
    assert events[-1].completed_step_executions == result["completed_step_executions"]
    assert events[-1].completed_loops == result["completed_loops"]
    assert result["cleanup"]["confirmed_off_channels"] == [1]


@pytest.mark.parametrize("action,cancel_wait,completed,output_at_cancel", [
    ("run-timed-output", 1, 2, True),
    ("run-output-cycle", 1, 1, True),
    ("run-output-cycle", 2, 3, False),
    ("run-waveform-sequence", 1, 2, True),
])
def test_basic_workflow_cancel_during_wait(
    fake_instrument, action, cancel_wait, completed, output_at_cancel,
):
    from wavegen_tool_core import run_basic_workflow

    state, writes, _ = fake_instrument
    observed = []
    real_wait = action == "run-timed-output"
    wait_entered = Event()
    wake_results = []
    sine = SINE
    square = _step("configure-square", frequency_hz=2000, amplitude_vpp=0.1)
    arguments = {
        "run-timed-output": {"waveform": sine, "duration_s": 10},
        "run-output-cycle": {"on_s": 1, "off_s": 1, "cycles": 2},
        "run-waveform-sequence": {"waveforms": [
            {"waveform": sine, "duration_s": 1}, {"waveform": square, "duration_s": 1},
        ]},
    }[action]

    class CancelDuringWait(Event):
        def wait(self, timeout=None):
            observed.append(state.ch1.output_enabled)
            if real_wait:
                # Use the real Event wait in one representative workflow.
                # The other thread requests cancellation at wait entry.
                wait_entered.set()
                result = super().wait(timeout)
                wake_results.append(result)
                return result
            if len(observed) == cancel_wait:
                self.set()
            return super().wait(0)

    cancel_event = CancelDuringWait()

    def cancel_from_thread():
        if wait_entered.wait(10):
            cancel_event.set()

    canceller = Thread(target=cancel_from_thread) if real_wait else None
    events = []
    if canceller is not None:
        canceller.start()
    try:
        with pytest.raises(SoftwareSequenceError) as caught:
            run_basic_workflow(
                action, arguments, resource=state.resource_name,
                cancel_event=cancel_event, progress_callback=events.append,
            )
    finally:
        if canceller is not None:
            wait_entered.set()
            canceller.join(10)
            assert not canceller.is_alive()
    if real_wait:
        assert wake_results == [True]
    assert isinstance(caught.value.cause, SoftwareSequenceCancelled)
    details = caught.value.details
    assert details["completed_step_executions"] == completed
    assert details["completed_loops"] == 0
    assert details["failed_step"]["action"] == "wait"
    assert len(observed) == cancel_wait and observed[-1] == output_at_cancel
    assert writes.count("OUTPut1 ON") == 1
    assert state.ch1.active_function == "SIN"
    assert details["cleanup"]["confirmed_off_channels"] == [1]
    assert not details["cleanup"]["errors"] and not state.ch1.output_enabled
    assert events[-3].current_action == "wait" and events[-3].checkpoint == "started"
    assert [(e.phase, e.checkpoint) for e in events[-2:]] == [
        ("cleanup", "started"), ("cleanup", "completed"),
    ]
    assert events[-1].completed_step_executions == completed


def test_cancel_at_output_started_checkpoint_prevents_on(fake_instrument):
    from wavegen_tool_core import run_basic_workflow

    state, writes, _ = fake_instrument
    event = Event()
    events = []

    def observer(progress):
        events.append(progress)
        if (progress.phase, progress.checkpoint, progress.current_action) == (
            "execution", "started", "output",
        ):
            event.set()

    with pytest.raises(SoftwareSequenceError) as caught:
        run_basic_workflow(
            "run-output-cycle", {"on_s": 1, "off_s": 1, "cycles": 2},
            resource=state.resource_name, cancel_event=event, progress_callback=observer,
        )
    assert event.is_set()
    assert isinstance(caught.value.cause, SoftwareSequenceCancelled)
    details = caught.value.details
    assert details["completed_step_executions"] == details["completed_loops"] == 0
    assert details["failed_step"]["action"] == "output"
    assert details["failed_step"]["step"] == details["failed_step"]["loop"] == 1
    assert "OUTPut1 ON" not in writes
    assert details["cleanup"]["confirmed_off_channels"] == [1]
    assert not details["cleanup"]["errors"] and not state.ch1.output_enabled
    execution = [e for e in events if e.phase == "execution"]
    assert [(e.current_action, e.checkpoint) for e in execution] == [("output", "started")]


def test_cancel_and_observer_failure_do_not_hide_failed_cleanup(fake_instrument, monkeypatch):
    from wavegen_tool_core import run_basic_workflow

    state, writes, _ = fake_instrument
    event = Event()
    phases = []
    original = SimulatedResource.write

    def fail_off(session, command):
        if command == "OUTPut1 OFF" and state.ch1.output_enabled:
            raise OSError("OFF failed")
        return original(session, command)

    def observer(progress):
        phases.append(progress.phase)
        if progress.current_action == "wait":
            event.set()
        raise RuntimeError("observer failed")

    monkeypatch.setattr(SimulatedResource, "write", fail_off)
    with pytest.raises(SoftwareSequenceError) as caught:
        run_basic_workflow(
            "run-output-cycle", {"on_s": 1, "off_s": 1, "cycles": 2},
            resource=state.resource_name, cancel_event=event, progress_callback=observer,
        )
    assert isinstance(caught.value.cause, SoftwareSequenceCancelled)
    assert caught.value.details["completed_step_executions"] == 1
    assert caught.value.details["cleanup"]["confirmed_off_channels"] == []
    assert caught.value.details["cleanup"]["errors"]
    assert phases[-2:] == ["cleanup", "cleanup"]
    assert writes.count("OUTPut1 ON") == 1


def test_progress_interrupt_at_cleanup_does_not_prevent_safe_off(fake_instrument):
    state, writes, _ = fake_instrument

    def observer(progress):
        if progress.phase == "cleanup" and progress.checkpoint == "started":
            raise KeyboardInterrupt

    with pytest.raises(SoftwareSequenceError) as caught:
        run_software_sequence(
            _document(ON), resource=state.resource_name, progress_callback=observer,
        )
    assert caught.value.code == "interrupted"
    assert caught.value.details["completed_step_executions"] == 1
    assert caught.value.details["cleanup"]["confirmed_off_channels"] == [1]
    assert writes[-1] == "OUTPut1 OFF" and not state.ch1.output_enabled


def test_basic_workflow_cancel_before_preflight_and_initial_on_rejection(fake_instrument):
    from wavegen_tool_core import run_basic_workflow

    state, writes, queries = fake_instrument
    event = Event()
    event.set()
    events = []
    arguments = {"on_s": 1, "off_s": 1, "cycles": 2}
    with pytest.raises(SoftwareSequenceError) as caught:
        run_basic_workflow(
            "run-output-cycle", arguments, resource=state.resource_name, cancel_event=event,
            progress_callback=events.append,
        )
    assert isinstance(caught.value.cause, SoftwareSequenceCancelled)
    assert caught.value.details["cleanup"] is None
    assert not writes and not queries
    assert [(e.phase, e.checkpoint) for e in events] == [("preflight", "started")]
    assert events[0].completed_step_executions == 0
    event.clear()
    events.clear()
    state.ch1.output_enabled = True
    with pytest.raises(SoftwareSequenceError) as caught:
        run_basic_workflow(
            "run-output-cycle", arguments, resource=state.resource_name, cancel_event=event,
            progress_callback=events.append,
        )
    assert caught.value.details["cleanup"] is None
    assert not writes and state.ch1.output_enabled
    assert [(e.phase, e.checkpoint) for e in events] == [("preflight", "started")]
    assert events[0].completed_step_executions == 0


def test_cancel_after_final_step_does_not_replace_completed_result(fake_instrument):
    state, _, _ = fake_instrument
    event = Event()

    def observer(progress):
        if progress.phase == "execution" and progress.checkpoint == "completed":
            event.set()

    result = run_software_sequence(
        _document(ON), resource=state.resource_name, cancel_event=event,
        progress_callback=observer,
    )
    assert event.is_set()
    assert result["status"] == "completed"
    assert result["cleanup"]["confirmed_off_channels"] == [1]
    assert not state.ch1.output_enabled

@pytest.mark.parametrize("mixed", [False, True])
def test_workflow_observer_records_status_before_result_redaction_and_cap(fake_instrument, mixed):
    state, writes, queries = fake_instrument
    status = _step("status", channel=1)
    state.ch1.output_enabled = not mixed
    document = _document(ON, status, loops=1) if mixed else _document(status, loops=201)
    outputs = []
    result = run_software_sequence(
        document, resource=state.resource_name, output_observer=lambda *event: outputs.append(event),
    )
    reads = [(identity, channel, output) for identity, channel, output in outputs if output == "on"]
    assert len(reads) == (1 if mixed else 201)
    assert all(identity.serial and channel == 1 for identity, channel, _ in reads)
    assert len(result["results"]) == (2 if mixed else 200)
    assert all("identity" not in step for step in result["results"])
    if mixed:
        assert outputs[-1][2] == "off" and not state.ch1.output_enabled
    else:
        assert not writes and state.ch1.output_enabled
        assert queries.count("OUTPut1?") == 201
