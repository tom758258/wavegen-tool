from decimal import FloatOperation, Inexact, localcontext
from unittest.mock import Mock

import pyvisa
from pyvisa.constants import RENLineOperation
import pytest

import wavegen_tool_core.visa as visa_module
from wavegen_tool_core.capabilities import capabilities_for_model_id
from wavegen_tool_core.errors import (
    ErrorQueueQueryError,
    IdnQueryError,
    MalformedIdnError,
    OperationInterrupted,
    ResourceDiscoveryError,
    ResourceManagerError,
    ResourceOpenError,
    StatusQueryError,
    UnsupportedConnectionScopeError,
    UnsupportedInstrumentError,
    UnsupportedTransportError,
    VisaCleanupError,
    VisaWriteError,
    WaveformParameterError,
    WaveformVerificationError,
)
from wavegen_tool_core.identity import SUPPORT_POLICY_MODE_VALIDATION
from wavegen_tool_core.simulator import (
    SIMULATED_33521B_RESOURCE,
    Simulated33521BState,
    SimulatedResource,
    SimulatedResourceManager,
    SimulatedResourceManagerFactory,
)
from wavegen_tool_core.visa import (
    AMConfig,
    BPSKConfig,
    CountedBurstConfig,
    DEFAULT_TIMEOUT_MS,
    FMConfig,
    FSKConfig,
    GatedBurstConfig,
    OutputConfig,
    PMConfig,
    PWMConfig,
    SumConfig,
    SyncConfig,
    IDN_QUERY,
    LIVE_VERIFY_TIMEOUT_MS,
    ResourceListEntry,
    configure_dc,
    configure_noise,
    configure_prbs,
    configure_pulse,
    configure_ramp,
    configure_ramp_sweep,
    configure_sine,
    configure_output,
    configure_sync,
    configure_sine_sweep,
    configure_square,
    configure_square_sweep,
    configure_triangle,
    configure_triangle_list_sweep,
    configure_triangle_sweep,
    dry_run_output,
    dry_run_sync,
    dry_run_prbs,
    dry_run_pulse,
    dry_run_ramp,
    dry_run_sine,
    dry_run_sine_sweep,
    dry_run_square,
    dry_run_triangle,
    identify_instrument,
    list_resources,
    normalize_serial_baud_rate,
    normalize_serial_termination,
    query_status,
    read_error_queue,
    resolve_voltage_inputs,
    send_bus_trigger,
    set_output,
    set_sync_output,
)

from visa_fakes import (
    FakeManager,
    FakeSession,
    RecordingFactory,
    USB_RESOURCE,
    VALID_IDN,
)


TCPIP_RESOURCE = "TCPIP0::192.0.2.10::inst0::INSTR"
ASRL_RESOURCE = "ASRL6::INSTR"
STATUS_RESPONSES = {
    "OUTPut1?": " 0 ",
    "SOURce1:FUNCtion?": " sin ",
    "SOURce1:FREQuency?": "1.000000000000000E+03",
    "SOURce1:VOLTage:UNIT?": " vpp ",
    "SOURce1:VOLTage?": "1.000000000000000E-01",
    "SOURce1:VOLTage:OFFSet?": "0.000000000000000E+00",
    "OUTPut1:LOAD?": "9.900000000000000E+37",
}
PULSE_RESPONSES = {
    "SOURce1:FUNCtion:PULSe:TRANsition? MAXimum": "1.000000000000000E-06",
    "OUTPut1?": "0",
    "SOURce1:FUNCtion?": "PULS",
    "SOURce1:FREQuency?": "10000000.0000005",
    "SOURce1:FUNCtion:PULSe:WIDTh?": "5.005e-08",
    "SOURce1:FUNCtion:PULSe:TRANsition?": "2.005e-08",
    "SOURce1:PHASe?": "0",
}


class FakeErrorQueueSession(FakeSession):
    """FakeSession with a FIFO response queue for SYSTem:ERRor?."""

    def __init__(
        self,
        error_queue_responses,
        response=VALID_IDN,
        *,
        close_error=None,
        events=None,
        responses_by_command=None,
    ):
        super().__init__(
            response,
            close_error=close_error,
            events=events,
            responses_by_command=responses_by_command,
        )
        self.error_queue_responses = list(error_queue_responses)

    def query(self, command):
        if command != "SYSTem:ERRor?":
            return super().query(command)
        self.queries.append(command)
        self.events.append(("query", command))
        if self.error_queue_responses:
            return self.error_queue_responses.pop(0)
        return '+0,"No error"'


@pytest.mark.parametrize("library", ["@ivi", "@py", "@bt"])
@pytest.mark.parametrize("configured_library", ["@py", "synthetic-visa-library@ivi"])
def test_create_resource_manager_uses_requested_pyvisa_arguments(
    monkeypatch, library, configured_library
):
    manager = FakeManager()
    resource_manager = Mock(return_value=manager)
    monkeypatch.setenv("PYVISA_LIBRARY", configured_library)
    monkeypatch.setattr(pyvisa, "ResourceManager", resource_manager)

    assert visa_module.create_resource_manager(library) is manager

    resource_manager.assert_called_once_with(library)


@pytest.mark.parametrize("operation", [identify_instrument, list_resources])
@pytest.mark.parametrize(
    ("backend", "library"),
    [(None, "@ivi"), ("system", "@ivi"), ("@py", "@py")],
)
def test_missing_requested_backend_uses_existing_error_without_fallback(
    monkeypatch, operation, backend, library
):
    load_error = ValueError(
        "Wrapper not found: No package named pyvisa_py"
        if library == "@py"
        else "IVI VISA library not found"
    )
    resource_manager = Mock(side_effect=load_error)
    monkeypatch.setenv("PYVISA_LIBRARY", "@ivi" if library == "@py" else "@py")
    monkeypatch.setattr(pyvisa, "ResourceManager", resource_manager)

    args = (TCPIP_RESOURCE,) if operation is identify_instrument else ()
    with pytest.raises(ResourceManagerError) as error:
        if backend is None:
            operation(*args)
        else:
            operation(*args, backend=backend)

    resource_manager.assert_called_once_with(library)
    assert error.value.backend == (backend or "system")
    assert str(error.value) == "Could not create the requested VISA ResourceManager."
    assert error.value.__cause__ is load_error


@pytest.mark.parametrize(
    ("backend", "library"),
    [
        ("system", "@ivi"),
        ("@py", "@py"),
    ],
)
def test_raw_resource_listing_uses_selected_backend_once_and_closes(backend, library):
    resources = (ASRL_RESOURCE, TCPIP_RESOURCE, "GPIB0::10::INSTR", USB_RESOURCE)
    manager = FakeManager(resources=resources)
    factory = RecordingFactory(manager)

    result = list_resources(backend, resource_manager_factory=factory)

    assert factory.calls == [library]
    assert manager.list_calls == 1
    assert manager.opened_resources == []
    assert manager.session.queries == []
    assert manager.session.control_ren_calls == []
    assert manager.close_calls == 1
    assert result.backend == backend
    assert result.resources == tuple(ResourceListEntry(resource=item) for item in resources)


def test_raw_resource_listing_empty_result_is_successful_and_closes():
    manager = FakeManager(resources=())

    result = list_resources(resource_manager_factory=RecordingFactory(manager))

    assert result.resources == ()
    assert manager.list_calls == 1
    assert manager.opened_resources == []
    assert manager.close_calls == 1


def test_resource_listing_manager_creation_failure_is_distinct():
    calls = []

    def failing_factory(pyvisa_library):
        calls.append(pyvisa_library)
        raise RuntimeError("private manager detail")

    with pytest.raises(ResourceManagerError) as error:
        list_resources("system", resource_manager_factory=failing_factory)

    assert calls == ["@ivi"]
    assert error.value.backend == "system"


def test_raw_resource_listing_failure_closes_manager_without_retry():
    manager = FakeManager(list_error=RuntimeError("private listing detail"))

    with pytest.raises(ResourceDiscoveryError) as error:
        list_resources("@py", resource_manager_factory=RecordingFactory(manager))

    assert error.value.backend == "@py"
    assert str(error.value) == "Could not list VISA resources."
    assert manager.list_calls == 1
    assert manager.opened_resources == []
    assert manager.session.queries == []
    assert manager.close_calls == 1


def test_resource_listing_failure_remains_primary_when_cleanup_fails():
    manager = FakeManager(
        list_error=RuntimeError("listing failed"),
        close_error=RuntimeError("close failed"),
    )

    with pytest.raises(ResourceDiscoveryError) as error:
        list_resources(resource_manager_factory=RecordingFactory(manager))

    assert error.value.cleanup_errors == ("ResourceManager close failed",)
    assert manager.list_calls == 1
    assert manager.close_calls == 1


def test_resource_listing_cleanup_only_failure_is_reported():
    manager = FakeManager(
        resources=(TCPIP_RESOURCE,),
        close_error=RuntimeError("close failed"),
    )

    with pytest.raises(VisaCleanupError) as error:
        list_resources(resource_manager_factory=RecordingFactory(manager))

    assert error.value.backend == "system"
    assert "ResourceManager close failed" in str(error.value)
    assert manager.list_calls == 1
    assert manager.close_calls == 1


def test_system_live_only_verifies_usb_tcpip_and_asrl_and_skips_other_transports():
    gpib = "GPIB0::10::INSTR"
    pxi = "PXI0::0::INSTR"
    vxi = "VXI0::1::INSTR"
    unknown = "SOME0::VALUE::INSTR"
    resources = (ASRL_RESOURCE, TCPIP_RESOURCE, gpib, USB_RESOURCE, pxi, vxi, unknown)
    asrl_session = FakeSession(response="Agilent Technologies,33521B,SERIAL,FIRMWARE")
    tcpip_session = FakeSession(response="Vendor,Model,Serial,Firmware")
    usb_session = FakeSession(response="not,a,required,identity")
    manager = FakeManager(
        resources=resources,
        sessions_by_resource={
            ASRL_RESOURCE: asrl_session,
            TCPIP_RESOURCE: tcpip_session,
            USB_RESOURCE: usb_session,
        },
    )

    result = list_resources(
        "system",
        live_only=True,
        resource_manager_factory=RecordingFactory(manager),
    )

    assert manager.list_calls == 1
    assert manager.opened_resources == [ASRL_RESOURCE, TCPIP_RESOURCE, USB_RESOURCE]
    assert manager.open_calls[0] == (
        ASRL_RESOURCE,
        {"open_timeout": LIVE_VERIFY_TIMEOUT_MS},
    )
    assert manager.open_calls[1:] == [(TCPIP_RESOURCE, {}), (USB_RESOURCE, {})]
    assert asrl_session.timeout == LIVE_VERIFY_TIMEOUT_MS
    assert tcpip_session.timeout == LIVE_VERIFY_TIMEOUT_MS
    assert usb_session.timeout == LIVE_VERIFY_TIMEOUT_MS
    assert asrl_session.queries == [IDN_QUERY]
    assert tcpip_session.queries == [IDN_QUERY]
    assert usb_session.queries == [IDN_QUERY]
    assert asrl_session.close_calls == 1
    assert tcpip_session.close_calls == 1
    assert usb_session.close_calls == 1
    assert asrl_session.control_ren_calls == []
    assert tcpip_session.control_ren_calls == []
    assert usb_session.control_ren_calls == [RENLineOperation.address_gtl]
    assert manager.close_calls == 1
    assert result.resources == (
        ResourceListEntry(
            ASRL_RESOURCE,
            "Agilent Technologies",
            "33521B",
            model_id="keysight-33521b",
            model_support_status="product_live_model",
        ),
        ResourceListEntry(
            TCPIP_RESOURCE,
            "Vendor",
            "Model",
            model_support_status="unsupported",
        ),
        ResourceListEntry(
            USB_RESOURCE,
            "not",
            "a",
            model_support_status="unsupported",
        ),
    )


def test_pyvisa_py_live_only_verifies_tcpip_and_skips_usb():
    tcpip_session = FakeSession(response="any non-empty response")
    manager = FakeManager(
        resources=(USB_RESOURCE, ASRL_RESOURCE, TCPIP_RESOURCE),
        sessions_by_resource={TCPIP_RESOURCE: tcpip_session},
    )
    factory = RecordingFactory(manager)

    result = list_resources(
        "@py",
        live_only=True,
        resource_manager_factory=factory,
    )

    assert factory.calls == ["@py"]
    assert manager.opened_resources == [TCPIP_RESOURCE]
    assert tcpip_session.queries == [IDN_QUERY]
    assert tcpip_session.control_ren_calls == []
    assert tcpip_session.close_calls == 1
    assert result.resources == (
        ResourceListEntry(TCPIP_RESOURCE, model_support_status="unidentified"),
    )


def test_system_usb_live_only_cleanup_orders_gtl_before_session_and_manager_close():
    events = []
    session = FakeSession(events=events)
    manager = FakeManager(
        resources=(USB_RESOURCE,),
        sessions_by_resource={USB_RESOURCE: session},
        events=events,
    )

    list_resources(
        "system",
        live_only=True,
        resource_manager_factory=RecordingFactory(manager),
    )

    assert session.control_ren_calls == [RENLineOperation.address_gtl]
    assert events == [
        ("query", IDN_QUERY),
        ("control_ren", RENLineOperation.address_gtl),
        ("close",),
        ("manager_close",),
    ]


def test_system_usb_live_only_gtl_failure_closes_session_and_manager():
    session = FakeSession(control_ren_error=RuntimeError("GTL failed"))
    manager = FakeManager(
        resources=(USB_RESOURCE,),
        sessions_by_resource={USB_RESOURCE: session},
    )

    with pytest.raises(VisaCleanupError) as error:
        list_resources(
            "system",
            live_only=True,
            resource_manager_factory=RecordingFactory(manager),
        )

    assert "return to local failed" in str(error.value)
    assert session.control_ren_calls == [RENLineOperation.address_gtl]
    assert session.close_calls == 1
    assert manager.close_calls == 1


def test_multiple_usb_live_only_cleanup_errors_preserve_candidate_order():
    first_resource = "USB0::0x0000::0x0000::MY00000001::INSTR"
    second_resource = "USB0::0x0000::0x0000::MY00000002::INSTR"
    events = []
    first_session = FakeSession(
        control_ren_error=RuntimeError("first GTL failed"),
        events=events,
    )
    second_session = FakeSession(
        close_error=RuntimeError("second close failed"),
        events=events,
    )
    manager = FakeManager(
        resources=(first_resource, second_resource),
        sessions_by_resource={
            first_resource: first_session,
            second_resource: second_session,
        },
        events=events,
    )

    with pytest.raises(VisaCleanupError) as error:
        list_resources(
            "system",
            live_only=True,
            resource_manager_factory=RecordingFactory(manager),
        )

    assert str(error.value) == (
        "VISA cleanup failed: return to local failed; session close failed."
    )
    assert first_session.control_ren_calls == [RENLineOperation.address_gtl]
    assert second_session.control_ren_calls == [RENLineOperation.address_gtl]
    assert first_session.close_calls == 1
    assert second_session.close_calls == 1
    assert manager.close_calls == 1
    assert events == [
        ("query", IDN_QUERY),
        ("control_ren", RENLineOperation.address_gtl),
        ("close",),
        ("query", IDN_QUERY),
        ("control_ren", RENLineOperation.address_gtl),
        ("close",),
        ("manager_close",),
    ]


def test_simulator_live_only_does_not_attempt_gtl():
    manager = SimulatedResourceManager()

    result = list_resources(
        "system",
        live_only=True,
        resource_manager_factory=lambda _library: manager,
    )

    assert result.resources == (
        ResourceListEntry(
            SIMULATED_33521B_RESOURCE,
            "KEYSIGHT TECHNOLOGIES",
            "33521B",
            model_id="keysight-33521b",
            model_support_status="product_live_model",
        ),
    )
    assert manager.closed


def test_live_only_keeps_parsed_identity_for_any_instrument_and_unknown_for_malformed():
    unsupported = "USB0::0x0000::0x0000::MY00000001::INSTR"
    malformed = "TCPIP0::192.0.2.11::inst0::INSTR"
    unsupported_session = FakeSession(
        response="Keysight Technologies,34465A,SERIAL,FIRMWARE"
    )
    malformed_session = FakeSession(response="non-standard response")
    manager = FakeManager(
        resources=(unsupported, malformed),
        sessions_by_resource={
            unsupported: unsupported_session,
            malformed: malformed_session,
        },
    )

    result = list_resources(
        live_only=True,
        resource_manager_factory=RecordingFactory(manager),
    )

    assert result.resources == (
        ResourceListEntry(
            unsupported,
            "Keysight Technologies",
            "34465A",
            model_support_status="unsupported",
        ),
        ResourceListEntry(malformed, model_support_status="unidentified"),
    )
    assert unsupported_session.queries == [IDN_QUERY]
    assert malformed_session.queries == [IDN_QUERY]


@pytest.mark.parametrize(
    ("token", "expected"),
    [
        ("CR", "\r"),
        ("LF", "\n"),
        ("CRLF", "\r\n"),
        ("NONE", None),
        (" cr ", "\r"),
    ],
)
def test_serial_termination_normalization(token, expected):
    assert normalize_serial_termination(token) == expected


@pytest.mark.parametrize("value", [9600, "9600"])
def test_positive_serial_baud_rate_normalization(value):
    assert normalize_serial_baud_rate(value) == 9600


@pytest.mark.parametrize("value", [0, -1, "not-an-integer", 9600.5, True])
def test_invalid_serial_baud_rate_is_rejected(value):
    with pytest.raises(ValueError):
        normalize_serial_baud_rate(value)


def test_explicit_serial_settings_apply_only_to_asrl():
    asrl_session = FakeSession()
    usb_session = FakeSession()
    manager = FakeManager(
        resources=(ASRL_RESOURCE, USB_RESOURCE),
        sessions_by_resource={
            ASRL_RESOURCE: asrl_session,
            USB_RESOURCE: usb_session,
        },
    )

    list_resources(
        live_only=True,
        serial_baud_rate=9600,
        serial_read_termination="LF",
        serial_write_termination="NONE",
        resource_manager_factory=RecordingFactory(manager),
    )

    assert asrl_session.baud_rate == 9600
    assert asrl_session.read_termination == "\n"
    assert asrl_session.write_termination is None
    assert usb_session.baud_rate == 4800
    assert usb_session.read_termination == "existing read"
    assert usb_session.write_termination == "existing write"


def test_omitted_serial_settings_do_not_overwrite_asrl_session():
    session = FakeSession()
    manager = FakeManager(
        resources=(ASRL_RESOURCE,),
        sessions_by_resource={ASRL_RESOURCE: session},
    )

    list_resources(
        live_only=True,
        resource_manager_factory=RecordingFactory(manager),
    )

    assert session.baud_rate == 4800
    assert session.read_termination == "existing read"
    assert session.write_termination == "existing write"


def test_asrl_query_timeout_is_filtered_closed_and_next_candidate_continues():
    timeout_session = FakeSession(query_error=TimeoutError("private timeout"))
    live_session = FakeSession(response="Vendor,Model,Serial,Firmware")
    manager = FakeManager(
        resources=(ASRL_RESOURCE, TCPIP_RESOURCE),
        sessions_by_resource={
            ASRL_RESOURCE: timeout_session,
            TCPIP_RESOURCE: live_session,
        },
    )

    result = list_resources(
        live_only=True,
        resource_manager_factory=RecordingFactory(manager),
    )

    assert manager.opened_resources == [ASRL_RESOURCE, TCPIP_RESOURCE]
    assert timeout_session.queries == [IDN_QUERY]
    assert timeout_session.close_calls == 1
    assert live_session.queries == [IDN_QUERY]
    assert result.resources == (
        ResourceListEntry(
            TCPIP_RESOURCE,
            "Vendor",
            "Model",
            model_support_status="unsupported",
        ),
    )


def test_asrl_open_failure_is_filtered_without_retry_and_next_candidate_continues():
    live_asrl = "ASRL7::INSTR"
    live_session = FakeSession(response="Vendor,Model,Serial,Firmware")
    manager = FakeManager(
        resources=(ASRL_RESOURCE, live_asrl),
        open_errors={ASRL_RESOURCE: TimeoutError("private open timeout")},
        sessions_by_resource={live_asrl: live_session},
    )

    result = list_resources(
        live_only=True,
        resource_manager_factory=RecordingFactory(manager),
    )

    assert manager.open_calls == [
        (ASRL_RESOURCE, {"open_timeout": LIVE_VERIFY_TIMEOUT_MS}),
        (live_asrl, {"open_timeout": LIVE_VERIFY_TIMEOUT_MS}),
    ]
    assert live_session.queries == [IDN_QUERY]
    assert live_session.close_calls == 1
    assert result.resources == (
        ResourceListEntry(
            live_asrl,
            "Vendor",
            "Model",
            model_support_status="unsupported",
        ),
    )


def test_live_only_filters_failures_and_empty_responses_without_retry():
    open_failure = "TCPIP0::192.0.2.11::inst0::INSTR"
    query_failure = "TCPIP0::192.0.2.12::inst0::INSTR"
    timeout = "TCPIP0::192.0.2.13::inst0::INSTR"
    empty = "TCPIP0::192.0.2.14::inst0::INSTR"
    live = "TCPIP0::192.0.2.15::inst0::INSTR"
    query_failure_session = FakeSession(query_error=RuntimeError("query failed"))
    timeout_session = FakeSession(query_error=TimeoutError("timed out"))
    empty_session = FakeSession(response="  \r\n")
    live_session = FakeSession(response="response")
    manager = FakeManager(
        resources=(open_failure, query_failure, timeout, empty, live),
        open_errors={open_failure: RuntimeError("open failed")},
        sessions_by_resource={
            query_failure: query_failure_session,
            timeout: timeout_session,
            empty: empty_session,
            live: live_session,
        },
    )

    result = list_resources(
        live_only=True,
        resource_manager_factory=RecordingFactory(manager),
    )

    assert manager.opened_resources == [
        open_failure,
        query_failure,
        timeout,
        empty,
        live,
    ]
    assert query_failure_session.queries == [IDN_QUERY]
    assert timeout_session.queries == [IDN_QUERY]
    assert empty_session.queries == [IDN_QUERY]
    assert live_session.queries == [IDN_QUERY]
    assert query_failure_session.close_calls == 1
    assert timeout_session.close_calls == 1
    assert empty_session.close_calls == 1
    assert live_session.close_calls == 1
    assert manager.close_calls == 1
    assert result.resources == (
        ResourceListEntry(live, model_support_status="unidentified"),
    )


def test_live_only_session_cleanup_failure_raises_after_manager_cleanup():
    session = FakeSession(response="response", close_error=RuntimeError("close failed"))
    manager = FakeManager(
        resources=(TCPIP_RESOURCE,),
        sessions_by_resource={TCPIP_RESOURCE: session},
    )

    with pytest.raises(VisaCleanupError) as error:
        list_resources(
            live_only=True,
            resource_manager_factory=RecordingFactory(manager),
        )

    assert "session close failed" in str(error.value)
    assert session.queries == [IDN_QUERY]
    assert session.close_calls == 1
    assert manager.close_calls == 1


def test_system_backend_lifecycle_queries_once_and_closes():
    session = FakeSession()
    manager = FakeManager(session)
    factory = RecordingFactory(manager)

    result = identify_instrument(USB_RESOURCE, "system", resource_manager_factory=factory)

    assert factory.calls == ["@ivi"]
    assert manager.opened_resources == [USB_RESOURCE]
    assert session.timeout == DEFAULT_TIMEOUT_MS
    assert session.queries == [IDN_QUERY]
    assert session.close_calls == 1
    assert manager.close_calls == 1
    assert result.backend == "system"
    assert result.transport == "usb"
    assert result.identity.canonical_model_id == "keysight-33521b"


def test_identify_validation_policy_accepts_matching_33512b():
    session = FakeSession(
        response="Keysight Technologies,33512B,MY00000000,1.00"
    )
    manager = FakeManager(session)

    result = identify_instrument(
        USB_RESOURCE,
        support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
        expected_model_id="keysight-33512b",
        resource_manager_factory=RecordingFactory(manager),
    )

    assert session.queries == [IDN_QUERY]
    assert session.writes == []
    assert result.identity.canonical_model_id == "keysight-33512b"
    assert result.identity.model_supported is True


