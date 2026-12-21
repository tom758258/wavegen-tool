"""Product Live admission policy and opened-feature equivalence.

The fake live instrument is backed by the simulator state machine, but the
resource-manager factory is an ordinary callable, so Core treats it as a
real instrument: detected identity and Product Live policy fully apply.
"""

import pytest

from wavegen_tool_core import (
    Simulated33521BState,
    plan_basic_workflow,
    plan_software_sequence,
    run_arbitrary,
    run_basic_workflow,
    run_dual_channel,
    run_software_sequence,
    visa,
)
from wavegen_tool_core.action_arguments import settings_capability_metadata
from wavegen_tool_core.errors import (
    UnsupportedConnectionScopeError,
    UnsupportedInstrumentError,
    WaveformParameterError,
)
from wavegen_tool_core.identity import (
    SUPPORT_POLICY_MODE_PRODUCT,
    SUPPORT_POLICY_MODE_VALIDATION,
)
from wavegen_tool_core.simulator import (
    SimulatedResource,
    SimulatedResourceManager,
    SimulatedResourceManagerFactory,
)
from wavegen_tool_core.software_sequence import (
    SoftwareSequenceError,
    validate_software_sequence,
)
from wavegen_tool_core.basic_workflows import validate_basic_workflow

USB_RESOURCE = "USB0::0x0000::0x0000::FAKE::INSTR"
TCPIP_RESOURCE = "TCPIP0::192.0.2.10::inst0::INSTR"
MODELS = ("keysight-33510b", "keysight-33512b", "keysight-33521b")
COMBINATIONS = (
    ("system", USB_RESOURCE, "@ivi"),
    ("system", TCPIP_RESOURCE, "@ivi"),
    ("@py", TCPIP_RESOURCE, "@py"),
)


class _RecordingSession(SimulatedResource):
    def __init__(self, state, writes, queries):
        super().__init__(state)
        self._writes = writes
        self._queries = queries

    def write(self, command):
        self._writes.append(command)
        return super().write(command)

    def write_raw(self, message):
        self._writes.append(message)
        return super().write_raw(message)

    def query(self, command):
        self._queries.append(command)
        return super().query(command)


class _RecordingManager(SimulatedResourceManager):
    def __init__(self, state, writes, queries):
        super().__init__(state)
        self._writes = writes
        self._queries = queries

    def open_resource(self, resource_name, **kwargs):
        return _RecordingSession(self.state, self._writes, self._queries)

    def close(self):
        pass


class FakeLive:
    """One detected model behind an ordinary (non-simulator) factory."""

    def __init__(self, model_id):
        self.model_id = model_id
        self.state = Simulated33521BState(model_id=model_id)
        self.writes = []
        self.queries = []
        self.factory_calls = []

    def factory(self, pyvisa_library):
        self.factory_calls.append(pyvisa_library)
        return _RecordingManager(self.state, self.writes, self.queries)

    def options(self, mode=SUPPORT_POLICY_MODE_PRODUCT):
        return {
            "resource_manager_factory": self.factory,
            "support_policy_mode": mode,
            # Contributor Validation keeps its exact-model requirement;
            # Product Live needs no special parameter.
            "expected_model_id": (
                self.model_id if mode == SUPPORT_POLICY_MODE_VALIDATION else None
            ),
        }


def assert_product_validation_equivalent(model_id, operation):
    """Same operation, fresh instruments: identical queries and writes."""
    product = FakeLive(model_id)
    product_result = operation(product, SUPPORT_POLICY_MODE_PRODUCT)
    validation = FakeLive(model_id)
    validation_result = operation(validation, SUPPORT_POLICY_MODE_VALIDATION)
    assert product.queries == validation.queries
    assert product.writes == validation.writes
    return product, product_result, validation_result


@pytest.mark.parametrize("model_id", MODELS)
@pytest.mark.parametrize(("backend", "resource", "library"), COMBINATIONS)
def test_product_live_model_backend_matrix(model_id, backend, resource, library):
    fake = FakeLive(model_id)
    if model_id == "keysight-33512b" and backend == "@py":
        with pytest.raises(UnsupportedConnectionScopeError) as caught:
            visa.identify_instrument(resource, backend, **fake.options())
        error = caught.value
        assert "33512B" in str(error)
        assert "'@py' backend is not supported for Product Live" in str(error)
        assert "use the 'system' backend" in str(error)
        assert error.backend == "@py"
        assert error.transport == "tcpip"
        assert error.identity.canonical_model_id == model_id
    else:
        result = visa.identify_instrument(resource, backend, **fake.options())
        assert result.identity.canonical_model_id == model_id
        assert result.backend == backend
    # Exactly one manager for the requested backend: no fallback attempt.
    assert fake.factory_calls == [library]
    assert fake.queries == [visa.IDN_QUERY]
    assert fake.writes == []


