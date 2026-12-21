from contextlib import suppress
import os
import struct

import pytest

from wavegen_tool_core import (
    ArbitraryCsvInspection,
    Simulated33521BState,
    inspect_arbitrary_csv,
    run_arbitrary,
    send_bus_trigger,
    set_output,
)
from wavegen_tool_core import visa
from wavegen_tool_core.errors import (
    VisaWriteError,
    WaveformParameterError,
    WaveformVerificationError,
)
from wavegen_tool_core.identity import SUPPORT_POLICY_MODE_VALIDATION
from wavegen_tool_core.simulator import SimulatedResource, SimulatedResourceManager


MODEL = "keysight-33512b"
DEFAULT_ARBITRARY = r"INT:\BUILTIN\EXP_RISE.ARB"
SAMPLES = (-1, -0.5, -0.25, 0, 0.25, 0.5, 0.75, 1)
PLAYBACK = {"name": "WAVE", "sample_rate_hz": 1e6, "amplitude_vpp": 1.0}
BUILTIN_PLAYBACK = {**PLAYBACK, "name": "SINC", "load_builtin": True}
SINC_PATH = r"INT:\BUILTIN\SINC.ARB"


@pytest.fixture
def csv_path(tmp_path):
    path = tmp_path / "waveform.csv"
    path.write_text("\n".join(map(str, SAMPLES)), encoding="utf-8")
    return path


def _sequence(**changes):
    return {
        **PLAYBACK,
        "version": 1,
        "name": "SEQ",
        "trigger_source": "bus",
        "steps": [
            {"waveform": "WAVE", "play_control": "once"},
            {"waveform": "WAVE", "play_control": "repeat", "repeat_count": 3},
            {"waveform": "WAVE", "play_control": "onceWaitTrig"},
            {"waveform": "WAVE", "play_control": "repeatTilTrig"},
        ],
        **changes,
    }


@pytest.fixture
def fake_visa(monkeypatch, request):
    state = Simulated33521BState(model_id=getattr(request, "param", MODEL))
    commands = []
    sessions = []

    class FakeSession(SimulatedResource):
        def __init__(self):
            super().__init__(state)
            self.io_timeouts = []

        def write(self, command):
            commands.append(command)
            return super().write(command)

        def query(self, command):
            commands.append(command)
            self.io_timeouts.append((command, self.timeout))
            return super().query(command)

        def write_raw(self, message):
            commands.append(message)
            self.io_timeouts.append((message, self.timeout))
            return super().write_raw(message)

    class FakeManager(SimulatedResourceManager):
        def open_resource(self, _resource_name):
            session = FakeSession()
            session.write_termination = "\r\n"
            sessions.append(session)
            return session

    monkeypatch.setattr(visa, "create_resource_manager", lambda _backend: FakeManager(state))

    def run(command, *, resource=None, **arguments):
        commands.clear()
        return run_arbitrary(
            command, arguments, resource=resource or state.resource_name,
            support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
        )

    return state, commands, sessions, run


@pytest.mark.parametrize("name,stem", [
    ("Cardiac", "CARDIAC"), ("Exponential Rise", "EXP_RISE"),
    ("exponential fall", "EXP_FALL"), ("Gaussian", "GAUSSIAN"),
    ("Haversine", "HAVERSINE"), ("Lorentz", "LORENTZ"),
    ("D-Lorentz", "D_LORENTZ"), ("Negative Ramp", "NEG_RAMP"), ("Sinc", "SINC"),
])
def test_builtin_arbitrary_plan_uses_documented_files(name, stem):
    path = rf"INT:\BUILTIN\{stem}.ARB"
    plan = run_arbitrary(
        "configure-arbitrary", {**BUILTIN_PLAYBACK, "name": name, "channel": 2}, model=MODEL
    )
    assert plan["name"] == stem and plan["executed"] is False
    assert "builtin_loaded" not in plan
    assert f'MMEMory:LOAD:DATA2 "{path}"' in plan["commands"]
    assert f'SOURce2:FUNCtion:ARBitrary "{path}"' in plan["commands"]


@pytest.mark.parametrize("changes,model,message", [
    ({"name": r"INT:\BUILTIN\SINC.ARB"}, MODEL, "Unknown built-in"),
    ({"name": 'SINC";*RST'}, MODEL, "Unknown built-in"),
    ({"load_builtin": 1}, MODEL, "boolean"),
    ({}, "keysight-33510b", "standard Arbitrary"),
    ({"channel": 2}, "keysight-33521b", "Channel 2"),
])
def test_builtin_arbitrary_rejects_invalid_requests(changes, model, message):
    with pytest.raises(WaveformParameterError, match=message):
        run_arbitrary("configure-arbitrary", {**BUILTIN_PLAYBACK, **changes}, model=model)


def test_builtin_arbitrary_loads_and_reuses_without_touching_other_channel(fake_visa):
    state, commands, sessions, run = fake_visa
    state.ch1.output_enabled = state.ch2.output_enabled = True
    state.ch2.arbitrary_points["EXISTING"] = 8
    settings = {**BUILTIN_PLAYBACK, "channel": 2, "offset_v": 0.1, "load": "high-z"}
    result = run("configure-arbitrary", **settings)
    assert result["builtin_loaded"] is True and result["output_state"] == "off"
    load = f'MMEMory:LOAD:DATA2 "{SINC_PATH}"'
    assert commands.index("OUTPut2?") < commands.index(load)
    assert commands.count("SOURce2:DATA:VOLatile:CATalog?") == 2
    assert sessions[-1].writes[0] == "OUTPut2 OFF"
    assert state.ch2.selected_arbitrary == SINC_PATH
    assert state.ch2.active_function == "ARB"
    assert state.ch2.arbitrary_sample_rate_hz == 1e6
    assert state.ch2.amplitude_vpp == 1.0 and state.ch2.offset_v == 0.1
    assert state.ch2.output_load == "high-z" and not state.ch2.output_enabled
    assert state.ch1.output_enabled and state.ch1.active_function == "SIN"
    assert state.ch1.arbitrary_points == {DEFAULT_ARBITRARY: 40}
    assert set(state.ch2.arbitrary_points) == {DEFAULT_ARBITRARY, "EXISTING", SINC_PATH}

    state.ch2.arbitrary_points[SINC_PATH.lower()] = state.ch2.arbitrary_points.pop(SINC_PATH)
    reused = run("configure-arbitrary", **settings)
    assert reused["builtin_loaded"] is False and load not in commands
    assert state.ch2.selected_arbitrary == SINC_PATH.lower()
    writes = [write for session in sessions for write in session.writes]
    assert all("CLEar" not in write and write != "*RST" and not write.endswith(" ON") for write in writes)


