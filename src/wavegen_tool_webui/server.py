"""Loopback HTTP and server-sent events for the browser adapter."""

from __future__ import annotations

import argparse
import asyncio
import hmac
import json
import secrets
from contextlib import asynccontextmanager
from dataclasses import replace
from importlib.metadata import version
from pathlib import Path
from typing import Annotated, Literal

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from wavegen_tool_core.basic_workflows import WaveformSequenceEntryError
from wavegen_tool_core.capabilities import capabilities_for_model_id
from wavegen_tool_core.errors import WaveformParameterError, WavegenError
from wavegen_tool_webui.arbitrary_files import FileInputError, InputFiles
from wavegen_tool_webui.icons import icon_path
from wavegen_tool_webui.workflows import (
    MAX_WORKFLOW_JSON_BYTES, import_document, prepare_workflow, review_workflow, safe_workflow_result,
)
from wavegen_tool_webui.settings import prepare_arguments
from wavegen_tool_webui.device import (
    Backend, ChannelSettings, Device, ErrorSettings, Mode, OutputSettings,
    Selection, SineSettings, models, public_error_reason,
)
from wavegen_tool_webui.jobs import EVENT_NAMES, TERMINAL, Job, Jobs, Rejected

HOST = "127.0.0.1"
PORT = 8030
STATIC = Path(__file__).with_name("static")


class RevisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    revision: int = Field(ge=0)


class ContextRequest(RevisionRequest):
    mode: Mode
    resource: str = Field(max_length=1024)
    backend: Backend
    expected_model: str | None = Field(max_length=100)
    planning_model: str = Field(max_length=100)


class AuthorizationRequest(RevisionRequest):
    authorized: bool


class DiscardFileRequest(RevisionRequest):
    channel: int = Field(ge=1)
    file_token: str = Field(max_length=100)


class SineRequest(BaseModel):
    model_config = RevisionRequest.model_config
    frequency_hz: float
    amplitude_vpp: float
    offset_v: float = 0
    phase_deg: float = 0
    load: float | Literal["high-z"] = 50.0
    channel: int = Field(default=1, ge=1)


class ConfigureRequest(RevisionRequest):
    action: Literal[
        "configure-sine", "configure-square", "configure-ramp", "configure-triangle",
        "configure-pulse", "configure-dc", "configure-noise", "configure-prbs",
        "configure-sine-sweep", "configure-square-sweep", "configure-ramp-sweep",
        "configure-triangle-sweep", "configure-sine-list-sweep", "configure-square-list-sweep",
        "configure-ramp-list-sweep", "configure-triangle-list-sweep",
        "configure-output", "configure-sync", "sync-output",
        "readback-waveform", "readback-output", "readback-sync", "read-settings",
        "phase-sync", "configure-frequency-coupling", "update-coupled-frequency",
        "configure-voltage-coupling", "update-coupled-voltage", "configure-tracking",
        "configure-tracked-waveform", "configure-combine",
        "upload-arbitrary", "configure-arbitrary", "list-arbitrary-memory",
        "clear-arbitrary-memory", "configure-arbitrary-sequence",
    ]
    arguments: dict


class WorkflowRequest(RevisionRequest):
    action: Literal[
        "apply-quick-output-preset", "run-timed-output", "run-output-cycle",
        "run-amplitude-ramp", "run-frequency-step", "run-waveform-sequence", "run-software-sequence",
    ]
    arguments: dict


class WorkflowImportRequest(RevisionRequest):
    action: Literal["run-timed-output", "run-waveform-sequence", "run-software-sequence"]
    channel: int = Field(ge=1)
    text: str = Field(max_length=MAX_WORKFLOW_JSON_BYTES)


class ReadRequest(RevisionRequest):
    action: Literal["scan", "identify", "system-information-snapshot", "read-status", "trigger", "dual-channel-status"]


class ChannelRequest(BaseModel):
    model_config = RevisionRequest.model_config
    channel: int = Field(ge=1)


class SelectedReadRequest(RevisionRequest):
    action: Literal["status", "readback-advanced"]
    arguments: ChannelRequest


class OutputArguments(ChannelRequest):
    channel: Annotated[int, Field(ge=1)] | Literal["all"]
    enabled: bool
    confirm_output: bool = False


class OutputRequest(RevisionRequest):
    action: Literal["output"]
    arguments: OutputArguments