def test_contributor_validation_still_admits_33512b_py():
    fake = FakeLive("keysight-33512b")
    options = fake.options(SUPPORT_POLICY_MODE_VALIDATION)
    result = visa.identify_instrument(TCPIP_RESOURCE, "@py", **options)
    assert result.identity.model == "33512B"
    configured = visa.configure_sine(TCPIP_RESOURCE, 1000, 0.1, backend="@py", **options)
    assert configured.output_state == "off"
    assert fake.writes
    assert fake.factory_calls == ["@py", "@py"]


def test_genuine_simulator_is_exempt_from_33512b_py_restriction():
    state = Simulated33521BState(model_id="keysight-33512b")

    class TcpipManager(SimulatedResourceManager):
        def open_resource(self, resource_name, **kwargs):
            return SimulatedResource(self.state)

    class TcpipFactory(SimulatedResourceManagerFactory):
        def __call__(self, pyvisa_library):
            return TcpipManager(self.state)

    result = visa.identify_instrument(
        TCPIP_RESOURCE, "@py", resource_manager_factory=TcpipFactory(state)
    )
    assert result.identity.model == "33512B"


def test_simulator_factory_returning_real_manager_is_not_exempt():
    fake = FakeLive("keysight-33512b")

    class PlainSession:
        timeout = None

        def query(self, command):
            fake.queries.append(command)
            return "Keysight Technologies,33512B,SERIAL,1.00"

        def write(self, command):
            fake.writes.append(command)

        def close(self):
            pass

    class PlainManager:
        def open_resource(self, resource_name, **kwargs):
            return PlainSession()

        def close(self):
            pass

    class ImpostorFactory(SimulatedResourceManagerFactory):
        def __call__(self, pyvisa_library):
            return PlainManager()

    factory = ImpostorFactory(Simulated33521BState(model_id="keysight-33521b"))
    with pytest.raises(UnsupportedConnectionScopeError, match="33512B"):
        visa.identify_instrument(
            TCPIP_RESOURCE, "@py", resource_manager_factory=factory
        )
    assert fake.queries == [visa.IDN_QUERY]
    assert fake.writes == []


def _sequence_document():
    return {
        "version": 1,
        "steps": [
            {
                "action": "configure-sine",
                "arguments": {
                    "frequency_hz": 1000,
                    "amplitude_vpp": 0.1,
                    "am": {
                        "modulation_frequency_hz": 100,
                        "depth_percent": 50,
                        "shape": "square",
                    },
                },
            },
            {"action": "configure-tracking", "arguments": {"mode": "on"}},
            {"action": "configure-tracking", "arguments": {"mode": "off"}},
            {"action": "list-arbitrary-memory", "arguments": {}},
            {"action": "status", "arguments": {}},
        ],
    }