@pytest.mark.parametrize("names", [
    (r"USB:\Other\SINC.BARB",), ("sinc.seq",), (SINC_PATH, "sinc"),
])
def test_builtin_arbitrary_rejects_catalog_conflicts_before_writes(fake_visa, names):
    state, _, sessions, run = fake_visa
    state.ch2.arbitrary_points.update(dict.fromkeys(names, 8))
    expected = state.ch2.arbitrary_points.copy()
    with pytest.raises(WaveformVerificationError, match="conflicts|ambiguous"):
        run("configure-arbitrary", **BUILTIN_PLAYBACK, channel=2)
    assert sessions[-1].writes == []
    assert state.ch2.arbitrary_points == expected


@pytest.mark.parametrize(
    "fake_visa,channel",
    [
        pytest.param("keysight-33521b", 1, id="33521b-ch1"),
        pytest.param("keysight-33512b", 1, id="33512b-ch1"),
        pytest.param("keysight-33512b", 2, id="33512b-ch2"),
    ],
    indirect=["fake_visa"],
)
def test_builtin_arbitrary_short_catalog_loads_and_reuses_with_full_paths(fake_visa, channel):
    state, commands, sessions, run = fake_visa
    state.channels[channel].arbitrary_catalog_short_names = True
    loaded = run("configure-arbitrary", **BUILTIN_PLAYBACK, channel=channel)
    assert loaded["builtin_loaded"] is True
    assert f'MMEMory:LOAD:DATA{channel} "{SINC_PATH}"' in sessions[-1].writes
    assert f'SOURce{channel}:FUNCtion:ARBitrary "{SINC_PATH}"' in sessions[-1].writes
    listed = run("list-arbitrary-memory", channel=channel)
    assert "SINC" in listed["names"] and SINC_PATH not in listed["names"]
    assert state.channels[channel].selected_arbitrary == SINC_PATH

    reused = run("configure-arbitrary", **BUILTIN_PLAYBACK, channel=channel)
    assert reused["builtin_loaded"] is False
    assert f"SOURce{channel}:FUNCtion:ARBitrary?" in commands
    assert f'SOURce{channel}:FUNCtion:ARBitrary "{SINC_PATH}"' in sessions[-1].writes
    loads = [
        write
        for session in sessions
        for write in session.writes
        if write.startswith(f"MMEMory:LOAD:DATA{channel} ")
    ]
    assert loads == [f'MMEMory:LOAD:DATA{channel} "{SINC_PATH}"']
    assert state.error_queue == []


def test_simulator_short_catalog_builtin_supports_named_selection_and_native_sequence(fake_visa):
    state, commands, sessions, run = fake_visa
    state.ch2.arbitrary_catalog_short_names = True
    state.ch2.arbitrary_points[SINC_PATH] = 128

    run("configure-arbitrary", **{**PLAYBACK, "name": "SINC"}, channel=2)
    assert 'SOURce2:FUNCtion:ARBitrary "SINC"' in sessions[-1].writes
    assert state.ch2.selected_arbitrary == SINC_PATH

    sequence = _sequence(steps=[{"waveform": "SINC", "play_control": "once"}])
    result = run("configure-arbitrary-sequence", document=sequence, channel=2)
    assert "SOURce2:DATA:ATTRibute:POINts? SINC" in commands
    assert result["step_count"] == 1
    assert result["output_state"] == "off"


def test_builtin_switch_round_trip_reuses_full_catalog_paths(fake_visa):
    state, _commands, sessions, run = fake_visa
    assert run("configure-arbitrary", **BUILTIN_PLAYBACK)["builtin_loaded"] is True
    switched = run("configure-arbitrary", **{**BUILTIN_PLAYBACK, "name": "EXP_RISE"})
    assert switched["builtin_loaded"] is False
    assert state.ch1.selected_arbitrary == DEFAULT_ARBITRARY
    reselected = run("configure-arbitrary", **BUILTIN_PLAYBACK)
    assert reselected["builtin_loaded"] is False
    assert state.ch1.selected_arbitrary == SINC_PATH
    loads = [
        write
        for session in sessions
        for write in session.writes
        if write.startswith("MMEMory:LOAD:DATA1 ")
    ]
    assert loads == [f'MMEMory:LOAD:DATA1 "{SINC_PATH}"']
    assert state.error_queue == []


def test_builtin_short_catalog_switch_reselect_rejects_before_writes(fake_visa):
    state, commands, sessions, run = fake_visa
    assert run("configure-arbitrary", **BUILTIN_PLAYBACK)["builtin_loaded"] is True
    switched = run("configure-arbitrary", **{**BUILTIN_PLAYBACK, "name": "EXP_RISE"})
    assert switched["builtin_loaded"] is False and state.ch1.selected_arbitrary == DEFAULT_ARBITRARY
    state.ch1.arbitrary_catalog_short_names = True
    before = dict(state.ch1.arbitrary_points)
    with pytest.raises(WaveformVerificationError, match="conflicts"):
        run("configure-arbitrary", **BUILTIN_PLAYBACK)
    assert sessions[-1].writes == []
    assert not any(
        isinstance(command, str)
        and command.startswith(("OUTPut1 ", "MMEMory:LOAD", "SOURce1:DATA:VOLatile:CLEar"))
        for command in commands
    )
    assert state.ch1.selected_arbitrary == DEFAULT_ARBITRARY
    assert state.ch1.arbitrary_points == before
    assert state.error_queue == []


