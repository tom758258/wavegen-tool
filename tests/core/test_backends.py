import pytest

from wavegen_tool_core.backends import (
    normalize_backend,
    product_live_model_backend_supported,
    validate_backend_transport,
    validate_product_live_model_backend,
)
from wavegen_tool_core.identity import (
    SUPPORT_POLICY_MODE_PRODUCT,
    SUPPORT_POLICY_MODE_VALIDATION,
)
from wavegen_tool_core.errors import UnsupportedBackendError, UnsupportedConnectionScopeError


@pytest.mark.parametrize("value", [None, "", "   "])
def test_default_backend_resolves_to_system_visa(value):
    backend = normalize_backend(value)

    assert backend.name == "system"
    assert backend.internal_name == "system_visa"
    assert backend.pyvisa_library == "@ivi"


def test_explicit_system_backend():
    backend = normalize_backend("system")

    assert backend.name == "system"
    assert backend.pyvisa_library == "@ivi"


def test_explicit_pyvisa_py_backend():
    backend = normalize_backend("@py")

    assert backend.name == "@py"
    assert backend.internal_name == "pyvisa_py"
    assert backend.pyvisa_library == "@py"


def test_explicit_pyvisa_bt_backend():
    backend = normalize_backend("@bt")

    assert backend.name == "@bt"
    assert backend.internal_name == "pyvisa_bt"
    assert backend.pyvisa_library == "@bt"


@pytest.mark.parametrize("value", ["py", "@ivi", "default", object()])
def test_unsupported_backend_is_rejected(value):
    with pytest.raises(UnsupportedBackendError) as error:
        normalize_backend(value)
    if isinstance(value, str):
        assert "choose 'system', '@py', or '@bt'." in str(error.value)
    else:
        assert "VISA backend must be text." in str(error.value)


@pytest.mark.parametrize(
    ("backend_name", "transport"),
    [
        ("system", "usb"),
        ("system", "tcpip"),
        ("@py", "tcpip"),
    ],
)
def test_supported_backend_transport_combinations_are_accepted(backend_name, transport):
    validate_backend_transport(normalize_backend(backend_name), transport)


def test_pyvisa_py_usb_combination_is_rejected_with_clear_guidance():
    with pytest.raises(UnsupportedConnectionScopeError) as error:
        validate_backend_transport(normalize_backend("@py"), "usb")

    assert error.value.backend == "@py"
    assert error.value.transport == "usb"
    message = str(error.value)
    assert "USB resources are supported with the 'system' backend" in message
    assert "'@py' currently accepts TCPIP/LAN resources only" in message


@pytest.mark.parametrize("transport", ["usb", "tcpip"])
def test_pyvisa_bt_live_scope_is_rejected_for_admitted_transports(transport):
    with pytest.raises(UnsupportedConnectionScopeError) as error:
        validate_backend_transport(normalize_backend("@bt"), transport)

    assert error.value.backend == "@bt"
    assert error.value.transport == transport
    message = str(error.value)
    assert "The '@bt' backend is recognized as 'pyvisa_bt'" in message
    assert "no Product-open live connection scope" in message


@pytest.mark.parametrize(
    ("model_id", "backend_name", "supported"),
    [
        ("keysight-33510b", "system", True),
        ("keysight-33510b", "@py", True),
        ("keysight-33512b", "system", True),
        ("keysight-33512b", "@py", False),
        ("keysight-33521b", "system", True),
        ("keysight-33521b", "@py", True),
        ("keysight-33512b", "@bt", False),
        ("keysight-33522b", "system", False),
        ("unknown-model", "@py", False),
    ],
)
def test_product_live_model_backend_supported_matrix(model_id, backend_name, supported):
    assert product_live_model_backend_supported(model_id, backend_name) is supported
    assert (
        product_live_model_backend_supported(model_id, normalize_backend(backend_name))
        is supported
    )


def test_validate_product_live_model_backend_modes():
    backend = normalize_backend("@py")
    validate_product_live_model_backend(
        backend, "keysight-33512b", support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION
    )
    validate_product_live_model_backend(
        normalize_backend("system"),
        "keysight-33512b",
        support_policy_mode=SUPPORT_POLICY_MODE_PRODUCT,
    )
    for mode in (SUPPORT_POLICY_MODE_PRODUCT, "unexpected-mode"):
        with pytest.raises(UnsupportedConnectionScopeError, match="33512B") as error:
            validate_product_live_model_backend(
                backend, "keysight-33512b", support_policy_mode=mode
            )
        assert error.value.backend == "@py"
        assert "No backend fallback was attempted" in str(error.value)