@pytest.mark.parametrize(
    "operation",
    [
        lambda fake: visa.identify_instrument(
            TCPIP_RESOURCE, "@py", **fake.options()
        ),
        lambda fake: visa.query_status(TCPIP_RESOURCE, "@py", **fake.options()),
        lambda fake: visa.query_waveform_settings(
            TCPIP_RESOURCE, "@py", **fake.options()
        ),
        lambda fake: visa.query_output_settings(
            TCPIP_RESOURCE, "@py", **fake.options()
        ),
        lambda fake: visa.query_sync_settings(
            TCPIP_RESOURCE, "@py", **fake.options()
        ),
        lambda fake: visa.query_advanced_mode(
            TCPIP_RESOURCE, "@py", **fake.options()
        ),
        lambda fake: visa.read_error_queue(TCPIP_RESOURCE, "@py", **fake.options()),
        lambda fake: visa.configure_sine(
            TCPIP_RESOURCE,
            1000,
            0.1,
            backend="@py",
            am=visa.AMConfig(100, 50, shape="square"),
            **fake.options(),
        ),
        lambda fake: visa.configure_sine_sweep(
            TCPIP_RESOURCE,
            2,
            8,
            "linear",
            1,
            0.1,
            backend="@py",
            trigger_source="external",
            trigger_delay_s=0.1,
            **fake.options(),
        ),
        lambda fake: visa.set_output(TCPIP_RESOURCE, "on", "@py", **fake.options()),
        lambda fake: visa.send_bus_trigger(TCPIP_RESOURCE, "@py", **fake.options()),
        lambda fake: visa.configure_sync(
            TCPIP_RESOURCE,
            visa.SyncConfig(1, "normal", "normal"),
            "@py",
            **fake.options(),
        ),
        lambda fake: visa.set_sync_output(
            TCPIP_RESOURCE, "on", "@py", **fake.options()
        ),
        lambda fake: visa.update_sine_amplitude(
            TCPIP_RESOURCE, 0.2, "@py", **fake.options()
        ),
        lambda fake: run_arbitrary(
            "list-arbitrary-memory",
            {},
            resource=TCPIP_RESOURCE,
            backend="@py",
            **fake.options(),
        ),
        lambda fake: run_arbitrary(
            "configure-arbitrary",
            {
                "name": "SINC",
                "load_builtin": True,
                "sample_rate_hz": 1e6,
                "amplitude_vpp": 1.0,
            },
            resource=TCPIP_RESOURCE,
            backend="@py",
            **fake.options(),
        ),
        lambda fake: run_dual_channel(
            "configure-tracking",
            {"mode": "on"},
            resource=TCPIP_RESOURCE,
            backend="@py",
            **fake.options(),
        ),
        lambda fake: run_dual_channel(
            "dual-channel-status",
            {},
            resource=TCPIP_RESOURCE,
            backend="@py",
            **fake.options(),
        ),
        lambda fake: run_dual_channel(
            "output",
            {"channel": "all", "enabled": True},
            resource=TCPIP_RESOURCE,
            backend="@py",
            **fake.options(),
        ),
        lambda fake: run_software_sequence(
            _sequence_document(),
            resource=TCPIP_RESOURCE,
            backend="@py",
            **fake.options(),
        ),
        lambda fake: run_basic_workflow(
            "run-amplitude-ramp",
            {"start_vpp": 0.1, "stop_vpp": 0.2, "step_vpp": 0.1, "dwell_s": 0.01},
            resource=TCPIP_RESOURCE,
            backend="@py",
            **fake.options(),
        ),
    ],
)
def test_33512b_py_product_rejected_before_control_writes_at_every_entry(operation):
    fake = FakeLive("keysight-33512b")
    with pytest.raises(Exception) as caught:
        operation(fake)
    error = caught.value
    if isinstance(error, SoftwareSequenceError):
        assert error.code == "unsupported_connection_scope"
        assert "33512B" in str(error)
    else:
        assert isinstance(error, UnsupportedConnectionScopeError)
    assert fake.factory_calls == ["@py"]
    assert fake.queries == [visa.IDN_QUERY]
    assert fake.writes == []


def test_expected_model_mismatch_and_unknown_model_still_fail_closed():
    fake = FakeLive("keysight-33512b")
    with pytest.raises(UnsupportedInstrumentError, match="expected exact model"):
        visa.identify_instrument(
            TCPIP_RESOURCE,
            backend="@py",
            expected_model_id="keysight-33521b",
            resource_manager_factory=fake.factory,
        )
    assert fake.writes == []

    unknown = FakeLive("keysight-33521b")
    unknown.state.model_id = "keysight-33521b"
    session_state = Simulated33521BState(model_id="keysight-33521b")

    class UnknownSession(SimulatedResource):
        def query(self, command):
            unknown.queries.append(command)
            if command == visa.IDN_QUERY:
                return "Keysight Technologies,33522B,SERIAL,1.00"
            return super().query(command)

        def write(self, command):
            unknown.writes.append(command)
            return super().write(command)

    class UnknownManager(SimulatedResourceManager):
        def open_resource(self, resource_name, **kwargs):
            return UnknownSession(session_state)

        def close(self):
            pass

    with pytest.raises(UnsupportedInstrumentError, match="Unsupported instrument"):
        visa.configure_sine(
            TCPIP_RESOURCE,
            1000,
            0.1,
            backend="@py",
            resource_manager_factory=lambda library: UnknownManager(session_state),
        )
    assert unknown.queries == [visa.IDN_QUERY]
    assert unknown.writes == []


