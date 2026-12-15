"""Hardware-free smoke checks against installed commands and extracted Windows apps."""

from __future__ import annotations

from contextlib import contextmanager
import ctypes as ct
from ctypes import wintypes
import json
import os
from pathlib import Path
import queue
import socket
import socketserver
import struct
import subprocess
import threading
import time

import httpx
import psutil

APPLICATION = "wavegen-tool-webui"
MODEL = "keysight-33521b"
CLI = "wavegen-tool"
LAUNCHER = "wavegen-tool-webui-launcher"
HOST = "wavegen-tool-webui-host"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def run(command, *, cwd, expected=0):
    result = subprocess.run(command, cwd=cwd, capture_output=True, text=True,
                            encoding="utf-8", timeout=45)
    require(
        result.returncode == expected if expected is not None else result.returncode != 0,
        f"{Path(command[0]).name} {command[1]} exited with status {result.returncode}: "
        f"{result.stdout[-1000:]} {result.stderr[-1000:]}",
    )
    return result.stdout


def wait_for(check, description, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(0.1)
    raise TimeoutError(description)


def free_port():
    with socket.create_server(("127.0.0.1", 0)) as listener:
        return listener.getsockname()[1]


def closed_port_resource(reserved):
    # A bound socket with no listener reserves the port without admitting an instrument.
    reserved.bind(("127.0.0.1", 0))
    return f"TCPIP0::127.0.0.1::{reserved.getsockname()[1]}::SOCKET"


@contextmanager
def fake_idn_resource():
    """Minimal read-only VXI-11 peer on loopback, with an explicit RPC END.

    Raw SOCKET sessions do not have a message-end signal under the default
    PyVISA-py settings. VXI-11 supplies it without changing product VISA
    termination settings, scanning a network, or accessing an instrument.
    """
    idn_queries = queue.Queue()
    unexpected = queue.Queue()
    links = queue.Queue()
    closed = queue.Queue()

    def words(*values):
        return struct.pack(f"!{len(values)}I", *values)

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            self.connection.settimeout(10)
            response = None
            linked = False
            while header := self.rfile.read(4):
                size, = struct.unpack("!I", header)
                require(size & 0x80000000 and 24 <= (size & 0x7fffffff) <= 4096,
                        "Unexpected VXI-11 RPC record")
                packet = self.rfile.read(size & 0x7fffffff)
                xid, kind, rpc, program, version, procedure = struct.unpack_from("!6I", packet)
                require((kind, rpc, program, version) == (0, 2, 0x0607AF, 1),
                        "Unexpected VXI-11 RPC request")
                # Skip the RPC credential and verifier, including XDR padding.
                offset = 24
                for _ in range(2):
                    _, length = struct.unpack_from("!2I", packet, offset)
                    offset += 8 + ((length + 3) & ~3)
                if procedure == 10 and not linked:  # create_link
                    linked = True
                    links.put(1)
                    payload = words(0, 1, 0, 4096)
                elif procedure == 11 and linked:  # device_write: SCPI query only
                    link, _, _, _, length = struct.unpack_from("!5I", packet, offset)
                    command = packet[offset + 20:offset + 20 + length].strip().upper()
                    require(link == 1, "Unexpected VXI-11 link")
                    if command == b"*IDN?":
                        idn_queries.put(command)
                        response = b"Keysight Technologies,33521B,FAKE000000,1.00-0.00-0.00\n"
                    elif command.endswith(b"?") and b";" not in command:
                        # Host Identify also requests readback. Do not fabricate
                        # status; only the identity and transport are under test.
                        response = b"UNSUPPORTED\n"
                    else:
                        unexpected.put(command)
                        return
                    payload = words(0, length)
                elif procedure == 12 and linked and response is not None:  # device_read
                    payload = words(0, 4, len(response)) + response
                    payload += b"\0" * (-len(response) % 4)
                    response = None
                elif procedure == 23 and linked:  # destroy_link
                    linked = False
                    closed.put(1)
                    payload = words(0)
                else:
                    unexpected.put(procedure)
                    return
                # Accepted ONC RPC reply with AUTH_NULL and SUCCESS.
                reply = words(xid, 1, 0, 0, 0, 0) + payload
                self.wfile.write(words(0x80000000 | len(reply)) + reply)

    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler) as server:
        reader = threading.Thread(target=server.serve_forever, daemon=True)
        reader.start()
        try:
            yield f"TCPIP0::127.0.0.1,{server.server_address[1]}::inst0::INSTR"
        finally:
            server.shutdown()
            reader.join(timeout=2)
    require(not idn_queries.empty() and unexpected.empty() and links.qsize() == closed.qsize(),
            "Fake VXI-11 peer did not complete read-only Identify and link cleanup")