def test_identify_validation_expected_model_mismatch_fails_closed():
    session = FakeSession()
    manager = FakeManager(session)

    with pytest.raises(UnsupportedInstrumentError, match="expected exact model ID"):
        identify_instrument(
            USB_RESOURCE,
            support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
            expected_model_id="keysight-33512b",
            resource_manager_factory=RecordingFactory(manager),
        )

    assert session.queries == [IDN_QUERY]
    assert session.writes == []


def test_identify_product_policy_accepts_33512b():
    session = FakeSession(
        response="Keysight Technologies,33512B,MY00000000,1.00"
    )
    manager = FakeManager(session)

    result = identify_instrument(
        USB_RESOURCE,
        resource_manager_factory=RecordingFactory(manager),
    )

    assert session.queries == [IDN_QUERY]
    assert session.writes == []
    assert result.identity.canonical_model_id == "keysight-33512b"
    assert result.identity.model_supported is True


def test_system_usb_cleanup_orders_gtl_before_session_and_manager_close():
    events = []
    session = FakeSession(events=events)
    manager = FakeManager(session, events=events)

    identify_instrument(
        USB_RESOURCE,
        "system",
        resource_manager_factory=RecordingFactory(manager),
    )

    assert session.control_ren_calls == [RENLineOperation.address_gtl]
    assert events == [
        ("query", IDN_QUERY),
        ("control_ren", RENLineOperation.address_gtl),
        ("close",),
        ("manager_close",),
    ]


def test_gtl_failure_closes_resources_and_reports_cleanup_failure():
    session = FakeSession(control_ren_error=RuntimeError("GTL failed"))
    manager = FakeManager(session)

    with pytest.raises(VisaCleanupError) as error:
        identify_instrument(
            USB_RESOURCE,
            resource_manager_factory=RecordingFactory(manager),
        )

    assert "return to local failed" in str(error.value)
    assert session.control_ren_calls == [RENLineOperation.address_gtl]
    assert session.close_calls == 1
    assert manager.close_calls == 1


def test_gtl_failure_does_not_hide_primary_operation_error():
    session = FakeSession(
        query_error=TimeoutError("query timed out"),
        control_ren_error=RuntimeError("GTL failed"),
    )
    manager = FakeManager(session)

    with pytest.raises(IdnQueryError) as error:
        identify_instrument(
            USB_RESOURCE,
            resource_manager_factory=RecordingFactory(manager),
        )

    assert error.value.cleanup_errors == ("return to local failed",)
    assert session.close_calls == 1
    assert manager.close_calls == 1


@pytest.mark.parametrize("step", ["return to local", "session close", "ResourceManager close"])
def test_cleanup_interrupt_preserves_timeout_and_attempts_both_closes(step):
    interrupt = KeyboardInterrupt()
    session = FakeSession(
        query_error=TimeoutError(),
        control_ren_error=interrupt if step == "return to local" else None,
        close_error=interrupt if step == "session close" else None,
    )
    manager = FakeManager(session, close_error=interrupt if step == "ResourceManager close" else None)
    with pytest.raises(IdnQueryError) as error:
        identify_instrument(USB_RESOURCE, resource_manager_factory=RecordingFactory(manager))
    assert isinstance(error.value.__cause__, TimeoutError)
    assert error.value.cleanup_errors == (f"{step} interrupted",)
    assert session.close_calls == manager.close_calls == 1


def test_primary_interrupt_retains_all_cleanup_failures():
    interrupt = KeyboardInterrupt()
    session = FakeSession(query_error=interrupt, control_ren_error=OSError(), close_error=OSError())
    manager = FakeManager(session, close_error=OSError())
    with pytest.raises(KeyboardInterrupt) as error:
        query_status(USB_RESOURCE, resource_manager_factory=RecordingFactory(manager))
    assert error.value is interrupt
    assert interrupt.cleanup_errors == (
        "return to local failed", "session close failed", "ResourceManager close failed",
    )
    assert session.close_calls == manager.close_calls == 1


def test_output_on_cleanup_interrupt_warns_and_closes_both_handles():
    session = FakeSession(control_ren_error=KeyboardInterrupt())
    manager = FakeManager(session)
    with pytest.raises(KeyboardInterrupt) as error:
        set_output(USB_RESOURCE, "on", resource_manager_factory=RecordingFactory(manager))
    assert error.value.output_state == "on"
    assert "may remain on" in str(error.value)
    assert session.writes == ["OUTPut1 ON"]
    assert session.close_calls == manager.close_calls == 1


def test_system_backend_accepts_tcpip():
    manager = FakeManager()
    factory = RecordingFactory(manager)

    result = identify_instrument(TCPIP_RESOURCE, "system", resource_manager_factory=factory)

    assert factory.calls == ["@ivi"]
    assert manager.opened_resources == [TCPIP_RESOURCE]
    assert manager.session.control_ren_calls == []
    assert manager.session.close_calls == 1
    assert manager.close_calls == 1
    assert result.backend == "system"
    assert result.transport == "tcpip"


def test_pyvisa_py_backend_accepts_tcpip_without_fallback():
    manager = FakeManager()
    factory = RecordingFactory(manager)

    result = identify_instrument(TCPIP_RESOURCE, "@py", resource_manager_factory=factory)

    assert factory.calls == ["@py"]
    assert manager.opened_resources == [TCPIP_RESOURCE]
    assert manager.session.control_ren_calls == []
    assert manager.session.close_calls == 1
    assert manager.close_calls == 1
    assert result.backend == "@py"
    assert result.transport == "tcpip"


def test_pyvisa_py_usb_is_rejected_before_resource_manager_creation():
    manager = FakeManager()
    factory = RecordingFactory(manager)

    with pytest.raises(UnsupportedConnectionScopeError) as error:
        identify_instrument(USB_RESOURCE, "@py", resource_manager_factory=factory)

    assert factory.calls == []
    assert manager.opened_resources == []
    assert manager.session.queries == []
    assert error.value.backend == "@py"
    assert error.value.transport == "usb"


@pytest.mark.parametrize(
    "resource",
    [
        "GPIB0::10::INSTR",
        "ASRL1::INSTR",
        "SOME0::VALUE::INSTR",
    ],
)
def test_unsupported_transport_is_rejected_before_resource_manager_creation(resource):
    manager = FakeManager()
    factory = RecordingFactory(manager)

    with pytest.raises(UnsupportedTransportError):
        identify_instrument(resource, "system", resource_manager_factory=factory)

    assert factory.calls == []
    assert manager.opened_resources == []
    assert manager.session.queries == []


def test_resource_manager_creation_failure_is_distinct():
    calls = []

    def failing_factory(pyvisa_library):
        calls.append(pyvisa_library)
        raise RuntimeError("manager failed")

    with pytest.raises(ResourceManagerError) as error:
        identify_instrument(USB_RESOURCE, "system", resource_manager_factory=failing_factory)

    assert calls == ["@ivi"]
    assert error.value.backend == "system"


def test_resource_open_failure_closes_manager():
    manager = FakeManager(open_error=RuntimeError("open failed"))

    with pytest.raises(ResourceOpenError):
        identify_instrument(USB_RESOURCE, resource_manager_factory=RecordingFactory(manager))

    assert manager.opened_resources == [USB_RESOURCE]
    assert manager.session.close_calls == 0
    assert manager.close_calls == 1


def test_query_failure_closes_session_and_manager():
    session = FakeSession(query_error=TimeoutError("query timed out"))
    manager = FakeManager(session)

    with pytest.raises(IdnQueryError):
        identify_instrument(USB_RESOURCE, resource_manager_factory=RecordingFactory(manager))

    assert session.queries == [IDN_QUERY]
    assert session.close_calls == 1
    assert manager.close_calls == 1


def test_malformed_idn_closes_session_and_manager():
    session = FakeSession(response="too,few,fields")
    manager = FakeManager(session)

    with pytest.raises(MalformedIdnError):
        identify_instrument(USB_RESOURCE, resource_manager_factory=RecordingFactory(manager))

    assert session.close_calls == 1
    assert manager.close_calls == 1


def test_unsupported_model_closes_session_and_manager():
    session = FakeSession(response="Keysight Technologies,33522B,MY00000000,1.00")
    manager = FakeManager(session)

    with pytest.raises(UnsupportedInstrumentError):
        identify_instrument(USB_RESOURCE, resource_manager_factory=RecordingFactory(manager))

    assert session.close_calls == 1
    assert manager.close_calls == 1


def test_cleanup_error_does_not_hide_query_error():
    session = FakeSession(
        query_error=TimeoutError("query timed out"),
        close_error=RuntimeError("session close failed"),
        control_ren_error=RuntimeError("GTL failed"),
    )
    manager = FakeManager(session, close_error=RuntimeError("manager close failed"))

    with pytest.raises(IdnQueryError) as error:
        identify_instrument(USB_RESOURCE, resource_manager_factory=RecordingFactory(manager))

    assert error.value.cleanup_errors == (
        "return to local failed",
        "session close failed",
        "ResourceManager close failed",
    )
    assert session.close_calls == 1
    assert manager.close_calls == 1


@pytest.mark.parametrize(
    ("session_close_error", "manager_close_error", "expected"),
    [
        (RuntimeError("session"), None, ("session close failed",)),
        (None, RuntimeError("manager"), ("ResourceManager close failed",)),
    ],
)
def test_cleanup_only_failure_is_reported(session_close_error, manager_close_error, expected):
    session = FakeSession(close_error=session_close_error)
    manager = FakeManager(session, close_error=manager_close_error)

    with pytest.raises(VisaCleanupError) as error:
        identify_instrument(USB_RESOURCE, resource_manager_factory=RecordingFactory(manager))

    assert all(item in str(error.value) for item in expected)


def test_configure_sine_identifies_then_writes_safe_channel_one_sequence():
    session = FakeSession()
    manager = FakeManager(session)

    result = configure_sine(
        USB_RESOURCE,
        1000,
        0.1,
        0,
        50,
        resource_manager_factory=RecordingFactory(manager),
    )

    assert session.queries == [IDN_QUERY]
    assert session.writes == [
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
    ]
    assert "OUTPut1 ON" not in session.writes
    assert result.output_state == "off"
    assert result.load == "50"
    assert session.close_calls == 1
    assert manager.close_calls == 1


def test_configure_sine_internal_am_writes_ordered_normal_sequence_with_output_off():
    session = FakeSession()
    manager = FakeManager(session)

    result = configure_sine(
        USB_RESOURCE,
        1_000_000,
        0.1,
        am=AMConfig(1_000, 50),
        resource_manager_factory=RecordingFactory(manager),
    )

    assert session.writes[:10] == [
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
    ]
    assert session.writes[-6:] == [
        "SOURce1:AM:SOURce INTernal",
        "SOURce1:AM:DSSC OFF",
        "SOURce1:AM:INTernal:FUNCtion SINusoid",
        "SOURce1:AM:INTernal:FREQuency 1000",
        "SOURce1:AM:DEPTh 50",
        "SOURce1:AM:STATe ON",
    ]
    assert "OUTPut1 ON" not in session.writes
    assert result.output_state == "off"
    assert result.am == AMConfig(1_000.0, 50.0, "normal", "sine")


@pytest.mark.parametrize(
    ("model", "shape", "frequency", "valid"),
    [
        ("keysight-33510b", "square", 20_000_000, True),
        ("keysight-33510b", "square", 20_000_001, False),
        ("keysight-33521b", "square", 30_000_000, True),
        ("keysight-33512b", "up-ramp", 200_000, True),
        ("keysight-33512b", "up-ramp", 200_001, False),
        ("keysight-33521b", "triangle", 200_001, False),
        ("keysight-33521b", "down-ramp", 200_001, False),
        ("keysight-33521b", "down-ramp", 1e-6, True),
        ("keysight-33521b", "down-ramp", 0.9e-6, False),
    ],
)
def test_modulation_shape_frequency_limits(model, shape, frequency, valid):
    config = AMConfig(frequency, 50, shape=shape)
    if valid:
        assert dry_run_sine(model, 1_000, 0.1, am=config).am == config
    else:
        with pytest.raises(WaveformParameterError, match="AM modulation frequency"):
            dry_run_sine(model, 1_000, 0.1, am=config)


@pytest.mark.parametrize("shape", ["noise", "prbs", "arbitrary", "up_ramp", None, []])
def test_invalid_modulation_shape_is_rejected_before_visa_io(shape):
    factory = Mock()
    with pytest.raises(WaveformParameterError, match="AM shape"):
        configure_sine(
            USB_RESOURCE, 1_000, 0.1, am=AMConfig(100, 50, shape=shape),
            resource_manager_factory=factory,
        )
    factory.assert_not_called()


@pytest.mark.parametrize(
    ("configure", "args", "options", "shape_write"),
    [
        (configure_sine, (1_000, 0.1), {"am": AMConfig(100, 50, shape="square")},
         "SOURce1:AM:INTernal:FUNCtion SQUare"),
        (configure_pulse, (1_000, 0.1, 0.0001), {"am": AMConfig(100, 50, shape="up-ramp")},
         "SOURce1:AM:INTernal:FUNCtion RAMP"),
        (configure_pulse, (1_000, 0.1, 0.0001), {"pwm": PWMConfig(100, 2e-5, "triangle")},
         "SOURce1:PWM:INTernal:FUNCtion TRIangle"),
        (configure_pulse, (1_000, 0.1, 0.0001), {"sum": SumConfig(100, 50, "down-ramp")},
         "SOURce1:SUM:INTernal:FUNCtion NRAMp"),
    ],
)
def test_non_sine_modulation_shape_is_admitted_in_product_live(
    configure, args, options, shape_write,
):
    session = FakeSession(responses_by_command={
        **PULSE_RESPONSES,
        "SOURce1:FREQuency?": "1000",
        "SOURce1:FUNCtion:PULSe:WIDTh?": "0.0001",
        "SOURce1:FUNCtion:PULSe:TRANsition?": "1e-08",
    })
    result = configure(
        USB_RESOURCE, *args,
        resource_manager_factory=RecordingFactory(FakeManager(session)), **options,
    )
    assert result.output_state == "off"
    assert shape_write in session.writes
    assert "OUTPut1 ON" not in session.writes


def test_dssc_am_differs_from_normal_only_in_dssc_selection():
    normal = dry_run_sine(
        "keysight-33521b",
        1_000,
        0.1,
        am=AMConfig(100, 25),
    )
    dssc = dry_run_sine(
        "keysight-33521b",
        1_000,
        0.1,
        am=AMConfig(100, 25, "dssc"),
    )

    differences = [
        (normal_command, dssc_command)
        for normal_command, dssc_command in zip(normal.commands, dssc.commands)
        if normal_command != dssc_command
    ]
    assert differences == [
        ("SOURce1:AM:DSSC OFF", "SOURce1:AM:DSSC ON")
    ]


@pytest.mark.parametrize(
    ("runner", "arguments"),
    [
        (dry_run_sine, (1_000, 0.1)),
        (dry_run_square, (1_000, 0.1)),
        (dry_run_ramp, (1_000, 0.1)),
        (dry_run_triangle, (1_000, 0.1)),
        (dry_run_pulse, (1_000, 0.1, 0.0001)),
    ],
)
def test_supported_static_carriers_enter_internal_am_path(runner, arguments):
    result = runner(
        "keysight-33521b",
        *arguments,
        am=AMConfig(100, 50),
    )

    assert result.commands[-1] == "SOURce1:AM:STATe ON"
    assert "OUTPut1 ON" not in result.commands
    assert result.am == AMConfig(100.0, 50.0, "normal")


@pytest.mark.parametrize(
    ("runner", "arguments"),
    [
        (dry_run_sine, (1_000, 0.1)),
        (dry_run_square, (1_000, 0.1)),
        (dry_run_ramp, (1_000, 0.1)),
        (dry_run_triangle, (1_000, 0.1)),
        (dry_run_pulse, (1_000, 0.1, 0.0001)),
    ],
)
def test_supported_static_carriers_accept_internal_sine_sum(runner, arguments):
    result = runner(
        "keysight-33521b",
        *arguments,
        sum=SumConfig(1_234, 20),
    )

    assert result.sum == SumConfig(1_234.0, 20.0)
    assert result.commands[-5:] == (
        "SOURce1:SUM:SOURce INTernal",
        "SOURce1:SUM:INTernal:FUNCtion SINusoid",
        "SOURce1:SUM:INTernal:FREQuency 1234",
        "SOURce1:SUM:AMPLitude 20",
        "SOURce1:SUM:STATe ON",
    )
    assert result.commands[8] == "SOURce1:SUM:STATe OFF"
    assert "OUTPut1 ON" not in result.commands


@pytest.mark.parametrize(
    ("model", "frequency_hz", "valid"),
    [
        ("keysight-33510b", 1e-6, True),
        ("keysight-33510b", 20_000_000, True),
        ("keysight-33521b", 30_000_000, True),
        ("keysight-33510b", 0.999e-6, False),
        ("keysight-33510b", 20_000_001, False),
    ],
)
def test_sum_frequency_uses_model_sine_capability(
    model, frequency_hz, valid
):
    if valid:
        result = dry_run_sine(
            model,
            1_000,
            0.1,
            sum=SumConfig(frequency_hz, 20),
        )
        assert result.sum.modulation_frequency_hz == float(frequency_hz)
    else:
        with pytest.raises(WaveformParameterError, match="Sum modulation frequency"):
            dry_run_sine(
                model,
                1_000,
                0.1,
                sum=SumConfig(frequency_hz, 20),
            )


@pytest.mark.parametrize(
    ("amplitude_percent", "valid"),
    [(0, True), (100, True), (-0.01, False), (100.01, False), (float("nan"), False)],
)
def test_sum_amplitude_percent_boundaries(amplitude_percent, valid):
    if valid:
        result = dry_run_sine(
            "keysight-33521b",
            1_000,
            0.1,
            sum=SumConfig(1_000, amplitude_percent),
        )
        assert result.sum.amplitude_percent == float(amplitude_percent)
    else:
        with pytest.raises(WaveformParameterError, match="Sum amplitude"):
            dry_run_sine(
                "keysight-33521b",
                1_000,
                0.1,
                sum=SumConfig(1_000, amplitude_percent),
            )


@pytest.mark.parametrize(
    ("runner", "arguments", "modulation"),
    [
        (dry_run_sine, (1_000, 0.1), {"am": AMConfig(100, 50)}),
        (dry_run_sine, (1_000, 0.1), {"fm": FMConfig(100, 100)}),
        (dry_run_sine, (1_000, 0.1), {"pm": PMConfig(100, 90)}),
        (dry_run_sine, (1_000, 0.1), {"fsk": FSKConfig(500, 100)}),
        (dry_run_sine, (1_000, 0.1), {"bpsk": BPSKConfig(180, 100)}),
        (dry_run_pulse, (1_000, 1, 0.0001), {"pwm": PWMConfig(5, 0.00002)}),
        (
            dry_run_sine,
            (1_000, 0.1),
            {"burst": CountedBurstConfig(2, 0.01)},
        ),
    ],
)
def test_sum_conflicts_with_existing_modulation_modes(
    runner, arguments, modulation
):
    with pytest.raises(WaveformParameterError, match="cannot be configured"):
        runner(
            "keysight-33521b",
            *arguments,
            sum=SumConfig(1_000, 20),
            **modulation,
        )


def test_sum_headroom_uses_effective_carrier_amplitude_before_visa_writes():
    valid = dry_run_sine(
        "keysight-33521b",
        1_000,
        5,
        sum=SumConfig(1_000, 20),
    )
    assert valid.amplitude_vpp == 5.0
    assert valid.sum == SumConfig(1_000.0, 20.0)

    manager = FakeManager()
    factory = RecordingFactory(manager)
    with pytest.raises(WaveformParameterError, match="peak limit"):
        configure_sine(
            USB_RESOURCE,
            1_000,
            8,
            1,
            sum=SumConfig(1_000, 20),
            resource_manager_factory=factory,
        )

    assert factory.calls == []
    assert manager.session.writes == []


@pytest.mark.parametrize("depth", [0, 100])
def test_am_depth_boundaries_are_accepted(depth):
    result = dry_run_sine(
        "keysight-33521b",
        1_000,
        0.1,
        am=AMConfig(100, depth),
    )

    assert result.am.depth_percent == float(depth)


def test_33510b_hardware_free_am_accepts_one_microhertz_minimum():
    result = dry_run_sine(
        "keysight-33510b",
        1_000,
        0.1,
        am=AMConfig(0.000001, 50),
    )

    assert result.am == AMConfig(0.000001, 50.0, "normal")
    with pytest.raises(WaveformParameterError, match="0.000001 Hz"):
        dry_run_sine(
            "keysight-33510b",
            1_000,
            0.1,
            am=AMConfig(0.0000009, 50),
        )


@pytest.mark.parametrize("depth", [-0.01, 100.01])
def test_invalid_am_depth_fails_before_visa_io(depth):
    manager = FakeManager()
    factory = RecordingFactory(manager)

    with pytest.raises(WaveformParameterError, match="AM depth"):
        configure_sine(
            USB_RESOURCE,
            1_000,
            0.1,
            am=AMConfig(100, depth),
            resource_manager_factory=factory,
        )

    assert factory.calls == []
    assert manager.session.writes == []


@pytest.mark.parametrize("carrier", ["dc", "noise", "prbs"])
def test_am_rejects_unsupported_static_carriers(carrier):
    capabilities = capabilities_for_model_id("keysight-33521b")

    assert capabilities is not None
    with pytest.raises(WaveformParameterError, match="not supported"):
        visa_module._prepare_am(
            carrier,
            AMConfig(100, 50),
            capabilities=capabilities,
        )


def test_am_frequency_uses_selected_model_sine_capability_before_writes():
    session = FakeSession(
        response="Keysight Technologies,33512B,MY00000000,1.00"
    )
    manager = FakeManager(session)

    with pytest.raises(WaveformParameterError, match="20000000 Hz"):
        configure_sine(
            USB_RESOURCE,
            1_000,
            0.1,
            am=AMConfig(20_000_001, 50),
            support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
            expected_model_id="keysight-33512b",
            resource_manager_factory=RecordingFactory(manager),
        )

    assert session.writes == []


def test_33512b_channel_two_am_is_scoped_and_33521b_channel_two_rejects():
    session = FakeSession(
        response="Keysight Technologies,33512B,MY00000000,1.00"
    )
    manager = FakeManager(session)

    result = configure_sine(
        USB_RESOURCE,
        1_000,
        0.1,
        channel=2,
        am=AMConfig(100, 50, "dssc"),
        support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
        expected_model_id="keysight-33512b",
        resource_manager_factory=RecordingFactory(manager),
    )

    assert result.channel == 2
    assert session.writes[-1] == "SOURce2:AM:STATe ON"
    assert all("SOURce1" not in command for command in session.writes)
    with pytest.raises(WaveformParameterError, match="Channel 2"):
        dry_run_sine(
            "keysight-33521b",
            1_000,
            0.1,
            channel=2,
            am=AMConfig(100, 50),
        )


@pytest.mark.parametrize(
    ("runner", "arguments", "deviation"),
    [
        (dry_run_sine, (1_000_000, 0.1), 100_000),
        (dry_run_square, (400_000, 0.1), 350_000),
        (dry_run_ramp, (100_000, 0.1), 50_000),
        (dry_run_triangle, (100_000, 0.1), 50_000),
    ],
)
def test_supported_static_carriers_enter_internal_fm_path(
    runner,
    arguments,
    deviation,
):
    result = runner(
        "keysight-33521b",
        *arguments,
        fm=FMConfig(1_000, deviation),
    )

    assert result.commands[:10] == (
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
    )
    assert result.commands[-5:] == (
        "SOURce1:FM:SOURce INTernal",
        "SOURce1:FM:INTernal:FUNCtion SINusoid",
        "SOURce1:FM:INTernal:FREQuency 1000",
        f"SOURce1:FM:DEViation {deviation}",
        "SOURce1:FM:STATe ON",
    )
    assert result.fm == FMConfig(1_000.0, float(deviation))
    assert "OUTPut1 ON" not in result.commands