def test_capability_limits_are_retained_in_product_live():
    # 33510B has no Arbitrary; rejection precedes any control write.
    fake = FakeLive("keysight-33510b")
    with pytest.raises(WaveformParameterError, match="standard Arbitrary"):
        run_arbitrary(
            "list-arbitrary-memory", {}, resource=USB_RESOURCE, **fake.options()
        )
    assert fake.writes == []

    # 33521B has no Channel 2 or dual-channel operations.
    for operation in (
        lambda f: visa.configure_sine(
            USB_RESOURCE, 1000, 0.1, channel=2, **f.options()
        ),
        lambda f: run_dual_channel(
            "configure-tracking", {"mode": "on"}, resource=USB_RESOURCE, **f.options()
        ),
        lambda f: run_dual_channel(
            "output",
            {"channel": "all", "enabled": True},
            resource=USB_RESOURCE,
            **f.options(),
        ),
    ):
        fake = FakeLive("keysight-33521b")
        with pytest.raises(WaveformParameterError):
            operation(fake)
        assert fake.writes == []

    # Phase Sync remains applicable to the single-channel model.
    fake = FakeLive("keysight-33521b")
    result = run_dual_channel(
        "phase-sync", {}, resource=USB_RESOURCE, **fake.options()
    )
    assert result["channels"] == [1]
    assert "PHASe:SYNChronize" in fake.writes


def _other_channel_release(fake, mode):
    options = fake.options(mode)
    visa.configure_sine(USB_RESOURCE, 100, 0.1, channel=2, **options)
    visa.configure_sine(
        USB_RESOURCE,
        10000,
        0.1,
        am=visa.AMConfig(depth_percent=40, source="ch2"),
        **options,
    )
    # Reconfiguring the receiver releases the other-channel route under the
    # same both-outputs-OFF safety flow as Contributor Validation.
    return visa.configure_sine(USB_RESOURCE, 1000, 0.1, **options)


def _sync_cycle(fake, mode):
    options = fake.options(mode)
    visa.configure_sync(
        USB_RESOURCE, visa.SyncConfig(1, "normal", "normal"), **options
    )
    visa.set_sync_output(USB_RESOURCE, "on", **options)
    return visa.set_sync_output(USB_RESOURCE, "off", **options)


def _readbacks(fake, mode):
    options = fake.options(mode)
    visa.query_status(USB_RESOURCE, **options)
    visa.query_waveform_settings(USB_RESOURCE, **options)
    visa.query_output_settings(USB_RESOURCE, **options)
    visa.query_sync_settings(USB_RESOURCE, **options)
    visa.query_advanced_mode(USB_RESOURCE, **options)
    return visa.read_error_queue(USB_RESOURCE, **options)


def _dual_cycle(fake, mode):
    options = fake.options(mode)
    run_dual_channel("configure-tracking", {"mode": "on"}, resource=USB_RESOURCE, **options)
    run_dual_channel("configure-tracking", {"mode": "off"}, resource=USB_RESOURCE, **options)
    return run_dual_channel(
        "output", {"channel": "all", "enabled": False}, resource=USB_RESOURCE, **options
    )


@pytest.mark.parametrize(
    ("model_id", "operation"),
    [
        (
            "keysight-33512b",
            lambda fake, mode: visa.configure_sine(
                USB_RESOURCE,
                1000,
                0.1,
                am=visa.AMConfig(100, 50, shape="square"),
                **fake.options(mode),
            ),
        ),
        ("keysight-33510b", _other_channel_release),
        (
            "keysight-33512b",
            lambda fake, mode: visa.configure_sine(
                USB_RESOURCE,
                1000,
                0.1,
                burst=visa.CountedBurstConfig(
                    2,
                    trigger_source="bus",
                    start_phase_deg=90,
                    trigger_delay_s=0.1,
                ),
                **fake.options(mode),
            ),
        ),
        (
            "keysight-33510b",
            lambda fake, mode: visa.configure_sine_sweep(
                USB_RESOURCE,
                2,
                8,
                "linear",
                1,
                0.1,
                trigger_source="external",
                trigger_delay_s=0.1,
                **fake.options(mode),
            ),
        ),
        ("keysight-33521b", _sync_cycle),
        (
            "keysight-33521b",
            lambda fake, mode: run_arbitrary(
                "configure-arbitrary",
                {
                    "name": "SINC",
                    "load_builtin": True,
                    "sample_rate_hz": 1e6,
                    "amplitude_vpp": 1.0,
                },
                resource=USB_RESOURCE,
                **fake.options(mode),
            ),
        ),
        ("keysight-33510b", _dual_cycle),
        (
            "keysight-33512b",
            lambda fake, mode: run_basic_workflow(
                "run-amplitude-ramp",
                {
                    "start_vpp": 0.1,
                    "stop_vpp": 0.2,
                    "step_vpp": 0.1,
                    "dwell_s": 0.01,
                },
                resource=USB_RESOURCE,
                **fake.options(mode),
            ),
        ),
        (
            "keysight-33512b",
            lambda fake, mode: run_software_sequence(
                _sequence_document(), resource=USB_RESOURCE, **fake.options(mode)
            ),
        ),
        ("keysight-33512b", _readbacks),
        (
            "keysight-33521b",
            lambda fake, mode: run_dual_channel(
                "phase-sync", {}, resource=USB_RESOURCE, **fake.options(mode)
            ),
        ),
    ],
)
def test_opened_features_match_contributor_validation(model_id, operation):
    fake, _, _ = assert_product_validation_equivalent(model_id, operation)
    assert fake.writes or operation is _readbacks