def cli_smoke(cli, cwd, version, *, basic=False):
    run([cli, "--help"], cwd=cwd)
    manifest = json.loads(run([cli, "manifest", "--json"], cwd=cwd))
    require(manifest["tool_id"] == "wavegen" and manifest["tool_version"] == version
            and manifest["schema_version"] == 2
            and 3 in manifest["worker_protocol"]["schema_versions"], "CLI manifest mismatch")
    help_text = run([cli, "user-guide", "--help"], cwd=cwd)
    require("--lang" in help_text and "zh-TW" in help_text, "CLI Help command is missing")
    run([cli, "user-guide", "--lang", "invalid"], cwd=cwd, expected=2)
    for mode in ("dry-run", "simulate"):
        output = run([cli, "configure-sine", f"--{mode}", "--model", MODEL,
                      "--frequency-hz", "1000", "--amplitude-vpp", "0.1", "--json"], cwd=cwd)
        result = json.loads(output)
        require(result["success"] and result["mode"] == mode
                and result["frequency_hz"] == 1000 and result["amplitude_vpp"] == 0.1
                and result["output_state"] == "off", f"CLI {mode} failed")
    if basic:
        return
    with fake_idn_resource() as resource:
        result = json.loads(run([cli, "identify", "--resource", resource, "--backend", "@py",
                                 "--json"], cwd=cwd))
        require(result["success"] and result["backend"] == "@py"
                and result["canonical_model_id"] == MODEL, "CLI @py TCPIP Identify failed")
    with socket.socket() as reserved:
        resource = closed_port_resource(reserved)
        output = run([cli, "identify", "--resource", resource, "--backend", "@py", "--json"],
                     cwd=cwd, expected=None)
        result = json.loads(output)
        require(result["backend"] == "@py" and result["error"].startswith(
            ("resource_open_error:", "idn_query_error:")
        ), "CLI could not load the explicit @py backend")
    invalid = run([cli, "configure-sine", "--simulate", "--model", MODEL, "--channel", "2",
                   "--frequency-hz", "1000", "--amplitude-vpp", "0.1", "--json"],
                  cwd=cwd, expected=None)
    require(not json.loads(invalid)["success"], "CLI domain error did not preserve JSON and exit status")


def worker_smoke(cli, cwd):
    process = subprocess.Popen([cli, "worker", "--mode", "simulate", "--control-port", "0"], cwd=cwd,
                               stdout=subprocess.PIPE, encoding="utf-8", text=True)
    first = queue.Queue()
    reader = threading.Thread(target=lambda: first.put(process.stdout.readline()), daemon=True)
    reader.start()
    try:
        ready = json.loads(first.get(timeout=30))
        require(ready["event"] == "ready" and ready["schema_version"] == 3,
                "Worker did not emit machine-readable readiness")
        port = str(ready["control_port"])
        job_id = "packaging-smoke"
        admitted = json.loads(run([
            cli, "send-command", "--port", port, "--command", "configure-sine",
            "--context-json", json.dumps({"mode": "simulate", "planning_model_id": MODEL}),
            "--arguments-json", json.dumps({"frequency_hz": 1000, "amplitude_vpp": 0.1}),
            "--job-id", job_id, "--json",
        ], cwd=cwd))["worker_response"]
        require(admitted["status"] == "accepted" and admitted["job_id"] == job_id
                and admitted["run_id"] == ready["run_id"], "Worker did not admit the simulated job")
        worker_job_id = admitted["worker_job_id"]

        def terminal():
            response = json.loads(run([cli, "worker-status", "--port", port, "--json"],
                                      cwd=cwd))["worker_response"]
            last_job = response.get("last_job")
            if last_job and last_job["worker_job_id"] == worker_job_id:
                return last_job
            return None

        completed = wait_for(terminal, "Worker job did not complete")
        require(completed["state"] == "succeeded" and completed["ok"] is True
                and completed["job_id"] == job_id and completed["command"] == "configure-sine"
                and isinstance(completed["result"], dict) and completed["error"] is None,
                "Worker simulated job failed or lost correlation")
        output = run([cli, "worker-stop", "--port", port, "--json"], cwd=cwd)
        require(json.loads(output)["ok"], "Worker refused a normal shutdown")
        stdout, _ = process.communicate(timeout=20)
        events = [json.loads(line) for line in stdout.splitlines()]
        require(process.returncode == 0 and events and events[-1]["event"] == "summary"
                and events[-1]["ok"] and all(event["run_id"] == ready["run_id"] for event in events),
                "Worker did not emit its terminal JSONL summary")
        require(loopback_port_closed(int(port)), "Worker control port did not close")
        finished = [event for event in events if event["event"] == "job_finished"]
        require(len(finished) == 1 and all(finished[0][key] == completed[key] for key in (
            "job_id", "worker_job_id", "command", "state", "ok", "result", "error",
        )), "Worker terminal event did not match its completed job")
    finally:
        if process.poll() is None:
            # The failed check owns this disposable simulation process.
            process.terminate()
            process.wait(timeout=10)
        reader.join(timeout=1)
        if process.stdout and not process.stdout.closed:
            process.stdout.close()