@pytest.mark.parametrize(
    "failure",
    ["other-readback", "short-readback", "error-queue", "selection-timeout", "error-queue-timeout"],
)
def test_builtin_short_catalog_source_failure_stops_before_writes(
    fake_visa, monkeypatch, failure
):
    state, commands, sessions, run = fake_visa
    state.ch1.arbitrary_points.clear()
    state.ch1.arbitrary_points["SINC"] = 128
    if failure == "other-readback":
        state.ch1.selected_arbitrary = DEFAULT_ARBITRARY
    elif failure == "short-readback":
        state.ch1.selected_arbitrary = "SINC"
    else:
        state.ch1.selected_arbitrary = SINC_PATH
    private_detail = "PRIVATE_TEST_VISA_DETAIL"
    if failure == "error-queue":
        state.error_queue = [f'-222,"{private_detail}"']
    timeout_command = {
        "selection-timeout": "SOURce1:FUNCtion:ARBitrary?",
        "error-queue-timeout": "SYSTem:ERRor?",
    }.get(failure)
    if timeout_command is not None:
        original = SimulatedResource.query

        def fail_query(session, command):
            if command == timeout_command:
                raise TimeoutError(private_detail)
            return original(session, command)

        monkeypatch.setattr(SimulatedResource, "query", fail_query)
    before_selected = state.ch1.selected_arbitrary
    before_points = dict(state.ch1.arbitrary_points)
    with pytest.raises(WaveformVerificationError, match="conflicts") as error:
        run("configure-arbitrary", **BUILTIN_PLAYBACK)
    assert private_detail not in str(error.value)
    if timeout_command is not None:
        assert isinstance(error.value.__cause__, TimeoutError)
    if failure == "error-queue":
        assert "SCPI error -222" in str(error.value)
    assert sessions[-1].writes == []
    assert not any(
        isinstance(command, str)
        and command.startswith(("OUTPut1 ", "MMEMory:LOAD", "SOURce1:FUNCtion:ARBitrary "))
        for command in commands
    )
    assert state.ch1.selected_arbitrary == before_selected
    assert state.ch1.arbitrary_points == before_points


def test_builtin_reuse_preserves_prewrite_error_queue_check(fake_visa):
    state, _commands, sessions, run = fake_visa
    state.ch1.arbitrary_points[SINC_PATH] = 128
    state.ch1.selected_arbitrary = SINC_PATH
    state.error_queue = ['-222,"Value out of range"']
    with pytest.raises(WaveformVerificationError, match="already contained SCPI error -222"):
        run("configure-arbitrary", **BUILTIN_PLAYBACK)
    assert sessions[-1].writes == []


@pytest.mark.parametrize("channel", [1, 2])
def test_simulator_duplicate_builtin_load_queues_786(channel):
    state = Simulated33521BState(model_id="keysight-33512b")
    session = SimulatedResource(state)
    load = f'MMEMory:LOAD:DATA{channel} "{SINC_PATH}"'
    session.write(load)
    session.write(load)
    assert state.channels[channel].arbitrary_points[SINC_PATH] == 128
    assert state.error_queue == ['+786,"Specified arb waveform already exists"']
    assert session.query("SYSTem:ERRor?") == '+786,"Specified arb waveform already exists"'


@pytest.mark.parametrize("failure,message", [
    ("memory", "SCPI error -225"), ("completion", "did not confirm completion"),
    ("missing", "missing after loading"),
])
def test_builtin_arbitrary_load_failures_stop_before_playback(fake_visa, monkeypatch, failure, message):
    state, _, sessions, run = fake_visa
    if failure == "memory":
        state.ch1.arbitrary_points["FULL"] = state.ch1.arbitrary_free_points
    elif failure == "completion":
        query = SimulatedResource.query
        monkeypatch.setattr(SimulatedResource, "query", lambda self, command:
                            "0" if command == "*OPC?" else query(self, command))
    else:
        write = SimulatedResource._apply_write
        monkeypatch.setattr(SimulatedResource, "_apply_write", lambda self, command:
                            None if command.startswith("MMEMory:LOAD:") else write(self, command))
    with pytest.raises(VisaWriteError, match=message):
        run("configure-arbitrary", **BUILTIN_PLAYBACK)
    assert sessions[-1].writes == ["OUTPut1 OFF", f'MMEMory:LOAD:DATA1 "{SINC_PATH}"']
    assert state.ch1.selected_arbitrary == DEFAULT_ARBITRARY
    assert not state.ch1.output_enabled and sessions[-1].closed


def test_builtin_arbitrary_rejects_wrong_selection_readback(fake_visa, monkeypatch):
    state, _, _, run = fake_visa
    query = SimulatedResource.query
    monkeypatch.setattr(SimulatedResource, "query", lambda self, command:
                        f'"{DEFAULT_ARBITRARY}"' if command == "SOURce1:FUNCtion:ARBitrary?"
                        else query(self, command))
    with pytest.raises(WaveformVerificationError, match="waveform did not match"):
        run("configure-arbitrary", **BUILTIN_PLAYBACK)
    assert not state.ch1.output_enabled


@pytest.mark.parametrize("order,endian", [("NORM", ">"), ("SWAP", "<")])
def test_binary_upload_uses_instrument_byte_order_without_selecting(
    csv_path,
    fake_visa,
    monkeypatch,
    order,
    endian,
):
    state, commands, sessions, run = fake_visa
    original = SimulatedResource._query_response
    monkeypatch.setattr(
        SimulatedResource,
        "_query_response",
        lambda session, query: order if query == "FORMat:BORDer?" else original(session, query),
    )
    result = run("upload-arbitrary", name="WAVE", path=csv_path, channel=2)
    block = b"SOURce2:DATA:ARBitrary WAVE,#232" + struct.pack(f"{endian}8f", *SAMPLES) + b"\r\n"
    assert [message for message in commands if isinstance(message, bytes)] == [block]
    assert state.ch2.selected_arbitrary == DEFAULT_ARBITRARY
    assert state.ch2.active_function == "SIN"
    assert state.ch2.arbitrary_points == {DEFAULT_ARBITRARY: 40, "WAVE": 8}
    assert state.ch1.arbitrary_points == {DEFAULT_ARBITRARY: 40}
    assert not sessions[-1].writes[:-1]
    assert result["sample_count"] == 8 and "path" not in result and "samples" not in result
    relevant = [
        "binary block" if isinstance(command, bytes) else command
        for command in commands
        if isinstance(command, bytes)
        or command in {"*OPC?", "SYSTem:ERRor?"}
        or "DATA:ATTRibute:POINts?" in command
    ]
    assert relevant == [
        "SYSTem:ERRor?",
        "binary block",
        "*OPC?",
        "SYSTem:ERRor?",
        "SOURce2:DATA:ATTRibute:POINts? WAVE",
    ]
    assert 'SOURce2:DATA:ATTRibute:POINts? "WAVE"' not in commands

    with pytest.raises(WaveformParameterError, match="already exists"):
        run("upload-arbitrary", name="wave", path=csv_path, channel=2)
    assert not sessions[-1].writes


