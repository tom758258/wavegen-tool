"""Hardware-free smoke checks against installed commands and extracted Windows apps."""

from __future__ import annotations

import ctypes as ct
from ctypes import wintypes
import json
import os
from pathlib import Path
import queue
import socket
import subprocess
import threading
import time

import httpx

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
        f"{Path(command[0]).name} {command[1]} exited with status {result.returncode}",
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


def cli_smoke(cli, cwd):
    run([cli, "--help"], cwd=cwd)
    for mode in ("dry-run", "simulate"):
        output = run([cli, "configure-sine", f"--{mode}", "--model", MODEL,
                      "--frequency-hz", "1000", "--amplitude-vpp", "0.1", "--json"], cwd=cwd)
        result = json.loads(output)
        require(result["success"] and result["mode"] == mode, f"CLI {mode} failed")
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
    worker_smoke(cli, cwd)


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
        output = run([cli, "worker-stop", "--port", str(ready["control_port"]), "--json"], cwd=cwd)
        require(json.loads(output)["ok"], "Worker refused a normal shutdown")
        stdout, _ = process.communicate(timeout=20)
        events = [json.loads(line) for line in stdout.splitlines()]
        require(process.returncode == 0 and events and events[-1]["event"] == "summary"
                and events[-1]["ok"] and all(event["run_id"] == ready["run_id"] for event in events),
                "Worker did not emit its terminal JSONL summary")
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
        for page in ("webui.html", "webui.zh-TW.html", "help.css", "help.js"):
            client.get(f"/static/help/{page}").raise_for_status()
        for icon in ("wavegen-icon.ico", "wavegen-icon.png"):
            client.get(f"/static/{icon}").raise_for_status()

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


def installed_smoke(venv, version, cwd):
    bindir = venv / ("Scripts" if os.name == "nt" else "bin")
    suffix = ".exe" if os.name == "nt" else ""
    cli_smoke(bindir / (CLI + suffix), cwd)
    run([bindir / ("wavegen-tool-webui" + suffix), "--help"], cwd=cwd)
    output = run([bindir / (LAUNCHER + suffix), "--version"], cwd=cwd)
    require(output.strip() == f"{LAUNCHER} {version}", "Installed launcher version mismatch")
    private_host_smoke([bindir / ("python" + suffix), "-I", "-m", "wavegen_tool_webui.host"], version, cwd)


def native_window_smoke(executable, version, cwd, *, desktop=False):
    user = ct.WinDLL("user32", use_last_error=True)
    enum_callback = ct.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user.EnumWindows.argtypes = [enum_callback, wintypes.LPARAM]
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ct.POINTER(wintypes.DWORD)]
    user.IsWindowVisible.argtypes = [wintypes.HWND]
    user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ct.c_int]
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
                if title.value in {"Wavegen Tool", "Wavegen Tool WebUI Launcher"}:
                    handles.append(hwnd)
            return True

        user.EnumWindows(visit, 0)
        if process.poll() is not None:
            raise RuntimeError(f"{executable.name} exited before displaying its window")
        return handles[0] if handles else None

    window = wait_for(window_handle, f"No native window appeared for {executable.name}", 45)
    try:
        identity = wait_for(lambda: health(port), f"No owned Host for {executable.name}")
        require(identity["application"] == APPLICATION and identity["version"] == version,
                f"Native window opened the wrong Host: {executable.name}")
        if desktop:
            require(user.SetWindowPos(window, None, 0, 0, 860, 620, 0x0016),
                    "Native desktop window could not be resized")
    finally:
        require(user.PostMessageW(window, 0x0010, 0, 0), "Could not request native window closure")
    require(process.wait(timeout=35) == 0, f"{executable.name} did not quit normally")
    require(health(port) is None, f"{executable.name} left its Host listening")


def frozen_smoke(bundle, version, cwd, *, desktop=False):
    cli_smoke(bundle / (CLI + ".exe"), cwd)
    result = run([bundle / (LAUNCHER + ".exe"), "--version"], cwd=cwd)
    require(result.strip() == f"{LAUNCHER} {version}", "Frozen launcher version mismatch")
    private_host_smoke([bundle / (HOST + ".exe")], version, cwd)
    native_window_smoke(bundle / (LAUNCHER + ".exe"), version, cwd)
    if desktop:
        native_window_smoke(bundle / "Wavegen Tool.exe", version, cwd, desktop=True)