def health(port, *, timeout=1):
    base = f"http://127.0.0.1:{port}"
    with httpx.Client(base_url=base, trust_env=False, timeout=timeout) as client:
        try:
            page = client.get("/")
            page.raise_for_status()
            result = client.get("/api/health")
            result.raise_for_status()
            return result.json()
        except httpx.HTTPError:
            return None


def host_http_smoke(port, identity):
    base = f"http://127.0.0.1:{port}"
    with httpx.Client(base_url=base, trust_env=False, timeout=4) as client:
        require(client.get("/api/health").status_code == 403, "Host admitted a request without a session")
        client.get("/").raise_for_status()
        health_data = client.get("/api/health").json()
        for field in ("host_id", "application", "version"):
            require(health_data[field] == identity[field], f"Host HTTP {field} mismatch")
        client.headers.update({
            "Origin": base,
            "X-Wavegen-Host": identity["host_id"],
            "X-Wavegen-Mutation-Epoch": str(health_data["mutation_epoch"]),
        })
        for page in ("webui.html", "webui.zh-TW.html", "supported-models.html",
                     "supported-models.zh-TW.html", "help.css", "help.js"):
            client.get(f"/static/help/{page}").raise_for_status()
        for icon in ("wavegen-icon.ico", "wavegen-icon.png"):
            response = client.get(f"/static/{icon}")
            response.raise_for_status()
            source = Path(__file__).resolve().parents[1] / "desktop" / "assets" / icon
            require(response.content == source.read_bytes(), f"Served {icon} differs from source")

        def select(mode, **changes):
            result = client.get("/api/context").json()
            fields = ("revision", "resource", "backend", "expected_model", "planning_model")
            payload = {field: result[field] for field in fields}
            result = client.post("/api/context", json={**payload, "mode": mode, **changes})
            result.raise_for_status()
            return result.json()["revision"]

        def job(revision, action, **arguments):
            payload = {"revision": revision, "action": action}
            if arguments:
                payload["arguments"] = arguments
            response = client.post("/api/jobs", json=payload)
            response.raise_for_status()
            url = f"/api/jobs/{response.json()['job_id']}"

            def terminal():
                result = client.get(url)
                result.raise_for_status()
                data = result.json()
                return data if data["status"] in {"finished", "failed", "cancelled"} else None
            return wait_for(terminal, f"Host job {action} did not finish")

        for mode in ("dry-run", "simulate"):
            revision = select(mode, planning_model=MODEL)
            result = job(revision, "configure-sine", frequency_hz=1000, amplitude_vpp=0.1)
            require(result["status"] == "finished", f"Host {mode} failed")
        with fake_idn_resource() as resource:
            revision = select("live", resource=resource, backend="@py")
            result = job(revision, "identify")
            require(result["status"] == "finished" and result["result"]["model_id"] == MODEL,
                    "Host @py TCPIP Identify failed")
        with socket.socket() as reserved:
            revision = select("live", resource=closed_port_resource(reserved), backend="@py")
            result = job(revision, "identify")
            require(result["status"] == "failed" and result["error"]["code"] in {
                "resource_open_error", "idn_query_error",
            }, "Host could not load the explicit @py backend")