@pytest.mark.parametrize(
    "fake_visa,channel",
    [
        pytest.param("keysight-33521b", 1, id="33521b-ch1"),
        pytest.param("keysight-33512b", 1, id="33512b-ch1"),
        pytest.param("keysight-33512b", 2, id="33512b-ch2"),
    ],
    indirect=["fake_visa"],
)
def test_upload_and_native_sequence_use_bare_points_query(csv_path, fake_visa, channel):
    state, commands, sessions, run = fake_visa
    run("upload-arbitrary", name="WAVE", path=csv_path, channel=channel)
    assert state.channels[channel].arbitrary_points["WAVE"] == 8
    assert f"SOURce{channel}:DATA:ATTRibute:POINts? WAVE" in commands
    assert f'SOURce{channel}:DATA:ATTRibute:POINts? "WAVE"' not in commands

    run("configure-arbitrary-sequence", document=_sequence(), channel=channel)
    assert state.channels[channel].arbitrary_sequences["SEQ"][0][0] == "WAVE"
    assert f"SOURce{channel}:DATA:ATTRibute:POINts? WAVE" in commands
    assert f'SOURce{channel}:DATA:ATTRibute:POINts? "WAVE"' not in commands
    assert sessions[-1].closed


def test_simulator_points_query_accepts_bare_name_and_quoted_path_only():
    state = Simulated33521BState(model_id="keysight-33521b")
    state.ch1.arbitrary_points["WAVE"] = 8
    state.ch1.arbitrary_points["EXT.ARB"] = 12
    state.ch1.arbitrary_points[r"USB:\Wave Files\A.ARB"] = 16
    session = SimulatedResource(state)
    assert session.query("SOURce1:DATA:ATTRibute:POINts? WAVE") == "8"
    assert session.query('SOURce1:DATA:ATTRibute:POINts? "EXT.ARB"') == "12"
    assert session.query(r'SOURce1:DATA:ATTRibute:POINts? "USB:\Wave Files\A.ARB"') == "16"
    with pytest.raises(ValueError, match="Invalid simulated Arbitrary point count query"):
        session.query('SOURce1:DATA:ATTRibute:POINts? "WAVE"')
    with pytest.raises(ValueError, match="Invalid simulated Arbitrary point count query"):
        session.query(r"SOURce1:DATA:ATTRibute:POINts? USB:\Wave Files\A.ARB")


@pytest.mark.parametrize("fake_visa", ["keysight-33510b"], indirect=True)
def test_33510b_arbitrary_is_rejected_before_arbitrary_queries(csv_path, fake_visa):
    _state, commands, sessions, run = fake_visa
    with pytest.raises(WaveformParameterError, match="standard Arbitrary"):
        run("upload-arbitrary", name="WAVE", path=csv_path)
    assert not any(
        isinstance(command, str)
        and ("DATA:ATTRibute" in command or "DATA:VOLatile" in command)
        for command in commands
    )
    assert sessions[-1].writes == []

    with pytest.raises(WaveformParameterError, match="standard Arbitrary"):
        run("configure-arbitrary-sequence", document=_sequence())
    assert not any(
        isinstance(command, str)
        and ("DATA:ATTRibute" in command or "DATA:VOLatile" in command)
        for command in commands
    )
    assert sessions[-1].writes == []

    with pytest.raises(WaveformParameterError, match="standard Arbitrary"):
        run("configure-arbitrary", **BUILTIN_PLAYBACK)
    assert not any(
        isinstance(command, str)
        and any(
            token in command
            for token in (
                "DATA:ATTRibute",
                "DATA:VOLatile",
                "FUNCtion:ARBitrary",
                "MMEMory:LOAD",
            )
        )
        for command in commands
    )
    assert sessions[-1].writes == []


@pytest.mark.parametrize(
    "resource",
    [
        pytest.param(None, id="usb"),
        pytest.param("TCPIP0::192.0.2.10::inst0::INSTR", id="lan"),
    ],
)
def test_upload_timeout_scales_with_binary_size_on_usb(tmp_path, fake_visa, resource):
    _state, _commands, sessions, run = fake_visa
    transfer_timeouts = []
    path = tmp_path / "transfer.csv"
    for name, sample_count in (("SMALL", 4_096), ("NORMAL", 250_000)):
        path.write_bytes(b"0\n" * sample_count)
        run("upload-arbitrary", name=name, path=path, resource=resource)
        session = sessions[-1]
        write_timeout, completion_timeout = [
            timeout
            for message, timeout in session.io_timeouts
            if isinstance(message, bytes) or message == "*OPC?"
        ]
        assert write_timeout == completion_timeout
        transfer_timeouts.append(write_timeout)
        assert all(
            timeout == visa.DEFAULT_TIMEOUT_MS
            for command, timeout in session.io_timeouts
            if isinstance(command, str) and command != "*OPC?"
        )
        assert session.timeout == visa.DEFAULT_TIMEOUT_MS
    small, normal = transfer_timeouts
    if resource is None:
        assert visa.DEFAULT_TIMEOUT_MS < small < normal
        assert normal >= 15_000
    else:
        assert small == normal == visa.DEFAULT_TIMEOUT_MS


