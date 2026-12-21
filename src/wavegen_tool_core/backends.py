"""VISA backend normalization owned by Core."""

from __future__ import annotations

from dataclasses import dataclass

from wavegen_tool_core.errors import UnsupportedBackendError, UnsupportedConnectionScopeError
from wavegen_tool_core.identity import (
    SUPPORT_POLICY_MODE_VALIDATION,
    product_live_model_supported,
)
from wavegen_tool_core.transport import TCPIP_TRANSPORT, USB_TRANSPORT


SYSTEM_BACKEND = "system"
PYVISA_PY_BACKEND = "@py"
PYVISA_BT_BACKEND = "@bt"

# Model/backend combinations withheld from Product Live. Contributor
# Validation may still use them; no backend fallback is ever attempted.
_PRODUCT_LIVE_RESTRICTED_MODEL_BACKENDS = frozenset(
    {("keysight-33512b", PYVISA_PY_BACKEND)}
)


@dataclass(frozen=True)
class VisaBackend:
    """Normalized backend metadata and the value passed to PyVISA."""

    name: str
    internal_name: str
    pyvisa_library: str


def normalize_backend(value: str | None) -> VisaBackend:
    """Resolve the supported backend scopes without fallback."""

    if value is None or (isinstance(value, str) and not value.strip()):
        return VisaBackend(SYSTEM_BACKEND, "system_visa", "@ivi")
    if not isinstance(value, str):
        raise UnsupportedBackendError("VISA backend must be text.")

    normalized = value.strip()
    if normalized.casefold() == SYSTEM_BACKEND:
        return VisaBackend(SYSTEM_BACKEND, "system_visa", "@ivi")
    if normalized == PYVISA_PY_BACKEND:
        return VisaBackend(PYVISA_PY_BACKEND, "pyvisa_py", PYVISA_PY_BACKEND)
    if normalized == PYVISA_BT_BACKEND:
        return VisaBackend(PYVISA_BT_BACKEND, "pyvisa_bt", PYVISA_BT_BACKEND)
    raise UnsupportedBackendError(
        f"Unsupported VISA backend {value!r}; choose 'system', '@py', or '@bt'."
    )


def validate_backend_transport(backend: VisaBackend, transport: str) -> None:
    """Allow only the backend and transport combinations in the identify scope."""

    if backend.name == SYSTEM_BACKEND and transport in {USB_TRANSPORT, TCPIP_TRANSPORT}:
        return
    if backend.name == PYVISA_PY_BACKEND and transport == TCPIP_TRANSPORT:
        return
    if backend.name == PYVISA_PY_BACKEND and transport == USB_TRANSPORT:
        raise UnsupportedConnectionScopeError(
            "The '@py' backend does not currently support USB resources. "
            "USB resources are supported with the 'system' backend; "
            "'@py' currently accepts TCPIP/LAN resources only.",
            backend=backend.name,
            transport=transport,
        )
    if backend.name == PYVISA_BT_BACKEND:
        raise UnsupportedConnectionScopeError(
            "The '@bt' backend is recognized as 'pyvisa_bt', but currently has no "
            "Product-open live connection scope.",
            backend=backend.name,
            transport=transport,
        )
    raise UnsupportedConnectionScopeError(
        f"Unsupported VISA connection scope {backend.name!r} + {transport!r}.",
        backend=backend.name,
        transport=transport,
    )


def product_live_model_backend_supported(
    model_id: str, backend: VisaBackend | str | None
) -> bool:
    """Report whether a model/backend combination is admitted for Product Live.

    This is a planning/display query only; live admission is decided from the
    detected instrument identity by ``validate_product_live_model_backend``.
    Transport scope remains governed by ``validate_backend_transport``.
    """

    selection = backend if isinstance(backend, VisaBackend) else normalize_backend(backend)
    return (
        product_live_model_supported(model_id)
        and selection.name in {SYSTEM_BACKEND, PYVISA_PY_BACKEND}
        and (model_id, selection.name) not in _PRODUCT_LIVE_RESTRICTED_MODEL_BACKENDS
    )


def validate_product_live_model_backend(
    backend: VisaBackend,
    model_id: str,
    *,
    support_policy_mode: str,
) -> None:
    """Reject a detected model/backend combination withheld from Product Live.

    Contributor Validation is admitted so the combination can still be
    diagnosed; every other mode fails closed. The backend is never switched.
    """

    if support_policy_mode == SUPPORT_POLICY_MODE_VALIDATION:
        return
    if (model_id, backend.name) in _PRODUCT_LIVE_RESTRICTED_MODEL_BACKENDS:
        raise UnsupportedConnectionScopeError(
            "Keysight 33512B with the '@py' backend is not supported for "
            "Product Live; use the 'system' backend for Product Live. "
            "Contributor Validation may still use '@py'. "
            "No backend fallback was attempted.",
            backend=backend.name,
        )