def private_host_smoke(command, version, cwd):
    # Occupy the requested port to verify both fixed refusal and owned auto fallback.
    with socket.create_server(("127.0.0.1", 0)) as occupied:
        port = occupied.getsockname()[1]
        require(port < 65535, "No neighboring port to test automatic fallback")
        conflict = run([*command, "--port", str(port)], cwd=cwd, expected=1)
        require(json.loads(conflict) == {"event": "startup_failed", "code": "port_unavailable"},
                "Fixed-port startup did not report the conflict")
        process = subprocess.Popen([*command, "--port", str(port), "--auto-port"], cwd=cwd,
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                   encoding="utf-8")
        events = queue.Queue()

        def read_events():
            for line in process.stdout:
                events.put(line)

        reader = threading.Thread(target=read_events, daemon=True)
        reader.start()

        def event(kind, request_id=None):
            reply = json.loads(events.get(timeout=25))
            require(reply["event"] == kind and reply.get("request_id") == request_id,
                    f"Expected private Host event {kind}, got {reply.get('event')}")
            return reply

        def send(command_name, request_id):
            process.stdin.write(json.dumps({"command": command_name, "request_id": request_id}) + "\n")
            process.stdin.flush()

        try:
            identity = event("ready")
            require(identity["application"] == APPLICATION and identity["version"] == version
                    and port < identity["port"] <= min(port + 99, 65535), "Invalid owned Host readiness")
            try:
                host_http_smoke(identity["port"], identity)
            finally:
                first = None
                for request_id, command_name, kind in (
                    (1, "prepare_shutdown", "shutdown_ready"),
                    (1, "check_control", "shutdown_ready"),
                    (2, "resume", "resumed"),
                    (3, "prepare_shutdown", "shutdown_ready"),
                    (4, "shutdown", "stopped"),
                ):
                    send(command_name, request_id)
                    reply = event(kind, request_id)
                    if request_id == 1:
                        if first is None:
                            first = reply
                        else:
                            require(first == reply, "Checking a private acknowledgement changed its result")
                    if kind == "shutdown_ready":
                        # The only Live selection above is the reserved, closed
                        # loopback port. The Host cannot itself prove output OFF.
                        require(set(reply["warnings"]) <= {"live_output_unconfirmed"},
                                "Unexpected output warning during artifact smoke")
                require(process.wait(timeout=15) == 0, "Owned Host did not stop normally")
                require(health(identity["port"]) is None, "Owned Host port remained available after exit")
        finally:
            # Closing the pipe uses the application's own owner-loss handling.
            process.stdin.close()
            process.wait(timeout=20)
            reader.join(timeout=2)
            process.stdout.close()


def smoke_step(checks, name, operation):
    if checks is not None:
        checks[name] = "failed"
    result = operation()
    if checks is not None:
        checks[name] = "passed"
    return result


def installed_smoke(venv, version, cwd, checks=None):
    bindir = venv / ("Scripts" if os.name == "nt" else "bin")
    suffix = ".exe" if os.name == "nt" else ""
    cli = bindir / (CLI + suffix)
    smoke_step(checks, "cli", lambda: cli_smoke(cli, cwd, version))
    # Check installed resources and dispatch without launching a real browser.
    probe = (
        "from pathlib import Path; import sys; from importlib.metadata import version; "
        "import wavegen_tool_core, wavegen_tool_cli, wavegen_tool_webui; "
        f"assert version('wavegen-tool') == {version!r}; "
        "assert all(Path(m.__file__).resolve().is_relative_to(Path(sys.prefix).resolve()) "
        "for m in (wavegen_tool_core, wavegen_tool_cli, wavegen_tool_webui)); "
        "from wavegen_tool_cli import cli; "
        "from urllib.parse import unquote, urlsplit; "
        "urls = []; cli.webbrowser.open = lambda url: urls.append(url) or True; "
        "assert cli.main(['user-guide']) == 0; "
        "assert cli.main(['user-guide', '--lang', 'zh-TW']) == 0; "
        "assert [unquote(urlsplit(u).path).rsplit('/', 1)[-1] for u in urls] "
        "== ['cli.html', 'cli.zh-TW.html']; "
        "base = Path(cli.__file__).resolve().parent / 'help'; "
        "assert all((base / n).is_file() for n in "
        "('cli.html', 'cli.zh-TW.html', 'supported-models.html', "
        "'supported-models.zh-TW.html', 'help.css', 'help.js'))"
    )
    smoke_step(checks, "imports_and_help", lambda: run(
        [bindir / ("python" + suffix), "-I", "-c", probe], cwd=cwd))
    smoke_step(checks, "worker", lambda: worker_smoke(cli, cwd))

    def launcher():
        run([bindir / ("wavegen-tool-webui" + suffix), "--help"], cwd=cwd)
        output = run([bindir / (LAUNCHER + suffix), "--version"], cwd=cwd)
        require(output.strip() == f"{LAUNCHER} {version}", "Installed launcher version mismatch")

    smoke_step(checks, "launcher", launcher)
    smoke_step(checks, "host", lambda: private_host_smoke(
        [bindir / ("python" + suffix), "-I", "-m", "wavegen_tool_webui.host"], version, cwd))