@pytest.mark.parametrize(
    "failure,message",
    [
        ("short write", r"binary write \(SOURce1:DATA:ARBitrary WAVE,<binary block>\)"),
        ("completion timeout", r"completion query \(\*OPC\?\)"),
        ("SCPI error", r"error queue query \(SYSTem:ERRor\?, SCPI error -222\)"),
        ("point query", r"point count query \(SOURce1:DATA:ATTRibute:POINts\? WAVE\)"),
        ("point mismatch", r"point count comparison \(SOURce1:DATA:ATTRibute:POINts\? WAVE\)"),
    ],
)
def test_upload_failure_reports_uncertain_memory_without_clearing(
    csv_path,
    fake_visa,
    monkeypatch,
    failure,
    message,
):
    state, commands, sessions, run = fake_visa
    original_query = SimulatedResource.query
    original_write_raw = SimulatedResource.write_raw

    def failed_write(session, write_message):
        count = original_write_raw(session, write_message)
        if failure == "SCPI error":
            state.error_queue.append('-222,"Value out of range"')
        return count - 1 if failure == "short write" else count

    def failed_query(session, command):
        if failure == "completion timeout" and command == "*OPC?":
            raise TimeoutError(r"C:\private\visa\timeout")
        if failure == "point query" and command.startswith("SOURce1:DATA:ATTRibute:POINts? "):
            raise OSError(r"C:\private\visa\path")
        response = original_query(session, command)
        if failure == "point mismatch" and command == "SOURce1:DATA:ATTRibute:POINts? WAVE":
            return "7"
        return response

    monkeypatch.setattr(SimulatedResource, "query", failed_query)
    monkeypatch.setattr(SimulatedResource, "write_raw", failed_write)
    with pytest.raises(VisaWriteError, match=message) as caught:
        run("upload-arbitrary", name="WAVE", path=csv_path)
    error = caught.value
    assert error.code == "visa_write_error"
    assert error.output_state == "off"
    assert error.__cause__ is not None
    assert "memory state may be uncertain" in str(error)
    assert str(csv_path) not in str(error) and "private" not in str(error)
    if failure in {"short write", "completion timeout"}:
        assert commands.count("SYSTem:ERRor?") == 1
    else:
        assert commands.count("SYSTem:ERRor?") == 2
    if failure == "SCPI error":
        assert not any(
            isinstance(command, str) and command.startswith("SOURce1:DATA:ATTRibute:POINts?")
            for command in commands
        )
    if failure in {"short write", "SCPI error"}:
        assert isinstance(error.__cause__, OSError if failure == "short write" else WaveformVerificationError)
    if failure == "completion timeout":
        assert isinstance(error.__cause__, TimeoutError)
    if failure in {"point query", "point mismatch"}:
        assert isinstance(error.__cause__, WaveformVerificationError)
    if failure == "point query":
        assert isinstance(error.__cause__.__cause__, OSError)
    assert state.ch1.arbitrary_points["WAVE"] == 8
    assert sum(isinstance(message, bytes) for message in commands) == 1
    assert all("CLEar" not in write for write in sessions[-1].writes)
    assert sessions[-1].timeout == visa.DEFAULT_TIMEOUT_MS
    assert sessions[-1].closed


@pytest.mark.parametrize(
    "transfer_failure,expected_stage",
    [
        (None, "VISA timeout restoration"),
        ("binary write", "binary write"),
        ("completion query", "completion query"),
    ],
)
def test_upload_timeout_restoration_error_preserves_primary_failure(
    csv_path, fake_visa, monkeypatch, transfer_failure, expected_stage,
):
    _state, commands, sessions, run = fake_visa
    transfer_error = OSError("Injected transfer failure")
    restoration_error = OSError("Injected timeout restoration failure")
    restoration_attempts = []
    original_query = SimulatedResource.query
    original_write = SimulatedResource.write_raw

    def set_timeout(session, timeout):
        if any(isinstance(command, bytes) for command in commands):
            restoration_attempts.append(timeout)
            raise restoration_error
        session.test_timeout = timeout

    def query(session, command):
        if transfer_failure == "completion query" and command == "*OPC?":
            raise transfer_error
        return original_query(session, command)

    def write_raw(session, message):
        if transfer_failure == "binary write":
            raise transfer_error
        return original_write(session, message)

    monkeypatch.setattr(
        SimulatedResource, "timeout", property(lambda session: session.test_timeout, set_timeout),
        raising=False,
    )
    monkeypatch.setattr(SimulatedResource, "query", query)
    monkeypatch.setattr(SimulatedResource, "write_raw", write_raw)

    with pytest.raises(VisaWriteError, match=f"during {expected_stage}") as caught:
        run("upload-arbitrary", name="WAVE", path=csv_path)
    assert caught.value.__cause__ is (transfer_error if transfer_failure else restoration_error)
    assert caught.value.output_state == "off"
    assert restoration_attempts == [visa.DEFAULT_TIMEOUT_MS]
    assert commands.count("SYSTem:ERRor?") == 1
    assert sessions[-1].closed


@pytest.mark.parametrize("row", ["", "1,2", "header", "NaN", "Inf", "-1.01", "1_", "1" * 257])
def test_invalid_csv_rejected_before_visa(tmp_path, row):
    path = tmp_path / "invalid.csv"
    path.write_text("0\n" * 8 + row + "\n", encoding="utf-8")
    with pytest.raises(WaveformParameterError, match="CSV") as upload_error:
        run_arbitrary("upload-arbitrary", {"name": "WAVE", "path": path}, model=MODEL)
    with pytest.raises(WaveformParameterError) as inspection_error:
        inspect_arbitrary_csv(path)
    assert str(inspection_error.value) == str(upload_error.value)


def test_file_bounds_and_model_admission(tmp_path, csv_path, fake_visa, monkeypatch):
    state, _commands, sessions, run = fake_visa
    args = {"name": "WAVE", "path": tmp_path / "missing.csv"}
    # Product Live admits Arbitrary; the missing file still fails before VISA.
    with pytest.raises(WaveformParameterError, match="UTF-8"):
        run_arbitrary("upload-arbitrary", args, resource=state.resource_name)
    with pytest.raises(WaveformParameterError, match="UTF-8"):
        run("upload-arbitrary", **args)
    with pytest.raises(WaveformParameterError, match="Arbitrary name"):
        run("upload-arbitrary", **dict(args, name="bad;*RST"))
    short = tmp_path / "short.csv"
    short.write_text("0\n" * 7, encoding="utf-8")
    with pytest.raises(WaveformParameterError, match="8 samples"):
        run("upload-arbitrary", **dict(args, path=short))
    assert not sessions
    with pytest.raises(WaveformParameterError, match="standard Arbitrary"):
        run_arbitrary("upload-arbitrary", args, model="keysight-33510b")
    with pytest.raises(WaveformParameterError, match="Channel 2"):
        run_arbitrary("list-arbitrary-memory", {"channel": 2}, model="keysight-33521b")

    def no_visa(*_args):
        pytest.fail("dry-run opened VISA")

    monkeypatch.setattr(visa, "create_resource_manager", no_visa)
    plan = run_arbitrary("upload-arbitrary", dict(args, path=csv_path), model=MODEL)
    assert plan["executed"] is False
    assert plan["sample_count"] == 8
    assert "<Float32 definite-length block>" in plan["commands"][0]


@pytest.mark.parametrize("guard", ["memory", "coupling", "output", "unknown tracking"])
def test_upload_respects_memory_allocation_and_channel_safety(csv_path, fake_visa, guard):
    state, _commands, sessions, run = fake_visa
    if guard == "memory":
        state.ch2.arbitrary_points["OLD"] = 999_808  # 64 free points, below one block.
    elif guard == "coupling":
        state.voltage_coupling = True
    elif guard == "output":
        state.ch2.output_enabled = True
    else:
        state.tracking = "UNKNOWN"

    with pytest.raises((WaveformParameterError, WaveformVerificationError)):
        run("upload-arbitrary", name="WAVE", path=csv_path, channel=2)
    assert sessions[-1].writes == []