def test_33512b_channel_two_fm_is_scoped_to_selected_channel():
    session = FakeSession(
        response="Keysight Technologies,33512B,MY00000000,1.00"
    )
    manager = FakeManager(session)

    result = configure_triangle(
        USB_RESOURCE,
        100_000,
        0.1,
        channel=2,
        fm=FMConfig(1_000, 50_000),
        support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
        expected_model_id="keysight-33512b",
        resource_manager_factory=RecordingFactory(manager),
    )

    assert result.channel == 2
    assert result.fm == FMConfig(1_000.0, 50_000.0)
    assert session.writes[-1] == "SOURce2:FM:STATe ON"
    assert all("SOURce1" not in command for command in session.writes)
    with pytest.raises(WaveformParameterError, match="Channel 2"):
        dry_run_sine(
            "keysight-33521b",
            1_000_000,
            0.1,
            channel=2,
            fm=FMConfig(1_000, 100_000),
        )


@pytest.mark.parametrize(
    ("carrier_frequency", "deviation"),
    [
        (1_000_000, 0.0000009),
        (1_000, 1_001),
        (29_000_000, 1_200_000),
        (15_050_000, 15_000_001),
    ],
)
def test_invalid_fm_deviation_fails_before_state_changing_writes(
    carrier_frequency,
    deviation,
):
    manager = FakeManager()
    factory = RecordingFactory(manager)

    with pytest.raises(WaveformParameterError, match="FM deviation"):
        configure_sine(
            USB_RESOURCE,
            carrier_frequency,
            0.1,
            fm=FMConfig(1_000, deviation),
            resource_manager_factory=factory,
        )

    assert factory.calls == []
    assert manager.session.writes == []


def test_ramp_fm_uses_200khz_function_maximum_before_visa_io():
    manager = FakeManager()
    factory = RecordingFactory(manager)

    with pytest.raises(WaveformParameterError, match="FM deviation"):
        configure_ramp(
            USB_RESOURCE,
            160_000,
            0.1,
            fm=FMConfig(1_000, 150_000),
            resource_manager_factory=factory,
        )

    assert factory.calls == []
    assert manager.session.writes == []


@pytest.mark.parametrize(
    "fm",
    [
        FMConfig(None, 100),
        FMConfig(1_000, None),
    ],
)
def test_partial_fm_configuration_fails_before_visa_io(fm):
    manager = FakeManager()
    factory = RecordingFactory(manager)

    with pytest.raises(WaveformParameterError):
        configure_sine(
            USB_RESOURCE,
            1_000,
            0.1,
            fm=fm,
            resource_manager_factory=factory,
        )

    assert factory.calls == []
    assert manager.session.writes == []


@pytest.mark.parametrize(
    ("am", "fm", "pm", "fsk", "bpsk"),
    [
        (AMConfig(100, 50), FMConfig(100, 100), None, None, None),
        (AMConfig(100, 50), None, PMConfig(10, 90), None, None),
        (None, FMConfig(100, 100), PMConfig(10, 90), None, None),
        (AMConfig(100, 50), None, None, FSKConfig(500, 100), None),
        (None, FMConfig(100, 100), None, FSKConfig(500, 100), None),
        (None, None, PMConfig(10, 90), FSKConfig(500, 100), None),
        (None, None, None, FSKConfig(500, 100), BPSKConfig(180, 100)),
    ],
)
def test_modulations_are_rejected_together_before_visa_io(am, fm, pm, fsk, bpsk):
    manager = FakeManager()
    factory = RecordingFactory(manager)

    with pytest.raises(WaveformParameterError, match="cannot be configured"):
        configure_sine(
            USB_RESOURCE,
            1_000,
            0.1,
            am=am,
            fm=fm,
            pm=pm,
            fsk=fsk,
            bpsk=bpsk,
            resource_manager_factory=factory,
        )

    assert factory.calls == []
    assert manager.session.writes == []


def test_fm_frequency_uses_selected_model_sine_capability_before_writes():
    session = FakeSession(
        response="Keysight Technologies,33512B,MY00000000,1.00"
    )
    manager = FakeManager(session)

    with pytest.raises(WaveformParameterError, match="20000000 Hz"):
        configure_sine(
            USB_RESOURCE,
            1_000_000,
            0.1,
            fm=FMConfig(20_000_001, 100_000),
            support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
            expected_model_id="keysight-33512b",
            resource_manager_factory=RecordingFactory(manager),
        )

    assert session.writes == []


def test_square_fm_validates_duty_cycle_at_peak_frequency_before_visa_io():
    manager = FakeManager()
    factory = RecordingFactory(manager)

    with pytest.raises(WaveformParameterError, match="Square duty cycle"):
        configure_square(
            USB_RESOURCE,
            10_000_000,
            0.1,
            duty_cycle_percent=25,
            fm=FMConfig(1_000, 9_000_000),
            resource_manager_factory=factory,
        )

    assert factory.calls == []
    assert manager.session.writes == []


@pytest.mark.parametrize(
    ("runner", "arguments"),
    [
        (dry_run_sine, (100_000, 0.1)),
        (dry_run_square, (100_000, 0.1)),
        (dry_run_ramp, (100_000, 0.1)),
        (dry_run_triangle, (100_000, 0.1)),
    ],
)
def test_supported_static_carriers_enter_internal_pm_path(runner, arguments):
    result = runner(
        "keysight-33521b",
        *arguments,
        pm=PMConfig(1_000, 90),
    )

    assert result.commands[-1] == "SOURce1:PM:STATe ON"
    assert result.pm == PMConfig(1_000.0, 90.0)


@pytest.mark.parametrize("deviation", [0, 360])
def test_pm_deviation_boundaries_are_accepted(deviation):
    result = dry_run_sine(
        "keysight-33521b",
        100_000,
        0.1,
        pm=PMConfig(1_000, deviation),
    )

    assert result.pm.deviation_deg == float(deviation)


def test_invalid_pm_deviation_fails_before_visa_io():
    manager = FakeManager()
    factory = RecordingFactory(manager)

    with pytest.raises(WaveformParameterError, match="PM deviation"):
        configure_sine(
            USB_RESOURCE,
            100_000,
            0.1,
            pm=PMConfig(1_000, 360.1),
            resource_manager_factory=factory,
        )

    assert factory.calls == []
    assert manager.session.writes == []


def test_pm_carrier_frequency_must_be_strictly_greater_than_twenty_times_rate():
    valid = dry_run_sine(
        "keysight-33521b",
        20_001,
        0.1,
        pm=PMConfig(1_000, 90),
    )
    assert valid.pm == PMConfig(1_000.0, 90.0)

    manager = FakeManager()
    factory = RecordingFactory(manager)
    with pytest.raises(WaveformParameterError, match="greater than 20 times"):
        configure_sine(
            USB_RESOURCE,
            20_000,
            0.1,
            pm=PMConfig(1_000, 90),
            resource_manager_factory=factory,
        )

    assert factory.calls == []
    assert manager.session.writes == []


@pytest.mark.parametrize("pm", [PMConfig(None, 90), object()])
def test_invalid_pm_configuration_fails_closed_before_visa_io(pm):
    manager = FakeManager()
    factory = RecordingFactory(manager)

    with pytest.raises(WaveformParameterError):
        configure_sine(
            USB_RESOURCE,
            100_000,
            0.1,
            pm=pm,
            resource_manager_factory=factory,
        )

    assert factory.calls == []
    assert manager.session.writes == []


@pytest.mark.parametrize("rate", [0.000124, 1_000_001])
def test_invalid_fsk_rate_fails_before_visa_io(rate):
    manager = FakeManager()
    factory = RecordingFactory(manager)

    with pytest.raises(WaveformParameterError, match="FSK rate"):
        configure_sine(
            USB_RESOURCE,
            1_000_000,
            0.1,
            fsk=FSKConfig(500_000, rate),
            resource_manager_factory=factory,
        )

    assert factory.calls == []
    assert manager.session.writes == []


def test_ramp_fsk_hop_uses_existing_200khz_function_limit():
    manager = FakeManager()
    factory = RecordingFactory(manager)

    with pytest.raises(WaveformParameterError, match="200000 Hz"):
        configure_ramp(
            USB_RESOURCE,
            100_000,
            0.1,
            fsk=FSKConfig(200_001, 1_000),
            resource_manager_factory=factory,
        )

    assert factory.calls == []
    assert manager.session.writes == []


def test_square_fsk_validates_duty_cycle_at_maximum_selected_frequency():
    manager = FakeManager()
    factory = RecordingFactory(manager)

    with pytest.raises(WaveformParameterError, match="Square duty cycle"):
        configure_square(
            USB_RESOURCE,
            10_000_000,
            0.1,
            duty_cycle_percent=25,
            fsk=FSKConfig(19_000_000, 1_000),
            resource_manager_factory=factory,
        )

    assert factory.calls == []
    assert manager.session.writes == []


@pytest.mark.parametrize(
    ("phase_shift", "rate"),
    [(0, 0.001), (360, 1_000_000)],
)
def test_bpsk_phase_and_rate_boundaries_are_accepted(phase_shift, rate):
    result = dry_run_sine(
        "keysight-33521b",
        1_000_000,
        0.1,
        bpsk=BPSKConfig(phase_shift, rate),
    )

    assert result.bpsk == BPSKConfig(float(phase_shift), float(rate))


@pytest.mark.parametrize(
    "bpsk",
    [BPSKConfig(-1, 1_000), BPSKConfig(180, 0.0009)],
)
def test_out_of_range_bpsk_configuration_fails_before_visa_io(bpsk):
    manager = FakeManager()
    factory = RecordingFactory(manager)

    with pytest.raises(WaveformParameterError, match="BPSK"):
        configure_sine(
            USB_RESOURCE,
            1_000_000,
            0.1,
            bpsk=bpsk,
            resource_manager_factory=factory,
        )

    assert factory.calls == []
    assert manager.session.writes == []


@pytest.mark.parametrize(
    "bpsk",
    [BPSKConfig(None, 1_000), BPSKConfig(180, None)],
)
def test_partial_bpsk_configuration_fails_before_visa_io(bpsk):
    manager = FakeManager()
    factory = RecordingFactory(manager)

    with pytest.raises(WaveformParameterError):
        configure_sine(
            USB_RESOURCE,
            1_000_000,
            0.1,
            bpsk=bpsk,
            resource_manager_factory=factory,
        )

    assert factory.calls == []
    assert manager.session.writes == []


def test_configure_sine_validation_policy_accepts_matching_33512b():
    session = FakeSession(
        response="Keysight Technologies,33512B,MY00000000,1.00"
    )
    manager = FakeManager(session)

    result = configure_sine(
        USB_RESOURCE,
        20_000_000,
        0.1,
        support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
        expected_model_id="keysight-33512b",
        resource_manager_factory=RecordingFactory(manager),
    )

    assert session.queries == [
        IDN_QUERY,
        "SOURce1:FREQuency:COUPle:STATe?",
        "SOURce1:VOLTage:COUPle:STATe?",
        "SOURce1:TRACk?",
        "SOURce2:TRACk?",
        *[query for ch in (1, 2) for query in (f"SOURce{ch}:COMBine:FEED?",
            *(f"SOURce{ch}:{mode}:STATe?" for mode in ("AM", "FM", "PM", "PWM", "SUM")))],
    ]
    assert session.writes[0] == "OUTPut1 OFF"
    assert "OUTPut1 ON" not in session.writes
    assert result.identity.model == "33512B"
    assert result.identity.canonical_model_id == "keysight-33512b"
    assert result.frequency_hz == 20_000_000.0


def test_configure_sine_validation_expected_model_mismatch_fails_before_writes():
    session = FakeSession()
    manager = FakeManager(session)

    with pytest.raises(UnsupportedInstrumentError, match="expected exact model ID"):
        configure_sine(
            USB_RESOURCE,
            1000,
            0.1,
            support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
            expected_model_id="keysight-33512b",
            resource_manager_factory=RecordingFactory(manager),
        )

    assert session.queries == [IDN_QUERY]
    assert session.writes == []


def test_configure_sine_uses_detected_33512b_capability_before_writes():
    session = FakeSession(
        response="Keysight Technologies,33512B,MY00000000,1.00"
    )
    manager = FakeManager(session)

    with pytest.raises(WaveformParameterError, match="20000000 Hz"):
        configure_sine(
            USB_RESOURCE,
            25_000_000,
            0.1,
            support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
            expected_model_id="keysight-33512b",
            resource_manager_factory=RecordingFactory(manager),
        )

    assert session.queries == [
        IDN_QUERY,
        "SOURce1:FREQuency:COUPle:STATe?",
        "SOURce1:VOLTage:COUPle:STATe?",
        "SOURce1:TRACk?",
        "SOURce2:TRACk?",
        *[query for ch in (1, 2) for query in (f"SOURce{ch}:COMBine:FEED?",
            *(f"SOURce{ch}:{mode}:STATe?" for mode in ("AM", "FM", "PM", "PWM", "SUM")))],
    ]
    assert session.writes == []


def test_33521b_channel_two_sweep_rejects_before_writes():
    session = FakeSession()
    manager = FakeManager(session)

    with pytest.raises(WaveformParameterError, match="Channel 2"):
        configure_sine_sweep(
            USB_RESOURCE,
            1000,
            10000,
            "linear",
            1,
            0.2,
            channel=2,
            resource_manager_factory=RecordingFactory(manager),
        )

    assert session.queries == [IDN_QUERY]
    assert session.writes == []


@pytest.mark.parametrize(("channel", "trigger_source"), [(1, "immediate"), (2, "external")])
def test_two_channel_sweep_guard_fails_closed_before_writes(channel, trigger_source):
    session = FakeSession(
        response="Keysight Technologies,33512B,MY00000000,1.00",
        responses_by_command={"SOURce2:TRACk?": "ON"},
    )
    manager = FakeManager(session)

    with pytest.raises(WaveformVerificationError, match="tracking is active"):
        configure_sine_sweep(
            USB_RESOURCE,
            1000,
            10000,
            "linear",
            1,
            0.2,
            channel=channel,
            trigger_source=trigger_source,
            support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
            resource_manager_factory=RecordingFactory(manager),
        )

    assert session.queries == [
        IDN_QUERY,
        "SOURce1:FREQuency:COUPle:STATe?",
        "SOURce1:VOLTage:COUPle:STATe?",
        "SOURce1:TRACk?",
        "SOURce2:TRACk?",
    ]
    assert session.writes == []


def test_two_channel_list_sweep_guard_fails_before_writes() -> None:
    session = FakeSession(
        response="Keysight Technologies,33512B,MY00000000,1.00",
        responses_by_command={"SOURce2:TRACk?": "ON"},
    )
    manager = FakeManager(session)

    with pytest.raises(WaveformVerificationError, match="tracking is active"):
        configure_triangle_list_sweep(
            USB_RESOURCE,
            [1000, 3000],
            0.1,
            dwell_s=0.005,
            channel=2,
            resource_manager_factory=RecordingFactory(manager),
        )

    assert session.writes == []


@pytest.mark.parametrize(
    ("frequency", "amplitude", "offset", "load", "phase"),
    [
        (0, 0.1, 0, 50, 0.0),
        (30_000_001, 0.1, 0, 50, 0.0),
        (1000, 0.0009, 0, 50, 0.0),
        (1000, 10.1, 0, 50, 0.0),
        (1000, 10, 0.001, 50, 0.0),
        (True, 0.1, 0, 50, 0.0),
        (float("nan"), 0.1, 0, 50, 0.0),
        (float("inf"), 0.1, 0, 50, 0.0),
        (float("-inf"), 0.1, 0, 50, 0.0),
        ("not-a-number", 0.1, 0, 50, 0.0),
        (1000, 0.1, 0, 50, -361.0),
        (1000, 0.1, 0, 50, 361.0),
        (1000, 0.1, 0, 50, True),
        (1000, 0.1, 0, 50, float("nan")),
        (1000, 0.1, 0, 50, float("inf")),
        (1000, 0.1, 0, 50, float("-inf")),
    ],
)
def test_invalid_sine_parameters_fail_before_visa_io(
    frequency, amplitude, offset, load, phase
):
    manager = FakeManager()
    factory = RecordingFactory(manager)

    with pytest.raises(WaveformParameterError):
        configure_sine(
            USB_RESOURCE,
            frequency,
            amplitude,
            offset,
            load,
            phase_deg=phase,
            resource_manager_factory=factory,
        )

    assert factory.calls == []
    assert manager.opened_resources == []
    assert manager.session.queries == []
    assert manager.session.writes == []


@pytest.mark.parametrize(
    ("prepare", "arguments"),
    [
        pytest.param(
            visa_module._prepare_sine,
            (20_000_001, 0.1, 0, 50, 0),
            id="sine",
        ),
        pytest.param(
            visa_module._prepare_square,
            (20_000_001, 0.1, 0, 50, 50, 0),
            id="square",
        ),
        pytest.param(
            visa_module._prepare_pulse,
            (20_000_001, 0.1, 0.0001, 0, 1e-8, 50, 0, None, None),
            id="pulse",
        ),
        pytest.param(
            visa_module._prepare_noise,
            (0.1, 20_000_001, 0, 50),
            id="noise",
        ),
    ],
)
def test_20_mhz_capability_limits_normal_waveform_frequency(prepare, arguments):
    capabilities = capabilities_for_model_id("keysight-33510b")

    assert capabilities is not None
    with pytest.raises(WaveformParameterError, match="20000000 Hz"):
        prepare(*arguments, capabilities=capabilities)


@pytest.mark.parametrize(
    ("amplitude", "offset", "high", "low", "expected", "error_match"),
    [
        (None, None, 3.3, 0.0, (3.3, 1.65), None),
        (None, None, 2.0, -3.0, (5.0, -0.5), None),
        (None, None, 0.0, 0.0, None, "greater than low"),
        (None, None, 1.0, None, None, "provided together"),
        (0.1, None, 1.0, 0.0, None, "cannot be combined"),
    ],
)
def test_resolve_voltage_inputs_canonicalizes_and_rejects_invalid_modes(
    amplitude,
    offset,
    high,
    low,
    expected,
    error_match,
):
    if error_match is not None:
        with pytest.raises(WaveformParameterError, match=error_match):
            resolve_voltage_inputs(
                amplitude,
                offset,
                high,
                low,
                50,
                "Sine",
            )
        return

    assert resolve_voltage_inputs(
        amplitude,
        offset,
        high,
        low,
        50,
        "Sine",
    ) == expected


def test_configure_square_identifies_then_writes_safe_channel_one_sequence():
    session = FakeSession()
    manager = FakeManager(session)

    result = configure_square(
        USB_RESOURCE,
        30_000_000,
        0.1,
        0,
        48,
        50,
        resource_manager_factory=RecordingFactory(manager),
    )

    assert session.queries == [IDN_QUERY]
    assert session.writes == [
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
        "SOURce1:FREQuency 30000000",
        "SOURce1:FUNCtion:SQUare:DCYCle 48",
        "SOURce1:VOLTage 0.1",
        "SOURce1:VOLTage:OFFSet 0",
        "UNIT:ANGLe DEGree",
        "SOURce1:PHASe 0",
    ]
    assert "OUTPut1 ON" not in session.writes
    assert result.frequency_hz == 30_000_000.0
    assert result.amplitude_vpp == 0.1
    assert result.offset_v == 0.0
    assert result.duty_cycle_percent == 48.0
    assert result.load == "50"
    assert result.output_state == "off"
    assert session.close_calls == 1
    assert manager.close_calls == 1


@pytest.mark.parametrize(
    ("frequency", "amplitude", "offset", "duty_cycle"),
    [
        (30_000_001, 0.1, 0, 50),
        (30_000_000, 0.1, 0, 47),
        (1000, 10, 0.1, 50),
    ],
)
def test_invalid_square_parameters_fail_before_visa_io(
    frequency, amplitude, offset, duty_cycle
):
    manager = FakeManager()
    factory = RecordingFactory(manager)

    with pytest.raises(WaveformParameterError):
        configure_square(
            USB_RESOURCE,
            frequency,
            amplitude,
            offset,
            duty_cycle,
            50,
            resource_manager_factory=factory,
        )

    assert factory.calls == []
    assert manager.opened_resources == []
    assert manager.session.queries == []
    assert manager.session.writes == []


def test_configure_ramp_identifies_then_writes_safe_channel_one_sequence():
    session = FakeSession()
    manager = FakeManager(session)

    result = configure_ramp(
        USB_RESOURCE,
        1000,
        0.1,
        0,
        25,
        50,
        resource_manager_factory=RecordingFactory(manager),
    )

    assert session.queries == [IDN_QUERY]
    assert session.writes == [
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
    ]
    assert "OUTPut1 ON" not in session.writes
    assert result.frequency_hz == 1000.0
    assert result.amplitude_vpp == 0.1
    assert result.offset_v == 0.0
    assert result.symmetry_percent == 25.0
    assert result.load == "50"
    assert result.output_state == "off"
    assert session.close_calls == 1
    assert manager.close_calls == 1


@pytest.mark.parametrize(
    ("frequency", "amplitude", "offset", "symmetry"),
    [
        (200_001, 0.1, 0, 25),
        (1000, 0.1, 0, -0.1),
        (1000, 0.1, 0, 100.1),
        (1000, 10, 0.1, 25),
    ],
)
def test_invalid_ramp_parameters_fail_before_visa_io(
    frequency, amplitude, offset, symmetry
):
    manager = FakeManager()
    factory = RecordingFactory(manager)

    with pytest.raises(WaveformParameterError):
        configure_ramp(
            USB_RESOURCE,
            frequency,
            amplitude,
            offset,
            symmetry,
            50,
            resource_manager_factory=factory,
        )

    assert factory.calls == []
    assert manager.opened_resources == []
    assert manager.session.queries == []
    assert manager.session.writes == []


@pytest.mark.parametrize("reply,timeout,state", [
    ("1", "SOURce1:FUNCtion?", "on"),
    ("0", "SOURce1:FUNCtion?", "off"),
    ("?", None, None),
    ("0", "OUTPut1?", None),
])
def test_pulse_verification_error_preserves_output_evidence(reply, timeout, state):
    session = FakeSession(
        responses_by_command={**PULSE_RESPONSES, "OUTPut1?": reply},
        query_errors_by_command={timeout: TimeoutError()} if timeout else {},
    )
    with pytest.raises(WaveformVerificationError) as error:
        configure_pulse(USB_RESOURCE, 1000, 0.1, 100e-6,
                        resource_manager_factory=RecordingFactory(FakeManager(session)))
    assert error.value.output_state == state
    assert "OUTPut1 ON" not in session.writes


@pytest.mark.parametrize("frequency,width,edge,query,reply,valid", [
    (1e-6, 100e-6, 10e-9, "FREQuency?", "0.5e-6", False),
    (13_333_333.333333336, 37.5e-9, 30e-9, "FREQuency?", "13333333.333333336", False),
    (1000, 16e-9, 10e-9, "FUNCtion:PULSe:WIDTh?", "15.95e-9", False),
    (1000, 100e-6, 8.4e-9, "FUNCtion:PULSe:TRANsition?", "8.35e-9", False),
    (1000, 100e-6, 10e-9, "FUNCtion:PULSe:WIDTh?", "99.9999e-6", True),
    (1000, 100e-6, 10e-9, "FUNCtion:PULSe:WIDTh?", "99.999899999999999e-6", False),
    (10000, 50e-6, 10e-9, "FREQuency?", "10000.000001", True),
    (10000, 50e-6, 10e-9, "FREQuency?", "10000.0000010000001", False),
    (1000, 100e-6, 10e-9, "FUNCtion:PULSe:TRANsition? MAXimum", "9.9e-9", True),
    (1000, 100e-6, 10e-9, "FUNCtion:PULSe:TRANsition? MAXimum", "9.8999999999999999e-9", False),
])
def test_pulse_limits_and_inclusive_tolerance(frequency, width, edge, query, reply, valid):
    session = FakeSession(responses_by_command={
        **PULSE_RESPONSES, "SOURce1:FREQuency?": str(frequency),
        "SOURce1:FUNCtion:PULSe:WIDTh?": str(width),
        "SOURce1:FUNCtion:PULSe:TRANsition?": str(edge), "SOURce1:" + query: reply,
    })
    factory = RecordingFactory(FakeManager(session))
    if valid:
        configure_pulse(USB_RESOURCE, frequency, 0.1, width, edge_time_s=edge, resource_manager_factory=factory)
    else:
        with pytest.raises(WaveformVerificationError) as error:
            configure_pulse(USB_RESOURCE, frequency, 0.1, width, edge_time_s=edge, resource_manager_factory=factory)
        assert error.value.output_state == (None if query.endswith("MAXimum") else "off")
    assert "OUTPut1 ON" not in session.writes


