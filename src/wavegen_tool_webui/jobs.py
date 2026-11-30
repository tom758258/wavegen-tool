"""Single foreground slot and bounded browser job snapshots."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from threading import Event
from uuid import uuid4

from wavegen_tool_core.errors import WavegenError
from wavegen_tool_webui.device import (
    Action,
    Context,
    Device,
    Outcome,
    Selection,
    SineSettings,
    public_error,
)

TERMINAL = frozenset({"finished", "failed", "cancelled"})
EVENT_NAMES = {"queued": "accepted", "running": "started"}
IDENTITY_ERRORS = frozenset({"unsupported_instrument", "malformed_idn", "idn_query_error"})


class Rejected(Exception):
    def __init__(self, code: str, status: int = 409):
        self.code = code
        self.status = status
        super().__init__(code)


@dataclass
class Job:
    action: Action
    context: Context
    sine: SineSettings | None
    sequence: int = 0
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    completed_at: str | None = None
    job_id: str = field(default_factory=lambda: uuid4().hex)
    status: str = "queued"
    revision: int = 1
    updated: asyncio.Event = field(default_factory=asyncio.Event)
    stop: Event = field(default_factory=Event)
    result: dict | None = None
    error: dict | None = None

    @property
    def cancellable(self) -> bool:
        return self.status == "queued" or (
            self.status == "running" and self.action == "read-status"
        )

    def snapshot(self) -> dict:
        selection = self.context.selection
        model_id = (self.context.detected_model if selection.mode == "live"
                    else selection.planning_model)
        if self.action == "scan":
            model_id = None
        elif self.action == "identify":
            model_id = (self.result or {}).get("model_id")
        return {
            "job_id": self.job_id,
            "sequence": self.sequence,
            "created_at": self.created_at,
            "completed_at": self.completed_at,
            "model_id": model_id,
            "channel": self.sine.channel if self.sine else None,
            "action": self.action,
            "mode": self.context.selection.mode,
            "context_revision": self.context.revision,
            "status": self.status,
            "revision": self.revision,
            "cancellable": self.cancellable,
        }

    def publish(self, status: str) -> None:
        self.status = status
        if status in TERMINAL:
            self.completed_at = datetime.now(timezone.utc).isoformat()
        self.revision += 1
        previous = self.updated
        self.updated = asyncio.Event()
        previous.set()


class Jobs:
    """State changes stay on the ASGI loop. Core operations run off the loop."""

    def __init__(self, device: Device):
        self.device = device
        self.context = Context()
        self.readback: dict = {}
        self.recent: dict[str, Job] = {}
        self.active: Job | None = None
        self.task: asyncio.Task | None = None
        self.closing = False
        self.sequence = 0
        self.scan_job_id: str | None = None
        self.scan_resources: list[dict] | None = None

    @property
    def availability(self) -> str:
        if self.closing or (self.active and self.active.status == "cancel_requested"):
            return "stopping"
        return "busy" if self.active else "ready"

    def check_available(self, revision: int) -> None:
        status = self.availability
        if status != "ready":
            raise Rejected(status)
        if revision != self.context.revision:
            raise Rejected("stale_context")

    def clear_scan(self) -> None:
        self.scan_job_id = None
        self.scan_resources = None

    def select(self, selection: Selection, revision: int) -> None:
        self.check_available(revision)
        chosen = self.context.select(selection)
        if chosen != self.context:
            self.context = chosen
            self.readback = {}
            self.clear_scan()

    def authorize(self, authorized: bool, revision: int) -> None:
        self.check_available(revision)
        current = self.context
        if current.selection.mode != "live" or not current.selection.resource:
            raise Rejected("live_resource_required", 400)
        self.context = replace(
            current,
            authorized=authorized,
            needs_reauthorization=not authorized and current.needs_reauthorization,
            revision=current.revision + 1,
        )
        self.clear_scan()

    def submit(self, action: Action, revision: int, sine: SineSettings | None) -> Job:
        self.check_available(revision)
        context = self.context
        selection = context.selection
        if action in {"scan", "identify"} and selection.mode != "live":
            raise Rejected("live_mode_required", 400)
        if action == "read-status" and selection.mode == "dry-run":
            raise Rejected("readback_unavailable", 400)
        if selection.mode == "live" and action != "scan":
            if not selection.resource:
                raise Rejected("live_resource_required", 400)
            if action == "configure-sine" and not context.authorized:
                raise Rejected("live_write_not_authorized", 403)
            if action != "identify" and not context.detected_model:
                raise Rejected("identify_required", 409)

        self.sequence += 1
        job = Job(action, context, sine, sequence=self.sequence)
        if action == "scan":
            self.clear_scan()
            self.scan_job_id = job.job_id
        self.recent[job.job_id] = job
        if len(self.recent) > 32:
            del self.recent[next(iter(self.recent))]
        self.active = job
        self.task = asyncio.create_task(self.run(job))
        return job

    def get(self, job_id: str) -> Job:
        job = self.recent.get(job_id)
        if job is None:
            raise Rejected("job_not_found", 404)
        return job

    def cancel(self, job: Job) -> None:
        if not job.cancellable:
            raise Rejected("job_not_cancellable")
        job.stop.set()
        job.publish("cancel_requested")

    async def run(self, job: Job) -> None:
        if job.stop.is_set():
            outcome = Outcome(cancelled=True)
        else:
            job.publish("running")
            try:
                outcome = await asyncio.to_thread(
                    self.device.execute, job.action, job.context, job.sine, job.stop
                )
            except WavegenError as exc:
                outcome = Outcome(error=public_error(
                    exc, channel=job.sine.channel if job.sine else None,
                ))
            except Exception:
                outcome = Outcome(error={"code": "internal_error"})

        self.update_readback(job, outcome)
        if self.context.revision != job.context.revision:
            self.clear_scan()
        if job.job_id == self.scan_job_id and not outcome.error:
            self.scan_resources = outcome.scan_resources
        job.result, job.error = outcome.result, outcome.error
        if outcome.cancelled and not outcome.error:
            job.publish("cancelled")
        elif outcome.error:
            job.publish("failed")
        else:
            job.publish("finished")
        self.active = None

    def update_readback(self, job: Job, outcome: Outcome) -> None:
        readback = outcome.readback or {}
        if job.context.selection.mode == "live":
            errors = [outcome.error or {}, *(entry.get("error", {}) for entry in readback.values())]
            lost_identity = any(error.get("code") in IDENTITY_ERRORS for error in errors)
            if lost_identity:
                self.context = self.context.identify(None)
                self.readback = {}
                return
            if job.action == "identify" and not outcome.cancelled:
                self.context = self.context.identify(outcome.detected_model)
                self.readback = {}
        if job.action == "configure-sine" and outcome.error:
            if job.context.selection.mode != "dry-run":
                for source, entry in self.readback.items():
                    if source.startswith(f"{job.sine.channel}:"):
                        self.readback[source] = {**entry, "state": "stale"}
        for source, entry in readback.items():
            entry = {**entry, "context_revision": self.context.revision}
            if entry["state"] == "available":
                entry["last_success_revision"] = self.context.revision
            previous = self.readback.get(source, {})
            if entry["state"] == "error" and "data" in previous:
                entry = {**previous, **entry, "state": "stale"}
            self.readback[source] = entry

    def begin_shutdown(self) -> None:
        self.closing = True
        if self.active and self.active.cancellable:
            self.cancel(self.active)

    async def close(self) -> None:
        self.begin_shutdown()
        if self.task:
            await asyncio.shield(self.task)