def test_single_waveform_and_confirmed_clear_keep_channel_isolation(csv_path, fake_visa):
    state, commands, sessions, run = fake_visa
    run("upload-arbitrary", name="WAVE", path=csv_path, channel=2)
    state.ch1.output_enabled = state.ch2.output_enabled = True
    result = run("configure-arbitrary", **PLAYBACK, channel=2)
    assert result["output_state"] == "off"
    assert sessions[-1].writes[0] == "OUTPut2 OFF"
    assert state.ch1.output_enabled is True
    assert state.ch2.selected_arbitrary == "WAVE"
    assert state.ch2.arbitrary_sample_rate_hz == PLAYBACK["sample_rate_hz"]
    assert "*RST" not in commands
    status = visa.query_status(state.resource_name, channel=2)
    assert status.sample_rate_hz == PLAYBACK["sample_rate_hz"]
    assert status.frequency_hz is None

    result = run("list-arbitrary-memory", channel=2)
    assert result["names"] == (DEFAULT_ARBITRARY, "WAVE")
    assert result["free_points"] == 999_744
    assert sessions[-1].writes == []
    with pytest.raises(WaveformParameterError, match="explicit confirmation"):
        run("clear-arbitrary-memory", channel=2)
    assert sessions[-1].writes == []
    run("clear-arbitrary-memory", channel=2, confirm_clear=True)
    assert sessions[-1].writes == ["OUTPut2 OFF", "SOURce2:DATA:VOLatile:CLEar"]
    assert state.ch1.output_enabled is True
    assert state.ch2.arbitrary_points == {DEFAULT_ARBITRARY: 40}
    assert state.ch2.selected_arbitrary == DEFAULT_ARBITRARY


@pytest.mark.parametrize("command,arguments", [
    ("configure-arbitrary", PLAYBACK),
    ("configure-arbitrary", BUILTIN_PLAYBACK),
    ("configure-arbitrary-sequence", {"document": _sequence()}),
])
@pytest.mark.parametrize("response", ["1", "UNKNOWN", None], ids=["on", "unknown", "timeout"])
def test_playback_rejects_unconfirmed_sample_rate_isolation(
    csv_path, fake_visa, monkeypatch, command, arguments, response
):
    state, commands, sessions, run = fake_visa
    run("upload-arbitrary", name="WAVE", path=csv_path, channel=2)
    state.ch1.active_function = state.ch2.active_function = "ARB"
    state.ch1.output_enabled = state.ch2.output_enabled = True
    state.ch1.arbitrary_sample_rate_hz = 40_000

    original = SimulatedResource._query_response

    def query(session, scpi):
        if scpi == "RATE:COUPle:STATe?":
            if response is None:
                raise TimeoutError
            return response
        return original(session, scpi)

    monkeypatch.setattr(SimulatedResource, "_query_response", query)
    with pytest.raises(WaveformVerificationError, match="sample rate coupling"):
        run(command, **arguments, channel=2)

    assert sessions[-1].writes == []
    assert not any(isinstance(scpi, bytes) for scpi in commands)
    assert state.ch1.arbitrary_sample_rate_hz == 40_000
    assert state.ch1.output_enabled and state.ch2.output_enabled


def test_catalog_resolves_loaded_paths_in_the_selected_channel(csv_path, fake_visa, monkeypatch):
    state, commands, sessions, run = fake_visa
    original = SimulatedResource._query_response

    def query(session, command):
        response = original(session, command)
        if command.endswith(":DATA:VOLatile:CATalog?"):
            return response.replace(',"', ', "')
        return response

    monkeypatch.setattr(SimulatedResource, "_query_response", query)
    loaded = r"USB:\Wave Files\A.ARB"
    state.ch2.arbitrary_points[loaded] = 40
    playback = {**PLAYBACK, "name": "a", "channel": 2}
    assert loaded in run("list-arbitrary-memory", channel=2)["names"]
    run("configure-arbitrary", **playback)
    assert f'SOURce2:FUNCtion:ARBitrary "{loaded}"' in commands
    step = {"waveform": "A", "play_control": "once"}
    run("configure-arbitrary-sequence", document=_sequence(steps=[step]), channel=2)
    assert f'SOURce2:DATA:ATTRibute:POINts? "{loaded}"' in commands
    assert f"SOURce2:DATA:ATTRibute:POINts? {loaded}" not in commands
    assert state.ch2.arbitrary_sequences["SEQ"][0][0] == loaded

    with pytest.raises(WaveformParameterError, match="already exists"):
        run("upload-arbitrary", name="A", path=csv_path, channel=2)
    with pytest.raises(WaveformParameterError, match="missing"):
        run("configure-arbitrary", **{**playback, "channel": 1})
    state.ch2.arbitrary_points[r"INT:\Another Folder\A.BARB"] = 40
    with pytest.raises(WaveformVerificationError, match="ambiguous"):
        run("configure-arbitrary", **playback)
    assert sessions[-1].writes == []

    state.ch2.arbitrary_points[r"USB:\X;\B.ARB"] = 40
    with pytest.raises(WaveformVerificationError, match="unsafe catalog"):
        run("configure-arbitrary", **{**playback, "name": "B"})
    assert sessions[-1].writes == []


def test_native_sequence_points_query_uses_catalog_name_format(fake_visa):
    state, commands, _sessions, run = fake_visa
    state.ch2.arbitrary_points["BARE"] = 40
    state.ch2.arbitrary_points["EXT.ARB"] = 40
    step = {"waveform": "BARE", "play_control": "once"}
    run(
        "configure-arbitrary-sequence",
        document=_sequence(name="BARE_SEQ", steps=[step]),
        channel=2,
    )
    assert "SOURce2:DATA:ATTRibute:POINts? BARE" in commands
    assert 'SOURce2:DATA:ATTRibute:POINts? "BARE"' not in commands

    step = {"waveform": "EXT", "play_control": "once"}
    run(
        "configure-arbitrary-sequence",
        document=_sequence(name="EXT_SEQ", steps=[step]),
        channel=2,
    )
    assert 'SOURce2:DATA:ATTRibute:POINts? "EXT.ARB"' in commands
    assert "SOURce2:DATA:ATTRibute:POINts? EXT.ARB" not in commands

    state.ch2.arbitrary_points["SHORT"] = 7
    step = {"waveform": "SHORT", "play_control": "once"}
    with pytest.raises(WaveformParameterError, match="too few samples"):
        run(
            "configure-arbitrary-sequence",
            document=_sequence(name="SHORT_SEQ", steps=[step]),
            channel=2,
        )
    assert "SOURce2:DATA:ATTRibute:POINts? SHORT" in commands