def test_configure_pulse_identifies_then_writes_safe_channel_one_sequence():
    session = FakeSession(
        responses_by_command={
            **PULSE_RESPONSES,
            "SOURce1:PHASe?": "90",
        }
    )
    manager = FakeManager(session)

    result = configure_pulse(
        USB_RESOURCE,
        10_000_000,
        0.1,
        50e-9,
        0,
        20e-9,
        50,
        phase_deg=90,
        resource_manager_factory=RecordingFactory(manager),
    )

    assert session.queries == [
        IDN_QUERY,
        "SOURce1:FUNCtion:PULSe:TRANsition? MAXimum",
        "OUTPut1?",
        "SOURce1:FUNCtion?",
        "SOURce1:FREQuency?",
        "SOURce1:FUNCtion:PULSe:WIDTh?",
        "SOURce1:FUNCtion:PULSe:TRANsition?",
        "SOURce1:PHASe?",
    ]
    assert session.writes == [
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
        "SOURce1:FUNCtion:PULSe:HOLD WIDTh",
        "SOURce1:FUNCtion:PULSe:TRANsition:BOTH MINimum",
        "SOURce1:FUNCtion:PULSe:WIDTh MINimum",
        "SOURce1:FUNCtion PULSe",
        "SOURce1:FREQuency 10000000",
        "SOURce1:FUNCtion:PULSe:WIDTh 5e-08",
        "SOURce1:FUNCtion:PULSe:TRANsition:BOTH 2e-08",
        "SOURce1:VOLTage 0.1",
        "SOURce1:VOLTage:OFFSet 0",
        "UNIT:ANGLe DEGree",
        "SOURce1:PHASe 90",
    ]
    assert session.events == [
        ("query", IDN_QUERY),
        ("write", "OUTPut1 OFF"),
        ("write", "SOURce1:AM:STATe OFF"),
        ("write", "SOURce1:FM:STATe OFF"),
        ("write", "SOURce1:PM:STATe OFF"),
        ("write", "SOURce1:FSKey:STATe OFF"),
        ("write", "SOURce1:BPSK:STATe OFF"),
        ("write", "SOURce1:PWM:STATe OFF"),
        ("write", "SOURce1:BURSt:STATe OFF"),
        ("write", "SOURce1:SUM:STATe OFF"),
        ("write", "SOURce1:FREQuency:MODE CW"),
        ("write", "OUTPut1:LOAD 50"),
        ("write", "SOURce1:VOLTage:UNIT VPP"),
        ("write", "SOURce1:FUNCtion:PULSe:HOLD WIDTh"),
        ("write", "SOURce1:FUNCtion:PULSe:TRANsition:BOTH MINimum"),
        ("write", "SOURce1:FUNCtion:PULSe:WIDTh MINimum"),
        ("write", "SOURce1:FUNCtion PULSe"),
        ("write", "SOURce1:FREQuency 10000000"),
        ("write", "SOURce1:FUNCtion:PULSe:WIDTh 5e-08"),
        ("query", "SOURce1:FUNCtion:PULSe:TRANsition? MAXimum"),
        ("write", "SOURce1:FUNCtion:PULSe:TRANsition:BOTH 2e-08"),
        ("write", "SOURce1:VOLTage 0.1"),
        ("write", "SOURce1:VOLTage:OFFSet 0"),
        ("write", "UNIT:ANGLe DEGree"),
        ("write", "SOURce1:PHASe 90"),
        ("query", "OUTPut1?"),
        ("query", "SOURce1:FUNCtion?"),
        ("query", "SOURce1:FREQuency?"),
        ("query", "SOURce1:FUNCtion:PULSe:WIDTh?"),
        ("query", "SOURce1:FUNCtion:PULSe:TRANsition?"),
        ("query", "SOURce1:PHASe?"),
        ("control_ren", RENLineOperation.address_gtl),
        ("close",),
    ]
    assert "OUTPut1 ON" not in session.writes
    assert result.frequency_hz == 10_000_000.0000005
    assert result.amplitude_vpp == 0.1
    assert result.pulse_width_s == 5.005e-08
    assert result.offset_v == 0.0
    assert result.edge_time_s == 2.005e-08
    assert result.leading_edge_s == 2.005e-08
    assert result.trailing_edge_s == 2.005e-08
    assert result.phase_deg == 90.0
    assert result.load == "50"
    assert result.output_state == "off"
    assert session.close_calls == 1
    assert manager.close_calls == 1


def test_configure_pulse_supports_independent_edges_and_hardware_free_preview():
    session = FakeSession(
        responses_by_command={
            "SOURce1:FUNCtion:PULSe:TRANsition:LEADing? MAXimum": "1e-6",
            "SOURce1:FUNCtion:PULSe:TRANsition:TRAiling? MAXimum": "1e-6",
            "OUTPut1?": "0",
            "SOURce1:FUNCtion?": "PULS",
            "SOURce1:FREQuency?": "1000000",
            "SOURce1:FUNCtion:PULSe:WIDTh?": "4e-7",
            "SOURce1:FUNCtion:PULSe:TRANsition:LEADing?": "1e-7",
            "SOURce1:FUNCtion:PULSe:TRANsition:TRAiling?": "5e-7",
            "SOURce1:PHASe?": "0",
        }
    )
    manager = FakeManager(session)

    result = configure_pulse(
        USB_RESOURCE,
        1_000_000,
        0.1,
        400e-9,
        leading_edge_s=100e-9,
        trailing_edge_s=500e-9,
        resource_manager_factory=RecordingFactory(manager),
    )

    assert session.queries == [
        IDN_QUERY,
        "SOURce1:FUNCtion:PULSe:TRANsition:LEADing? MAXimum",
        "SOURce1:FUNCtion:PULSe:TRANsition:TRAiling? MAXimum",
        "OUTPut1?",
        "SOURce1:FUNCtion?",
        "SOURce1:FREQuency?",
        "SOURce1:FUNCtion:PULSe:WIDTh?",
        "SOURce1:FUNCtion:PULSe:TRANsition:LEADing?",
        "SOURce1:FUNCtion:PULSe:TRANsition:TRAiling?",
        "SOURce1:PHASe?",
    ]
    assert session.writes == [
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
        "SOURce1:FUNCtion:PULSe:HOLD WIDTh",
        "SOURce1:FUNCtion:PULSe:TRANsition:BOTH MINimum",
        "SOURce1:FUNCtion:PULSe:WIDTh MINimum",
        "SOURce1:FUNCtion PULSe",
        "SOURce1:FREQuency 1000000",
        "SOURce1:FUNCtion:PULSe:WIDTh 4e-07",
        "SOURce1:FUNCtion:PULSe:TRANsition:LEADing 1e-07",
        "SOURce1:FUNCtion:PULSe:TRANsition:TRAiling 5e-07",
        "SOURce1:VOLTage 0.1",
        "SOURce1:VOLTage:OFFSet 0",
        "UNIT:ANGLe DEGree",
        "SOURce1:PHASe 0",
    ]
    assert "OUTPut1 ON" not in session.writes
    assert result.edge_time_s is None
    assert result.leading_edge_s == 1e-7
    assert result.trailing_edge_s == 5e-7
    assert result.output_state == "off"

    preview = dry_run_pulse(
        "keysight-33521b",
        1_000_000,
        0.1,
        400e-9,
        leading_edge_s=100e-9,
        trailing_edge_s=500e-9,
    )
    assert preview.edge_time_s is None
    assert preview.leading_edge_s == 100e-9
    assert preview.trailing_edge_s == 500e-9
    assert "SOURce1:FUNCtion:PULSe:TRANsition:LEADing 1e-07" in preview.commands
    assert "SOURce1:FUNCtion:PULSe:TRANsition:TRAiling 5e-07" in preview.commands
    assert preview.executed is False


@pytest.mark.parametrize(
    (
        "responses",
        "frequency",
        "pulse_width",
        "edge_time",
        "expected_writes",
        "message",
        "expected_output_state",
        "target_edge",
    ),
    [
        (
            {
                **PULSE_RESPONSES,
                "SOURce1:FUNCtion:PULSe:TRANsition? MAXimum": "2.9e-08",
            },
            10_000_000,
            50e-9,
            30e-9,
            False,
            "exceeds instrument maximum",
            None,  # The dynamic limit is queried before the output is read back.
            "3e-08",
        ),
        (
            {
                **PULSE_RESPONSES,
                "SOURce1:FREQuency?": "10000000",
                "SOURce1:FUNCtion:PULSe:WIDTh?": "5e-08",
                "SOURce1:FUNCtion:PULSe:TRANsition?": "2.9e-08",
            },
            10_000_000,
            50e-9,
            30e-9,
            True,
            "readback mismatch",
            "off",
            "3e-08",
        ),
        (
            {
                **PULSE_RESPONSES,
                "OUTPut1?": "1",
            },
            10_000_000,
            50e-9,
            30e-9,
            True,
            "reported output state 'on'; expected 'off'",
            "on",
            "3e-08",
        ),
        (
            {
                **PULSE_RESPONSES,
                "SOURce1:FREQuency?": "1000",
                "SOURce1:FUNCtion:PULSe:WIDTh?": "9.995e-05",
            },
            1000,
            100e-6,
            20e-9,
            True,
            "readback mismatch",
            "off",
            "2e-08",
        ),
    ],
)
def test_configure_pulse_verification_failures(
    responses,
    frequency,
    pulse_width,
    edge_time,
    expected_writes,
    message,
    expected_output_state,
    target_edge,
):
    session = FakeSession(responses_by_command=responses)
    manager = FakeManager(session)

    with pytest.raises(WaveformVerificationError, match=message) as error:
        configure_pulse(
            USB_RESOURCE,
            frequency,
            0.1,
            pulse_width,
            0,
            edge_time,
            50,
            resource_manager_factory=RecordingFactory(manager),
        )

    assert error.value.output_state == expected_output_state
    assert "SYSTem:ERRor?" not in session.queries
    assert (
        f"SOURce1:FUNCtion:PULSe:TRANsition:BOTH {target_edge}"
        in session.writes
    ) is expected_writes
    assert "OUTPut1 ON" not in session.writes
    assert session.close_calls == 1
    assert manager.close_calls == 1


def test_pulse_pwm_validation_rejects_invalid_inputs_before_visa_io():
    manager = FakeManager()
    factory = RecordingFactory(manager)
    boundary_deviation = 0.0001 - (0.8 * 50e-9 + 0.8 * 50e-9)

    invalid_configs = (
        PWMConfig(30_000_001, 0.00002),
        PWMConfig(None, 0.00002),
        PWMConfig(5, boundary_deviation),
    )
    for pwm in invalid_configs:
        with pytest.raises(WaveformParameterError, match="PWM"):
            configure_pulse(
                USB_RESOURCE,
                1000,
                1,
                0.0001,
                edge_time_s=50e-9,
                pwm=pwm,
                resource_manager_factory=factory,
            )

    assert factory.calls == []
    assert manager.opened_resources == []
    assert manager.session.queries == []
    assert manager.session.writes == []


def test_configure_pulse_accepts_float_equal_width_window_boundary():
    session = FakeSession(
        responses_by_command={
            **PULSE_RESPONSES,
            # The actual 15-digit command leaves room for two 37.5 ns intervals.
            "SOURce1:FREQuency?": "13333333.3333333",
            "SOURce1:FUNCtion:PULSe:WIDTh?": "3.75e-08",
            "SOURce1:FUNCtion:PULSe:TRANsition?": "3e-08",
        }
    )
    manager = FakeManager(session)

    result = configure_pulse(
        USB_RESOURCE,
        13_333_333.333333336,
        0.1,
        37.5e-9,
        0,
        30e-9,
        50,
        resource_manager_factory=RecordingFactory(manager),
    )

    assert session.queries == [
        IDN_QUERY,
        "SOURce1:FUNCtion:PULSe:TRANsition? MAXimum",
        "OUTPut1?",
        "SOURce1:FUNCtion?",
        "SOURce1:FREQuency?",
        "SOURce1:FUNCtion:PULSe:WIDTh?",
        "SOURce1:FUNCtion:PULSe:TRANsition?",
        "SOURce1:PHASe?",
    ]
    assert session.writes[0] == "OUTPut1 OFF"
    assert "OUTPut1 ON" not in session.writes
    assert result.frequency_hz == 13_333_333.3333333
    assert result.pulse_width_s == 37.5e-9
    assert result.edge_time_s == 30e-9
    assert result.phase_deg == 0.0
    assert result.output_state == "off"
    assert session.close_calls == 1
    assert manager.close_calls == 1


@pytest.mark.parametrize(
    ("frequency", "pulse_width", "edge_time", "leading_edge", "trailing_edge"),
    [
        (30_000_001, 0.0001, 1e-8, None, None),
        (1_000_000, 15e-9, 10e-9, None, None),
        (1000, 0.0001, 8e-9, None, None),
        (1_000_000, 100e-9, 100e-9, None, None),
        (1000, 0.0001, None, 20e-9, None),
        (1000, 0.0001, None, None, 20e-9),
        (1000, 0.0001, 10e-9, 20e-9, 20e-9),
    ],
)
def test_invalid_pulse_parameters_fail_before_visa_io(
    frequency, pulse_width, edge_time, leading_edge, trailing_edge
):
    manager = FakeManager()
    factory = RecordingFactory(manager)

    with pytest.raises(WaveformParameterError):
        configure_pulse(
            USB_RESOURCE,
            frequency,
            0.1,
            pulse_width,
            0,
            edge_time,
            50,
            leading_edge_s=leading_edge,
            trailing_edge_s=trailing_edge,
            resource_manager_factory=factory,
        )

    assert factory.calls == []
    assert manager.opened_resources == []
    assert manager.session.queries == []
    assert manager.session.writes == []


def test_configure_dc_identifies_then_writes_safe_channel_one_sequence():
    session = FakeSession()
    manager = FakeManager(session)

    result = configure_dc(
        USB_RESOURCE,
        1.5,
        50,
        resource_manager_factory=RecordingFactory(manager),
    )

    assert session.queries == [IDN_QUERY]
    assert session.writes == [
        "OUTPut1 OFF",
        "SOURce1:AM:STATe OFF",
        "SOURce1:FM:STATe OFF",
        "SOURce1:PM:STATe OFF",
        "SOURce1:FSKey:STATe OFF",
        "SOURce1:BPSK:STATe OFF",
        "SOURce1:PWM:STATe OFF",
        "SOURce1:BURSt:STATe OFF",
        "SOURce1:SUM:STATe OFF",
        "OUTPut1:LOAD 50",
        "SOURce1:FUNCtion DC",
        "SOURce1:VOLTage:OFFSet 1.5",
    ]
    assert not any(
        command.startswith(
            (
                "SOURce1:FREQuency",
                "SOURce1:VOLTage ",
                "SOURce1:VOLTage:UNIT",
            )
        )
        for command in session.writes
    )
    assert "OUTPut1 ON" not in session.writes
    assert result.voltage_v == 1.5
    assert result.load == "50"
    assert result.output_state == "off"
    assert session.close_calls == 1
    assert manager.close_calls == 1


@pytest.mark.parametrize(
    ("voltage", "load"),
    [
        (5.1, 50),
        (-10.1, "high-z"),
    ],
)
def test_invalid_dc_parameters_fail_before_visa_io(voltage, load):
    manager = FakeManager()
    factory = RecordingFactory(manager)

    with pytest.raises(WaveformParameterError):
        configure_dc(
            USB_RESOURCE,
            voltage,
            load,
            resource_manager_factory=factory,
        )

    assert factory.calls == []
    assert manager.opened_resources == []
    assert manager.session.queries == []
    assert manager.session.writes == []


def test_configure_noise_identifies_then_writes_safe_channel_one_sequence():
    session = FakeSession()
    manager = FakeManager(session)

    result = configure_noise(
        USB_RESOURCE,
        0.1,
        100_000,
        0,
        50,
        resource_manager_factory=RecordingFactory(manager),
    )

    assert session.queries == [IDN_QUERY]
    assert session.writes == [
        "OUTPut1 OFF",
        "SOURce1:AM:STATe OFF",
        "SOURce1:FM:STATe OFF",
        "SOURce1:PM:STATe OFF",
        "SOURce1:FSKey:STATe OFF",
        "SOURce1:BPSK:STATe OFF",
        "SOURce1:PWM:STATe OFF",
        "SOURce1:BURSt:STATe OFF",
        "SOURce1:SUM:STATe OFF",
        "OUTPut1:LOAD 50",
        "SOURce1:VOLTage:UNIT VPP",
        "SOURce1:FUNCtion NOISe",
        "SOURce1:FUNCtion:NOISe:BANDwidth 100000",
        "SOURce1:VOLTage 0.1",
        "SOURce1:VOLTage:OFFSet 0",
    ]
    assert not any(
        command.startswith("SOURce1:FREQuency") for command in session.writes
    )
    assert "OUTPut1 ON" not in session.writes
    assert result.amplitude_vpp == 0.1
    assert result.offset_v == 0.0
    assert result.bandwidth_hz == 100_000.0
    assert result.load == "50"
    assert result.output_state == "off"
    assert session.close_calls == 1
    assert manager.close_calls == 1


@pytest.mark.parametrize("bandwidth", [0.0009, 30_000_001])
def test_invalid_noise_bandwidth_fails_before_visa_io(bandwidth):
    manager = FakeManager()
    factory = RecordingFactory(manager)

    with pytest.raises(WaveformParameterError):
        configure_noise(
            USB_RESOURCE,
            0.1,
            bandwidth,
            0,
            50,
            resource_manager_factory=factory,
        )

    assert factory.calls == []
    assert manager.opened_resources == []
    assert manager.session.queries == []
    assert manager.session.writes == []


def test_configure_prbs_identifies_then_writes_safe_channel_one_sequence():
    session = FakeSession()
    manager = FakeManager(session)

    result = configure_prbs(
        USB_RESOURCE,
        1_000_000,
        0.1,
        " pn15 ",
        0,
        1e-8,
        50,
        resource_manager_factory=RecordingFactory(manager),
    )

    assert session.queries == [IDN_QUERY]
    assert session.writes == [
        "OUTPut1 OFF",
        "SOURce1:AM:STATe OFF",
        "SOURce1:FM:STATe OFF",
        "SOURce1:PM:STATe OFF",
        "SOURce1:FSKey:STATe OFF",
        "SOURce1:BPSK:STATe OFF",
        "SOURce1:PWM:STATe OFF",
        "SOURce1:BURSt:STATe OFF",
        "SOURce1:SUM:STATe OFF",
        "OUTPut1:LOAD 50",
        "SOURce1:VOLTage:UNIT VPP",
        "SOURce1:FUNCtion PRBS",
        "SOURce1:FUNCtion:PRBS:BRATe 1000000",
        "SOURce1:FUNCtion:PRBS:DATA PN15",
        "SOURce1:FUNCtion:PRBS:TRANsition:BOTH 1e-08",
        "SOURce1:VOLTage 0.1",
        "SOURce1:VOLTage:OFFSet 0",
    ]
    assert not any(
        command.startswith("SOURce1:FREQuency") for command in session.writes
    )
    assert "OUTPut1 ON" not in session.writes
    assert result.bit_rate_bps == 1_000_000.0
    assert result.amplitude_vpp == 0.1
    assert result.pattern == "PN15"
    assert result.offset_v == 0.0
    assert result.edge_time_s == 1e-8
    assert result.load == "50"
    assert result.output_state == "off"
    assert session.close_calls == 1
    assert manager.close_calls == 1


@pytest.mark.parametrize("phase", [-360, 0, 45.1, 360])
def test_counted_burst_start_phase_accepts_tenth_degree_steps(phase):
    result = dry_run_sine(
        "keysight-33521b", 1000, 0.1, burst=CountedBurstConfig(2, 0.01, start_phase_deg=phase)
    )

    assert result.burst.start_phase_deg == phase
    assert f"SOURce1:BURSt:PHASe {phase:g}" in result.commands


@pytest.mark.parametrize("phase", [
    -360.1, 360.1, 45.15, "45.100000000000001", float("nan"), float("inf"), "invalid", True,
])
def test_gated_burst_start_phase_rejects_invalid_values(phase):
    with pytest.raises(WaveformParameterError, match="Burst start phase"):
        dry_run_sine("keysight-33521b", 1000, 0.1, burst=GatedBurstConfig(start_phase_deg=phase))


def test_configure_sine_counted_burst_writes_tail_and_returns_canonical_result() -> None:
    session = FakeSession()
    manager = FakeManager(session)

    result = configure_sine(
        USB_RESOURCE,
        1000,
        0.1,
        burst=CountedBurstConfig(2, 0.01),
        resource_manager_factory=RecordingFactory(manager),
    )

    assert result.burst == CountedBurstConfig(2, 0.01)
    assert result.output_state == "off"
    assert session.writes[0] == "OUTPut1 OFF"
    assert session.writes[-6:] == [
        "SOURce1:BURSt:MODE TRIGgered",
        "SOURce1:BURSt:NCYCles 2",
        "SOURce1:BURSt:INTernal:PERiod 0.01",
        "SOURce1:BURSt:PHASe 0",
        "TRIGger1:SOURce IMMediate",
        "SOURce1:BURSt:STATe ON",
    ]
    assert "OUTPut1 ON" not in session.writes


def test_counted_burst_bus_and_timer_use_source_specific_tail() -> None:
    bus = dry_run_sine(
        "keysight-33521b",
        1000,
        0.1,
        burst=CountedBurstConfig(2, trigger_source="bus"),
    )
    timer = dry_run_sine(
        "keysight-33521b",
        1000,
        0.1,
        burst=CountedBurstConfig(2, trigger_source="timer", trigger_timer_s=0.01),
    )

    assert bus.burst == CountedBurstConfig(2, trigger_source="bus")
    assert "SOURce1:BURSt:INTernal:PERiod" not in "\n".join(bus.commands)
    assert bus.commands[-5:] == (
        "SOURce1:BURSt:MODE TRIGgered",
        "SOURce1:BURSt:NCYCles 2",
        "SOURce1:BURSt:PHASe 0",
        "TRIGger1:SOURce BUS",
        "SOURce1:BURSt:STATe ON",
    )
    assert timer.burst == CountedBurstConfig(
        2,
        trigger_source="timer",
        trigger_timer_s=0.01,
    )
    assert "SOURce1:BURSt:INTernal:PERiod" not in "\n".join(timer.commands)
    assert timer.commands[-6:] == (
        "SOURce1:BURSt:MODE TRIGgered",
        "SOURce1:BURSt:NCYCles 2",
        "TRIGger1:TIMer 0.01",
        "SOURce1:BURSt:PHASe 0",
        "TRIGger1:SOURce TIMer",
        "SOURce1:BURSt:STATe ON",
    )


@pytest.mark.parametrize(
    ("slope", "expected_slope"),
    [(None, "positive"), ("negative", "negative")],
)
def test_external_counted_burst_uses_external_plan_and_canonical_slope(
    slope, expected_slope
) -> None:
    result = dry_run_sine(
        "keysight-33521b",
        1000,
        0.1,
        burst=CountedBurstConfig(
            5,
            trigger_source="external",
            trigger_slope=slope,
        ),
    )

    assert result.burst == CountedBurstConfig(
        5,
        trigger_source="external",
        trigger_slope=expected_slope,
    )
    assert result.commands[-6:] == (
        "SOURce1:BURSt:MODE TRIGgered",
        "SOURce1:BURSt:NCYCles 5",
        "SOURce1:BURSt:PHASe 0",
        "TRIGger1:SOURce EXTernal",
        f"TRIGger1:SLOPe {'POSitive' if expected_slope == 'positive' else 'NEGative'}",
        "SOURce1:BURSt:STATe ON",
    )
    assert not any(
        "SOURce1:BURSt:INTernal:PERiod" in command
        or "TRIGger1:TIMer" in command
        for command in result.commands
    )
    assert result.output_state == "off"
    assert "OUTPut1 ON" not in result.commands


def test_gated_burst_uses_gate_plan_without_counted_or_trigger_commands() -> None:
    result = dry_run_sine(
        "keysight-33521b",
        1000,
        0.1,
        burst=GatedBurstConfig(),
    )

    assert result.burst == GatedBurstConfig()
    assert result.commands[-4:] == (
        "SOURce1:BURSt:MODE GATed",
        "SOURce1:BURSt:GATE:POLarity NORMal",
        "SOURce1:BURSt:PHASe 0",
        "SOURce1:BURSt:STATe ON",
    )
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
        for command in result.commands
    )
    assert result.output_state == "off"
    assert "OUTPut1 ON" not in result.commands


