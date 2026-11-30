"""Translate foreground WebUI requests to public Core operations."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from threading import Event
from typing import Literal

from wavegen_tool_core import (
    CANONICAL_MODEL_ID,
    Simulated33521BState,
    configure_sine,
    dry_run_sine,
    identify_instrument,
    list_resources,
    query_advanced_mode,
    query_status,
)
from wavegen_tool_core.action_arguments import settings_capability_metadata
from wavegen_tool_core.capabilities import capabilities_for_model_id
from wavegen_tool_core.errors import WavegenError
from wavegen_tool_core.identity import (
    model_info_for_model_id,
    product_live_model_supported,
    registered_model_ids,
)
from wavegen_tool_core.simulator import SimulatedResourceManagerFactory

Mode = Literal["live", "simulate", "dry-run"]
Backend = Literal["system", "@py"]
Action = Literal["scan", "identify", "read-status", "configure-sine"]


@dataclass(frozen=True)
class Selection:
    mode: Mode = "live"
    resource: str = ""
    backend: Backend = "system"
    expected_model: str | None = None
    planning_model: str = CANONICAL_MODEL_ID


@dataclass(frozen=True)
class Context:
    selection: Selection = Selection()
    revision: int = 0
    detected_model: str | None = None
    authorized: bool = False
    needs_reauthorization: bool = False

    def select(self, selection: Selection) -> Context:
        # Disabled controls cannot create a new authorization context.
        previous = self.selection
        if selection.mode == "live":
            selection = replace(selection, planning_model=previous.planning_model)
        else:
            selection = replace(
                selection, resource=previous.resource, backend=previous.backend,
                expected_model=previous.expected_model,
            )
        if selection == previous:
            return self
        backend_changed = selection.backend != self.selection.backend
        locked = self.needs_reauthorization or backend_changed
        return Context(
            selection=selection,
            revision=self.revision + 1,
            authorized=selection.mode == "live" and bool(selection.resource) and not locked,
            needs_reauthorization=locked,
        )

    def identify(self, model: str | None) -> Context:
        if model == self.detected_model:
            return self
        return replace(
            self,
            revision=self.revision + 1,
            detected_model=model,
            authorized=bool(model) and not self.needs_reauthorization,
        )


@dataclass(frozen=True)
class SineSettings:
    frequency_hz: float
    amplitude_vpp: float
    offset_v: float = 0
    phase_deg: float = 0
    load: float | Literal["high-z"] = 50
    channel: int = 1


@dataclass
class Outcome:
    result: dict | None = None
    error: dict | None = None
    readback: dict | None = None
    detected_model: str | None = None
    cancelled: bool = False
    scan_resources: list[dict] | None = None


def models() -> list[dict]:
    return [
        {
            **asdict(model_info_for_model_id(model_id)),
            "capabilities": asdict(capabilities_for_model_id(model_id)),
            "settings_metadata": settings_capability_metadata(model_id),
            "product_live": product_live_model_supported(model_id),
        }
        for model_id in registered_model_ids()
    ]


def public_error(
    exc: WavegenError, *, channel: int | None = None, stage: str = "operation"
) -> dict:
    # Preserve only safe structured evidence, not raw exception or identity text.
    return {
        "code": exc.code,
        "cleanup_failed": bool(exc.cleanup_errors) or exc.code == "visa_cleanup_error",
        "stage": stage,
        "channel": channel,
        "output_state": exc.output_state if exc.output_state in ("on", "off", "unknown") else None,
    }


def public_result(value) -> dict:
    return {
        key: field for key, field in asdict(value).items() if key not in {"resource", "identity"}
    }


def read_status(connection: dict, model: str, stop: Event | None = None) -> tuple[dict, bool]:
    capabilities = capabilities_for_model_id(model)
    sources = {}
    for channel in range(1, capabilities.channel_count + 1):
        for name, query in (("basic", query_status), ("advanced", query_advanced_mode)):
            if stop is not None and stop.is_set():
                return sources, True
            stamp = datetime.now(timezone.utc).isoformat()
            try:
                status = query(channel=channel, **connection)
            except WavegenError as exc:
                entry = {
                    "state": "error",
                    "error": public_error(exc, channel=channel, stage="readback"),
                }
            else:
                entry = {
                    "state": "available",
                    "data": public_result(status),
                    "last_success_at": datetime.now(timezone.utc).isoformat(),
                }
            sources[f"{channel}:{name}"] = {**entry, "attempted_at": stamp}
    return sources, False


def refresh_details(sources: dict, *, cancelled: bool = False) -> dict:
    return {
        "complete": not cancelled and bool(sources),
        "ok": not cancelled and bool(sources) and all(
            entry["state"] == "available" for entry in sources.values()
        ),
        "sources": sources,
    }


def readback_cleanup_error(sources: dict) -> dict | None:
    return next(
        (entry["error"] for entry in sources.values() if entry.get("error", {}).get("cleanup_failed")),
        None,
    )


class Device:
    """Own simulator factories for the lifetime of this host."""

    def __init__(self, live_factory=None):
        self.live_factory = live_factory
        self.simulators: dict[str, SimulatedResourceManagerFactory] = {}

    def connection(self, context: Context) -> dict:
        selection = context.selection
        if selection.mode == "live":
            return {
                "resource": selection.resource,
                "backend": selection.backend,
                "expected_model_id": context.detected_model or selection.expected_model,
                "resource_manager_factory": self.live_factory,
            }
        model = selection.planning_model
        if model not in self.simulators:
            self.simulators[model] = SimulatedResourceManagerFactory(
                Simulated33521BState(model_id=model)
            )
        factory = self.simulators[model]
        return {
            "resource": factory.resource_name,
            "expected_model_id": model,
            "resource_manager_factory": factory,
        }

    def execute(
        self, action: Action, context: Context, sine: SineSettings | None, stop: Event
    ) -> Outcome:
        selection = context.selection
        if action == "scan":
            result = list_resources(
                selection.backend, live_only=True, resource_manager_factory=self.live_factory
            )
            return Outcome(
                result={"resource_count": len(result.resources)},
                scan_resources=[asdict(entry) for entry in result.resources],
            )

        if action == "identify":
            connection = self.connection(context)
            connection["expected_model_id"] = selection.expected_model
            result = identify_instrument(**connection)
            model = result.identity.canonical_model_id
            connection["expected_model_id"] = model
            readback, _ = read_status(connection, model)
            return Outcome(
                result={"model_id": model, "refresh": refresh_details(readback)},
                readback=readback,
                detected_model=model,
                error=readback_cleanup_error(readback),
            )

        if selection.mode == "dry-run":
            planned = dry_run_sine(selection.planning_model, **asdict(sine))
            return Outcome(result=public_result(planned))

        connection = self.connection(context)
        model = connection["expected_model_id"]
        if action == "read-status":
            readback, cancelled = read_status(connection, model, stop)
            result = refresh_details(readback, cancelled=cancelled)
            errors = [entry["error"] for entry in readback.values() if entry["state"] == "error"]
            cleanup_error = readback_cleanup_error(readback)
            failed = errors and len(errors) == len(readback)
            return Outcome(
                result=result,
                error=cleanup_error or ({"code": "readback_failed"} if failed else None),
                readback=readback,
                cancelled=cancelled,
            )

        configured = configure_sine(**connection, **asdict(sine))
        readback, _ = read_status(connection, model)
        return Outcome(
            result={
                **public_result(configured),
                "executed": True,
                "refresh": refresh_details(readback),
            },
            readback=readback,
            error=readback_cleanup_error(readback),
        )
