"""Private Launcher-owned local WebUI Host (JSON Lines on private pipes)."""
from __future__ import annotations

import argparse
import asyncio
import errno
import json
import os
import socket
import sys
import threading
from collections.abc import Callable
from typing import Any

from wavegen_tool_webui.arbitrary_files import FileInputError
from wavegen_tool_webui.server import ForegroundServer, HOST, PORT, create_app

AUTO_PORT_ATTEMPTS = 100
DRAIN_TIMEOUT_S = 10.0
STARTUP_TIMEOUT_S = 7.0
MAX_CONTROL_BYTES = 8192


def bind_listener(port: int, auto_port: bool) -> socket.socket:
    """Keep the bound socket through startup; never probe and release it."""
    if not 1 <= port <= 65535:
        raise ValueError("Invalid port")
    last_error = None
    for candidate in range(port, min(65536, port + (AUTO_PORT_ATTEMPTS if auto_port else 1))):
        try:
            return socket.create_server((HOST, candidate))
        except OSError as exc:
            if exc.errno not in {errno.EADDRINUSE, errno.EACCES, errno.EPERM, 10013, 10048} and getattr(exc, "winerror", None) not in {10013, 10048}:
                raise
            last_error = exc
    raise OSError("port_unavailable") from last_error


class ShutdownController:
    """Coordinate on the ASGI loop, without re-executing an instrument action."""

    def __init__(self, app: Any, *, timeout_s: float = DRAIN_TIMEOUT_S):
        self.state = app.state
        self.jobs = self.state.jobs
        self.files = self.state.files
        self.timeout_s = timeout_s
        self.prepared = False

    async def prepare(self) -> tuple[str | None, list[str]]:
        self.prepared = False
        self.state.fence_shutdown(True)
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.timeout_s
        try:
            if self.jobs.task is not None:
                await asyncio.wait_for(asyncio.shield(self.jobs.task), self.timeout_s)
            # CSV inspection and Offline Review own their input until their
            # background readers finish, even if the HTTP client disconnects.
            while self.files.receiving or self.files.reviewing:
                if loop.time() >= deadline:
                    return "timeout", []
                await asyncio.sleep(0.02)
        except asyncio.TimeoutError:
            return "timeout", []
        except Exception:
            return "cleanup_error", []
        if self.jobs.active is not None:
            return "cleanup_error", []
        if self.jobs.core_cleanup_failed:
            # Core's completed calls no longer expose the original session.
            # Unlike a temporary-file error, there is no safe retry handle.
            return "core_cleanup_unconfirmed", []
        try:
            self.files.retry_cleanup()
        except FileInputError:
            return "file_cleanup_error", []
        self.prepared = True
        return None, self.jobs.shutdown_warnings()

    def resume(self) -> str | None:
        if self.jobs.active is not None or self.files.receiving or self.files.reviewing or (
            self.jobs.task is not None and not self.jobs.task.done()
        ):
            return "still_stopping"
        try:
            self.files.resume_after_failed_close()
        except FileInputError:
            return "file_cleanup_error"
        self.prepared = False
        self.state.fence_shutdown(False)
        return None

    def finish(self) -> str | None:
        if (not self.prepared or not self.jobs.closing or self.jobs.active is not None
                or self.files.receiving or self.files.reviewing):
            return "not_prepared"
        if self.jobs.core_cleanup_failed:
            return "core_cleanup_unconfirmed"
        try:
            self.files.close()
        except FileInputError:
            self.prepared = False
            return "file_cleanup_error"
        return None


def emit(event: str, **fields: Any) -> None:
    data = (json.dumps({"event": event, **fields}, separators=(",", ":")) + "\n").encode("utf-8")
    try:
        # Private stdout contains only lifecycle events. No instrument or
        # caller data; Uvicorn diagnostics go to stderr.
        os.write(sys.stdout.fileno(), data)
    except OSError:
        pass  # Loss of owner is detected independently on stdin.


def read_commands(post: Callable[[dict | None], None]) -> None:
    """Daemon pipe reader; raw reads avoid buffered IO locks at process exit."""
    pending = bytearray()
    try:
        while True:
            block = os.read(sys.stdin.fileno(), 4096)
            if not block:
                break
            pending.extend(block)
            while b"\n" in pending:
                line, _, remainder = pending.partition(b"\n")
                pending = bytearray(remainder)
                if len(line) > MAX_CONTROL_BYTES:
                    post({})
                    continue
                try:
                    message = json.loads(line)
                except (ValueError, UnicodeError):
                    message = None
                post(message if isinstance(message, dict) else {})
            if len(pending) > MAX_CONTROL_BYTES:
                # An invalid private peer must not grow memory without bound.
                post({})
                break
    except (OSError, RuntimeError):
        pass
    finally:
        try:
            post(None)
        except RuntimeError:
            pass