class ErrorArguments(BaseModel):
    model_config = RevisionRequest.model_config
    max_reads: int = Field(default=20, ge=1, le=100)


class DiagnosticsRequest(RevisionRequest):
    action: Literal["read-errors"]
    arguments: ErrorArguments = Field(default_factory=ErrorArguments)


JobRequest = Annotated[
    ConfigureRequest | ReadRequest | SelectedReadRequest | OutputRequest | DiagnosticsRequest | WorkflowRequest,
    Field(discriminator="action"),
]


def error(code: str, status: int, reason: str | None = None, details: dict | None = None) -> JSONResponse:
    return JSONResponse({"error": {"code": code, **({"reason": reason} if reason else {}),
                                   **({"details": details} if details else {})}},
                        status_code=status)


async def stream(job: Job):
    while True:
        snapshot, updated = job.snapshot(), job.updated
        status = snapshot["status"]
        name = EVENT_NAMES.get(status, status)
        yield f"id: {snapshot['revision']}\nevent: {name}\ndata: {json.dumps(snapshot)}\n\n"
        if status in TERMINAL:
            return
        while not updated.is_set():
            try:
                await asyncio.wait_for(updated.wait(), 15)
            except asyncio.TimeoutError:
                yield ": keep-alive\n\n"


def create_app(*, port: int = PORT, live_factory=None) -> FastAPI:
    authorities = {f"{HOST}:{port}"}
    # HTTP clients omit the default port. Both spellings denote the same
    # exact IPv4 loopback authority; do not accept other host aliases.
    if port == 80:
        authorities.add(HOST)
    allowed_origins = {f"http://{authority}" for authority in authorities}
    session_cookie = f"wavegen_session_{port}"
    session_token = secrets.token_urlsafe(32).encode()
    host_id = secrets.token_hex(16)
    files = InputFiles()
    jobs = Jobs(Device(live_factory), files)
    mutation_epoch = 0
    application_version = version("wavegen-tool")

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        try:
            yield
        finally:
            try:
                await jobs.close()
            finally:
                await files.wait_reviews()
                files.close()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.jobs = jobs
    app.state.files = files
    app.state.host_id = host_id
    app.state.application_version = application_version

    def fence_shutdown(closing: bool) -> None:
        # Called only on the owning ASGI loop by the private Host. Fence
        # delayed mutations at both transitions, without changing selection.
        nonlocal mutation_epoch
        if jobs.closing != closing:
            mutation_epoch += 1
        if closing:
            jobs.begin_shutdown()
        else:
            jobs.closing = False

    app.state.fence_shutdown = fence_shutdown

    @app.middleware("http")
    async def local_session(request: Request, call_next):
        hosts = request.headers.getlist("host")
        if len(hosts) != 1 or hosts[0] not in authorities:
            return error("invalid_host", 400)
        origins = request.headers.getlist("origin")
        fetch_site = request.headers.get("sec-fetch-site")
        if len(origins) > 1 or (origins and origins[0] not in allowed_origins):
            return error("invalid_origin", 403)
        if fetch_site not in {None, "same-origin", "none"}:
            return error("invalid_origin", 403)
        if request.url.path.startswith("/api/"):
            supplied = request.cookies.get(session_cookie, "").encode()
            if not hmac.compare_digest(supplied, session_token):
                return error("invalid_session", 403)
            if request.method == "POST" and not origins:
                return error("invalid_origin", 403)
            generations = request.headers.getlist("x-wavegen-host")
            if (generations or request.method == "POST") and generations != [host_id]:
                return error("stale_host", 409)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
        )
        return response

    @app.exception_handler(Rejected)
    async def rejected(_request: Request, exc: Rejected):
        return error(exc.code, exc.status, exc.reason, exc.details)

    @app.exception_handler(FileInputError)
    async def file_error(_request: Request, exc: FileInputError):
        return error(str(exc), 400)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, _exc: RequestValidationError):
        return error("invalid_request", 422)

    def request_epoch(request: Request) -> int:
        values = request.headers.getlist("x-wavegen-mutation-epoch")
        if (len(values) != 1 or not values[0].isascii()
                or not values[0].isdecimal() or len(values[0]) > 20):
            raise Rejected("invalid_request", 422)
        return int(values[0])

    def check_epoch(request: Request) -> None:
        if request_epoch(request) != mutation_epoch:
            raise Rejected("stale_mutation")

    def current_context() -> dict:
        context = jobs.context
        selection = context.selection
        return {
            "host_id": host_id,
            "mutation_epoch": mutation_epoch,
            "mode": selection.mode,
            "resource": selection.resource,
            "backend": selection.backend,
            "expected_model": selection.expected_model,
            "planning_model": selection.planning_model,
            "detected_model": context.detected_model,
            "authorized": context.authorized,
            "revision": context.revision,
            "readback": jobs.readback,
            "latest_results": jobs.latest_results(),
            "active_job": jobs.active.snapshot() if jobs.active else None,
            "availability": jobs.availability,
            "file_generation": files.generation,
        }

    @app.get("/")
    async def index():
        response = FileResponse(STATIC / "index.html")
        response.set_cookie(
            session_cookie, session_token.decode(), httponly=True, samesite="strict"
        )
        return response

    @app.get("/api/health")
    async def health():
        return {
            "application": "wavegen-tool-webui",
            "host_id": host_id,
            "mutation_epoch": mutation_epoch,
            "version": application_version,
            "status": jobs.availability,
        }

    @app.get("/api/models")
    async def model_list():
        return models()

    @app.get("/api/context")
    async def get_context():
        return current_context()

    @app.post("/api/context")
    async def set_context(data: ContextRequest, request: Request):
        check_epoch(request)
        for model in (data.planning_model, data.expected_model):
            if model is not None and capabilities_for_model_id(model) is None:
                raise Rejected("unknown_model", 400)
        jobs.select(
            Selection(
                data.mode,
                data.resource.strip(),
                data.backend,
                data.expected_model,
                data.planning_model,
            ),
            data.revision,
        )
        try:
            files.discard_old(jobs.context.revision)
        except FileInputError:
            # Selection already committed; return its authoritative snapshot,
            # not an admission rejection or an ambiguous mutation response.
            return {**current_context(), "warning": {"code": "file_cleanup_error"}}
        return current_context()

    @app.post("/api/authorization")
    async def set_authorization(data: AuthorizationRequest, request: Request):
        check_epoch(request)
        jobs.authorize(data.authorized, data.revision)
        return current_context()

    @app.post("/api/reconcile")
    async def reconcile(request: Request):
        # Fence late admissions without cancelling an already admitted job.
        # Repeating the same old epoch is harmless if the reply was lost.
        nonlocal mutation_epoch
        epoch = request_epoch(request)
        if epoch > mutation_epoch:
            raise Rejected("stale_mutation")
        if epoch == mutation_epoch:
            mutation_epoch += 1
        return {"host_id": host_id, "mutation_epoch": mutation_epoch}

    def recent_jobs() -> list[dict]:
        return [job.snapshot() for job in reversed(jobs.recent.values())]

    @app.get("/api/observation")
    async def observation():
        # All state is owned by the ASGI loop; capture it without yielding.
        # No instrument calls or transient discovery resource names here.
        return {
            "context": current_context(),
            "jobs": recent_jobs(),
            "scan_job_id": jobs.scan_job_id if jobs.scan_job_id in jobs.recent else None,
        }

    @app.get("/api/jobs")
    async def job_history():
        return recent_jobs()

    @app.post("/api/arbitrary/files/{kind}/{channel}")
    async def receive_file(kind: Literal["csv", "sequence", "workflow-csv"], channel: int,
                           revision: int, request: Request, receipt: str | None = None):
        def effective_model() -> str:
            selection = jobs.context.selection
            model = (
                jobs.context.detected_model if selection.mode == "live"
                else selection.planning_model
            )
            if model is None:
                raise Rejected("identify_required")
            return model

        def check_current():
            check_epoch(request)
            jobs.check_available(revision)
            caps = capabilities_for_model_id(effective_model())
            if caps is None or not 1 <= channel <= caps.channel_count:
                raise Rejected("unsupported_channel", 400)
            if caps.max_arbitrary_sample_rate_hz is None:
                raise Rejected("operation_not_admitted", 400, reason="arbitrary_unsupported")

        try:
            return await files.receive(
                request.stream(), revision=revision, channel=channel,
                check_current=check_current, model=effective_model(),
                sequence=kind == "sequence", workflow=kind == "workflow-csv", receipt=receipt,
            )
        except WavegenError as exc:
            return error(exc.code, 422, public_error_reason(exc))

    @app.post("/api/arbitrary/discard")
    async def discard_file(data: DiscardFileRequest, request: Request):
        check_epoch(request)
        jobs.check_available(data.revision)
        files.release(data.file_token, data.revision, data.channel)
        return {"host_id": host_id, "revision": jobs.context.revision,
                "mutation_epoch": mutation_epoch}

    def workflow_error_details(action: str, exc: Exception) -> dict:
        if isinstance(exc, WaveformSequenceEntryError):
            return {"failed_step": {"step": exc.waveform_index}}
        details = safe_workflow_result(getattr(exc, "details", {}))
        failed = details.get("failed_step", {})
        index = failed.get("step")
        if type(index) is int and index > 0:
            if action == "run-waveform-sequence":
                failed["step"] = (index - 1) // 4 + 1
            elif action == "run-timed-output":
                failed["step"] = 1
        return details

    def workflow_arguments(data: WorkflowRequest, request: Request):
        check_epoch(request)
        jobs.check_available(data.revision)
        selection = jobs.context.selection
        model = jobs.context.detected_model if selection.mode == "live" else selection.planning_model
        if model is None:
            raise Rejected("identify_required")
        try:
            return prepare_workflow(data.action, data.arguments, model=model, mode=selection.mode,
                                    revision=data.revision, files=files)
        except (WavegenError, ValueError, OverflowError, TypeError, KeyError, RecursionError) as exc:
            code = exc.code if isinstance(exc, WavegenError) else "invalid_request"
            cause = getattr(exc, "cause", exc)
            reason = public_error_reason(cause) if isinstance(cause, WavegenError) else None
            details = workflow_error_details(data.action, exc)
            raise Rejected(code, 422, reason=reason, details=details) from exc

    @app.post("/api/workflows/import")
    async def load_workflow(data: WorkflowImportRequest, request: Request):
        check_epoch(request)
        jobs.check_available(data.revision)
        try:
            selection = jobs.context.selection
            model = jobs.context.detected_model if selection.mode == "live" else selection.planning_model
            if model is None:
                raise Rejected("identify_required")
            if len(data.text.encode("utf-8")) > MAX_WORKFLOW_JSON_BYTES:
                raise Rejected("invalid_request", 422)
            document, mismatch = import_document(data.action, data.text, data.channel, model, selection.mode)
        except WavegenError as exc:
            cause = getattr(exc, "cause", exc)
            failed = getattr(exc, "details", {}).get("failed_step", {})
            index = failed.get("step")
            # Only publish the document position and a known diagnostic code,
            # never caller-provided action identifiers or raw exception text.
            details = None
            if isinstance(exc, WaveformSequenceEntryError):
                details = {"failed_step": {"step": exc.waveform_index}}
            elif type(index) is int and index > 0:
                if data.action == "run-waveform-sequence":
                    index = (index - 1) // 4 + 1
                elif data.action == "run-timed-output":
                    index = 1
                details = {"failed_step": {"step": index}}
            raise Rejected("invalid_request", 422, reason=public_error_reason(cause), details=details) from exc
        except (ValueError, OverflowError, TypeError, KeyError, RecursionError) as exc:
            raise Rejected("invalid_request", 422) from exc
        return {"host_id": host_id, "revision": data.revision, "mutation_epoch": mutation_epoch,
                "document": document, **({"warning": "workflow_context_mismatch"} if mismatch else {})}

    @app.post("/api/workflows/review")
    async def review(data: WorkflowRequest, request: Request):
        arguments = workflow_arguments(data, request)
        selection = jobs.context.selection
        model = jobs.context.detected_model if selection.mode == "live" else selection.planning_model
        def check_review_current():
            check_epoch(request)
            jobs.check_available(data.revision)
            # Discard can revoke a binding without changing context or epoch.
            # Review owns no file token and never transfers file ownership.
            for item in arguments.staged:
                files.resolve(item.token, data.revision, item.channel, workflow=True)

        try:
            result = await files.review(review_workflow, data.action, arguments, model, selection.mode,
                                        paths=arguments.file_paths)
        except WavegenError as exc:
            # A delayed refusal belongs to the same generation as a successful plan.
            check_review_current()
            return error(exc.code, 422, public_error_reason(getattr(exc, "cause", exc)),
                         workflow_error_details(data.action, exc))
        check_review_current()
        return {"host_id": host_id, "revision": data.revision, "mutation_epoch": mutation_epoch,
                "review": result}

    @app.post("/api/jobs", status_code=202)
    async def submit(data: JobRequest, request: Request):
        check_epoch(request)
        arguments = None
        staged = None
        if isinstance(data, WorkflowRequest):
            arguments = workflow_arguments(data, request)
        elif isinstance(data, ConfigureRequest):
            try:
                if (data.action == "configure-sine"
                        and data.arguments.keys() <= SineRequest.model_fields.keys()):
                    arguments = SineSettings(**SineRequest.model_validate(data.arguments).model_dump())
                elif data.action == "upload-arbitrary":
                    jobs.check_available(data.revision)
                    raw = data.arguments
                    if set(raw) != {"channel", "name", "file_token"} or type(raw["channel"]) is not int:
                        raise Rejected("invalid_request", 422)
                    staged = files.resolve(raw["file_token"], data.revision, raw["channel"])
                    arguments = replace(prepare_arguments(data.action, {
                        "channel": raw["channel"], "name": raw["name"], "path": str(staged.path),
                    }), inspection=staged.inspection)
                else:
                    arguments = prepare_arguments(data.action, data.arguments)
            except (WaveformParameterError, ValueError, OverflowError) as exc:
                raise Rejected("invalid_request", 422) from exc
        elif isinstance(data, SelectedReadRequest):
            arguments = ChannelSettings(**data.arguments.model_dump())
        elif isinstance(data, OutputRequest):
            if data.arguments.channel == "all":
                try:
                    arguments = prepare_arguments("output", data.arguments.model_dump())
                except (WaveformParameterError, ValueError, OverflowError) as exc:
                    raise Rejected("invalid_request", 422) from exc
            else:
                arguments = OutputSettings(**data.arguments.model_dump())
        elif isinstance(data, DiagnosticsRequest):
            arguments = ErrorSettings(**data.arguments.model_dump())
        job = jobs.submit(data.action, data.revision, arguments)
        if staged is not None:
            files.take(staged)
        if isinstance(data, WorkflowRequest):
            for item in arguments.staged:
                files.take(item)
        return job.snapshot()

    @app.get("/api/jobs/{job_id}")
    async def get_job(job_id: str):
        job = jobs.get(job_id)
        detail = {**job.snapshot(), "result": job.result, "error": job.error}
        if (job.job_id == jobs.scan_job_id and jobs.scan_resources is not None
                and job.context.revision == jobs.context.revision):
            detail["scan_resources"] = jobs.scan_resources
        return detail

    @app.post("/api/jobs/{job_id}/cancel", status_code=202)
    async def cancel(job_id: str, request: Request):
        check_epoch(request)
        job = jobs.get(job_id)
        jobs.cancel(job)
        return job.snapshot()

    @app.get("/api/events")
    async def events(job_id: str, host: str):
        if host != host_id:
            raise Rejected("stale_host")
        return StreamingResponse(stream(jobs.get(job_id)), media_type="text/event-stream")

    @app.api_route("/static/wavegen-icon.ico", methods=["GET", "HEAD"], include_in_schema=False)
    @app.api_route("/static/wavegen-icon.png", methods=["GET", "HEAD"], include_in_schema=False)
    async def application_icon(request: Request):
        file = icon_path(Path(request.url.path).name)
        if not file.is_file():
            raise HTTPException(status_code=404)
        return FileResponse(file)

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


class ForegroundServer(uvicorn.Server):
    """Stop admission and request cooperative cancellation before draining SSE."""

    def __init__(self, app: FastAPI, *, port: int):
        super().__init__(uvicorn.Config(
            app, host=HOST, port=port, proxy_headers=False, access_log=False,
        ))
        self.jobs = app.state.jobs

    async def shutdown(self, sockets=None):
        self.jobs.begin_shutdown()
        await super().shutdown(sockets=sockets)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the local Wavegen WebUI.")
    parser.add_argument("--version", action="version", version=version("wavegen-tool"))
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    ForegroundServer(create_app(port=args.port), port=args.port).run()


if __name__ == "__main__":
    main()