@pytest.mark.parametrize("frequency", [1e-6, 10_000_000])
def test_gated_burst_uses_normal_sine_frequency_limits(frequency) -> None:
    result = dry_run_sine(
        "keysight-33521b",
        frequency,
        0.1,
        burst=GatedBurstConfig(),
    )

    assert result.burst == GatedBurstConfig()


@pytest.mark.parametrize("source", ["bus", "external"])
def test_non_internal_counted_burst_accepts_normal_low_frequency(source) -> None:
    result = dry_run_sine(
        "keysight-33521b",
        1e-6,
        0.1,
        burst=CountedBurstConfig(2, trigger_source=source),
    )

    expected_slope = "positive" if source == "external" else None
    assert result.burst == CountedBurstConfig(
        2,
        trigger_source=source,
        trigger_slope=expected_slope,
    )
    assert not any(
        "SOURce1:BURSt:INTernal:PERiod" in command
        or "TRIGger1:TIMer" in command
        for command in result.commands
    )


@pytest.mark.parametrize(
    "burst",
    [
        CountedBurstConfig(1, 8000),
        CountedBurstConfig(1, trigger_source="timer", trigger_timer_s=800),
    ],
)
def test_internal_counted_burst_rejects_below_minimum_carrier_rate(burst) -> None:
    with pytest.raises(WaveformParameterError, match="0.002001"):
        dry_run_sine("keysight-33521b", 0.002, 0.1, burst=burst)


@pytest.mark.parametrize("source,field", [("timer", "trigger_timer_s"), ("immediate", "period_s")])
def test_counted_burst_minimum_duration_is_inclusive(source, field):
    def plan(seconds, frequency=100_000):
        burst = CountedBurstConfig(1, trigger_source=source, **{field: seconds})
        return dry_run_sine("keysight-33521b", frequency, 0.1, burst=burst)

    with localcontext() as ctx:
        ctx.prec = 6
        ctx.traps[Inexact] = True
        ctx.clear_flags()
        assert getattr(plan(11e-6).burst, field) == 11e-6
        assert getattr(plan(1, 3).burst, field) == 1
        with pytest.raises(WaveformParameterError):
            plan(10.999e-6)
        with pytest.raises(WaveformParameterError):
            plan(11e-6, 99999.99)
        assert not any(ctx.flags.values())


def test_counted_burst_timer_reuses_minimum_duration_validation() -> None:
    with pytest.raises(WaveformParameterError, match="too short"):
        dry_run_sine(
            "keysight-33521b",
            1000,
            0.1,
            burst=CountedBurstConfig(
                2,
                trigger_source="timer",
                trigger_timer_s=0.002,
            ),
        )


@pytest.mark.parametrize(
    "burst",
    [
        CountedBurstConfig(2, trigger_source="immediate"),
        CountedBurstConfig(2, 0.01, "bus"),
        CountedBurstConfig(2, trigger_source="bus", trigger_timer_s=0.01),
        CountedBurstConfig(2, 0.01, "timer", 0.01),
        CountedBurstConfig(2, trigger_source="timer"),
    ],
)
def test_counted_burst_rejects_incompatible_trigger_options(burst) -> None:
    with pytest.raises(WaveformParameterError):
        dry_run_sine("keysight-33521b", 1000, 0.1, burst=burst)


@pytest.mark.parametrize(
    "burst",
    [
        CountedBurstConfig(2, 0.01, "external"),
        CountedBurstConfig(2, trigger_source="external", trigger_timer_s=0.01),
        CountedBurstConfig(2, 0.01, trigger_slope="positive"),
    ],
)
def test_external_counted_burst_invalid_options_fail_before_visa_io(burst) -> None:
    session = FakeSession()
    manager = FakeManager(session)

    with pytest.raises(WaveformParameterError):
        configure_sine(
            USB_RESOURCE,
            1000,
            0.1,
            burst=burst,
            resource_manager_factory=RecordingFactory(manager),
        )

    assert session.queries == []
    assert session.writes == []


def test_send_bus_trigger_writes_exactly_one_instrument_wide_command() -> None:
    session = FakeSession()
    manager = FakeManager(session)

    result = send_bus_trigger(
        USB_RESOURCE,
        resource_manager_factory=RecordingFactory(manager),
    )

    assert result.identity.model == "33521B"
    assert session.queries == [IDN_QUERY]
    assert session.writes == ["*TRG"]
    assert not any("OUTPut" in command for command in session.writes)
    assert not any("WAI" in command or "OPC" in command for command in session.writes)


def test_invalid_counted_burst_fails_before_visa_io() -> None:
    session = FakeSession()
    manager = FakeManager(session)

    with pytest.raises(WaveformParameterError):
        configure_sine(
            USB_RESOURCE,
            1000,
            0.1,
            burst=CountedBurstConfig(2, 0.001),
            resource_manager_factory=RecordingFactory(manager),
        )

    assert session.queries == []
    assert session.writes == []


@pytest.mark.parametrize(
    ("runner", "arguments"),
    [
        (dry_run_sine, ("keysight-33521b", 1000, 0.1)),
        (dry_run_square, ("keysight-33521b", 1000, 0.1)),
        (dry_run_ramp, ("keysight-33521b", 1000, 0.1)),
        (dry_run_triangle, ("keysight-33521b", 1000, 0.1)),
        (dry_run_pulse, ("keysight-33521b", 1000, 0.1, 0.0001)),
    ],
)
def test_counted_burst_rejects_nonzero_waveform_phase(runner, arguments) -> None:
    with pytest.raises(WaveformParameterError):
        runner(
            *arguments,
            phase_deg=90,
            burst=CountedBurstConfig(2, 0.01),
        )


def test_nonzero_counted_burst_phase_fails_before_visa_io() -> None:
    session = FakeSession()
    manager = FakeManager(session)

    with pytest.raises(WaveformParameterError):
        configure_sine(
            USB_RESOURCE,
            1000,
            0.1,
            phase_deg=90,
            burst=CountedBurstConfig(2, 0.01),
            resource_manager_factory=RecordingFactory(manager),
        )

    assert session.queries == []
    assert session.writes == []


@pytest.mark.parametrize(
    ("runner", "arguments"),
    [
        (dry_run_sine, ("keysight-33521b", 1000, 0.1)),
        (dry_run_square, ("keysight-33521b", 1000, 0.1)),
        (dry_run_ramp, ("keysight-33521b", 1000, 0.1)),
        (dry_run_triangle, ("keysight-33521b", 1000, 0.1)),
        (dry_run_pulse, ("keysight-33521b", 1000, 0.1, 0.0001)),
        (dry_run_prbs, ("keysight-33521b", 1000, 0.1)),
    ],
)
def test_counted_burst_supported_static_carriers_share_tail(runner, arguments) -> None:
    result = runner(*arguments, burst=CountedBurstConfig(2, 0.01))

    assert result.commands[-1] == "SOURce1:BURSt:STATe ON"
    assert result.burst == CountedBurstConfig(2, 0.01)


@pytest.mark.parametrize(
    "burst",
    [
        CountedBurstConfig(None, 1),
        CountedBurstConfig(1, None),
        CountedBurstConfig(True, 1),
        CountedBurstConfig(0, 1),
        CountedBurstConfig(100_000_001, 1),
        CountedBurstConfig(1, 0),
        CountedBurstConfig(1, 8001),
        CountedBurstConfig(1, float("nan")),
        CountedBurstConfig(2, 0.001),
    ],
)
def test_counted_burst_rejects_invalid_count_or_period(burst) -> None:
    with pytest.raises(WaveformParameterError):
        dry_run_sine("keysight-33521b", 1000, 0.1, burst=burst)


@pytest.mark.parametrize("frequency", [0.002, 6_000_001])
def test_counted_burst_rejects_sine_frequency_limits(frequency) -> None:
    with pytest.raises(WaveformParameterError):
        dry_run_sine(
            "keysight-33521b",
            frequency,
            0.1,
            burst=CountedBurstConfig(1, 8000),
        )


def test_counted_burst_prbs_count_represents_bits_for_minimum_period() -> None:
    result = dry_run_prbs(
        "keysight-33521b",
        1000,
        0.1,
        burst=CountedBurstConfig(8, 0.008001),
    )
    assert result.burst == CountedBurstConfig(8, 0.008001)

    with pytest.raises(WaveformParameterError):
        dry_run_prbs(
            "keysight-33521b",
            1000,
            0.1,
            burst=CountedBurstConfig(8, 0.008),
        )


@pytest.mark.parametrize(
    "modulation",
    [
        {"am": AMConfig(100, 50)},
        {"fm": FMConfig(100, 100)},
        {"pm": PMConfig(10, 90)},
        {"fsk": FSKConfig(2000, 10)},
        {"bpsk": BPSKConfig(180, 10)},
    ],
)
def test_counted_burst_rejects_sine_modulation(modulation) -> None:
    with pytest.raises(WaveformParameterError):
        dry_run_sine(
            "keysight-33521b",
            1000,
            0.1,
            burst=CountedBurstConfig(2, 0.01),
            **modulation,
        )


def test_counted_burst_rejects_pulse_pwm() -> None:
    with pytest.raises(WaveformParameterError):
        dry_run_pulse(
            "keysight-33521b",
            1000,
            0.1,
            0.0001,
            pwm=PWMConfig(5, 0.00002),
            burst=CountedBurstConfig(2, 0.01),
        )


@pytest.mark.parametrize(
    ("bit_rate", "pattern", "edge_time"),
    [
        (50_000_001, "PN7", 8.4e-9),
        (1_000_000, "PN13", 8.4e-9),
        (1_000_000, "PN7", 8e-9),
        (50_000_000, "PN7", 21e-9),
    ],
)
def test_invalid_prbs_parameters_fail_before_visa_io(
    bit_rate, pattern, edge_time
):
    manager = FakeManager()
    factory = RecordingFactory(manager)

    with pytest.raises(WaveformParameterError):
        configure_prbs(
            USB_RESOURCE,
            bit_rate,
            0.1,
            pattern,
            0,
            edge_time,
            50,
            resource_manager_factory=factory,
        )

    assert factory.calls == []
    assert manager.opened_resources == []
    assert manager.session.queries == []
    assert manager.session.writes == []


@pytest.mark.parametrize("state", ["on", "off"])
def test_output_identifies_then_writes_only_requested_state(state):
    session = FakeSession()
    manager = FakeManager(session)

    result = set_output(
        USB_RESOURCE,
        state,
        resource_manager_factory=RecordingFactory(manager),
    )

    assert session.queries == [IDN_QUERY]
    assert session.writes == [f"OUTPut1 {state.upper()}"]
    assert result.output_state == state
    assert session.close_calls == 1
    assert manager.close_calls == 1


@pytest.mark.parametrize("state", ["on", "off"])
def test_output_validation_policy_accepts_matching_33512b(state):
    session = FakeSession(
        response="Keysight Technologies,33512B,MY00000000,1.00"
    )
    manager = FakeManager(session)

    result = set_output(
        USB_RESOURCE,
        state,
        support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
        expected_model_id="keysight-33512b",
        resource_manager_factory=RecordingFactory(manager),
    )

    assert session.queries == [
        IDN_QUERY,
        "SOURce1:FREQuency:COUPle:STATe?",
        "SOURce1:VOLTage:COUPle:STATe?",
        "SOURce1:TRACk?",
        "SOURce2:TRACk?",
        *([query for ch in (1, 2) for query in (f"SOURce{ch}:COMBine:FEED?",
            *(f"SOURce{ch}:{mode}:STATe?" for mode in ("AM", "FM", "PM", "PWM", "SUM")))] if state == "on" else []),
    ]
    assert session.writes == [f"OUTPut1 {state.upper()}"]
    assert result.identity.canonical_model_id == "keysight-33512b"
    assert result.output_state == state


def test_output_validation_expected_model_mismatch_fails_before_write():
    session = FakeSession()
    manager = FakeManager(session)

    with pytest.raises(UnsupportedInstrumentError, match="expected exact model ID"):
        set_output(
            USB_RESOURCE,
            "on",
            support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
            expected_model_id="keysight-33512b",
            resource_manager_factory=RecordingFactory(manager),
        )

    assert session.queries == [IDN_QUERY]
    assert session.writes == []


def test_control_rejects_unsupported_model_before_any_write():
    session = FakeSession(response="Keysight Technologies,33522B,SERIAL,FIRMWARE")
    manager = FakeManager(session)

    with pytest.raises(UnsupportedInstrumentError):
        set_output(
            USB_RESOURCE,
            "on",
            resource_manager_factory=RecordingFactory(manager),
        )

    assert session.queries == [IDN_QUERY]
    assert session.writes == []
    assert session.close_calls == 1
    assert manager.close_calls == 1


def test_sim_looking_resource_does_not_bypass_live_identity_guard():
    session = FakeSession(
        response="Keysight Technologies,33522B,SERIAL,FIRMWARE"
    )
    manager = FakeManager(session)

    with pytest.raises(UnsupportedInstrumentError):
        configure_sine(
            "USB0::SIM::33522B::INSTR",
            1000,
            0.1,
            resource_manager_factory=RecordingFactory(manager),
        )

    assert session.queries == [IDN_QUERY]
    assert session.writes == []


def test_control_write_failure_is_domain_error_and_resources_are_closed():
    session = FakeSession(write_error=RuntimeError("private write detail"))
    manager = FakeManager(session)

    with pytest.raises(VisaWriteError):
        set_output(
            USB_RESOURCE,
            "off",
            resource_manager_factory=RecordingFactory(manager),
        )

    assert session.writes == ["OUTPut1 OFF"]
    assert session.close_calls == 1
    assert manager.close_calls == 1

    pulse_session = FakeSession(write_error=RuntimeError("private pulse write detail"))
    pulse_manager = FakeManager(pulse_session)

    with pytest.raises(VisaWriteError) as pulse_error:
        configure_pulse(
            USB_RESOURCE,
            1000,
            0.1,
            100e-9,
            resource_manager_factory=RecordingFactory(pulse_manager),
        )

    assert pulse_error.value.output_state is None
    assert isinstance(pulse_error.value.__cause__, RuntimeError)
    assert pulse_session.writes == ["OUTPut1 OFF"]
    assert pulse_session.close_calls == 1
    assert pulse_manager.close_calls == 1


@pytest.mark.parametrize("state,expected", [("on", "on"), ("off", None)])
def test_output_cleanup_failure_preserves_possible_output_state(state, expected):
    session = FakeSession(close_error=RuntimeError("session close failed"))
    manager = FakeManager(session)

    with pytest.raises(VisaCleanupError) as error:
        set_output(
            USB_RESOURCE,
            state,
            resource_manager_factory=RecordingFactory(manager),
        )

    assert error.value.output_state == expected
    assert ("selected output may remain on" in str(error.value)) == (state == "on")
    assert session.writes == [f"OUTPut1 {state.upper()}"]
    assert session.close_calls == 1
    assert manager.close_calls == 1


def test_channel_two_output_on_cleanup_failure_does_not_claim_channel_one():
    session = FakeSession(
        response="Keysight Technologies,33512B,MY00000000,1.00",
        close_error=RuntimeError("session close failed"),
    )
    manager = FakeManager(session)

    with pytest.raises(VisaCleanupError) as error:
        set_output(
            USB_RESOURCE,
            "on",
            channel=2,
            support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
            expected_model_id="keysight-33512b",
            resource_manager_factory=RecordingFactory(manager),
        )

    assert error.value.output_state == "on"
    assert "selected output may remain on" in str(error.value)
    assert "Channel 1" not in str(error.value)
    assert session.writes == ["OUTPut2 ON"]


def test_invalid_output_state_is_domain_error_before_visa_io():
    manager = FakeManager()
    factory = RecordingFactory(manager)

    with pytest.raises(WaveformParameterError, match="on or off"):
        set_output(
            USB_RESOURCE,
            "enabled",
            resource_manager_factory=factory,
        )

    assert factory.calls == []
    assert manager.opened_resources == []
    assert manager.session.queries == []
    assert manager.session.writes == []


@pytest.mark.parametrize(
    (
        "function_response",
        "extra_responses",
        "expected_queries",
        "expected_frequency",
        "expected_amplitude",
        "expected_unit",
        "expected_bandwidth",
        "expected_offset",
    ),
    [
        (
            " sin ",
            {},
            [
                IDN_QUERY,
                "OUTPut1?",
                "SOURce1:FUNCtion?",
                "SOURce1:VOLTage:OFFSet?",
                "OUTPut1:LOAD?",
                "SOURce1:FREQuency?",
                "SOURce1:VOLTage:UNIT?",
                "SOURce1:VOLTage?",
            ],
            1000.0,
            0.1,
            "VPP",
            None,
            0.0,
        ),
        (
            " DC ",
            {"SOURce1:VOLTage:OFFSet?": "1.5"},
            [
                IDN_QUERY,
                "OUTPut1?",
                "SOURce1:FUNCtion?",
                "SOURce1:VOLTage:OFFSet?",
                "OUTPut1:LOAD?",
            ],
            None,
            None,
            None,
            None,
            1.5,
        ),
        (
            " NOIS ",
            {"SOURce1:FUNCtion:NOISe:BANDwidth?": "200000"},
            [
                IDN_QUERY,
                "OUTPut1?",
                "SOURce1:FUNCtion?",
                "SOURce1:VOLTage:OFFSet?",
                "OUTPut1:LOAD?",
                "SOURce1:VOLTage:UNIT?",
                "SOURce1:VOLTage?",
                "SOURce1:FUNCtion:NOISe:BANDwidth?",
            ],
            None,
            0.1,
            "VPP",
            200000.0,
            0.0,
        ),
    ],
)
def test_status_uses_one_session_and_parses_mode_aware_channel_one_state(
    function_response,
    extra_responses,
    expected_queries,
    expected_frequency,
    expected_amplitude,
    expected_unit,
    expected_bandwidth,
    expected_offset,
):
    responses = {
        **STATUS_RESPONSES,
        "SOURce1:FUNCtion?": function_response,
        **extra_responses,
    }
    session = FakeSession(
        response="Agilent Technologies,33521B,SERIAL,FIRMWARE",
        responses_by_command=responses,
    )
    manager = FakeManager(session)
    factory = RecordingFactory(manager)

    result = query_status(
        USB_RESOURCE,
        resource_manager_factory=factory,
    )

    assert factory.calls == ["@ivi"]
    assert manager.opened_resources == [USB_RESOURCE]
    assert session.queries == expected_queries
    assert session.writes == []
    assert result.identity.manufacturer == "Agilent Technologies"
    assert result.output_state == "off"
    assert result.function == function_response.strip().upper()
    assert result.frequency_hz == expected_frequency
    assert result.amplitude == expected_amplitude
    assert result.amplitude_unit == expected_unit
    assert result.bandwidth_hz == expected_bandwidth
    assert result.bit_rate_bps is None
    assert result.offset_v == expected_offset
    assert result.load == "high-z"
    assert session.close_calls == 1
    assert manager.close_calls == 1


@pytest.mark.parametrize("channel", [1, 2])
def test_prbs_status_uses_selected_channel_bit_rate_query(channel):
    responses = {
        f"OUTPut{channel}?": "0",
        f"SOURce{channel}:FUNCtion?": "PRBS",
        f"SOURce{channel}:VOLTage:OFFSet?": "0",
        f"OUTPut{channel}:LOAD?": "50",
        f"SOURce{channel}:FUNCtion:PRBS:BRATe?": "1e6",
        f"SOURce{channel}:VOLTage:UNIT?": "VPP",
        f"SOURce{channel}:VOLTage?": "0.1",
    }
    session = FakeSession(
        response="Keysight Technologies,33512B,MY00000000,1.00",
        responses_by_command=responses,
    )
    manager = FakeManager(session)

    result = query_status(
        USB_RESOURCE,
        channel=channel,
        resource_manager_factory=RecordingFactory(manager),
    )

    assert result.channel == channel
    assert result.function == "PRBS"
    assert result.frequency_hz is None
    assert result.bit_rate_bps == 1_000_000.0
    assert session.queries == [
        IDN_QUERY,
        f"OUTPut{channel}?",
        f"SOURce{channel}:FUNCtion?",
        f"SOURce{channel}:VOLTage:OFFSet?",
        f"OUTPut{channel}:LOAD?",
        f"SOURce{channel}:FUNCtion:PRBS:BRATe?",
        f"SOURce{channel}:VOLTage:UNIT?",
        f"SOURce{channel}:VOLTage?",
    ]
    assert f"SOURce{channel}:FREQuency?" not in session.queries
    assert session.writes == []


def test_status_validation_policy_accepts_matching_33512b():
    session = FakeSession(
        response="Keysight Technologies,33512B,MY00000000,1.00",
        responses_by_command=STATUS_RESPONSES,
    )
    manager = FakeManager(session)

    result = query_status(
        USB_RESOURCE,
        support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
        expected_model_id="keysight-33512b",
        resource_manager_factory=RecordingFactory(manager),
    )

    assert session.queries[0] == IDN_QUERY
    assert "SOURce1:FUNCtion?" in session.queries
    assert session.writes == []
    assert result.identity.canonical_model_id == "keysight-33512b"
    assert result.function == "SIN"


@pytest.mark.parametrize(
    ("query", "response", "query_error"),
    [
        ("SOURce1:FREQuency?", "not-a-number", None),
        ("SOURce1:FREQuency?", "1_000", None),
        ("SOURce1:FREQuency?", "-1", None),
        ("SOURce1:VOLTage:OFFSet?", "-9.9e37", None),
        ("SOURce1:FREQuency?", "1000", TimeoutError("private status timeout")),
        ("OUTPut1:LOAD?", "-100", None),
        ("OUTPut1:LOAD?", "0", None),
        ("OUTPut1:LOAD?", "10001", None),
        ("OUTPut1:LOAD?", "9e37", None),
    ],
)
def test_status_query_or_numeric_parse_failure_is_domain_error_and_closes(
    query, response, query_error
):
    responses = dict(STATUS_RESPONSES)
    responses[query] = response
    query_errors = {query: query_error} if query_error is not None else {}
    session = FakeSession(
        responses_by_command=responses,
        query_errors_by_command=query_errors,
    )
    manager = FakeManager(session)

    with pytest.raises(StatusQueryError):
        query_status(
            USB_RESOURCE,
            resource_manager_factory=RecordingFactory(manager),
        )

    assert session.writes == []
    assert session.close_calls == 1
    assert manager.close_calls == 1


def test_status_rejects_unsupported_model_before_status_queries():
    session = FakeSession(
        response="Keysight Technologies,33522B,SERIAL,FIRMWARE",
        responses_by_command=STATUS_RESPONSES,
    )
    manager = FakeManager(session)

    with pytest.raises(UnsupportedInstrumentError):
        query_status(
            USB_RESOURCE,
            resource_manager_factory=RecordingFactory(manager),
        )

    assert session.queries == [IDN_QUERY]
    assert session.writes == []
    assert session.close_calls == 1
    assert manager.close_calls == 1


def test_read_error_queue_live_drains_fifo():
    """Drain the error queue FIFO with comma-in-message, sentinel, read_count."""
    error_responses = [
        '-100,"Data out of range"',
        '-222,"Data out of range, value clipped to upper limit"',
        '+0,"No error"',
    ]
    session = FakeErrorQueueSession(error_responses)
    manager = FakeManager(session)
    factory = RecordingFactory(manager)

    result = read_error_queue(
        USB_RESOURCE,
        resource_manager_factory=factory,
    )

    assert result.read_count == 3
    assert result.max_reads == 20
    assert result.empty_confirmed is True
    assert result.limit_reached is False
    assert len(result.errors) == 2
    assert result.errors[0].code == -100
    assert result.errors[0].message == "Data out of range"
    assert result.errors[1].code == -222
    assert result.errors[1].message == "Data out of range, value clipped to upper limit"
    assert result.errors[1].raw_response == '-222,"Data out of range, value clipped to upper limit"'
    assert session.queries == [IDN_QUERY, "SYSTem:ERRor?", "SYSTem:ERRor?", "SYSTem:ERRor?"]
    assert session.writes == []
    assert session.close_calls == 1
    assert manager.close_calls == 1


