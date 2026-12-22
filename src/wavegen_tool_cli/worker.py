"""Local Wavegen Worker runtime and loopback control plane."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, is_dataclass
from wavegen_tool_core.dual_channel import is_dual_action, run_dual_channel
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import sys
import threading
import time
import traceback
import uuid

from wavegen_tool_cli._stdio import diagnostic, discard_failed_buffer, write_event
from wavegen_tool_core import (
    SYSTEM_BACKEND,
    OutputConfig,
    SyncConfig,
    configure_output,
    configure_sync,
    configure_ramp_list_sweep,
    configure_sine_list_sweep,
    configure_square_list_sweep,
    configure_triangle_list_sweep,
    dry_run_output,
    dry_run_sync,
    dry_run_ramp_list_sweep,
    dry_run_sine_list_sweep,
    dry_run_square_list_sweep,
    dry_run_triangle_list_sweep,
    send_bus_trigger,
    Simulated33521BState,
    WavegenError,
    classify_transport,
    configure_dc,
    configure_noise,
    configure_prbs,
    configure_pulse,
    configure_ramp,
    configure_ramp_sweep,
    configure_sine,
    configure_sine_sweep,
    configure_square,
    configure_square_sweep,
    configure_triangle,
    configure_triangle_sweep,
    dry_run_dc,
    dry_run_noise,
    dry_run_prbs,
    dry_run_pulse,
    dry_run_ramp,
    dry_run_ramp_sweep,
    dry_run_sine,
    dry_run_sine_sweep,
    dry_run_square,
    dry_run_square_sweep,
    dry_run_triangle,
    dry_run_triangle_sweep,
    identify_instrument,
    normalize_backend,
    query_advanced_mode,
    query_waveform_settings,
    query_output_settings,
    query_sync_settings,
    query_status,
    read_error_queue,
    set_output,
    set_sync_output,
    validate_backend_transport,
)
from wavegen_tool_core.arbitrary import ARBITRARY_COMMANDS, run_arbitrary
from wavegen_tool_core.basic_workflows import BASIC_WORKFLOW_COMMANDS, run_basic_workflow
from wavegen_tool_core.software_sequence import (
    SOFTWARE_SEQUENCE_ACTION,
    SoftwareSequenceCancelled,
    SoftwareSequenceError,
    parse_software_sequence_json,
    run_software_sequence,
)
from wavegen_tool_core.identity import SUPPORT_POLICY_MODE_PRODUCT
from wavegen_tool_core.simulator import SimulatedResourceManagerFactory
from wavegen_tool_core.transport import normalize_resource
from wavegen_tool_cli.worker_protocol import (
    CANCELLABLE_COMMANDS,
    WORKER_SCHEMA_VERSION,
    WORKER_SERVICE_NAME,
    common_error,
    worker_features,
)
from wavegen_tool_cli.worker_commands import (
    SUPPORTED_WORKER_COMMANDS,
    configuration_options,
    ValidatedWorkerCommand,
    WorkerRequestValidationError,
    validate_worker_command_request,
)

__all__ = [
    "JobRecord",
    "WorkerConfig",
    "WorkerRuntime",
    "run_worker",
    "validate_worker_startup",
]


@dataclass(frozen=True)
class WorkerConfig:
    """Purely validated startup configuration."""

    mode: str
    resource: str | None
    backend: str
    control_port: int
    allow_output_writes: bool


@dataclass
class JobRecord:
    """The small in-memory record retained for one accepted job."""

    worker_job_id: str
    job_id: str | None
    command: str
    arguments: dict[str, object]
    context: dict[str, object]
    state: str
    accepted_at: str
    started_at: str | None = None
    finished_at: str | None = None
    result: object = None
    error: dict[str, object] | None = None
    cancel_event: threading.Event | None = None


def validate_worker_startup(
    *,
    mode: str,
    resource: str | None,
    backend: str,
    control_port: int,
    allow_output_writes: bool,
) -> WorkerConfig:
    """Validate startup options without creating a VISA or simulator session."""

    if type(control_port) is not int or not 0 <= control_port <= 65535:
        raise ValueError("control port must be an integer between 0 and 65535.")
    if type(allow_output_writes) is not bool:
        raise ValueError("allow_output_writes must be a boolean.")
    if mode not in {"live", "simulate"}:
        raise ValueError("worker mode must be live or simulate.")

    backend_selection = normalize_backend(backend)
    if mode == "simulate":
        if resource is not None:
            raise ValueError("--resource cannot be used with --mode simulate.")
        if backend_selection.name != SYSTEM_BACKEND:
            raise ValueError("--mode simulate requires the system backend.")
        return WorkerConfig(
            mode=mode,
            resource=None,
            backend=backend_selection.name,
            control_port=control_port,
            allow_output_writes=allow_output_writes,
        )

    if resource is None or not isinstance(resource, str) or not resource.strip():
        raise ValueError("the following arguments are required: --resource")
    normalized_resource = normalize_resource(resource)
    transport = classify_transport(normalized_resource)
    validate_backend_transport(backend_selection, transport)
    return WorkerConfig(
        mode=mode,
        resource=normalized_resource,
        backend=backend_selection.name,
        control_port=control_port,
        allow_output_writes=allow_output_writes,
    )


class WorkerRuntime:
    """One local Worker service with a single cooperative command runner."""

    def __init__(self, config: WorkerConfig) -> None:
        self.config = config
        self.run_id = str(uuid.uuid4())
        self._condition = threading.Condition(threading.RLock())
        self._event_lock = threading.Lock()
        self._stdout_failed = False
        self._server: _WorkerHTTPServer | None = None
        self._server_thread: threading.Thread | None = None
        self._runner_thread: threading.Thread | None = None
        self._server_started = threading.Event()
        self._runner_done = threading.Event()
        self._service_status = "ready"
        self._active_job: JobRecord | None = None
        self._last_job: JobRecord | None = None
        self._fatal_error: dict[str, object] | None = None
        self._stop_requested = False
        self._stop_ack_pending = False
        self._accepted_jobs = 0
        self._succeeded_jobs = 0
        self._failed_jobs = 0
        self._cancelled_jobs = 0
        self._summary_emitted = False
        self._exit_code = 0
        self._simulator_state: Simulated33521BState | None = None

    @property
    def control_port(self) -> int:
        server = self._server
        if server is None:
            return self.config.control_port
        return int(server.server_address[1])

    @property
    def simulator_state(self) -> Simulated33521BState | None:
        return self._simulator_state

    @property
    def exit_code(self) -> int:
        return self._exit_code

    def start(self) -> None:
        """Bind the loopback server and emit ready after serving starts."""
        try:
            self._server = _WorkerHTTPServer(
                ("127.0.0.1", self.config.control_port), self
            )
            self._server_thread = threading.Thread(
                target=self._serve,
                name="wavegen-worker-http",
                daemon=True,
            )
            self._runner_thread = threading.Thread(
                target=self._run_commands,
                name="wavegen-worker-runner",
                daemon=True,
            )
            self._server_thread.start()
            if not self._server_started.wait(timeout=2.0):
                raise RuntimeError("Worker HTTP server did not start.")
            self._wait_until_serving()
            if not self._emit_event(
                "ready",
                control_port=self.control_port,
                command_url=self.command_url,
                status_url=self.status_url,
                stop_url=self.stop_url,
                cancel_url=self.cancel_url,
                features=worker_features(),
            ):
                raise OSError("Cannot report Worker readiness.")
            self._runner_thread.start()
        except Exception:
            server = self._server
            if server is not None:
                if self._server_started.is_set():
                    server.shutdown()
                if self._server_thread is not None:
                    self._server_thread.join(timeout=1.0)
                server.server_close()
            raise

    @property
    def command_url(self) -> str:
        return f"http://127.0.0.1:{self.control_port}/command"

    @property
    def status_url(self) -> str:
        return f"http://127.0.0.1:{self.control_port}/status"

    @property
    def stop_url(self) -> str:
        return f"http://127.0.0.1:{self.control_port}/stop"

    @property
    def cancel_url(self) -> str:
        return f"http://127.0.0.1:{self.control_port}/cancel"

    def wait(self, timeout: float | None = None) -> bool:
        """Wait for cooperative shutdown and close the listening socket."""

        deadline = None
        if timeout is not None:
            deadline = time.monotonic() + timeout
        for thread in (self._runner_thread, self._server_thread):
            if thread is None:
                continue
            remaining = (
                None if deadline is None else max(0.0, deadline - time.monotonic())
            )
            thread.join(remaining)
        done = self._runner_done.is_set() and (
            self._server_thread is None or not self._server_thread.is_alive()
        )
        if done and self._server is not None:
            self._server.server_close()
        if done:
            self._emit_summary()
        return done

    def request_stop(self, acknowledge: Callable[[], None] | None = None) -> None:
        """Request a cooperative stop and send any HTTP acknowledgment before shutdown."""

        with self._condition:
            first_request = not self._stop_requested
            if first_request:
                self._stop_requested = True
                self._service_status = "stopping"
                self._stop_ack_pending = True
        try:
            if first_request and not self._emit_event("stop_requested"):
                if acknowledge is not None:
                    raise OSError("Cannot report Worker stop.")
                return
            if acknowledge is not None:
                acknowledge()
        finally:
            if first_request:
                with self._condition:
                    self._stop_ack_pending = False
                    self._condition.notify_all()

    def admit(
        self, command: ValidatedWorkerCommand
    ) -> tuple[str, JobRecord | None]:
        """Reserve the one active slot after admission validation."""

        with self._condition:
            if self._stop_requested or self._service_status in {"stopping", "error"}:
                return "stopping", None
            if self._active_job is not None:
                return "busy", None
            simulator_state = self._simulator_state
            if command.context["mode"] == "simulate":
                planning_model_id = str(command.context["planning_model_id"])
                if (
                    simulator_state is not None
                    and simulator_state.model_id != planning_model_id
                ):
                    return "simulator_model_mismatch", None
                if simulator_state is None:
                    simulator_state = Simulated33521BState(
                        model_id=planning_model_id
                    )
            job = JobRecord(
                worker_job_id=str(uuid.uuid4()),
                job_id=command.job_id,
                command=command.command,
                arguments=dict(command.arguments),
                context=dict(command.context),
                state="queued",
                accepted_at=_timestamp(),
                cancel_event=threading.Event() if command.command in CANCELLABLE_COMMANDS else None,
            )
            # Publish under the admission lock before exposing work to the runner.
            if not self._emit_event(
                "job_accepted",
                worker_job_id=job.worker_job_id,
                job_id=job.job_id,
                command=job.command,
            ):
                raise OSError("Cannot report job acceptance.")
            if command.context["mode"] == "simulate":
                self._simulator_state = simulator_state
            self._active_job = job
            self._service_status = "busy"
            self._accepted_jobs += 1
            self._condition.notify_all()
        return "accepted", job

    def request_cancel(self, worker_job_id: str) -> bool:
        """Signal the specified active job if it can stop cooperatively."""
        with self._condition:
            job = self._active_job
            if job is None or job.worker_job_id != worker_job_id or job.cancel_event is None:
                return False
            job.cancel_event.set()
            return True

    def status_payload(self) -> dict[str, object]:
        with self._condition:
            return {
                "schema_version": WORKER_SCHEMA_VERSION,
                "service": WORKER_SERVICE_NAME,
                "run_id": self.run_id,
                "status": self._service_status,
                "worker_state": (
                    "failed" if self._fatal_error is not None
                    else "stopping" if self._stop_requested else "running"
                ),
                "features": worker_features(),
                "active_job": _job_payload(self._active_job),
                "last_job": _job_payload(self._last_job),
                "fatal_error": self._fatal_error,
                "command_url": self.command_url,
                "status_url": self.status_url,
                "stop_url": self.stop_url,
                "cancel_url": self.cancel_url,
                "timestamp_utc": _timestamp(),
            }

    def fail_startup(self, exc: BaseException) -> None:
        """Record a bind/startup failure before the HTTP server is available."""

        self._set_fatal(exc, emit_summary=False)
        self._emit_summary()

    def _serve(self) -> None:
        server = self._server
        if server is None:
            return
        self._server_started.set()
        try:
            server.serve_forever(poll_interval=0.05)
        except Exception as exc:  # pragma: no cover - server lifecycle failure
            self._set_fatal(exc)

    def _wait_until_serving(self) -> None:
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            connection = HTTPConnection(
                "127.0.0.1", self.control_port, timeout=0.2
            )
            try:
                connection.request("GET", "/status")
                response = connection.getresponse()
                response.read()
                if response.status == 200:
                    return
            except OSError:
                pass
            finally:
                connection.close()
            time.sleep(0.01)
        raise RuntimeError("Worker HTTP server did not accept status requests.")

    def _run_commands(self) -> None:
        try:
            while True:
                with self._condition:
                    while self._active_job is None and (
                        not self._stop_requested or self._stop_ack_pending
                    ):
                        self._condition.wait()
                    if self._active_job is None:
                        break
                    job = self._active_job
                    job.state = "running"
                    job.started_at = _timestamp()
                if not self._emit_event(
                    "job_started",
                    worker_job_id=job.worker_job_id,
                    job_id=job.job_id,
                    command=job.command,
                ):
                    self._finish_job(job, result=None, error=self._fatal_error)
                    break
                try:
                    result = self._execute_command(job)
                except WavegenError as exc:
                    domain_error = _wavegen_error_payload(exc)
                    cancelled = isinstance(exc, SoftwareSequenceError) and isinstance(
                        exc.cause, SoftwareSequenceCancelled
                    )
                    cleanup_failed = cancelled and bool(
                        exc.cleanup_errors or (exc.details.get("cleanup") or {}).get("errors")
                    )
                    error = common_error(
                        "execution",
                        "visa_cleanup_error" if cleanup_failed else exc.code,
                        "Output cleanup failed after cancellation." if cleanup_failed
                        else str(exc) or "Wavegen command failed.",
                        details={"domain_error": domain_error},
                    )
                    self._finish_job(job, result=None, error=error, cancelled=cancelled and not cleanup_failed)
                except Exception:
                    diagnostic(traceback.format_exc())
                    error = common_error(
                        "worker", "internal_error", "unexpected internal failure."
                    )
                    self._finish_job(job, result=None, error=error)
                else:
                    serialized = _json_safe(result)
                    if (
                        job.arguments.get("verify_readback") is True
                        and job.context["mode"] != "dry_run"
                        and isinstance(serialized, dict)
                    ):
                        serialized["readback_verified"] = True
                    self._finish_job(job, result=serialized, error=None)
                self._emit_event("job_finished", **_job_payload(job))
        except Exception as exc:  # pragma: no cover - runner lifecycle failure
            self._set_fatal(exc)
        finally:
            self._runner_done.set()
            self._shutdown_server()

    def _finish_job(
        self,
        job: JobRecord,
        *,
        result: object,
        error: dict[str, object] | None,
        cancelled: bool = False,
    ) -> None:
        with self._condition:
            job.state = "cancelled" if cancelled else ("failed" if error is not None else "succeeded")
            job.finished_at = _timestamp()
            job.result = result
            job.error = error
            self._last_job = job
            self._active_job = None
            if cancelled:
                self._cancelled_jobs += 1
            elif error is None:
                self._succeeded_jobs += 1
            else:
                self._failed_jobs += 1
            if self._fatal_error is None:
                self._service_status = "stopping" if self._stop_requested else "ready"
            self._condition.notify_all()

    def _execute_command(self, job: JobRecord) -> object:
        arguments = job.arguments
        context_mode = str(job.context["mode"])
        if context_mode == "dry_run":
            if job.command == SOFTWARE_SEQUENCE_ACTION:
                return run_software_sequence(
                    arguments["document"], model=job.context["planning_model_id"],
                    cancel_event=job.cancel_event,
                )
            if job.command in BASIC_WORKFLOW_COMMANDS:
                return run_basic_workflow(
                    job.command, {key: value for key, value in arguments.items() if key != "confirm_output"},
                    model=job.context["planning_model_id"], cancel_event=job.cancel_event,
                )
            return self._execute_dry_run(job.command, arguments, job.context)

        simulator_state = self._simulator_state
        if self.config.mode == "simulate":
            if simulator_state is None:  # pragma: no cover - admission invariant
                raise RuntimeError("Simulator state is not bound.")
            resource = simulator_state.resource_name
        else:
            resource = self.config.resource
        core_kwargs = self._factory_kwargs()
        core_kwargs["support_policy_mode"] = SUPPORT_POLICY_MODE_PRODUCT
        expected_model_id = job.context.get("expected_model_id")
        if isinstance(expected_model_id, str):
            core_kwargs["expected_model_id"] = expected_model_id
        backend = self.config.backend
        if is_dual_action(job.command, arguments):
            return run_dual_channel(job.command, arguments, resource=resource, backend=backend, **core_kwargs)
        if job.command == SOFTWARE_SEQUENCE_ACTION:
            return run_software_sequence(
                arguments["document"], resource=resource, backend=backend,
                cancel_event=job.cancel_event, **core_kwargs,
            )
        if job.command in BASIC_WORKFLOW_COMMANDS:
            return run_basic_workflow(
                job.command, {key: value for key, value in arguments.items() if key != "confirm_output"},
                resource=resource, backend=backend, cancel_event=job.cancel_event, **core_kwargs,
            )
        if job.command in ARBITRARY_COMMANDS:
            return run_arbitrary(
                job.command, arguments, resource=resource, backend=backend, **core_kwargs
            )
        if job.command == "trigger":
            return send_bus_trigger(resource, backend, **core_kwargs)
        if job.command == "configure-sync":
            return configure_sync(resource, SyncConfig(**arguments), backend, **core_kwargs)
        if job.command == "sync-output":
            return set_sync_output(resource, arguments["state"], backend, **core_kwargs)
        if job.command == "configure-output":
            config = OutputConfig(**{key: value for key, value in arguments.items() if key != "channel"})
            return configure_output(resource, config, backend, channel=arguments["channel"], **core_kwargs)
        list_operation = {
            "configure-sine-list-sweep": configure_sine_list_sweep,
            "configure-square-list-sweep": configure_square_list_sweep,
            "configure-ramp-list-sweep": configure_ramp_list_sweep,
            "configure-triangle-list-sweep": configure_triangle_list_sweep,
        }.get(job.command)
        if list_operation is not None:
            return list_operation(resource, backend=backend, **arguments, **core_kwargs)
        core_kwargs.update(configuration_options(job.command, arguments, readback=True))
        if job.command == "identify":
            return identify_instrument(resource, backend, **core_kwargs)
        if job.command == "status":
            return query_status(
                resource,
                backend,
                channel=arguments["channel"],
                **core_kwargs,
            )
        if job.command == "readback-advanced":
            return query_advanced_mode(
                resource, backend, channel=arguments["channel"], **core_kwargs
            )
        if job.command == "readback-waveform":
            return query_waveform_settings(resource, backend, channel=arguments["channel"], **core_kwargs)
        if job.command == "readback-output":
            return query_output_settings(resource, backend, channel=arguments["channel"], **core_kwargs)
        if job.command == "readback-sync":
            return query_sync_settings(resource, backend, **core_kwargs)
        if job.command == "read-errors":
            return read_error_queue(
                resource,
                backend,
                max_reads=arguments["max_reads"],
                **core_kwargs,
            )
        if job.command == "configure-sine":
            return configure_sine(
                resource,
                arguments["frequency_hz"],
                arguments["amplitude_vpp"],
                arguments["offset_v"],
                arguments["load"],
                backend,
                arguments["phase_deg"],
                channel=arguments["channel"],
                **core_kwargs,
            )
        if job.command == "configure-sine-sweep":
            return configure_sine_sweep(
                resource,
                arguments["start_frequency_hz"],
                arguments["stop_frequency_hz"],
                arguments["spacing"],
                arguments["sweep_time_s"],
                arguments["amplitude_vpp"],
                arguments["offset_v"],
                arguments["hold_time_s"],
                arguments["return_time_s"],
                arguments["load"],
                backend,
                arguments["phase_deg"],
                channel=arguments["channel"],
                **core_kwargs,
            )
        if job.command == "configure-square-sweep":
            return configure_square_sweep(
                resource,
                arguments["start_frequency_hz"],
                arguments["stop_frequency_hz"],
                arguments["spacing"],
                arguments["sweep_time_s"],
                arguments["amplitude_vpp"],
                arguments["offset_v"],
                arguments["hold_time_s"],
                arguments["return_time_s"],
                arguments["load"],
                backend,
                arguments["phase_deg"],
                duty_cycle_percent=arguments["duty_cycle_percent"],
                channel=arguments["channel"],
                **core_kwargs,
            )
        if job.command == "configure-ramp-sweep":
            return configure_ramp_sweep(
                resource,
                arguments["start_frequency_hz"],
                arguments["stop_frequency_hz"],
                arguments["spacing"],
                arguments["sweep_time_s"],
                arguments["amplitude_vpp"],
                arguments["offset_v"],
                arguments["hold_time_s"],
                arguments["return_time_s"],
                arguments["load"],
                backend,
                arguments["phase_deg"],
                symmetry_percent=arguments["symmetry_percent"],
                channel=arguments["channel"],
                **core_kwargs,
            )
        if job.command == "configure-triangle-sweep":
            return configure_triangle_sweep(
                resource,
                arguments["start_frequency_hz"],
                arguments["stop_frequency_hz"],
                arguments["spacing"],
                arguments["sweep_time_s"],
                arguments["amplitude_vpp"],
                arguments["offset_v"],
                arguments["hold_time_s"],
                arguments["return_time_s"],
                arguments["load"],
                backend,
                arguments["phase_deg"],
                channel=arguments["channel"],
                **core_kwargs,
            )
        if job.command == "configure-square":
            return configure_square(
                resource,
                arguments["frequency_hz"],
                arguments["amplitude_vpp"],
                arguments["offset_v"],
                arguments["duty_cycle_percent"],
                arguments["load"],
                backend,
                arguments["phase_deg"],
                channel=arguments["channel"],
                **core_kwargs,
            )
        if job.command == "configure-ramp":
            return configure_ramp(
                resource,
                arguments["frequency_hz"],
                arguments["amplitude_vpp"],
                arguments["offset_v"],
                arguments["symmetry_percent"],
                arguments["load"],
                backend,
                arguments["phase_deg"],
                channel=arguments["channel"],
                **core_kwargs,
            )
        if job.command == "configure-triangle":
            return configure_triangle(
                resource,
                arguments["frequency_hz"],
                arguments["amplitude_vpp"],
                arguments["offset_v"],
                arguments["load"],
                backend,
                arguments["phase_deg"],
                channel=arguments["channel"],
                **core_kwargs,
            )
        if job.command == "configure-pulse":
            return configure_pulse(
                resource,
                arguments["frequency_hz"],
                arguments["amplitude_vpp"],
                arguments["pulse_width_s"],
                arguments["offset_v"],
                arguments.get("edge_time_s"),
                arguments["load"],
                backend,
                arguments["phase_deg"],
                arguments.get("leading_edge_s"),
                arguments.get("trailing_edge_s"),
                channel=arguments["channel"],
                **core_kwargs,
            )
        if job.command == "configure-dc":
            return configure_dc(
                resource,
                arguments["voltage_v"],
                arguments["load"],
                backend,
                channel=arguments["channel"],
                **core_kwargs,
            )
        if job.command == "configure-noise":
            return configure_noise(
                resource,
                arguments["amplitude_vpp"],
                arguments["bandwidth_hz"],
                arguments["offset_v"],
                arguments["load"],
                backend,
                channel=arguments["channel"],
                **core_kwargs,
            )
        if job.command == "configure-prbs":
            return configure_prbs(
                resource,
                arguments["bit_rate_bps"],
                arguments["amplitude_vpp"],
                arguments["pattern"],
                arguments["offset_v"],
                arguments["edge_time_s"],
                arguments["load"],
                backend,
                channel=arguments["channel"],
                **core_kwargs,
            )
        if job.command == "output":
            return set_output(
                resource,
                "on" if arguments["enabled"] else "off",
                backend,
                channel=arguments["channel"],
                **core_kwargs,
            )
        raise RuntimeError(f"Unsupported admitted command: {job.command}.")

    def _execute_dry_run(
        self,
        command: str,
        arguments: dict[str, object],
        context: dict[str, object],
    ) -> object:
        model = context["planning_model_id"]
        if is_dual_action(command, arguments):
            return run_dual_channel(command, arguments, model=model)
        if command in ARBITRARY_COMMANDS:
            return run_arbitrary(command, arguments, model=model)
        if command == "configure-sync":
            return dry_run_sync(model, SyncConfig(**arguments))
        if command == "configure-output":
            config = OutputConfig(**{key: value for key, value in arguments.items() if key != "channel"})
            return dry_run_output(model, config, channel=arguments["channel"])
        list_operation = {
            "configure-sine-list-sweep": dry_run_sine_list_sweep,
            "configure-square-list-sweep": dry_run_square_list_sweep,
            "configure-ramp-list-sweep": dry_run_ramp_list_sweep,
            "configure-triangle-list-sweep": dry_run_triangle_list_sweep,
        }.get(command)
        if list_operation is not None:
            values = {key: value for key, value in arguments.items() if key != "verify_readback"}
            return list_operation(model, **values)
        options = configuration_options(command, arguments)
        if command == "configure-sine":
            return dry_run_sine(
                model,
                arguments["frequency_hz"],
                arguments["amplitude_vpp"],
                arguments["offset_v"],
                arguments["load"],
                arguments["phase_deg"],
                channel=arguments["channel"],
                **options,
            )
        if command == "configure-sine-sweep":
            return dry_run_sine_sweep(
                model,
                arguments["start_frequency_hz"],
                arguments["stop_frequency_hz"],
                arguments["spacing"],
                arguments["sweep_time_s"],
                arguments["amplitude_vpp"],
                arguments["offset_v"],
                arguments["hold_time_s"],
                arguments["return_time_s"],
                arguments["load"],
                arguments["phase_deg"],
                channel=arguments["channel"],
                **options,
            )
        if command == "configure-square-sweep":
            return dry_run_square_sweep(
                model,
                arguments["start_frequency_hz"],
                arguments["stop_frequency_hz"],
                arguments["spacing"],
                arguments["sweep_time_s"],
                arguments["amplitude_vpp"],
                arguments["offset_v"],
                arguments["hold_time_s"],
                arguments["return_time_s"],
                arguments["load"],
                arguments["phase_deg"],
                duty_cycle_percent=arguments["duty_cycle_percent"],
                channel=arguments["channel"],
                **options,
            )
        if command == "configure-ramp-sweep":
            return dry_run_ramp_sweep(
                model,
                arguments["start_frequency_hz"],
                arguments["stop_frequency_hz"],
                arguments["spacing"],
                arguments["sweep_time_s"],
                arguments["amplitude_vpp"],
                arguments["offset_v"],
                arguments["hold_time_s"],
                arguments["return_time_s"],
                arguments["load"],
                arguments["phase_deg"],
                symmetry_percent=arguments["symmetry_percent"],
                channel=arguments["channel"],
                **options,
            )
        if command == "configure-triangle-sweep":
            return dry_run_triangle_sweep(
                model,
                arguments["start_frequency_hz"],
                arguments["stop_frequency_hz"],
                arguments["spacing"],
                arguments["sweep_time_s"],
                arguments["amplitude_vpp"],
                arguments["offset_v"],
                arguments["hold_time_s"],
                arguments["return_time_s"],
                arguments["load"],
                arguments["phase_deg"],
                channel=arguments["channel"],
                **options,
            )
        if command == "configure-square":
            return dry_run_square(
                model,
                arguments["frequency_hz"],
                arguments["amplitude_vpp"],
                arguments["offset_v"],
                arguments["duty_cycle_percent"],
                arguments["load"],
                arguments["phase_deg"],
                channel=arguments["channel"],
                **options,
            )
        if command == "configure-ramp":
            return dry_run_ramp(
                model,
                arguments["frequency_hz"],
                arguments["amplitude_vpp"],
                arguments["offset_v"],
                arguments["symmetry_percent"],
                arguments["load"],
                arguments["phase_deg"],
                channel=arguments["channel"],
                **options,
            )
        if command == "configure-triangle":
            return dry_run_triangle(
                model,
                arguments["frequency_hz"],
                arguments["amplitude_vpp"],
                arguments["offset_v"],
                arguments["load"],
                arguments["phase_deg"],
                channel=arguments["channel"],
                **options,
            )
        if command == "configure-pulse":
            return dry_run_pulse(
                model,
                arguments["frequency_hz"],
                arguments["amplitude_vpp"],
                arguments["pulse_width_s"],
                arguments["offset_v"],
                arguments.get("edge_time_s"),
                arguments["load"],
                arguments["phase_deg"],
                arguments.get("leading_edge_s"),
                arguments.get("trailing_edge_s"),
                channel=arguments["channel"],
                **options,
            )
        if command == "configure-dc":
            return dry_run_dc(
                model,
                arguments["voltage_v"],
                arguments["load"],
                channel=arguments["channel"],
                **options,
            )
        if command == "configure-noise":
            return dry_run_noise(
                model,
                arguments["amplitude_vpp"],
                arguments["bandwidth_hz"],
                arguments["offset_v"],
                arguments["load"],
                channel=arguments["channel"],
                **options,
            )
        if command == "configure-prbs":
            return dry_run_prbs(
                model,
                arguments["bit_rate_bps"],
                arguments["amplitude_vpp"],
                arguments["pattern"],
                arguments["offset_v"],
                arguments["edge_time_s"],
                arguments["load"],
                channel=arguments["channel"],
                **options,
            )
        raise RuntimeError(f"Unsupported admitted dry-run command: {command}.")

    def _factory_kwargs(self) -> dict[str, object]:
        if self.config.mode != "simulate":
            return {}
        state = self._simulator_state
        if state is None:  # pragma: no cover - admission invariant
            raise RuntimeError("Simulator state is not bound.")
        return {
            "resource_manager_factory": SimulatedResourceManagerFactory(state)
        }

    def _shutdown_server(self) -> None:
        server = self._server
        if server is not None:
            try:
                server.shutdown()
            except Exception as exc:  # pragma: no cover - server lifecycle failure
                self._set_fatal(exc)

    def _record_fatal(self) -> None:
        with self._condition:
            self._fatal_error = common_error(
                "worker", "internal_error", "unexpected internal failure."
            )
            self._service_status = "error"
            self._stop_requested = True
            self._exit_code = 3
            self._condition.notify_all()

    def _set_fatal(self, exc: BaseException, *, emit_summary: bool = False) -> None:
        self._record_fatal()
        diagnostic("".join(traceback.format_exception(exc)))
        self._emit_event("error", scope="worker", fatal=True, error=self._fatal_error)
        if emit_summary:
            self._emit_summary()

    def _emit_summary(self) -> None:
        with self._condition:
            if self._summary_emitted:
                return
            self._summary_emitted = True
            exit_code = 3 if self._fatal_error is not None else self._exit_code
            self._exit_code = exit_code
            payload = {
                "ok": self._fatal_error is None,
                "fatal_error": self._fatal_error,
                "exit_code": exit_code,
                "accepted_jobs": self._accepted_jobs,
                "succeeded_jobs": self._succeeded_jobs,
                "failed_jobs": self._failed_jobs,
                "cancelled_jobs": self._cancelled_jobs,
            }
        self._emit_event("summary", **payload)

    def _emit_event(self, event: str, **fields: object) -> bool:
        payload: dict[str, object] = {
            "schema_version": WORKER_SCHEMA_VERSION,
            "event": event,
            "service": WORKER_SERVICE_NAME,
            "run_id": self.run_id,
            "timestamp_utc": _timestamp(),
        }
        payload.update(fields)
        line = json.dumps(_json_safe(payload), separators=(",", ":"))
        failure = None
        with self._event_lock:
            if not self._stdout_failed:
                try:
                    write_event(line)
                    return True
                except (OSError, ValueError) as exc:
                    self._stdout_failed = True
                    discard_failed_buffer(sys.stdout)
                    failure = exc
        # Admission takes the condition before the event lock. Never invert that order
        # or try to publish a fatal event over the same failed pipe.
        self._record_fatal()
        if failure is not None:
            diagnostic(f"Worker stdout failed: {failure}\n")
        return False


class _WorkerHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, server_address: tuple[str, int], runtime: WorkerRuntime) -> None:
        self.runtime = runtime
        super().__init__(server_address, _WorkerRequestHandler)


class _WorkerRequestHandler(BaseHTTPRequestHandler):
    server: _WorkerHTTPServer

    def do_GET(self) -> None:
        if self.path != "/status":
            self._send_json(404, self._error_envelope("not_found", "Unknown HTTP endpoint."))
            return
        try:
            payload = self.server.runtime.status_payload()
        except Exception:
            diagnostic(traceback.format_exc())
            self._send_json(500, self._error_envelope("status_failed", "Status request failed."))
            return
        self._send_json(200, payload)

    def do_POST(self) -> None:
        if self.path == "/command":
            self._handle_command()
        elif self.path == "/stop":
            try:
                self._handle_stop()
            except Exception:
                diagnostic(traceback.format_exc())
                self._send_json(500, self._error_envelope("stop_failed", "Stop request failed."))
        elif self.path == "/cancel":
            self._handle_cancel()
        else:
            self._send_json(404, self._error_envelope("not_found", "Unknown HTTP endpoint."))

    def send_error(
        self,
        code: int,
        message: str | None = None,
        explain: str | None = None,
    ) -> None:
        del explain
        self._send_json(
            code,
            self._error_envelope("http_error", message or "HTTP request failed."),
        )

    def _error_envelope(
        self, code: str, message: str, *, category: str = "worker"
    ) -> dict[str, object]:
        return {
            "schema_version": WORKER_SCHEMA_VERSION,
            "run_id": self.server.runtime.run_id,
            "status": "error",
            "error": common_error(category, code, message),
        }

    def _handle_command(self) -> None:
        payload, parse_error = self._read_json(preserve_stepped_values=True)
        if parse_error is not None:
            self._send_json(
                400,
                _request_error(
                    None,
                    None,
                    "invalid_request",
                    parse_error,
                    run_id=self.server.runtime.run_id,
                ),
            )
            return
        command = payload.get("command") if isinstance(payload, Mapping) else None
        job_id = payload.get("job_id") if isinstance(payload, Mapping) else None
        if not isinstance(command, str) or not command.strip():
            command = None
        if not isinstance(job_id, str):
            job_id = None
        try:
            validated = validate_worker_command_request(
                payload,
                worker_mode=self.server.runtime.config.mode,
                allow_output_writes=self.server.runtime.config.allow_output_writes,
            )
            reason, job = self.server.runtime.admit(validated)
        except WorkerRequestValidationError as exc:
            self._send_json(
                400,
                _request_error(
                    command,
                    job_id,
                    exc.code,
                    str(exc),
                    run_id=self.server.runtime.run_id,
                    details=exc.details,
                ),
            )
            return
        except Exception:
            diagnostic(traceback.format_exc())
            self._send_json(
                500,
                _request_error(
                    command, job_id, "command_failed", "Command request failed.",
                    run_id=self.server.runtime.run_id, category="worker",
                ),
            )
            return
        if reason == "simulator_model_mismatch":
            self._send_json(
                400,
                _request_error(
                    validated.command,
                    validated.job_id,
                    "invalid_context",
                    "planning_model_id does not match the bound simulator model.",
                    run_id=self.server.runtime.run_id,
                ),
            )
            return
        if reason != "accepted" or job is None:
            self._send_json(
                409,
                {
                    "schema_version": WORKER_SCHEMA_VERSION,
                    "status": "rejected",
                    "command": validated.command,
                    "job_id": validated.job_id,
                    "reason": reason,
                    "kind": "async_job",
                    "worker_job_id": None,
                    "error": common_error("admission", reason, f"Worker is {reason}."),
                    "run_id": self.server.runtime.run_id,
                },
            )
            return
        self._send_json(
            202,
            {
                "schema_version": WORKER_SCHEMA_VERSION,
                "status": "accepted",
                "command": job.command,
                "job_id": job.job_id,
                "worker_job_id": job.worker_job_id,
                "kind": "async_job",
                "error": None,
                "run_id": self.server.runtime.run_id,
            },
        )

    def _handle_stop(self) -> None:
        body, parse_error = self._read_json(allow_empty=True)
        if parse_error is not None:
            self._send_json(400, self._error_envelope(
                "invalid_request", parse_error, category="validation"
            ))
            return
        if (
            not isinstance(body, dict)
            or set(body) - {"schema_version", "reason"}
            or ("schema_version" in body and (
                type(body["schema_version"]) is not int
                or body["schema_version"] != WORKER_SCHEMA_VERSION
            ))
            or ("reason" in body and not isinstance(body["reason"], str))
        ):
            self._send_json(
                400,
                self._error_envelope(
                    "invalid_request",
                    "POST /stop accepts an empty body or an object with optional "
                    "schema_version: 3 and reason: string only.",
                    category="validation",
                ),
            )
            return

        def acknowledge() -> None:
            try:
                self.connection.settimeout(1.0)
                self._send_json(
                    202,
                    {
                        "schema_version": WORKER_SCHEMA_VERSION,
                        "status": "accepted",
                        "run_id": self.server.runtime.run_id,
                        "error": None,
                    },
                )
            except OSError:
                # A disconnected or unresponsive client cannot cancel an accepted stop.
                pass

        self.server.runtime.request_stop(acknowledge)

    def _handle_cancel(self) -> None:
        body, parse_error = self._read_json()
        candidate = body.get("worker_job_id") if isinstance(body, dict) else None
        job_id = candidate if isinstance(candidate, str) and candidate.strip() else None
        response = {
            "schema_version": WORKER_SCHEMA_VERSION,
            "run_id": self.server.runtime.run_id,
            "worker_job_id": job_id,
        }
        if (
            parse_error is not None or not isinstance(body, dict) or job_id is None
            or body.keys() - {"schema_version", "worker_job_id", "reason"}
            or type(body.get("schema_version")) is not int
            or body["schema_version"] != WORKER_SCHEMA_VERSION
            or ("reason" in body and not isinstance(body["reason"], str))
        ):
            error = common_error(
                "validation", "invalid_request", parse_error or "Invalid POST /cancel request."
            )
            self._send_json(400, dict(response, status="error", error=error))
            return
        try:
            accepted = self.server.runtime.request_cancel(job_id)
        except Exception:
            diagnostic(traceback.format_exc())
            error = common_error("worker", "cancel_failed", "Cancel request failed.")
            self._send_json(500, dict(response, status="error", error=error))
            return
        if accepted:
            self._send_json(202, dict(response, status="accepted", error=None))
        else:
            error = common_error("admission", "job_not_cancellable", "No cancellable active job matches this ID.")
            self._send_json(409, dict(response, status="rejected", error=error))

    def _read_json(
        self, *, allow_empty: bool = False, preserve_stepped_values: bool = False
    ) -> tuple[object, str | None]:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return None, "Content-Length must be an integer."
        raw = self.rfile.read(length)
        if not raw.strip() and allow_empty:
            return {}, None
        if not raw.strip():
            return None, "Request body must be a JSON value."
        try:
            body = raw.decode("utf-8")
            payload = json.loads(body)
            if preserve_stepped_values and isinstance(payload, dict):
                command = payload.get("command")
                if isinstance(command, str) and command in BASIC_WORKFLOW_COMMANDS | {
                    SOFTWARE_SEQUENCE_ACTION, "configure-tracked-waveform",
                }:
                    try:
                        return parse_software_sequence_json(body), None
                    except (ValueError, RecursionError, ArithmeticError):
                        label = {
                            SOFTWARE_SEQUENCE_ACTION: "software sequence",
                            "configure-tracked-waveform": "tracked waveform",
                        }.get(command, "workflow")
                        return None, f"Request body must contain valid {label} JSON."
                arguments = payload.get("arguments")
                if isinstance(arguments, dict):
                    exact_arguments = None
                    groups = (
                        (None, arguments, ("trigger_delay_s",)),
                        ("burst", arguments.get("burst"), ("start_phase_deg", "trigger_delay_s")),
                    )
                    for key, options, fields in groups:
                        if not isinstance(options, dict):
                            continue
                        for field in fields:
                            if type(options.get(field)) is float:
                                # Keep the original decimal where Core validates exact increments.
                                if exact_arguments is None:
                                    exact_arguments = json.loads(body, parse_float=str)["arguments"]
                                exact_options = exact_arguments if key is None else exact_arguments[key]
                                value = exact_options[field]
                                if field == "trigger_delay_s" and isinstance(value, str):
                                    try:
                                        value = Decimal(value)
                                    except InvalidOperation:
                                        value = Decimal("NaN")
                                options[field] = value
            return payload, None
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None, "Request body must contain valid UTF-8 JSON."

    def _send_json(self, status: int, payload: Mapping[str, object]) -> None:
        body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode(
            "utf-8"
        )
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


def run_worker(config: WorkerConfig) -> int:
    """Run one Worker until a cooperative stop or fatal runtime failure."""

    runtime = WorkerRuntime(config)
    try:
        runtime.start()
    except Exception as exc:
        diagnostic(f"Worker startup failed: {exc}\n")
        runtime.fail_startup(exc)
        return 3
    try:
        runtime.wait()
    except KeyboardInterrupt:
        runtime.request_stop()
        runtime.wait()
    return runtime.exit_code


def _request_error(
    command: str | None,
    job_id: str | None,
    code: str,
    message: str,
    *,
    run_id: str,
    category: str = "validation",
    details: dict[str, object] | None = None,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "schema_version": WORKER_SCHEMA_VERSION,
        "status": "error",
        "command": command,
        "job_id": job_id,
        "kind": "async_job" if command in SUPPORTED_WORKER_COMMANDS else None,
        "worker_job_id": None,
        "error": common_error(category, code, message, details=details),
        "run_id": run_id,
    }
    return payload


def _job_payload(job: JobRecord | None) -> dict[str, object] | None:
    if job is None:
        return None
    return {
        "worker_job_id": job.worker_job_id,
        "job_id": job.job_id,
        "command": job.command,
        "context": dict(job.context),
        "state": job.state,
        "timestamp_utc": job.finished_at or job.started_at or job.accepted_at,
        **({"ok": job.state == "succeeded"} if job.finished_at is not None else {}),
        "accepted_at": job.accepted_at,
        "started_at": job.started_at,
        "finished_at": job.finished_at,
        "result": job.result,
        "error": job.error,
    }


def _wavegen_error_payload(error: WavegenError) -> dict[str, object]:
    payload: dict[str, object] = {
        "code": error.code,
        "message": str(error),
    }
    if isinstance(error, SoftwareSequenceError):
        payload["sequence"] = error.details
    if error.error_queue_result is not None:
        payload["error_queue"] = error.error_queue_result.diagnostics()
    for name in ("backend", "transport", "output_state"):
        value = getattr(error, name, None)
        if value is not None:
            payload[name] = value
    identity = getattr(error, "identity", None)
    if identity is not None:
        payload["identity"] = _json_safe(identity)
    cleanup_errors = getattr(error, "cleanup_errors", ())
    if cleanup_errors:
        payload["cleanup_errors"] = list(cleanup_errors)
    return payload


def _json_safe(value: object) -> object:
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, tuple):
        return [_json_safe(item) for item in value]
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    return value


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