@pytest.mark.parametrize("trigger_source,slope", [("bus", None), ("external", "negative")])
def test_native_sequence_descriptor_and_trigger_routing(csv_path, fake_visa, trigger_source, slope):
    state, commands, sessions, run = fake_visa
    run("upload-arbitrary", name="WAVE", path=csv_path, channel=2)
    document = _sequence(trigger_source=trigger_source)
    if slope is not None:
        document["trigger_slope"] = slope

    result = run("configure-arbitrary-sequence", document=document, channel=2)
    descriptor = (
        b'"SEQ","WAVE",0,once,lowAtStart,4,"WAVE",3,repeat,lowAtStart,4,'
        b'"WAVE",0,onceWaitTrig,lowAtStart,4,"WAVE",0,repeatTilTrig,lowAtStart,4'
    )
    size = str(len(descriptor)).encode()
    assert next(message for message in commands if isinstance(message, bytes)) == (
        b"SOURce2:DATA:SEQuence #" + str(len(size)).encode() + size + descriptor + b"\r\n"
    )
    writes = sessions[-1].writes
    assert writes[0] == "OUTPut2 OFF"
    assert writes.index('SOURce2:FUNCtion:ARBitrary "SEQ"') < writes.index("SOURce2:FUNCtion ARB")
    advance = "SOURce2:FUNCtion:ARBitrary:ADVance SRATe"
    assert writes.index(advance) < writes.index(
        f"TRIGger2:SOURce {'BUS' if trigger_source == 'bus' else 'EXTernal'}"
    )
    assert ("TRIGger2:SLOPe NEGative" in writes) == (trigger_source == "external")
    assert "SOURce2:FUNCtion:ARBitrary?" in commands
    assert "TRIGger2:SOURce?" in commands
    assert ("TRIGger2:SLOPe?" in commands) == (slope is not None)
    assert not any(
        "FILTer" in write or "SYNC" in write.upper() or " ON" in write for write in writes
    )
    assert result["step_count"] == 4
    assert state.ch2.selected_arbitrary == "SEQ"
    assert state.ch2.output_enabled is False
    assert state.ch2.arbitrary_sequences["SEQ"][-1] == ("WAVE", 0, "repeatTilTrig", "lowAtStart", 4)
    set_output(state.resource_name, "on", channel=2)
    send_bus_trigger(state.resource_name)
    assert state.ch2.arbitrary_bus_triggers == (1 if trigger_source == "bus" else 0)
    run("clear-arbitrary-memory", channel=2, confirm_clear=True)
    assert not state.ch2.arbitrary_sequences


@pytest.mark.parametrize("header,response,message", [
    ("SOURce2:FUNCtion:ARBitrary?", '"WAVE"', "did not match the requested name"),
    ("TRIGger2:SOURce?", "BUS", "readback mismatch"),
    ("TRIGger2:SLOPe?", "POS", "readback mismatch"),
    ("TRIGger2:SLOPe?", None, "query error or timeout"),
    ("SOURce2:DATA:VOLatile:CATalog?", '"WAVE"', "missing from the Arbitrary catalog"),
])
def test_native_sequence_rejects_unconfirmed_readback(
    csv_path, fake_visa, monkeypatch, header, response, message,
):
    state, _, sessions, run = fake_visa
    run("upload-arbitrary", name="WAVE", path=csv_path, channel=2)
    query = SimulatedResource.query

    def bad_readback(self, command):
        if command == header and "SEQ" in state.ch2.arbitrary_sequences:
            if response is None:
                raise TimeoutError
            return response
        return query(self, command)

    monkeypatch.setattr(SimulatedResource, "query", bad_readback)
    with pytest.raises(WaveformVerificationError, match=message):
        run("configure-arbitrary-sequence", channel=2,
            document=_sequence(trigger_source="external", trigger_slope="negative"))
    assert not state.ch2.output_enabled and sessions[-1].closed


@pytest.mark.parametrize(("catalog_entry", "selection", "accepted"), [
    (r"INT:\FIRST\SEQ.seq", r"INT:\SECOND\SEQ.seq", False),
    (r"INT:\FIRST\SEQ.SEQ", "int:/first/seq.seq", True),
    (r"INT:\FIRST\SEQ.seq", "seq", True),
    ("SEQ", r"INT:\FIRST\SEQ.seq", True),
])
def test_native_sequence_checks_catalog_and_selection_path(
    csv_path, fake_visa, monkeypatch, catalog_entry, selection, accepted,
):
    state, _, _, run = fake_visa
    run("upload-arbitrary", name="WAVE", path=csv_path, channel=2)
    query = SimulatedResource.query

    def instrument_paths(self, command):
        if "SEQ" in state.ch2.arbitrary_sequences:
            if command == "SOURce2:DATA:VOLatile:CATalog?":
                return f'"WAVE","{catalog_entry}"'
            if command == "SOURce2:FUNCtion:ARBitrary?":
                return f'"{selection}"'
        return query(self, command)

    monkeypatch.setattr(SimulatedResource, "query", instrument_paths)
    if accepted:
        assert run("configure-arbitrary-sequence", channel=2, document=_sequence())["step_count"] == 4
    else:
        with pytest.raises(WaveformVerificationError, match="path did not match the catalog"):
            run("configure-arbitrary-sequence", channel=2, document=_sequence())
    assert not state.ch2.output_enabled


def test_sequence_model_and_memory_errors_fail_before_writes(csv_path, fake_visa):
    state, _commands, sessions, run = fake_visa
    run("upload-arbitrary", name="WAVE", path=csv_path, channel=1)
    with pytest.raises(WaveformParameterError, match="missing"):
        run("configure-arbitrary-sequence", document=_sequence(), channel=2)
    assert not sessions[-1].writes
    with pytest.raises(WaveformParameterError, match="limit"):
        run(
            "configure-arbitrary-sequence",
            document=_sequence(sample_rate_hz=160_000_001),
            channel=1,
        )
    assert not sessions[-1].writes
    state.model_id = "keysight-33510b"
    with pytest.raises(WaveformParameterError, match="standard Arbitrary"):
        run("list-arbitrary-memory")
    assert not sessions[-1].writes