def test_read_error_queue_validation_policy_accepts_matching_33512b():
    session = FakeErrorQueueSession(
        ['+0,"No error"'],
        response="Keysight Technologies,33512B,MY00000000,1.00",
    )
    manager = FakeManager(session)

    result = read_error_queue(
        USB_RESOURCE,
        support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
        expected_model_id="keysight-33512b",
        resource_manager_factory=RecordingFactory(manager),
    )

    assert session.queries == [IDN_QUERY, "SYSTem:ERRor?"]
    assert session.writes == []
    assert result.identity.canonical_model_id == "keysight-33512b"
    assert result.empty_confirmed is True


def test_read_error_queue_max_reads_cap():
    """Stops at max_reads without confirming that the queue is empty."""
    # Queue longer than max_reads, no sentinel
    session = FakeErrorQueueSession(
        ['-100,"A"', '-200,"B"', '-300,"C"', '-400,"D"', '-500,"E"'],
    )
    manager = FakeManager(session)
    factory = RecordingFactory(manager)

    result = read_error_queue(
        USB_RESOURCE,
        resource_manager_factory=factory,
        max_reads=3,
    )

    assert result.read_count == 3
    assert result.max_reads == 3
    assert result.empty_confirmed is False
    assert result.limit_reached is True
    assert len(result.errors) == 3
    assert result.errors[0].code == -100
    assert result.errors[1].code == -200
    assert result.errors[2].code == -300
    assert session.close_calls == 1
    assert manager.close_calls == 1


@pytest.mark.parametrize("bad_max_reads", [0, 101, True])
def test_read_error_queue_rejects_invalid_max_reads_before_manager(bad_max_reads):
    """Invalid max_reads must be rejected before any ResourceManager is created."""
    session = FakeSession()
    manager = FakeManager(session)
    factory = RecordingFactory(manager)

    with pytest.raises(ValueError, match="must be an integer between 1 and 100"):
        read_error_queue(
            USB_RESOURCE,
            resource_manager_factory=factory,
            max_reads=bad_max_reads,
        )

    # RecordingFactory was never called; manager must not have been opened
    assert factory.calls == []
    assert manager.open_calls == []
    assert manager.close_calls == 0
    assert session.queries == []
    assert session.close_calls == 0


def test_read_error_queue_rejects_unsupported_idn_before_queue():
    """Unsupported IDN must stop before SYSTem:ERRor? is sent."""
    session = FakeSession(response="Keysight Technologies,33522B,SERIAL,FIRMWARE")
    manager = FakeManager(session)
    factory = RecordingFactory(manager)

    with pytest.raises(UnsupportedInstrumentError):
        read_error_queue(
            USB_RESOURCE,
            resource_manager_factory=factory,
        )

    assert session.queries == [IDN_QUERY]
    assert session.writes == []
    assert session.close_calls == 1
    assert manager.close_calls == 1


def test_read_error_queue_malformed_response_raises_and_closes():
    """Malformed SYSTem:ERRor? raises ErrorQueueQueryError and cleans up."""
    session = FakeErrorQueueSession(["not a valid response"])
    manager = FakeManager(session)
    factory = RecordingFactory(manager)

    with pytest.raises(ErrorQueueQueryError, match="Malformed SYSTem:ERRor?"):
        read_error_queue(
            USB_RESOURCE,
            resource_manager_factory=factory,
        )

    assert session.close_calls == 1
    assert manager.close_calls == 1


def test_read_error_queue_query_failure_chains_and_closes():
    """Query failure on SYSTem:ERRor? raises ErrorQueueQueryError, chains cause, cleans up."""
    session = FakeSession(
        query_errors_by_command={"SYSTem:ERRor?": TimeoutError("query timed out")},
        close_error=RuntimeError("session close failed"),
    )
    manager = FakeManager(session, close_error=RuntimeError("manager close failed"))
    factory = RecordingFactory(manager)

    with pytest.raises(ErrorQueueQueryError, match="failed or timed out") as caught:
        read_error_queue(
            USB_RESOURCE,
            resource_manager_factory=factory,
        )

    assert isinstance(caught.value.__cause__, TimeoutError)
    assert caught.value.cleanup_errors == (
        "session close failed",
        "ResourceManager close failed",
    )
    assert session.queries == [IDN_QUERY, "SYSTem:ERRor?"]
    assert session.close_calls == 1
    assert manager.close_calls == 1


@pytest.mark.parametrize("resource", [USB_RESOURCE, TCPIP_RESOURCE])
def test_pyvisa_bt_is_rejected_before_resource_manager_creation(resource):
    manager = FakeManager()
    factory = RecordingFactory(manager)

    with pytest.raises(UnsupportedConnectionScopeError) as error:
        identify_instrument(resource, "@bt", resource_manager_factory=factory)

    assert factory.calls == []
    assert manager.opened_resources == []
    assert manager.session.queries == []
    assert error.value.backend == "@bt"


def test_pyvisa_bt_live_only_skips_all_resources():
    tcpip_session = FakeSession(response="any non-empty response")
    manager = FakeManager(
        resources=(USB_RESOURCE, TCPIP_RESOURCE),
        sessions_by_resource={TCPIP_RESOURCE: tcpip_session},
    )
    factory = RecordingFactory(manager)

    result = list_resources(
        "@bt",
        live_only=True,
        resource_manager_factory=factory,
    )

    assert factory.calls == ["@bt"]
    assert manager.opened_resources == []
    assert result.resources == ()


def test_live_33521b_channel_two_rejects_after_identity_before_writes():
    session = FakeSession()
    manager = FakeManager(session)

    with pytest.raises(WaveformParameterError, match="Channel 2"):
        configure_sine(
            USB_RESOURCE,
            1000,
            0.1,
            channel=2,
            resource_manager_factory=RecordingFactory(manager),
        )

    assert session.queries == [IDN_QUERY]
    assert session.writes == []


@pytest.mark.parametrize(
    ("command", "response", "query_error"),
    [
        ("SOURce1:FREQuency:COUPle:STATe?", "1", None),
        ("SOURce1:VOLTage:COUPle:STATe?", "ON", None),
        ("SOURce1:TRACk?", "ON", None),
        ("SOURce1:TRACk?", "INV", None),
        ("SOURce2:TRACk?", "ON", None),
        ("SOURce1:FREQuency:COUPle:STATe?", "MALFORMED", None),
        ("SOURce1:FREQuency:COUPle:STATe?", None, TimeoutError("timeout")),
    ],
)
def test_independent_channel_guard_fails_closed_before_any_write(
    command,
    response,
    query_error,
):
    session = FakeSession(
        response="Keysight Technologies,33512B,MY00000000,1.00",
        responses_by_command={} if response is None else {command: response},
        query_errors_by_command={} if query_error is None else {command: query_error},
    )
    manager = FakeManager(session)

    with pytest.raises(WaveformVerificationError) as error:
        configure_sine(
            USB_RESOURCE,
            1000,
            0.1,
            channel=2,
            support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
            expected_model_id="keysight-33512b",
            resource_manager_factory=RecordingFactory(manager),
        )

    assert error.value.output_state is None
    assert session.writes == []
    assert any(event[0] == "query" for event in session.events)
    assert all(event[0] != "write" for event in session.events)


def test_independent_channel_guard_allows_channel_two_when_all_modes_are_off():
    session = FakeSession(
        response="Keysight Technologies,33512B,MY00000000,1.00"
    )
    manager = FakeManager(session)

    result = configure_sine(
        USB_RESOURCE,
        1000,
        0.1,
        channel=2,
        support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
        expected_model_id="keysight-33512b",
        resource_manager_factory=RecordingFactory(manager),
    )

    assert result.channel == 2
    assert session.writes[0] == "OUTPut2 OFF"
    assert all("SOURce1" not in command for command in session.writes)
    assert all("OUTPut1" not in command for command in session.writes)


def test_status_channel_two_is_read_only_and_uses_channel_two_queries():
    responses = {
        "OUTPut2?": "0",
        "SOURce2:FUNCtion?": "SIN",
        "SOURce2:VOLTage:OFFSet?": "0",
        "OUTPut2:LOAD?": "50",
        "SOURce2:FREQuency?": "1000",
        "SOURce2:VOLTage:UNIT?": "VPP",
        "SOURce2:VOLTage?": "0.1",
        "SOURce1:FREQuency:COUPle:STATe?": "1",
        "SOURce1:VOLTage:COUPle:STATe?": "1",
        "SOURce1:TRACk?": "ON",
        "SOURce2:TRACk?": "INV",
    }
    session = FakeSession(
        response="Keysight Technologies,33512B,MY00000000,1.00",
        responses_by_command=responses,
    )
    manager = FakeManager(session)

    result = query_status(
        USB_RESOURCE,
        channel=2,
        support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
        expected_model_id="keysight-33512b",
        resource_manager_factory=RecordingFactory(manager),
    )

    assert result.channel == 2
    assert result.frequency_hz == 1000.0
    assert session.writes == []
    assert all("SOURce1" not in command for command in session.queries[1:])


def test_output_channel_two_changes_only_selected_output():
    session = FakeSession(
        response="Keysight Technologies,33512B,MY00000000,1.00"
    )
    manager = FakeManager(session)

    result = set_output(
        USB_RESOURCE,
        "on",
        channel=2,
        support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
        expected_model_id="keysight-33512b",
        resource_manager_factory=RecordingFactory(manager),
    )

    assert result.channel == 2
    assert session.writes == ["OUTPut2 ON"]


def test_configure_output_happy_path_exact_plan():
    config = OutputConfig(
        load=1000,
        polarity="inverted",
        voltage_limit_low=-1,
        voltage_limit_high=1,
        voltage_limits_enabled=True,
        autorange_enabled=False,
    )
    result = dry_run_output("keysight-33512b", config, channel=1)
    assert result.load == "1000"
    assert result.polarity == "inverted"
    assert result.voltage_limit_low == -1.0
    assert result.voltage_limit_high == 1.0
    assert result.voltage_limits_enabled is True
    assert result.autorange_enabled is False
    assert result.output_state == "off"
    assert result.commands[0] == "OUTPut1 OFF"
    assert result.commands[-1] == "OUTPut1 OFF"
    assert "OUTPut1 ON" not in result.commands
    assert result.commands == (
        "OUTPut1 OFF",
        "SOURce1:VOLTage:LIMit:STATe OFF",
        "OUTPut1:LOAD 1000",
        "OUTPut1:POLarity INVerted",
        "SOURce1:VOLTage:LIMit:LOW -1",
        "SOURce1:VOLTage:LIMit:HIGH 1",
        "SOURce1:VOLTage:RANGe:AUTO OFF",
        "SOURce1:VOLTage:LIMit:STATe ON",
        "OUTPut1 OFF",
    )
    # Live path shares same ordered plan and guard
    session = FakeSession(response="Keysight Technologies,33512B,MY00000000,1.00")
    manager = FakeManager(session)
    live = configure_output(
        USB_RESOURCE,
        config,
        channel=1,
        support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
        expected_model_id="keysight-33512b",
        resource_manager_factory=RecordingFactory(manager),
    )
    assert live.load == "1000"
    assert live.channel == 1
    assert session.writes == list(result.commands)


@pytest.mark.parametrize("state, error", [("1", WaveformParameterError), ("?", StatusQueryError), ("0", None)])
def test_load_change_requires_confirmed_disabled_limits_or_explicit_state(state, error):
    session = FakeSession(
        response="Keysight Technologies,33512B,MY00000000,1.00",
        responses_by_command={"SOURce2:VOLTage:LIMit:STATe?": state},
    )
    factory = RecordingFactory(FakeManager(session))
    if error:
        with pytest.raises(error):
            configure_output(USB_RESOURCE, OutputConfig(load=1000), channel=2, resource_manager_factory=factory)
        assert not session.writes
    else:
        configure_output(USB_RESOURCE, OutputConfig(load=1000), channel=2, resource_manager_factory=factory)
        assert session.writes == ["OUTPut2 OFF", "OUTPut2:LOAD 1000", "OUTPut2 OFF"]


@pytest.mark.parametrize("failure, error", [(OSError, VisaWriteError), (KeyboardInterrupt, OperationInterrupted)])
def test_incomplete_load_change_warns_without_reenabling_limits(failure, error):
    session = FakeSession(close_error=OSError())
    write = session.write

    def fail_high(command):
        if command.startswith("SOURce1:VOLTage:LIMit:HIGH "):
            raise failure()
        write(command)

    session.write = fail_high
    config = OutputConfig(load=1000, voltage_limit_low=-1, voltage_limit_high=1, voltage_limits_enabled=True)
    with pytest.raises(error, match="voltage limits") as caught:
        configure_output(USB_RESOURCE, config, resource_manager_factory=RecordingFactory(FakeManager(session)))
    assert "SOURce1:VOLTage:LIMit:STATe OFF" in session.writes
    assert "SOURce1:VOLTage:LIMit:STATe ON" not in session.writes
    assert caught.value.internal_reason == "output_limits_unconfirmed"
    assert caught.value.cleanup_errors


def test_configure_output_polarity_only_does_not_disable_limits():
    config = OutputConfig(polarity="inverted")
    result = dry_run_output("keysight-33512b", config, channel=1)
    assert result.commands == (
        "OUTPut1 OFF",
        "OUTPut1:POLarity INVerted",
        "OUTPut1 OFF",
    )
    assert "VOLTage:LIMit:STATe OFF" not in result.commands


def test_configure_output_load_only_and_high_z():
    highz = dry_run_output("keysight-33512b", OutputConfig(load="high-z"), channel=1)
    assert highz.commands == ("OUTPut1 OFF", "OUTPut1:LOAD INF", "OUTPut1 OFF")
    assert highz.load == "high-z"
    assert "VOLTage:LIMit:STATe" not in highz.commands
    numeric = dry_run_output("keysight-33512b", OutputConfig(load=1000), channel=2)
    assert numeric.commands == ("OUTPut2 OFF", "OUTPut2:LOAD 1000", "OUTPut2 OFF")


@pytest.mark.parametrize(
    ("config", "valid"),
    [
        (OutputConfig(load=0.5), False),
        (OutputConfig(load=10001), False),
        (OutputConfig(voltage_limit_low=1), False),
        (OutputConfig(voltage_limit_high=1), False),
        (OutputConfig(), False),
        (OutputConfig(voltage_limits_enabled=True), False),
        (OutputConfig(load=1000, voltage_limits_enabled=True), False),
        (OutputConfig(load=1000, voltage_limit_low=-1, voltage_limit_high=1), False),
        (OutputConfig(voltage_limit_low=1, voltage_limit_high=1), False),
        (OutputConfig(voltage_limit_low=1, voltage_limit_high=1.0005), False),
        (OutputConfig(voltage_limit_low=0, voltage_limit_high=0.000999), False),
        (OutputConfig(load=True), False),
        (OutputConfig(voltage_limit_low=0, voltage_limit_high=0.001), True),
        (OutputConfig(voltage_limit_low=1, voltage_limit_high=1.001), True),
        (OutputConfig(voltage_limit_low=-1, voltage_limit_high=1), True),
        (OutputConfig(load=1000, voltage_limit_low=-1, voltage_limit_high=1, voltage_limits_enabled=True), True),
        (OutputConfig(polarity="inverted"), True),
        (OutputConfig(autorange_enabled=True), True),
    ],
)
def test_configure_output_validation_boundaries(config, valid):
    if valid:
        result = dry_run_output("keysight-33512b", config, channel=1)
        assert result is not None
    else:
        with pytest.raises(WaveformParameterError):
            dry_run_output("keysight-33512b", config, channel=1)


def test_configure_output_independent_channel_guard_fails_before_write():
    session = FakeSession(
        response="Keysight Technologies,33512B,MY00000000,1.00",
        responses_by_command={
            "SOURce1:FREQuency:COUPle:STATe?": "1",
        },
    )
    manager = FakeManager(session)
    config = OutputConfig(polarity="inverted")
    with pytest.raises(WaveformVerificationError):
        configure_output(
            USB_RESOURCE,
            config,
            channel=1,
            support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
            expected_model_id="keysight-33512b",
            resource_manager_factory=RecordingFactory(manager),
        )
    assert session.writes == []


@pytest.mark.parametrize("source,mode,polarity", [
    (True, "normal", "normal"),
    ("1", "normal", "normal"),
    (1, "marker", "normal"),
    (1, "normal", None),
])
def test_sync_config_rejects_invalid_fields(source, mode, polarity):
    with pytest.raises(WaveformParameterError):
        SyncConfig(source, mode, polarity)


def test_sync_entry_points_reject_invalid_config_before_visa():
    factory = RecordingFactory(FakeManager())
    with pytest.raises(WaveformParameterError):
        dry_run_sync("keysight-33521b", None)
    with pytest.raises(WaveformParameterError):
        configure_sync(USB_RESOURCE, None, resource_manager_factory=factory)
    assert not factory.calls


@pytest.mark.parametrize("model,channel", [
    ("keysight-33521b", 1), ("keysight-33512b", 2), ("keysight-33510b", 2),
])
def test_sync_dry_run_keeps_global_and_source_channel_commands_separate(model, channel):
    plan = dry_run_sync(model, SyncConfig(channel, "carrier", "inverted"))
    assert plan.commands == (
        "OUTPut:SYNC OFF",
        f"OUTPut:SYNC:SOURce CH{channel}",
        f"OUTPut{channel}:SYNC:MODE CARRier",
        f"OUTPut{channel}:SYNC:POLarity INVerted",
        "OUTPut:SYNC OFF",
    )
    assert plan.canonical_model_id == model
    assert plan.executed is False
    assert plan.sync_state == "off"


def test_configure_sync_verifies_off_before_settings_and_reads_every_setting():
    session = FakeSession(
        response="Keysight Technologies,33512B,MY00000000,1.00",
        responses_by_command={
            "OUTPut:SYNC?": "0",
            "OUTPut:SYNC:SOURce?": "CH2",
            "OUTPut2:SYNC:MODE?": "CARR",
            "OUTPut2:SYNC:POLarity?": "INV",
        },
    )
    result = configure_sync(
        USB_RESOURCE, SyncConfig(2, "carrier", "inverted"),
        support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
        resource_manager_factory=RecordingFactory(FakeManager(session)),
    )
    assert result.sync_state == "off"
    assert result.readback_verified
    assert result.source_channel == 2
    assert tuple(session.writes) == result.commands
    sync_events = [
        event for event in session.events if event[0] in {"query", "write"} and ":SYNC" in event[1]
    ]
    assert sync_events == [
        ("write", "OUTPut:SYNC OFF"),
        ("query", "OUTPut:SYNC?"),
        ("write", "OUTPut:SYNC:SOURce CH2"),
        ("write", "OUTPut2:SYNC:MODE CARRier"),
        ("write", "OUTPut2:SYNC:POLarity INVerted"),
        ("write", "OUTPut:SYNC OFF"),
        ("query", "OUTPut:SYNC?"),
        ("query", "OUTPut:SYNC:SOURce?"),
        ("query", "OUTPut2:SYNC:MODE?"),
        ("query", "OUTPut2:SYNC:POLarity?"),
    ]


@pytest.mark.parametrize(
    "model,channel,guard,expected_model,error",
    [
        ("33521B", 2, "0", None, WaveformParameterError),
        ("33512B", 1, "1", None, WaveformVerificationError),
        ("33512B", 1, "unknown", None, WaveformVerificationError),
        ("33512B", 1, "0", "keysight-33521b", UnsupportedInstrumentError),
    ],
)
def test_configure_sync_fails_before_write_on_unsupported_scope(
    model, channel, guard, expected_model, error,
):
    session = FakeSession(
        response=f"Keysight Technologies,{model},MY00000000,1.00",
        responses_by_command={"SOURce1:FREQuency:COUPle:STATe?": guard},
    )
    with pytest.raises(error):
        configure_sync(
            USB_RESOURCE, SyncConfig(channel, "normal", "normal"), expected_model_id=expected_model,
            support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
            resource_manager_factory=RecordingFactory(FakeManager(session)),
        )
    assert session.writes == []


@pytest.mark.parametrize("failure", ["write", "query", "mismatch", "initial-off"])
def test_configure_sync_preserves_failure_and_attempts_safe_off(failure):
    class FaultySyncSession(FakeSession):
        def write(self, command):
            super().write(command)
            if command == "OUTPut1:SYNC:MODE NORMal" and failure == "write":
                raise TimeoutError

        def query(self, command):
            if command == "OUTPut:SYNC?" and failure == "initial-off":
                return "1"
            if command == "OUTPut:SYNC:SOURce?" and failure == "mismatch":
                return "CH2"
            if command == "OUTPut:SYNC:SOURce?" and failure == "query":
                raise TimeoutError
            return super().query(command)

    session = FaultySyncSession(responses_by_command={"OUTPut:SYNC?": "0"})
    with pytest.raises(VisaWriteError if failure == "write" else WaveformVerificationError) as error:
        configure_sync(
            USB_RESOURCE, SyncConfig(1, "normal", "normal"),
            support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
            resource_manager_factory=RecordingFactory(FakeManager(session)),
        )
    assert session.writes.count("OUTPut:SYNC OFF") == (
        2 if failure in {"write", "initial-off"} else 3
    )
    assert session.writes[-1] == "OUTPut:SYNC OFF"
    if failure == "initial-off":
        assert session.writes == ["OUTPut:SYNC OFF", "OUTPut:SYNC OFF"]
        assert "Sync OFF was not confirmed" in error.value.cleanup_errors[0]
    else:
        assert not error.value.cleanup_errors


def test_sync_product_live_admits_configure_on_and_off():
    session = EchoAdvancedReadbackSession()
    factory = RecordingFactory(FakeManager(session))
    configured = configure_sync(
        USB_RESOURCE, SyncConfig(1, "normal", "normal"), resource_manager_factory=factory,
    )
    assert configured.sync_state == "off" and configured.readback_verified
    assert set_sync_output(
        USB_RESOURCE, "on", resource_manager_factory=factory
    ).sync_state == "on"
    result = set_sync_output(USB_RESOURCE, "off", resource_manager_factory=factory)
    assert result.sync_state == "off" and result.readback_verified
    assert session.writes[-2:] == ["OUTPut:SYNC ON", "OUTPut:SYNC OFF"]


def test_sync_output_on_uses_guard_but_safe_off_remains_available():
    session = FakeSession(
        response="Keysight Technologies,33512B,MY00000000,1.00",
        responses_by_command={"SOURce1:TRACk?": "ON", "OUTPut:SYNC?": "0"},
    )
    factory = RecordingFactory(FakeManager(session))
    with pytest.raises(WaveformVerificationError):
        set_sync_output(
            USB_RESOURCE, "on", support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
            resource_manager_factory=factory,
        )
    assert session.writes == []
    result = set_sync_output(USB_RESOURCE, "off", resource_manager_factory=factory)
    assert result.sync_state == "off" and result.readback_verified
    assert session.writes == ["OUTPut:SYNC OFF"]


@pytest.mark.parametrize(
    "failure,error,detail",
    [
        ("readback", WaveformVerificationError, "expected on"),
        ("interrupt", KeyboardInterrupt, "readback interrupted"),
        ("interrupt-off-unconfirmed", KeyboardInterrupt, "readback interrupted.*Sync may remain ON"),
        ("session-close", VisaCleanupError, "session close failed; Sync OFF was confirmed"),
        ("resource-manager-close", VisaCleanupError, "Sync OFF was not confirmed"),
    ],
)
def test_sync_output_failed_enable_attempts_off(failure, error, detail):
    session = FakeSession(
        responses_by_command={"OUTPut:SYNC?": "0" if failure == "readback" else "1"},
        close_error=OSError() if failure == "session-close" else None,
    )
    original_query = session.query

    def readback(command):
        if command == "OUTPut:SYNC?":
            if session.writes[-1] == "OUTPut:SYNC OFF":
                return "1" if failure == "interrupt-off-unconfirmed" else "0"
            if failure.startswith("interrupt"):
                raise KeyboardInterrupt("readback interrupted")
        return original_query(command)

    session.query = readback
    manager = FakeManager(
        session, close_error=OSError() if failure == "resource-manager-close" else None,
    )
    with pytest.raises(error, match=detail):
        set_sync_output(
            USB_RESOURCE, "on", support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
            resource_manager_factory=RecordingFactory(manager),
        )
    expected = ["OUTPut:SYNC ON"]
    if failure != "resource-manager-close":
        expected.append("OUTPut:SYNC OFF")
    assert session.writes == expected