async def wait_ready(server: ForegroundServer, task: asyncio.Task) -> bool:
    deadline = asyncio.get_running_loop().time() + STARTUP_TIMEOUT_S
    while not task.done() and asyncio.get_running_loop().time() < deadline:
        if server.started:
            return True
        await asyncio.sleep(0.02)
    return False


async def run_host(listener: socket.socket) -> int:
    port = listener.getsockname()[1]
    app = create_app(port=port)
    controller = ShutdownController(app)
    # Do not admit work until this child has actually started its server.
    app.state.fence_shutdown(True)
    server = ForegroundServer(app, port=port)
    # All admitted work and file owners have drained before should_exit. The
    # bound here applies only to residual HTTP connections, not VISA calls.
    server.config.timeout_graceful_shutdown = 3
    server_task = asyncio.create_task(server.serve(sockets=[listener]))
    try:
        if not await wait_ready(server, server_task):
            emit("startup_failed", code="startup_timeout")
            server.should_exit = True
            await server_task
            return 1
        app.state.fence_shutdown(False)
        commands: asyncio.Queue = asyncio.Queue()
        loop = asyncio.get_running_loop()
        threading.Thread(
            target=read_commands,
            args=(lambda value: loop.call_soon_threadsafe(commands.put_nowait, value),),
            daemon=True,
            name="wavegen-host-control",
        ).start()
        emit("ready", application="wavegen-tool-webui", version=app.state.application_version,
             port=port, host_id=app.state.host_id)
        last_reply: dict[str, Any] | None = None

        def reply(event: str, **fields: Any) -> None:
            nonlocal last_reply
            # Record only the latest mutation response before writing its
            # acknowledgment. The private check never repeats the mutation.
            last_reply = {"event": event, **fields}
            emit(event, **fields)

        while True:
            command_task = asyncio.create_task(commands.get())
            done, _ = await asyncio.wait({server_task, command_task}, return_when=asyncio.FIRST_COMPLETED)
            if server_task in done:
                command_task.cancel()
                await server_task
                emit("protocol_error")
                return 1
            request = command_task.result()
            if request is None:
                # Abnormal owner loss is not user confirmation. Keep the
                # Host available for inspection if any risk remains. Drain
                # previously admitted work without parallel hardware calls.
                error, warnings = await controller.prepare()
                if error is None and not warnings and controller.finish() is None:
                    server.should_exit = True
                    await server_task
                    return 0
                print("Launcher disconnected; shutdown is not confirmed. Check the WebUI and instrument.", file=sys.stderr)
                if controller.jobs.task is not None:
                    try:
                        await asyncio.shield(controller.jobs.task)
                    except Exception:
                        pass
                while (controller.files.receiving or controller.files.reviewing) and not server_task.done():
                    await asyncio.sleep(0.05)
                controller.resume()
                await server_task
                return 1
            request_id = request.get("request_id")
            command = request.get("command")
            if type(request_id) is not int or request_id < 1:
                emit("protocol_error")
                continue
            try:
                if command == "check_control":
                    if last_reply is not None and last_reply["request_id"] == request_id:
                        emit(**last_reply)
                    elif last_reply is None or last_reply["request_id"] < request_id:
                        # The ordered pipe has reached this check without
                        # processing the requested mutation. No auto-replay.
                        emit("control_not_received", request_id=request_id)
                    else:
                        emit("control_unknown", request_id=request_id)
                elif command == "prepare_shutdown":
                    error, warnings = await controller.prepare()
                    if error is None:
                        reply("shutdown_ready", request_id=request_id, warnings=warnings)
                    else:
                        reply("shutdown_incomplete", request_id=request_id, code=error)
                elif command == "resume":
                    error = controller.resume()
                    if error is None:
                        reply("resumed", request_id=request_id)
                    else:
                        reply("shutdown_incomplete", request_id=request_id, code=error)
                elif command == "shutdown":
                    error = controller.finish()
                    if error is not None:
                        reply("shutdown_incomplete", request_id=request_id, code=error)
                        continue
                    server.should_exit = True
                    await server_task
                    reply("stopped", request_id=request_id)
                    return 0
                else:
                    reply("shutdown_incomplete", request_id=request_id, code="invalid_command")
            except Exception:
                if server.should_exit:
                    raise
                controller.prepared = False
                reply("shutdown_incomplete", request_id=request_id, code="cleanup_error")
    finally:
        # Do not force-cancel the server task or an admitted instrument job.
        if not server_task.done():
            server.should_exit = True
            await server_task


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Private Wavegen Launcher Host")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--auto-port", action="store_true")
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    try:
        listener = bind_listener(args.port, args.auto_port)
    except OSError as exc:
        emit("startup_failed", code="port_unavailable" if str(exc) == "port_unavailable" else "bind_failed")
        return 1
    with listener:
        try:
            return asyncio.run(run_host(listener))
        except Exception:
            # Never emit a success acknowledgement on an uncertain failure.
            emit("protocol_error")
            return 1


if __name__ == "__main__":
    raise SystemExit(main())