@pytest.mark.parametrize(
    "changes",
    [
        {"version": True},
        {"steps": []},
        {"steps": [{}] * 513},
        {"trigger_source": "immediate"},
        {"trigger_slope": "positive"},
        {"marker_mode": "maintain"},
        {"steps": [{"waveform": "WAVE", "play_control": "repeat", "repeat_count": 1_000_001}]},
        {"steps": [{"waveform": "WAVE", "play_control": "onceWaitTrig", "repeat_count": 1}]},
    ],
)
def test_sequence_document_bounds(changes):
    with pytest.raises(WaveformParameterError):
        run_arbitrary(
            "configure-arbitrary-sequence", {"document": _sequence(**changes)}, model=MODEL
        )


def test_dry_run_sequence_maximum_steps():
    fixed = {"waveform": "WAVE", "play_control": "repeat", "repeat_count": 1_000_000}
    document = _sequence(steps=[fixed] * 512)
    result = run_arbitrary("configure-arbitrary-sequence", {"document": document}, model=MODEL)
    assert result["step_count"] == 512
    assert result["executed"] is False
    assert "SOURce1:FUNCtion:ARBitrary:ADVance SRATe" in result["commands"]


def test_simulator_sequence_capacity_is_shared_per_channel_and_reset_by_clear(fake_visa):
    state, _commands, _sessions, run = fake_visa
    step = {"waveform": "EXP_RISE", "play_control": "once"}
    run("configure-arbitrary-sequence", document=_sequence(steps=[step] * 512), channel=2)
    extra = _sequence(name="EXTRA", steps=[step])
    with pytest.raises(VisaWriteError):
        run("configure-arbitrary-sequence", document=extra, channel=2)
    assert "EXTRA.seq" not in run("list-arbitrary-memory", channel=2)["names"]
    assert state.ch2.selected_arbitrary == "SEQ"

    run("configure-arbitrary-sequence", document=extra, channel=1)
    run("clear-arbitrary-memory", channel=2, confirm_clear=True)
    assert run("list-arbitrary-memory", channel=2)["names"] == (DEFAULT_ARBITRARY,)
    assert state.ch2.selected_arbitrary == DEFAULT_ARBITRARY
    run("configure-arbitrary-sequence", document=extra, channel=2)
    assert "EXTRA.seq" in run("list-arbitrary-memory", channel=1)["names"]
    assert "EXTRA.seq" in run("list-arbitrary-memory", channel=2)["names"]


def test_csv_inspection_is_hardware_free_and_matches_upload(csv_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Inspection opened VISA")

    monkeypatch.setattr(visa, "create_resource_manager", forbidden)
    result = inspect_arbitrary_csv(csv_path)
    assert isinstance(result, ArbitraryCsvInspection)
    assert result.sample_count == 8
    assert (result.min_sample, result.max_sample, result.allocation_points) == (-1, 1, 128)
    assert result.preview_representation == "samples"
    assert result.preview == tuple(enumerate(SAMPLES))
    plan = run_arbitrary("upload-arbitrary", {"name": "WAVE", "path": csv_path}, model=MODEL)
    assert plan["sample_count"] == result.sample_count and not plan["executed"]

    # Exercise Float32 rounding and allocation across the 128-point boundary.
    csv_path.write_text("0.1\n" * 129, encoding="utf-8")
    rounded = struct.unpack("f", struct.pack("f", 0.1))[0]
    result = inspect_arbitrary_csv(str(csv_path))
    assert result.sample_count == 129 and result.allocation_points == 256
    assert result.min_sample == result.max_sample == rounded
    assert result.preview == tuple(enumerate([rounded] * 129))


def test_csv_inspection_bounded_preview_preserves_endpoints_and_extrema(tmp_path):
    path = tmp_path / "large.csv"
    samples = [0.0] * 10001
    samples[0], samples[-1] = 0.25, -0.25
    samples[31], samples[9991] = -1.0, 1.0
    samples[401], samples[402] = 0.75, -0.75
    path.write_text("\n".join(map(str, samples)), encoding="utf-8-sig")
    result = inspect_arbitrary_csv(path, preview_max_points=101)
    assert result.sample_count == 10001 and result.allocation_points == 10112
    assert result.preview_representation == "min-max"
    assert len(result.preview) <= 101
    assert result.preview[0] == (0, 0.25) and result.preview[-1] == (10000, -0.25)
    assert (31, -1.0) in result.preview and (9991, 1.0) in result.preview
    assert (401, 0.75) in result.preview and (402, -0.75) in result.preview
    assert [i for i, _ in result.preview] == sorted({i for i, _ in result.preview})
    assert all(samples[i] == value for i, value in result.preview)
    minimal = inspect_arbitrary_csv(path, preview_max_points=4)
    assert minimal.preview == ((0, 0.25), (31, -1.0), (9991, 1.0), (10000, -0.25))
    stats = inspect_arbitrary_csv(path, preview_max_points=0)
    assert stats.preview_representation == "none" and stats.preview == ()
    assert (stats.min_sample, stats.max_sample) == (-1.0, 1.0)


@pytest.mark.parametrize("budget", [True, -1, 1, 3, 4.0, 10001])
def test_csv_inspection_rejects_invalid_preview_budget(csv_path, budget):
    with pytest.raises(WaveformParameterError):
        inspect_arbitrary_csv(csv_path, preview_max_points=budget)


def test_csv_inspection_file_errors_match_parser(tmp_path, monkeypatch):
    from wavegen_tool_core import arbitrary

    monkeypatch.setattr(arbitrary, "_MAX_POINTS", 8)
    cases = {
        "short.csv": b"0\n" * 7,
        "too-many.csv": b"0\n" * 9,
        "invalid-utf8.csv": b"0\n" * 7 + b"\xff",
    }
    for name, content in cases.items():
        (tmp_path / name).write_bytes(content)
    # A descriptor must not bypass regular-file admission or be consumed/closed.
    read_fd, write_fd = os.pipe()
    try:
        try:
            os.write(write_fd, b"0\n" * 8)
        finally:
            os.close(write_fd)
        for path in [*(tmp_path / name for name in cases), tmp_path / "missing.csv", tmp_path, read_fd]:
            with pytest.raises(WaveformParameterError) as upload:
                run_arbitrary("upload-arbitrary", {"name": "WAVE", "path": path}, model=MODEL)
            with pytest.raises(WaveformParameterError) as inspection:
                inspect_arbitrary_csv(path)
            assert str(inspection.value) == str(upload.value)
        assert os.read(read_fd, 16) == b"0\n" * 8
    finally:
        with suppress(OSError):
            os.close(read_fd)