class EchoAdvancedReadbackSession(FakeSession):
    """Fake instrument that reports the most recently programmed mode value."""

    def query(self, command):
        if (
            command not in self.responses_by_command
            and command not in self.query_errors_by_command
            and command.endswith("?")
        ):
            prefix = command[:-1] + " "
            for written in reversed(self.writes):
                if written.startswith(prefix):
                    self.queries.append(command)
                    self.events.append(("query", command))
                    return written[len(prefix):]
        return super().query(command)


@pytest.mark.parametrize(
    ("configure", "args", "options", "query", "stale"),
    [
        pytest.param(configure_square, (1000, 0.1), {"phase_deg": 45},
                     "SOURce1:PHASe?", "0", id="square-phase"),
        pytest.param(configure_square, (1000, 0.1), {"channel": 2, "duty_cycle_percent": 30},
                     "SOURce2:FUNCtion:SQUare:DCYCle?", "35", id="square-duty"),
        pytest.param(configure_ramp, (1000, 0.1), {"phase_deg": 45},
                     "SOURce1:PHASe?", "0", id="ramp-phase"),
        pytest.param(configure_triangle, (1000, 0.1), {"phase_deg": 45},
                     "SOURce1:PHASe?", "0", id="triangle-phase"),
        pytest.param(configure_prbs, (10000, 0.1, "PN9"), {"edge_time_s": 50e-9},
                     "SOURce1:FUNCtion:PRBS:DATA?", "PN7", id="prbs-pattern"),
        pytest.param(configure_prbs, (10000, 0.1, "PN9"), {"edge_time_s": 50e-9},
                     "SOURce1:FUNCtion:PRBS:TRANsition:BOTH?", "8.4e-9", id="prbs-edge"),
        pytest.param(configure_square_sweep, (2, 8, "logarithmic", 0.1, 0.1),
                     {"channel": 2, "duty_cycle_percent": 30, "verify_readback": True},
                     "SOURce2:FUNCtion:SQUare:DCYCle?", "50", id="square-sweep-duty"),
        pytest.param(configure_ramp_sweep, (2, 8, "logarithmic", 0.1, 0.1),
                     {"symmetry_percent": 30, "verify_readback": True},
                     "SOURce1:FUNCtion:RAMP:SYMMetry?", "100", id="ramp-sweep-symmetry"),
        pytest.param(configure_square, (20e6, 0.1), {"duty_cycle_percent": 32},
                     "SOURce1:FUNCtion:SQUare:DCYCle?", "31.999", id="square-width-limit"),
        pytest.param(configure_triangle, (1000, 0.1), {"phase_deg": 360},
                     "SOURce1:PHASe?", "360.01", id="phase-limit"),
        pytest.param(configure_ramp_sweep, (2, 8, "linear", 0.1, 0.1), {"symmetry_percent": 100},
                     "SOURce1:FUNCtion:RAMP:SYMMetry?", "100.001", id="symmetry-limit"),
        pytest.param(configure_prbs, (10000, 0.1, "PN9"), {"edge_time_s": 8.4e-9},
                     "SOURce1:FUNCtion:PRBS:TRANsition:BOTH?", "8.3995e-9", id="prbs-min-edge"),
    ],
)
@pytest.mark.parametrize("settings_match", [True, False], ids=["matches", "stale"])
def test_waveform_setting_readback_checks_programmed_value(
    configure, args, options, query, stale, settings_match
):
    session = EchoAdvancedReadbackSession(
        response="Keysight Technologies,33512B,MY00000000,1.00",
        responses_by_command={} if settings_match else {query: stale},
    )
    manager = FakeManager(session)
    settings = {
        **options,
        "verify_waveform_readback": True,
        "support_policy_mode": SUPPORT_POLICY_MODE_VALIDATION,
        "resource_manager_factory": RecordingFactory(manager),
    }

    if settings_match:
        assert configure(USB_RESOURCE, *args, **settings).output_state == "off"
    else:
        with pytest.raises(WaveformVerificationError) as error:
            configure(USB_RESOURCE, *args, **settings)
        assert query in str(error.value)
        assert error.value.output_state is None

    assert query in session.queries
    assert session.writes[0] == f"OUTPut{options.get('channel', 1)} OFF"
    assert not {"OUTPut1 ON", "OUTPut2 ON", "*RST"}.intersection(session.writes)
    assert session.close_calls == manager.close_calls == 1


@pytest.mark.parametrize(
    ("channel", "trigger_options", "slope", "slope_command", "slope_reply"),
    [
        (1, {}, "positive", "POSitive", "POS"),
        (2, {"trigger_slope": " NEGATIVE "}, "negative", "NEGative", "NEG"),
    ],
)
def test_external_sweep_plan_and_fake_visa_readback(
    channel, trigger_options, slope, slope_command, slope_reply
):
    trigger = f"TRIGger{channel}:"
    sweep_mode = f"SOURce{channel}:FREQuency:MODE SWEep"
    session = EchoAdvancedReadbackSession(
        response="Keysight Technologies,33512B,MY00000000,1.00",
        responses_by_command={trigger + "SOURce?": "EXT", trigger + "SLOPe?": slope_reply},
    )
    manager = FakeManager(session)
    options = {"channel": channel, "trigger_source": "External", **trigger_options}
    plan = dry_run_sine_sweep("keysight-33512b", 2, 8, "linear", 1, 0.1, **options)
    result = configure_sine_sweep(
        USB_RESOURCE, 2, 8, "linear", 1, 0.1,
        verify_readback=True,
        support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
        resource_manager_factory=RecordingFactory(manager),
        **options,
    )

    assert plan.trigger_slope == result.trigger_slope == slope
    assert plan.trigger_source == result.trigger_source == "external"
    assert plan.trigger_timer_s is result.trigger_timer_s is None
    assert plan.output_state == result.output_state == "off"
    assert session.writes == list(plan.commands)
    assert session.writes[0] == f"OUTPut{channel} OFF"
    assert session.writes[-3:] == [
        trigger + "SOURce EXTernal", trigger + f"SLOPe {slope_command}", sweep_mode,
    ]
    assert all(write not in {"OUTPut1 ON", "OUTPut2 ON", "*TRG", "*RST"} for write in session.writes)
    assert session.events.index(("write", sweep_mode)) < session.events.index(
        ("query", trigger + "SOURce?")
    )
    assert trigger + "SLOPe?" in session.queries
    assert session.close_calls == manager.close_calls == 1


@pytest.mark.parametrize(
    "configure_sweep",
    [configure_sine_sweep, configure_square_sweep, configure_ramp_sweep, configure_triangle_sweep],
)
def test_external_sweep_is_admitted_in_product_live(configure_sweep):
    session = FakeSession()
    result = configure_sweep(
        USB_RESOURCE, 2, 8, "linear", 1, 0.1,
        trigger_source="external",
        resource_manager_factory=RecordingFactory(FakeManager(session)),
    )
    assert result.trigger_source == "external"
    assert result.output_state == "off"
    assert "TRIGger1:SOURce EXTernal" in session.writes
    assert "OUTPut1 ON" not in session.writes


@pytest.mark.parametrize("configure_sweep", [configure_sine_sweep, configure_ramp_sweep])
def test_external_sweep_uses_detected_identity_from_non_simulator_manager(
    configure_sweep, monkeypatch
):
    # A simulator factory returning a real manager gets no simulator
    # exemption; the detected 33521B identity is admitted on its own.
    session = FakeSession()
    manager = FakeManager(session)
    factory = SimulatedResourceManagerFactory(Simulated33521BState())
    monkeypatch.setattr(SimulatedResourceManagerFactory, "__call__", lambda _self, _library: manager)

    result = configure_sweep(
        USB_RESOURCE, 2, 8, "linear", 1, 0.1,
        trigger_source="external",
        resource_manager_factory=factory,
    )

    assert result.trigger_source == "external"
    assert len(manager.open_calls) == 1
    assert "TRIGger1:SOURce EXTernal" in session.writes
    assert manager.close_calls == 1


@pytest.mark.parametrize("field,reply", [("STARt", "100.001"), ("STOP", "100")])
def test_sweep_rejects_equal_readback_endpoints_within_individual_tolerances(field, reply):
    session = EchoAdvancedReadbackSession(
        responses_by_command={f"SOURce1:FREQuency:{field}?": reply},
    )
    with pytest.raises(WaveformVerificationError) as error:
        configure_sine_sweep(
            USB_RESOURCE, 100, 100.001, "linear", 0.1, 0.1,
            verify_readback=True, resource_manager_factory=RecordingFactory(FakeManager(session)),
        )
    assert error.value.output_state is None
    assert "OUTPut1 ON" not in session.writes


@pytest.mark.parametrize("configure,args,options,query,reply", [
    (configure_sine_sweep, (100, 100.001, "linear", 1, 0.1), {}, "SOURce1:FREQuency:STOP?", "99.999"),
    (configure_square_sweep, (100, 1000, "linear", 1, 0.1),
     {"trigger_source": "timer", "trigger_timer_s": 1}, "TRIGger1:TIMer?", "0.99999"),
    (configure_ramp_sweep, (100, 200000, "linear", 1, 0.1), {}, "SOURce1:FREQuency:STOP?", "200001"),
    (configure_triangle_sweep, (100, 200, "logarithmic", 499, 0.1),
     {"hold_time_s": 1}, "SOURce1:SWEep:HTIMe?", "1.00001"),
    (configure_triangle_list_sweep, ([100, 200000], 0.1),
     {"trigger_source": "bus"}, "SOURce1:LIST:FREQuency?", "100,200001"),
    (visa_module.configure_sine_list_sweep, ([100, 100], 0.1),
     {"dwell_s": 1e-6}, "SOURce1:LIST:DWELl?", "9.9999e-7"),
])
def test_sweep_verification_enforces_observed_limits(configure, args, options, query, reply):
    session = EchoAdvancedReadbackSession()
    factory = RecordingFactory(FakeManager(session))
    configure(USB_RESOURCE, *args, **options, verify_readback=True, resource_manager_factory=factory)
    session.responses_by_command[query] = reply
    with pytest.raises(WaveformVerificationError):
        configure(USB_RESOURCE, *args, **options, verify_readback=True, resource_manager_factory=factory)
    assert "OUTPut1 ON" not in session.writes


@pytest.mark.parametrize("duty", ["16.001", "16", None])
def test_square_sweep_checks_duty_at_observed_peak(duty):
    # At the observed peak the minimum is 16.00016%. Both replies are
    # within the comparison tolerance of the requested 16%.
    query = "SOURce1:FUNCtion:SQUare:DCYCle?"
    session = EchoAdvancedReadbackSession(
        responses_by_command={"SOURce1:FREQuency:STOP?": "10000100", query: duty},
    )

    def configure():
        return configure_square_sweep(
            USB_RESOURCE, 100, 10e6, "linear", 1, 0.1, duty_cycle_percent=16,
            verify_readback=True, verify_waveform_readback=duty is not None,
            resource_manager_factory=RecordingFactory(FakeManager(session)),
        )

    if duty == "16.001":
        assert configure().output_state == "off"
    else:
        with pytest.raises(WaveformVerificationError):
            configure()
    assert session.queries.count(query) == (0 if duty is None else 1)
    assert "OUTPut1 ON" not in session.writes


def test_external_sweep_slope_readback_mismatch_leaves_output_off():
    session = EchoAdvancedReadbackSession(responses_by_command={"TRIGger1:SLOPe?": "NEG"})
    manager = FakeManager(session)
    with pytest.raises(WaveformVerificationError, match="TRIGger1:SLOPe") as error:
        configure_sine_sweep(
            USB_RESOURCE, 2, 8, "linear", 1, 0.1,
            trigger_source="external",
            verify_readback=True,
            support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
            resource_manager_factory=RecordingFactory(manager),
        )
    assert error.value.output_state is None
    assert session.writes[0] == "OUTPut1 OFF"
    assert "OUTPut1 ON" not in session.writes
    assert session.close_calls == manager.close_calls == 1


@pytest.mark.parametrize(("response", "matches"), [("NRAM", True), ("RAMP", False)])
def test_advanced_mode_readback_compares_modulation_shape(response, matches):
    query = "SOURce1:AM:INTernal:FUNCtion?"
    session = EchoAdvancedReadbackSession(responses_by_command={query: response})
    manager = FakeManager(session)

    def configure():
        return configure_sine(
            USB_RESOURCE,
            1_000,
            0.1,
            am=AMConfig(10, 50, shape="down-ramp"),
            verify_readback=True,
            support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
            resource_manager_factory=RecordingFactory(manager),
        )

    if matches:
        result = configure()
        assert result.am.shape == "down-ramp"
        assert result.output_state == "off"
    else:
        with pytest.raises(WaveformVerificationError, match="AM:INTernal:FUNCtion") as error:
            configure()
        assert error.value.output_state is None

    assert "SOURce1:AM:INTernal:FUNCtion NRAMp" in session.writes
    assert query in session.queries
    assert "OUTPut1 ON" not in session.writes
    assert session.close_calls == manager.close_calls == 1


@pytest.mark.parametrize("configure, frequency, options", [
    (configure_square, 1e6, {"duty_cycle_percent": 3.1999999999999, "fm": FMConfig(10, 1e6)}),
    (configure_prbs, 15e6, {"edge_time_s": 1 / 15e6, "burst": CountedBurstConfig(1, 0.001)}),
    (configure_pulse, 20e6, {"pulse_width_s": 15.99999e-9, "edge_time_s": 1e-8,
                             "burst": CountedBurstConfig(1, 0.001)}),
    (configure_sine, 1000, {"pm": PMConfig(49.99999999999999, 5)}),
    (configure_sine, 19999999.999999996, {"fm": FMConfig(10, 100000.00000000373)}),
    (configure_pulse, 1000, {"pulse_width_s": 0.0002, "edge_time_s": 1e-8,
                             "pwm": PWMConfig(2, 0.00019998399999999997)}),
])
def test_configuration_rejects_unsafe_rounded_commands_before_io(configure, frequency, options):
    factory = Mock(spec=SimulatedResourceManagerFactory, model_id="keysight-33512b")
    with pytest.raises(WaveformParameterError):
        configure(USB_RESOURCE, frequency, 0.1, **options, resource_manager_factory=factory)
    factory.assert_not_called()


@pytest.mark.parametrize("options, query, reply", [
    ({"burst": CountedBurstConfig(1, 0.001001)}, "SOURce1:BURSt:INTernal:PERiod?", "0.00100099"),
    ({"burst": CountedBurstConfig(1, trigger_source="timer", trigger_timer_s=0.001001)},
     "TRIGger1:TIMer?", "0.00100099999999999999"),
    ({"burst": GatedBurstConfig(start_phase_deg=45.1)}, "SOURce1:BURSt:PHASe?", "45.1001"),
    ({"burst": CountedBurstConfig(1, 0.001001, trigger_delay_s=0)}, "TRIGger1:DELay?", "-5e-10"),
    ({"burst": CountedBurstConfig(1, 0.001001, trigger_delay_s=1000)},
     "TRIGger1:DELay?", "1000.0000000005"),
    ({"am": AMConfig(10, 100)}, "SOURce1:AM:DEPTh?", "100.001"),
    ({"fm": FMConfig(10, 1000)}, "SOURce1:FM:DEViation?", "1000.01"),
    ({"pm": PMConfig(49.999, 5)}, "SOURce1:PM:INTernal:FREQuency?", "50"),
    ({"fsk": FSKConfig(2000, 1e6)}, "SOURce1:FSKey:INTernal:RATE?", "1000001"),
    ({"bpsk": BPSKConfig(360, 10)}, "SOURce1:BPSK:PHASe?", "360.01"),
    ({"sum": SumConfig(10, 100)}, "SOURce1:SUM:AMPLitude?", "100.001"),
])
def test_advanced_readback_tolerance_cannot_override_limits(options, query, reply):
    session = EchoAdvancedReadbackSession(responses_by_command={
        "SYSTem:ERRor?": '+0,"No error"', query: reply,
    })
    with pytest.raises(WaveformVerificationError):
        configure_sine(USB_RESOURCE, 1000, 0.1, **options, verify_readback=True,
                       resource_manager_factory=RecordingFactory(FakeManager(session)))
    assert query in session.queries
    assert "OUTPut1 ON" not in session.writes


@pytest.mark.parametrize("options, query, reply, valid", [
    ({"pwm": PWMConfig(2, 0.000199983)}, "SOURce1:PWM:DEViation?", "0.00019998399999999999", True),
    ({"pwm": PWMConfig(2, 0.000199983)}, "SOURce1:PWM:DEViation?", "0.000199984", False),
    ({"burst": CountedBurstConfig(1, 0.001001)}, "SOURce1:FREQuency?", "999.99999999999999999", False),
])
def test_pulse_advanced_readback_preserves_timing_precision(options, query, reply, valid):
    session = EchoAdvancedReadbackSession(responses_by_command={
        **PULSE_RESPONSES,
        "SOURce1:FREQuency?": "1000",
        "SOURce1:FUNCtion:PULSe:WIDTh?": "0.0002",
        "SOURce1:FUNCtion:PULSe:TRANsition?": "1e-8",
        "SOURce1:FUNCtion:PULSe:TRANsition:LEADing?": "1e-8",
        "SOURce1:FUNCtion:PULSe:TRANsition:TRAiling?": "1e-8",
        query: reply,
    })

    def configure():
        return configure_pulse(
            USB_RESOURCE, 1000, 0.1, 0.0002, edge_time_s=1e-8, **options, verify_readback=True,
            resource_manager_factory=RecordingFactory(FakeManager(session)),
        )

    if valid:
        assert configure().output_state == "off"
    else:
        with pytest.raises(WaveformVerificationError) as caught:
            configure()
        assert caught.value.output_state == "off"
    mode = "PWM" if "pwm" in options else "BURSt"
    enabled = session.events.index(("write", f"SOURce1:{mode}:STATe ON"))
    after = session.events[enabled + 1:]
    assert after.count(("query", query)) == 1
    for edge in ("LEADing", "TRAiling"):
        assert ("query", f"SOURce1:FUNCtion:PULSe:TRANsition:{edge}?") in after


@pytest.mark.parametrize("configure, args, options, query, reply", [
    (configure_square, (1e6, 0.1), {"duty_cycle_percent": 3.2, "fm": FMConfig(10, 1e6)},
     "SOURce1:FREQuency?", "1000050"),
    (configure_square, (1e6, 0.1), {"duty_cycle_percent": 3.2, "fsk": FSKConfig(2e6, 500)},
     "SOURce1:FSKey:FREQuency?", "2000100"),
    (configure_prbs, (2e7, 0.1), {"edge_time_s": 5e-8, "burst": CountedBurstConfig(1, 0.001)},
     "SOURce1:FUNCtion:PRBS:BRATe?", "20001000"),
    (configure_sine, (1000, 8), {"load": "high-z", "sum": SumConfig(10, 50)},
     "OUTPut1:LOAD?", "50"),
    (configure_sine, (1000, 0.001), {"sum": SumConfig(10, 50)},
     "SOURce1:VOLTage?", "0.00099999"),
])
def test_advanced_readback_checks_actual_carrier(configure, args, options, query, reply):
    session = EchoAdvancedReadbackSession(responses_by_command={query: reply})
    with pytest.raises(WaveformVerificationError):
        configure(USB_RESOURCE, *args, **options, verify_readback=True,
                  resource_manager_factory=RecordingFactory(FakeManager(session)))
    assert query in session.queries


@pytest.mark.parametrize("mode, field, value", [
    ("PWM", "pulse_width_s", 0.00009999994),
    ("PWM", "pulse_trailing_edge_s", 8.35e-9),
    ("BURSt", "frequency_hz", 999.9999995),
])
def test_pulse_verifies_timing_after_mode_enabled(monkeypatch, mode, field, value):
    state = Simulated33521BState()
    write = SimulatedResource.write

    def drift(session, command):
        result = write(session, command)
        if command == f"SOURce1:{mode}:STATe ON":
            setattr(state.ch1, field, value)
        return result

    monkeypatch.setattr(SimulatedResource, "write", drift)
    options = ({"pwm": PWMConfig(2, 0.00009998395)} if mode == "PWM"
               else {"burst": CountedBurstConfig(1, 0.001001)})
    with pytest.raises(WaveformVerificationError) as caught:
        configure_pulse(state.resource_name, 1000, 0.1, 0.0001, edge_time_s=1e-8,
                        **options, verify_readback=True,
                        resource_manager_factory=SimulatedResourceManagerFactory(state))
    assert caught.value.output_state == "off" and not state.ch1.output_enabled


def test_advanced_mode_readback_queries_written_settings_in_same_session():
    session = EchoAdvancedReadbackSession()
    manager = FakeManager(session)
    result = configure_sine(
        USB_RESOURCE,
        1000,
        0.1,
        am=AMConfig(10, 50),
        verify_readback=True,
        resource_manager_factory=RecordingFactory(manager),
    )

    assert result.output_state == "off"
    assert "SOURce1:AM:DEPTh?" in session.queries
    assert session.events.index(("write", "SOURce1:AM:STATe ON")) < (
        session.events.index(("query", "SOURce1:AM:STATe?"))
    )
    assert all("OUTPut1 ON" != write for write in session.writes)
    assert session.close_calls == manager.close_calls == 1


@pytest.mark.parametrize("response", ["25", "not-a-number"])
def test_advanced_mode_readback_mismatch_fails_and_closes_session(response):
    session = EchoAdvancedReadbackSession(
        responses_by_command={"SOURce1:AM:DEPTh?": response},
    )
    manager = FakeManager(session)

    with pytest.raises(WaveformVerificationError, match="expected '50', actual"):
        configure_sine(
            USB_RESOURCE,
            1000,
            0.1,
            am=AMConfig(10, 50),
            verify_readback=True,
            resource_manager_factory=RecordingFactory(manager),
        )

    assert session.close_calls == manager.close_calls == 1
    assert "OUTPut1 ON" not in session.writes


def test_advanced_mode_readback_query_error_fails_and_closes_session():
    session = EchoAdvancedReadbackSession(
        query_errors_by_command={"SOURce1:AM:DEPTh?": TimeoutError()},
    )
    manager = FakeManager(session)

    with pytest.raises(WaveformVerificationError, match="query error or timeout"):
        configure_sine(
            USB_RESOURCE,
            1000,
            0.1,
            am=AMConfig(10, 50),
            verify_readback=True,
            resource_manager_factory=RecordingFactory(manager),
        )

    assert session.close_calls == manager.close_calls == 1


def test_advanced_mode_verification_rejects_ordinary_sine_without_writes():
    session = EchoAdvancedReadbackSession()
    manager = FakeManager(session)

    with pytest.raises(WaveformParameterError, match="Advanced Mode"):
        configure_sine(
            USB_RESOURCE,
            1000,
            0.1,
            verify_readback=True,
            resource_manager_factory=RecordingFactory(manager),
        )

    assert session.writes == []


@pytest.mark.parametrize(
    ("reported_count", "should_fail"),
    [("100000.0", False), ("100001", True), ("100000.000000000001", True)],
)
def test_advanced_mode_burst_count_readback_is_exact(reported_count, should_fail):
    session = EchoAdvancedReadbackSession(
        responses_by_command={"SOURce1:BURSt:NCYCles?": reported_count},
    )
    manager = FakeManager(session)

    def configure():
        return configure_sine(
            USB_RESOURCE,
            1000,
            0.1,
            burst=CountedBurstConfig(100_000, trigger_source="bus"),
            verify_readback=True,
            resource_manager_factory=RecordingFactory(manager),
        )

    if should_fail:
        with pytest.raises(WaveformVerificationError, match="SOURce1:BURSt:NCYCles"):
            configure()
    else:
        assert configure().output_state == "off"

    assert "SOURce1:BURSt:NCYCles?" in session.queries
    assert "TRIGger1:DELay?" not in session.queries
    assert "SYSTem:ERRor?" not in session.queries
    assert "OUTPut1 ON" not in session.writes
    assert session.close_calls == manager.close_calls == 1