def test_readback_operations_never_write_in_product_live():
    fake, _, _ = assert_product_validation_equivalent("keysight-33512b", _readbacks)
    assert fake.writes == []
    assert fake.queries


def test_arbitrary_and_native_sequence_match_contributor_validation(tmp_path):
    csv_path = tmp_path / "wave.csv"
    csv_path.write_text("0\n0.25\n0.5\n0.25\n0\n-0.25\n-0.5\n-0.25\n", encoding="utf-8")
    document = {
        "version": 1,
        "steps": [
            {
                "action": "upload-arbitrary",
                "arguments": {"name": "WAVE", "path": str(csv_path)},
            },
            {
                "action": "configure-arbitrary",
                "arguments": {
                    "name": "WAVE",
                    "sample_rate_hz": 1e6,
                    "amplitude_vpp": 1.0,
                },
            },
            {
                "action": "configure-arbitrary-sequence",
                "arguments": {
                    "document": {
                        "version": 1,
                        "name": "SEQ",
                        "sample_rate_hz": 1e6,
                        "amplitude_vpp": 1.0,
                        "trigger_source": "bus",
                        "steps": [{"waveform": "WAVE", "play_control": "once"}],
                    }
                },
            },
            {"action": "list-arbitrary-memory", "arguments": {}},
        ],
    }

    def operation(fake, mode):
        return run_software_sequence(
            document, resource=USB_RESOURCE, **fake.options(mode)
        )

    fake, result, _ = assert_product_validation_equivalent(
        "keysight-33512b", operation
    )
    assert result["status"] == "completed"
    assert any(isinstance(write, bytes) for write in fake.writes)


def test_product_live_plan_parameters_are_retained_without_rejection():
    document = _sequence_document()
    sequence = validate_software_sequence(document, product_live=True)
    assert len(sequence.steps) == len(document["steps"])
    plan = plan_software_sequence(document, "keysight-33512b", product_live=True)
    assert plan["status"] == "planned"

    ramp = {"start_vpp": 0.1, "stop_vpp": 0.2, "step_vpp": 0.1, "dwell_s": 1}
    validate_basic_workflow("run-amplitude-ramp", ramp, product_live=True)
    plan = plan_basic_workflow(
        "run-amplitude-ramp", ramp, "keysight-33512b", product_live=True
    )
    assert plan["status"] == "planned"


@pytest.mark.parametrize("model_id", MODELS)
def test_settings_metadata_admits_applicable_operations(model_id):
    metadata = settings_capability_metadata(model_id)
    assert metadata["product_live_model"] is True
    operations = metadata["operations"]
    assert operations
    assert all(
        scope["product_live"] == "admitted" for scope in operations.values()
    )
    if model_id == "keysight-33510b":
        assert not any("arbitrary" in name for name in operations)
        assert "configure-tracking" in operations
    if model_id == "keysight-33521b":
        assert "configure-arbitrary" in operations
        assert "configure-tracking" not in operations
        assert "phase-sync" in operations
    restrictions = metadata["product_live_parameter_restrictions"]
    assert restrictions["modulation_shape"] == [
        "sine",
        "square",
        "up-ramp",
        "triangle",
        "down-ramp",
    ]
    assert restrictions["modulation_source"] == (
        ["internal"] if model_id == "keysight-33521b" else ["internal", "ch1", "ch2"]
    )
    assert restrictions["burst_start_phase_deg"] == [-360.0, 360.0]
    assert restrictions["explicit_trigger_delay"] is True
    assert restrictions["sweep_trigger_sources"] == [
        "immediate",
        "bus",
        "timer",
        "external",
    ]
    assert restrictions["sync_output"] == ["off", "on"]