def loopback_port_closed(port):
    # Windows may time out connecting to a closed port instead of refusing.
    # Inspect the local TCP listening table rather than infer closure from a connect.
    return not any(
        connection.status == psutil.CONN_LISTEN
        and connection.laddr.port == port
        and connection.laddr.ip in {"127.0.0.1", "0.0.0.0"}
        for connection in psutil.net_connections(kind="tcp4")
    )


@contextmanager
def native_test_cleanup(process, port, request_close):
    """Reap only the disposable, hardware-free app started by this smoke test."""
    try:
        yield
    finally:
        try:
            if process.poll() is None:
                require(request_close(), "Could not request native window closure")
            require(process.wait(timeout=35) == 0, "Native test app did not quit normally")
        finally:
            try:
                if process.poll() is None:
                    # No hardware or user jobs are admitted by this test app.
                    # Owner loss lets the existing Host perform its own cleanup.
                    process.terminate()
                    process.wait(timeout=10)
            finally:
                wait_for(lambda: loopback_port_closed(port),
                         "Native test app left its Host listening", 20)


def native_window_smoke(executable, version, cwd, *, desktop=False):
    user = ct.WinDLL("user32", use_last_error=True)
    enum_callback = ct.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user.EnumWindows.argtypes = [enum_callback, wintypes.LPARAM]
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ct.POINTER(wintypes.DWORD)]
    user.IsWindowVisible.argtypes = [wintypes.HWND]
    user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ct.c_int]
    user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ct.c_int]
    user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ct.c_int, ct.c_int,
                                 ct.c_int, ct.c_int, wintypes.UINT]
    port = free_port()
    process = subprocess.Popen([executable, "--port", str(port)], cwd=cwd)

    def window_handle():
        handles = []

        @enum_callback
        def visit(hwnd, _):
            pid = wintypes.DWORD()
            user.GetWindowThreadProcessId(hwnd, ct.byref(pid))
            if pid.value == process.pid and user.IsWindowVisible(hwnd):
                title = ct.create_unicode_buffer(160)
                user.GetWindowTextW(hwnd, title, len(title))
                window_class = ct.create_unicode_buffer(160)
                user.GetClassNameW(hwnd, window_class, len(window_class))
                # Native error dialogs can have the application title, but
                # are not its actual Electron/Tk main window. Electron only
                # shows that main window after loading the WebUI renderer.
                expected = ("Wavegen Tool", "Chrome_WidgetWin_1") if desktop else (
                    "Wavegen Tool WebUI Launcher", "TkTopLevel"
                )
                if (title.value, window_class.value) == expected:
                    handles.append(hwnd)
            return True

        user.EnumWindows(visit, 0)
        if process.poll() is not None:
            raise RuntimeError(f"{executable.name} exited before displaying its window")
        return handles[0] if handles else None

    window = None

    def request_close():
        return window is not None and user.PostMessageW(window, 0x0010, 0, 0)

    with native_test_cleanup(process, port, request_close):
        window = wait_for(window_handle, f"No native window appeared for {executable.name}", 45)
        identity = wait_for(lambda: health(port), f"No owned Host for {executable.name}")
        require(identity["application"] == APPLICATION and identity["version"] == version,
                f"Native window opened the wrong Host: {executable.name}")
        if desktop:
            require(user.SetWindowPos(window, None, 0, 0, 860, 620, 0x0016),
                    "Native desktop window could not be resized")


def frozen_smoke(bundle, version, cwd, *, desktop=False, basic=False, checks=None):
    cli = bundle / (CLI + ".exe")
    smoke_step(checks, "cli", lambda: cli_smoke(cli, cwd, version, basic=basic))
    if not basic:
        smoke_step(checks, "worker", lambda: worker_smoke(cli, cwd))
        smoke_step(checks, "host", lambda: private_host_smoke(
            [bundle / (HOST + ".exe")], version, cwd))

    def launcher():
        result = run([bundle / (LAUNCHER + ".exe"), "--version"], cwd=cwd)
        require(result.strip() == f"{LAUNCHER} {version}", "Frozen launcher version mismatch")
        native_window_smoke(bundle / (LAUNCHER + ".exe"), version, cwd)

    smoke_step(checks, "launcher", launcher)
    if desktop:
        smoke_step(checks, "desktop", lambda: native_window_smoke(
            bundle / "Wavegen Tool.exe", version, cwd, desktop=True))