@pytest.mark.parametrize(("configure", "dry_run", "burst"), [
    (configure_sine, dry_run_sine, CountedBurstConfig(2, 0.01, start_phase_deg=90)),
    (configure_prbs, dry_run_prbs, GatedBurstConfig(start_phase_deg=-45.1)),
])
@pytest.mark.parametrize("matches", [True, False])
def test_burst_start_phase_contributor_visa_readback(configure, dry_run, burst, matches):
    query = "SOURce1:BURSt:PHASe?"
    session = EchoAdvancedReadbackSession(
        responses_by_command={} if matches else {query: "0"},
    )
    manager = FakeManager(session)
    plan = dry_run("keysight-33521b", 1000, 0.1, burst=burst)

    def execute():
        return configure(
            USB_RESOURCE, 1000, 0.1, burst=burst, verify_readback=True,
            support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
            expected_model_id="keysight-33521b",
            resource_manager_factory=RecordingFactory(manager),
        )

    if matches:
        result = execute()
        assert result.burst == burst
        assert result.output_state == "off"
    else:
        with pytest.raises(WaveformVerificationError, match="BURSt:PHASe") as error:
            execute()
        assert error.value.output_state is None

    assert session.writes == list(plan.commands)
    phase_write = f"SOURce1:BURSt:PHASe {burst.start_phase_deg:g}"
    assert session.writes.index("UNIT:ANGLe DEGree") < session.writes.index(phase_write)
    assert session.events.index(("write", phase_write)) < session.events.index(("query", query))
    assert session.writes[0] == "OUTPut1 OFF"
    assert "OUTPut1 ON" not in session.writes
    assert session.close_calls == manager.close_calls == 1


@pytest.mark.parametrize(("configure", "args"), [
    (configure_sine, (1000, 0.1)),
    (configure_prbs, (1000, 0.1)),
    (configure_pulse, (1000, 0.1, 0.0001)),
])
def test_nonzero_burst_start_phase_is_admitted_in_product_live(configure, args):
    session = FakeSession(responses_by_command={
        **PULSE_RESPONSES,
        "SOURce1:FREQuency?": "1000",
        "SOURce1:FUNCtion:PULSe:WIDTh?": "0.0001",
        "SOURce1:FUNCtion:PULSe:TRANsition?": "1e-08",
    })
    result = configure(
        USB_RESOURCE, *args, burst=GatedBurstConfig(start_phase_deg=45.1),
        resource_manager_factory=RecordingFactory(FakeManager(session)),
    )
    assert result.burst.start_phase_deg == 45.1
    assert result.output_state == "off"
    assert "SOURce1:BURSt:PHASe 45.1" in session.writes
    assert "OUTPut1 ON" not in session.writes


@pytest.mark.parametrize(
    ("enabled", "expected_mode", "frequency_response"),
    [
        (None, "CW", "CW"),
        (None, "CW", "FIX"),
        (None, "CW", "FIXED"),
        ("AM", "AM", "CW"),
        ("AM", "AM", "FIX"),
        ("AM", "AM", "FIXED"),
    ],
)
def test_independent_advanced_readback_only_queries_active_mode(
    enabled, expected_mode, frequency_response
):
    replies = {
        f"SOURce1:{key}:STATe?": "1" if key == enabled else "0"
        for key in ("AM", "FM", "PM", "FSKey", "BPSK", "PWM", "SUM", "BURSt")
    }
    replies["SOURce1:FREQuency:MODE?"] = frequency_response
    if enabled == "AM":
        replies.update({
            "SOURce1:AM:SOURce?": "INT",
            "SOURce1:AM:INTernal:FUNCtion?": "SIN",
            "SOURce1:AM:INTernal:FREQuency?": "10",
            "SOURce1:AM:DEPTh?": "50",
            "SOURce1:AM:DSSC?": "0",
        })
    session = FakeSession(responses_by_command=replies)
    manager = FakeManager(session)
    result = visa_module.query_advanced_mode(
        USB_RESOURCE, resource_manager_factory=RecordingFactory(manager)
    )
    assert result.advanced_mode == expected_mode
    if enabled == "AM":
        assert result.settings["depth_percent"] == 50.0
        assert result.settings["source"] == "internal"
    else:
        assert result.settings == {}
        assert all("DEPTh?" not in query for query in session.queries)
    assert session.writes == []
    assert session.close_calls == manager.close_calls == 1


@pytest.mark.parametrize("mode", ["FSKey", "BPSK"])
def test_independent_keying_readback_rejects_negative_internal_rate(mode):
    session = FakeSession(responses_by_command={
        "SOURce1:FREQuency:MODE?": "CW", f"SOURce1:{mode}:STATe?": "1",
        f"SOURce1:{mode}:SOURce?": "INT", f"SOURce1:{mode}:INTernal:RATE?": "-1",
        f"SOURce1:{mode}:FREQuency?": "100", f"SOURce1:{mode}:PHASe?": "45",
    })
    factory = RecordingFactory(FakeManager(session))
    with pytest.raises(StatusQueryError):
        visa_module.query_advanced_mode(USB_RESOURCE, resource_manager_factory=factory)
    session.responses_by_command[f"SOURce1:{mode}:INTernal:RATE?"] = "1e-6"
    result = visa_module.query_advanced_mode(USB_RESOURCE, resource_manager_factory=factory)
    assert result.settings["rate_hz"] == 1e-6
    assert not session.writes


def test_independent_advanced_readback_fails_ambiguous_and_invalid_mode():
    replies = {
        f"SOURce1:{key}:STATe?": "1" if key in {"AM", "FM"} else "0"
        for key in ("AM", "FM", "PM", "FSKey", "BPSK", "PWM", "SUM", "BURSt")
    }
    replies["SOURce1:FREQuency:MODE?"] = "CW"
    session = FakeSession(responses_by_command=replies)
    with pytest.raises(StatusQueryError, match="ambiguous"):
        visa_module.query_advanced_mode(
            USB_RESOURCE, resource_manager_factory=RecordingFactory(FakeManager(session))
        )
    assert session.writes == []
    replies["SOURce1:AM:STATe?"] = "wrong"
    with pytest.raises(StatusQueryError, match="unknown value"):
        visa_module.query_advanced_mode(
            USB_RESOURCE,
            resource_manager_factory=RecordingFactory(
                FakeManager(FakeSession(responses_by_command=replies))
            ),
        )


def test_independent_advanced_readback_query_timeout_does_not_write():
    session = FakeSession(query_errors_by_command={
        "SOURce1:AM:STATe?": TimeoutError(),
    })
    with pytest.raises(StatusQueryError, match="failed or timed out"):
        visa_module.query_advanced_mode(
            USB_RESOURCE, resource_manager_factory=RecordingFactory(FakeManager(session))
        )
    assert session.writes == []


@pytest.mark.parametrize(
    ("delay", "scpi_value"),
    [(0, "0"), (4e-9, "4e-09"), (12e-9, "1.2e-08"), ("0.1", "0.1"), (1000, "1000")],
)
def test_counted_burst_trigger_delay_adds_only_the_delay_write(delay, scpi_value):
    burst = CountedBurstConfig(3, trigger_source="bus")
    baseline = dry_run_sine("keysight-33510b", 1000, 0.1, burst=burst)
    plan = dry_run_sine(
        "keysight-33510b", 1000, 0.1,
        burst=CountedBurstConfig(3, trigger_source="bus", trigger_delay_s=delay),
    )

    assert baseline.burst.trigger_delay_s is None
    assert plan.burst.trigger_delay_s == float(delay)
    delay_command = f"TRIGger1:DELay {scpi_value}"
    assert plan.commands[-3:] == (delay_command, "TRIGger1:SOURce BUS", "SOURce1:BURSt:STATe ON")
    assert tuple(command for command in plan.commands if command != delay_command) == baseline.commands


@pytest.mark.parametrize(
    "delay", [5e-9, -0.1, 1000.000000004, "0.100000000000000001", "1e-325", "NaN", "Infinity", True, False],
)
def test_off_grid_or_invalid_trigger_delay_is_rejected_before_visa_io(delay):
    factory = Mock(side_effect=AssertionError("Invalid delay must fail before VISA I/O"))
    with pytest.raises(WaveformParameterError, match="trigger delay"):
        configure_sine_sweep(
            USB_RESOURCE, 2, 8, "linear", 1, 0.1, trigger_delay_s=delay,
            support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
            resource_manager_factory=factory,
        )
    factory.assert_not_called()


@pytest.mark.parametrize(("configure", "args", "options"), [
    (configure_sine, (1000, 0.1),
     {"burst": CountedBurstConfig(3, trigger_source="bus", trigger_delay_s=0)}),
    (configure_sine_sweep, (2, 8, "linear", 1, 0.1), {"trigger_delay_s": 0}),
])
def test_product_live_admits_explicit_zero_trigger_delay(configure, args, options):
    session = FakeSession(responses_by_command={"SYSTem:ERRor?": '+0,"No error"'})
    result = configure(
        USB_RESOURCE, *args, **options,
        resource_manager_factory=RecordingFactory(FakeManager(session)),
    )
    assert result.output_state == "off"
    assert "TRIGger1:DELay 0" in session.writes
    assert "OUTPut1 ON" not in session.writes


@pytest.mark.parametrize("outcome", ["success", "at-tolerance", "one-step-mismatch", "timeout", "coupled"])
def test_contributor_trigger_delay_checks_readback_and_instrument_safety(outcome):
    query = "TRIGger2:DELay?"
    responses = {"SYSTem:ERRor?": '+0,"No error"'}
    query_errors = {}
    if outcome == "at-tolerance":
        responses[query] = "0.099999999"
    elif outcome == "one-step-mismatch":
        responses[query] = "0.100000004"
    elif outcome == "timeout":
        query_errors[query] = TimeoutError()
    elif outcome == "coupled":
        responses["SOURce1:FREQuency:COUPle:STATe?"] = "ON"

    session = EchoAdvancedReadbackSession(
        response="Keysight Technologies,33512B,MY00000000,1.00",
        responses_by_command=responses,
        query_errors_by_command=query_errors,
    )
    manager = FakeManager(session)

    def configure():
        with localcontext() as ctx:
            ctx.prec = 6
            ctx.traps[FloatOperation] = ctx.traps[Inexact] = True
            return configure_ramp_sweep(
                USB_RESOURCE, 2, 8, "logarithmic", 1, 0.1, channel=2,
                trigger_source="timer", trigger_timer_s=2, trigger_delay_s=0.1,
                verify_readback=True,
                support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
                resource_manager_factory=RecordingFactory(manager),
            )

    if outcome == "coupled":
        with pytest.raises(WaveformVerificationError):
            configure()
        assert session.writes == []
        assert query not in session.queries
        assert "SYSTem:ERRor?" not in session.queries
    else:
        if outcome in {"success", "at-tolerance"}:
            assert configure().trigger_delay_s == 0.1
        else:
            with pytest.raises(WaveformVerificationError, match=query.removesuffix("?")) as error:
                configure()
            assert error.value.output_state is None
        assert session.writes[-4:] == [
            "TRIGger2:DELay 0.1", "TRIGger2:TIMer 2",
            "TRIGger2:SOURce TIMer", "SOURce2:FREQuency:MODE SWEep",
        ]
        assert session.writes[0] == "OUTPut2 OFF"
        assert not {"*RST", "OUTPut1 ON", "OUTPut2 ON"}.intersection(session.writes)
        assert query in session.queries

    assert session.close_calls == manager.close_calls == 1


@pytest.mark.parametrize(
    ("configure", "args", "mode_command", "pre_existing"),
    [
        (configure_sine, (1000, 0.1), "SOURce1:BURSt:STATe ON", True),
        (configure_pulse, (10_000_000, 0.1, 50e-9, 0, 20e-9), "SOURce1:BURSt:STATe ON", False),
        (configure_ramp_sweep, (2, 8, "linear", 1, 0.1), "SOURce1:FREQuency:MODE SWEep", False),
    ],
)
def test_trigger_delay_configuration_reports_queued_errors(configure, args, mode_command, pre_existing):
    queue_query = "SYSTem:ERRor?"
    remaining_error = '-222,"Data out of range"'
    queue_responses = ['-221,"Settings conflict"', remaining_error]
    if not pre_existing:
        queue_responses.insert(0, '+0,"No error"')
    session = FakeErrorQueueSession(queue_responses, responses_by_command=PULSE_RESPONSES)
    manager = FakeManager(session)
    if configure is configure_ramp_sweep:
        delay_options = {"trigger_delay_s": 0.1}
    else:
        delay_options = {"burst": CountedBurstConfig(3, trigger_source="bus", trigger_delay_s=0.1)}

    with pytest.raises(VisaWriteError) as error:
        configure(
            USB_RESOURCE, *args, **delay_options,
            support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
            resource_manager_factory=RecordingFactory(manager),
        )

    assert "Settings conflict" in str(error.value)
    assert session.error_queue_responses == [remaining_error]
    assert "TRIGger1:DELay?" not in session.queries
    if pre_existing:
        assert "pre-existing" in str(error.value)
        assert error.value.output_state is None
        assert session.queries.count(queue_query) == 1
        assert session.writes == []
    else:
        assert "after configuration" in str(error.value)
        assert error.value.output_state == ("off" if configure is configure_pulse else None)
        assert session.queries.count(queue_query) == 2
        assert session.writes[0] == "OUTPut1 OFF"
        assert "TRIGger1:DELay 0.1" in session.writes
        assert "OUTPut1 ON" not in session.writes
        first_check = session.events.index(("query", queue_query))
        write_off = session.events.index(("write", "OUTPut1 OFF"))
        enable_mode = session.events.index(("write", mode_command))
        final_check = session.events.index(("query", queue_query), first_check + 1)
        assert first_check < write_off < enable_mode < final_check
    assert session.close_calls == manager.close_calls == 1


@pytest.mark.parametrize(("bad_command", "bad_reply"), [
    (None, None),
    ("SOURce1:PHASe?", "nan"),
    ("SOURce1:PHASe?", "unknown"),
    ("SOURce1:PHASe?", "1e308"),
    ("SOURce1:PHASe?", "9.9e37"),
    ("SOURce1:FREQuency?", "-1"),
    ("SOURce1:FREQuency?", "1e9"),
    ("SOURce1:VOLTage:UNIT?", "unknown"),
    ("UNIT:ANGLe?", "unknown"),
])
def test_independent_waveform_readback_never_writes_even_on_query_failure(bad_command, bad_reply):
    replies = {
        **STATUS_RESPONSES,
        "OUTPut1?": "1",
        "SOURce1:VOLTage:UNIT?": "VRMS",
        "SOURce1:VOLTage?": "0.25",
        "SOURce1:VOLTage:HIGH?": "0.5",
        "SOURce1:VOLTage:LOW?": "-0.5",
        "UNIT:ANGLe?": "RAD",
        "SOURce1:PHASe?": "1.5707963267948966",
    }
    if bad_command is not None:
        replies[bad_command] = bad_reply
    session = FakeSession(responses_by_command=replies)
    manager = FakeManager(session)
    kwargs = dict(
        support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
        expected_model_id="keysight-33521b",
        resource_manager_factory=lambda _: manager,
    )
    if bad_reply is None:
        result = visa_module.query_waveform_settings(USB_RESOURCE, **kwargs)
        assert result.settings["phase_deg"] == pytest.approx(90)
        assert result.settings["amplitude"] == 0.25
        assert result.settings["load"] == "high-z"
        assert result.settings["output_state"] == "on"
    else:
        with pytest.raises(StatusQueryError):
            visa_module.query_waveform_settings(USB_RESOURCE, **kwargs)
    assert session.writes == []
    assert "SYSTem:ERRor?" not in session.queries
    assert session.close_calls == 1


@pytest.mark.parametrize(("operation", "replies"), [
    (visa_module.query_waveform_settings, {
        **STATUS_RESPONSES,
        "SOURce1:VOLTage:HIGH?": "0.05",
        "SOURce1:VOLTage:LOW?": "-0.05",
        "SOURce1:PHASe?": "0",
        "UNIT:ANGLe?": "DEG",
    }),
    (visa_module.query_output_settings, {
        **STATUS_RESPONSES,
        "OUTPut1:POLarity?": "NORM",
        "SOURce1:VOLTage:LIMit:LOW?": "-1",
        "SOURce1:VOLTage:LIMit:HIGH?": "1",
        "SOURce1:VOLTage:LIMit:STATe?": "0",
        "SOURce1:VOLTage:RANGe:AUTO?": "1",
    }),
    (visa_module.query_sync_settings, {
        "OUTPut:SYNC:SOURce?": "CH1",
        "OUTPut:SYNC?": "0",
        "OUTPut1:SYNC:MODE?": "NORM",
        "OUTPut1:SYNC:POLarity?": "NORM",
    }),
])
def test_settings_readback_is_admitted_and_read_only_in_product_live(operation, replies):
    session = FakeSession(responses_by_command=replies)
    result = operation(
        USB_RESOURCE, resource_manager_factory=RecordingFactory(FakeManager(session))
    )
    assert result.identity.model == "33521B"
    assert session.writes == []
    assert "SYSTem:ERRor?" not in session.queries


@pytest.mark.parametrize("count_reply,expected", [
    ("9.9E37", "infinite"), ("INFinity", "infinite"), ("3", 3), ("-1", None),
    ("1.0000000000000001", None), ("+1.0E+0", 1),
])
def test_independent_burst_readback_infinite_and_negative_radians(count_reply, expected):
    replies = {
        f"SOURce1:{key}:STATe?": "1" if key == "BURSt" else "0"
        for key in ("AM", "FM", "PM", "FSKey", "BPSK", "PWM", "SUM", "BURSt")
    }
    replies.update({
        "SOURce1:FREQuency:MODE?": "CW",
        "SOURce1:BURSt:MODE?": "TRIG",
        "UNIT:ANGLe?": "RAD",
        "SOURce1:BURSt:PHASe?": "-1.5707963267948966",
        "SOURce1:BURSt:NCYCles?": count_reply,
        "TRIGger1:SOURce?": "BUS",
        "TRIGger1:DELay?": "0",
    })
    session = FakeSession(responses_by_command=replies)
    manager = FakeManager(session)
    if expected is None:
        with pytest.raises(StatusQueryError):
            visa_module.query_advanced_mode(USB_RESOURCE, resource_manager_factory=RecordingFactory(manager))
    else:
        result = visa_module.query_advanced_mode(USB_RESOURCE, resource_manager_factory=RecordingFactory(manager))
        assert result.settings["count"] == expected
        assert result.settings["phase_deg"] == pytest.approx(-90)
    assert session.writes == []
    assert session.close_calls == manager.close_calls == 1


def test_noise_gated_burst_does_not_read_ineffective_phase():
    replies = {
        f"SOURce1:{key}:STATe?": "1" if key == "BURSt" else "0"
        for key in ("AM", "FM", "PM", "FSKey", "BPSK", "PWM", "SUM", "BURSt")
    }
    replies.update({
        "SOURce1:FREQuency:MODE?": "CW",
        "SOURce1:BURSt:MODE?": "GAT",
        "SOURce1:FUNCtion?": "NOIS",
        "SOURce1:BURSt:GATE:POLarity?": "NORM",
    })
    session = FakeSession(responses_by_command=replies)
    result = visa_module.query_advanced_mode(
        USB_RESOURCE, resource_manager_factory=RecordingFactory(FakeManager(session))
    )
    assert result.settings == {"burst_mode": "gated", "gate_polarity": "normal"}
    assert "SOURce1:BURSt:PHASe?" not in session.queries
    assert "UNIT:ANGLe?" not in session.queries
    assert session.writes == []


@pytest.mark.parametrize("operation,command", [
    (visa_module.query_output_settings, "OUTPut1?"),
    (visa_module.query_sync_settings, "OUTPut:SYNC:SOURce?"),
])
def test_settings_readback_timeout_preserves_state(operation, command):
    session = FakeSession(query_errors_by_command={command: TimeoutError()})
    manager = FakeManager(session)
    with pytest.raises(StatusQueryError):
        operation(USB_RESOURCE, support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
                  expected_model_id="keysight-33521b", resource_manager_factory=RecordingFactory(manager))
    assert session.writes == []
    assert "SYSTem:ERRor?" not in session.queries
    assert session.close_calls == manager.close_calls == 1


@pytest.mark.parametrize("kwargs,error", [
    ({"channel": 2, "expected_model_id": "keysight-33521b"}, WaveformParameterError),
    ({"expected_model_id": "keysight-33512b"}, UnsupportedInstrumentError),
])
def test_settings_readback_rejects_channel_or_model_before_settings_queries(kwargs, error):
    session = FakeSession()
    manager = FakeManager(session)
    with pytest.raises(error):
        visa_module.query_waveform_settings(
            USB_RESOURCE, support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
            resource_manager_factory=RecordingFactory(manager), **kwargs,
        )
    assert session.queries == [IDN_QUERY]
    assert session.writes == []
    assert session.close_calls == manager.close_calls == 1


def test_sync_readback_cleanup_failure_leaves_queue_and_output_untouched():
    queued = ['-222,"Data out of range"']
    session = FakeErrorQueueSession(
        queued, close_error=RuntimeError("close failed"),
        responses_by_command={
            "OUTPut:SYNC:SOURce?": "CH1",
            "OUTPut:SYNC?": "1",
            "OUTPut1:SYNC:MODE?": "CARR",
            "OUTPut1:SYNC:POLarity?": "NORM",
        },
    )
    manager = FakeManager(session)
    with pytest.raises(VisaCleanupError):
        visa_module.query_sync_settings(
            USB_RESOURCE, support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
            expected_model_id="keysight-33521b", resource_manager_factory=RecordingFactory(manager),
        )
    assert session.writes == []
    assert session.error_queue_responses == queued
    assert session.close_calls == manager.close_calls == 1


@pytest.mark.parametrize("low,high,valid", [("-1", "1", True), ("1", "-1", False), ("0", "0.0005", False)])
def test_independent_output_readback_validates_retained_limit_pair(low, high, valid):
    replies = {
        **STATUS_RESPONSES,
        "OUTPut1:POLarity?": "NORM",
        "SOURce1:VOLTage:LIMit:LOW?": low,
        "SOURce1:VOLTage:LIMit:HIGH?": high,
        "SOURce1:VOLTage:LIMit:STATe?": "0",
        "SOURce1:VOLTage:RANGe:AUTO?": "1",
    }
    session = FakeSession(responses_by_command=replies)
    manager = FakeManager(session)
    kwargs = {
        "support_policy_mode": SUPPORT_POLICY_MODE_VALIDATION,
        "resource_manager_factory": RecordingFactory(manager),
    }
    if valid:
        result = visa_module.query_output_settings(USB_RESOURCE, **kwargs)
        assert result.settings["voltage_limits_enabled"] is False
        assert result.settings["voltage_limit_low"] == -1
        assert result.settings["voltage_limit_high"] == 1
    else:
        with pytest.raises(StatusQueryError):
            visa_module.query_output_settings(USB_RESOURCE, **kwargs)
    assert session.writes == []
    assert "SYSTem:ERRor?" not in session.queries
    assert session.close_calls == manager.close_calls == 1


@pytest.mark.parametrize("depth,valid", [("120", True), ("-1", False), ("9.9e37", False)])
def test_independent_advanced_prbs_and_am_readable_only_values(depth, valid):
    replies = {
        f"SOURce1:{key}:STATe?": "1" if key == "AM" else "0"
        for key in ("AM", "FM", "PM", "FSKey", "BPSK", "PWM", "SUM", "BURSt")
    }
    replies.update({
        "SOURce1:FREQuency:MODE?": "CW",
        "SOURce1:AM:SOURce?": "INT",
        "SOURce1:AM:INTernal:FUNCtion?": "PRBS",
        "SOURce1:AM:INTernal:FREQuency?": "1234",
        "SOURce1:AM:DEPTh?": depth,
        "SOURce1:AM:DSSC?": "0",
    })
    session = FakeSession(responses_by_command=replies)
    manager = FakeManager(session)
    kwargs = {"resource_manager_factory": RecordingFactory(manager)}
    if valid:
        result = visa_module.query_advanced_mode(USB_RESOURCE, **kwargs)
        assert result.settings["internal_function"] == "prbs"
        assert result.settings["internal_frequency_hz"] == 1234
        assert "shape" not in result.settings
        assert result.settings["depth_percent"] == 120
    else:
        with pytest.raises(StatusQueryError):
            visa_module.query_advanced_mode(USB_RESOURCE, **kwargs)
    assert session.writes == []
    assert "SYSTem:ERRor?" not in session.queries
    assert session.close_calls == manager.close_calls == 1
