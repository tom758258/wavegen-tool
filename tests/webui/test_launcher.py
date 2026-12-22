"""Real owned Host lifecycle over local pipes; no instrument access."""
import errno
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.metadata import version
import json
from queue import Queue
import socket
import sys
from threading import Event, Thread
import time
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("tkinter")

from wavegen_tool_webui import host, launcher  # noqa: E402
from wavegen_tool_webui.launcher import (  # noqa: E402
    LauncherApp, OwnedHost, candidate_ports, source_host_command, verify_health,
)


def receive(events, expected):
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        _, payload = events.get(timeout=max(0.1, deadline - time.monotonic()))
        if payload["event"] == expected:
            return payload
        assert payload["event"] not in {"protocol_error", "identity_error"}, payload
        assert payload["event"] != "exited", payload
    pytest.fail(f"Missing {expected}")


def test_launcher_preferences_round_trip_and_fall_back(monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert launcher._read_preferences() == ("en", "system")

    directory = tmp_path / "wavegen-tool"
    directory.mkdir()
    previous = directory / "launcher-preferences.json"
    previous.write_text('{"language": "zh-TW", "theme": "light"}', encoding="utf-8")
    assert launcher._read_preferences() == ("zh-TW", "light")

    launcher._save_preference("theme", "dark")
    assert launcher._read_preferences() == ("zh-TW", "dark")
    launcher._save_preference("language", "en")
    assert launcher._read_preferences() == ("en", "dark")

    previous.write_text("{", encoding="utf-8")
    assert launcher._read_preferences() == ("en", "dark")
    theme = directory / "launcher-theme.txt"
    theme.write_text("invalid", encoding="utf-8")
    assert launcher._read_preferences() == ("en", "system")

    # The directory is an unsuitable destination for the atomic replacement.
    theme.unlink()
    theme.mkdir()
    before = set(directory.iterdir())
    launcher._save_preference("theme", "dark")
    assert launcher._read_preferences() == ("en", "system")
    assert set(directory.iterdir()) == before


@pytest.mark.posix_only
@pytest.mark.skipif(sys.platform == "win32", reason="Windows uses APPDATA")
def test_launcher_preferences_ignore_relative_xdg_config_home(monkeypatch, tmp_path):
    home, first, second = (tmp_path / name for name in ("home", "first", "second"))
    for directory in (home, first, second):
        directory.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", "relative-config")

    monkeypatch.chdir(first)
    launcher._save_preference("theme", "dark")
    monkeypatch.chdir(second)

    assert launcher._read_preferences() == ("en", "dark")
    assert (home / ".config" / "wavegen-tool" / "launcher-theme.txt").is_file()
    assert not (first / "relative-config").exists()
    assert not (second / "relative-config").exists()


def test_owned_host_port_conflict_identity_and_clean_exit():
    with socket.create_server(("127.0.0.1", 0)) as occupied:
        port = occupied.getsockname()[1]
        if port == 65535:
            pytest.skip("No higher candidate port")
        events = Queue()
        child = OwnedHost(source_host_command(port, True), candidate_ports(port, True),
                          version("wavegen-tool"), events)
        try:
            ready = receive(events, "ready")
            assert child.port != port
            assert child.host_id == ready["host_id"]
            assert verify_health(child.port, child.host_id, version("wavegen-tool"))
            assert not verify_health(child.port, "other-host", version("wavegen-tool"))
            assert not verify_health(child.port, child.host_id, "other-version")
            child.request("prepare_shutdown", 1)
            prepared = receive(events, "shutdown_ready")
            assert prepared["request_id"] == 1 and prepared["warnings"] == []
            child.request("check_control", 1)
            assert receive(events, "shutdown_ready") == prepared
            child.request("resume", 2)
            resumed = receive(events, "resumed")
            assert resumed["request_id"] == 2
            child.request("check_control", 2)
            assert receive(events, "resumed") == resumed
            child.request("check_control", 1)
            assert receive(events, "control_unknown")["request_id"] == 1
            child.request("check_control", 3)
            assert receive(events, "control_not_received")["request_id"] == 3
            child.request("prepare_shutdown", 3)
            assert receive(events, "shutdown_ready")["request_id"] == 3
            child.request("shutdown", 4)
            assert receive(events, "stopped")["request_id"] == 4
            assert child.process.wait(timeout=10) == 0
            assert not child.alive
            with socket.create_connection(("127.0.0.1", port), timeout=2):
                pass  # Foreign listener was never taken over or stopped.
        finally:
            if child.alive:
                # Only this hardware-free test fixture can be terminated.
                child.process.terminate()
                child.process.wait(timeout=10)


def test_fixed_occupied_port_is_not_reused():
    with socket.create_server(("127.0.0.1", 0)) as occupied:
        port = occupied.getsockname()[1]
        events = Queue()
        child = OwnedHost(source_host_command(port, False), candidate_ports(port, False),
                          version("wavegen-tool"), events)
        try:
            assert receive(events, "startup_failed")["code"] == "port_unavailable"
            assert child.process.wait(timeout=10) != 0
            assert child.port is None
        finally:
            if child.alive:
                child.process.terminate()
                child.process.wait(timeout=10)


def test_port_search_bound(monkeypatch):
    tried = []

    def denied(address):
        tried.append(address[1])
        raise OSError(errno.EACCES, "fixture")

    monkeypatch.setattr(host.socket, "create_server", denied)
    for start, auto, count in ((8030, True, 100), (65534, True, 2), (8030, False, 1)):
        tried.clear()
        with pytest.raises(OSError, match="port_unavailable"):
            host.bind_listener(start, auto)
        assert tried == list(range(start, start + count))
        assert list(candidate_ports(start, auto)) == tried



def launcher_fixture(*, ready=True):
    """Exercise the actual Launcher controller without requiring a display."""
    app = LauncherApp.__new__(LauncherApp)
    requests, statuses, button = [], [], {}
    app.host = SimpleNamespace(
        alive=True, port=8030 if ready else None, host_id="fixture" if ready else None,
        request=lambda command, request_id: requests.append((command, request_id)),
        check_health=lambda: True,
    )
    app.events = Queue()
    app.root = SimpleNamespace(after=lambda *_args: "alarm", after_cancel=lambda *_args: None,
                               deiconify=lambda: None)
    app.quit_button = SimpleNamespace(configure=lambda **kwargs: button.update(kwargs))
    app.url = SimpleNamespace(set=lambda _url: None, get=lambda: "http://127.0.0.1:8030")
    app.set_status = lambda key, **_values: statuses.append(key)
    app.t = lambda key, **_values: key
    app._show_running = lambda: None
    app._update_minimum_size = lambda: None
    app.phase = "running" if ready else "starting"
    app.pending = None
    app.request_id = 0
    app._startup_alarm = app._control_alarm = None
    app._ready_seen = ready
    app._retry_startup = False
    app._recover_to_controls = False
    app._browser_cancel = None
    app._stopped_ack = False
    app._startup_failure = None
    app._attempt_ports = candidate_ports(8030, True)
    app._attempt_auto = True
    app._core_cleanup_unconfirmed = False
    app.default = SimpleNamespace(set=lambda _value: None)
    app.port = SimpleNamespace(set=lambda _value: None)
    return app, requests, statuses, button


def test_control_timeout_checks_previous_request_before_return():
    app, requests, statuses, button = launcher_fixture()
    app.quit()
    app._control_timeout()
    assert button["state"] == "normal"
    assert statuses[-1] == "control_unconfirmed"
    app.quit()
    app.quit()  # Do not enqueue another check while a reply is pending.
    assert requests == [("prepare_shutdown", 1), ("check_control", 1)]
    app.resume()  # Return intent can change while the same check is in flight.
    assert requests == [("prepare_shutdown", 1), ("check_control", 1)]
    app.handle_event({"event": "shutdown_ready", "request_id": 1, "warnings": []})
    assert requests[-1] == ("resume", 2)
    app.handle_event({"event": "shutdown_ready", "request_id": 1, "warnings": []})
    assert requests.count(("resume", 2)) == 1
    app.handle_event({"event": "resumed", "request_id": 2})
    assert app.phase == "running"
    assert app.pending is None
    assert button["state"] == "normal"


def test_control_check_not_received_requires_explicit_retry():
    app, requests, statuses, button = launcher_fixture()
    app.quit()
    app._control_timeout()
    app.quit()
    app.handle_event({"event": "control_not_received", "request_id": 1})
    assert requests == [("prepare_shutdown", 1), ("check_control", 1)]
    assert app.pending is None and button["state"] == "normal"
    assert statuses[-1] == "control_not_received"
    app.quit()
    assert requests[-1] == ("prepare_shutdown", 2)


def test_unverified_startup_cannot_resume_and_late_ready_recovers():
    app, requests, statuses, _button = launcher_fixture(ready=False)
    opened = []
    app._launch_browser = lambda: opened.append(True)
    app._startup_timeout()
    app.resume()
    app.open_browser()
    assert requests == [] and opened == []
    app.handle_event({"event": "identity_error"})
    app.resume()
    assert requests == []
    assert app.phase == "startup_incomplete"
    app.host.port, app.host.host_id = 8030, "fixture"
    app.handle_event({"event": "ready"})
    assert app.phase == "running" and statuses[-1] == "running"
    assert opened == [True]


def test_slow_browser_open_does_not_block_quit_or_overwrite_shutdown():
    app, requests, statuses, _button = launcher_fixture()
    entered, release = Event(), Event()

    def slow_open(_url):
        entered.set()
        assert release.wait(5)
        return False

    app.browser_open = slow_open
    try:
        app.open_browser()
        assert entered.wait(2)
        app.quit()
        assert requests == [("prepare_shutdown", 1)]
        assert app.phase == "stopping"
    finally:
        release.set()
    owner, event = app.events.get(timeout=3)
    assert owner is app.host
    app.handle_event(event)
    assert statuses[-1] == "stopping"
    assert app.pending == ("prepare_shutdown", 1)


@pytest.fixture
def health_server():
    """Real HTTP transport failures, with no instrument or production Host."""
    state = SimpleNamespace(modes=["valid"], attempts=0, host_id="fixture-host",
                            version=version("wavegen-tool"))

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            if self.path == "/":
                self.send_response(200)
                self.end_headers()
                return
            assert self.path == "/api/health"
            state.attempts += 1
            mode = state.modes.pop(0) if len(state.modes) > 1 else state.modes[0]
            data = json.dumps(dict(application="wavegen-tool-webui",
                                   host_id=state.host_id, version=state.version,
                                   status="ready")).encode()
            if mode == "slow-headers":
                # Each byte arrives before the socket inactivity timeout.
                try:
                    for byte in b"HTTP/1.1 200 OK\r\n":
                        self.wfile.write(bytes([byte]))
                        self.wfile.flush()
                        time.sleep(0.12)
                except OSError:
                    pass
                return
            self.send_response(200)
            self.send_header("Connection", "close")
            if mode == "chunked":
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                self.wfile.write(b"5\r\n")
            else:
                self.send_header("Content-Length", str(len(data) + (5 if mode == "length" else 0)))
                self.end_headers()
                if mode == "slow-body":
                    try:
                        for byte in data:
                            self.wfile.write(bytes([byte]))
                            self.wfile.flush()
                            time.sleep(0.12)
                    except OSError:
                        pass
                else:
                    self.wfile.write(data)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        state.port = server.server_port
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield state
        finally:
            server.shutdown()
            thread.join(timeout=5)


@pytest.mark.parametrize("recovers", [True, False])
@pytest.mark.parametrize("malformed", ["chunked", "length"])
def test_owned_host_retries_single_ready_health_verification(health_server, recovers, malformed):
    events = Queue()
    server = health_server
    server.modes = [malformed, "valid"] if recovers else [malformed]
    script = (
        "import json, sys\n"
        "print(json.dumps(dict(event='ready', application='wavegen-tool-webui', "
        f"version={server.version!r}, port={server.port}, host_id={server.host_id!r})), flush=True)\n"
        "for line in sys.stdin:\n"
        "    req = json.loads(line)\n"
        "    if req['command'] == 'prepare_shutdown':\n"
        "        print(json.dumps(dict(event='shutdown_ready', request_id=req['request_id'], warnings=[])), flush=True)\n"
        "    elif req['command'] == 'shutdown':\n"
        "        print(json.dumps(dict(event='stopped', request_id=req['request_id'])), flush=True)\n"
        "        break\n"
    )
    child = OwnedHost([sys.executable, "-c", script], range(server.port, server.port + 1),
                      server.version, events)
    try:
        if recovers:
            assert receive(events, "ready")["host_id"] == server.host_id
            assert child.port == server.port and child.alive
            assert server.attempts == 2
        else:
            _, event = events.get(timeout=10)
            assert event["event"] == "identity_error"
            assert child.port is None and child.alive
            assert server.attempts == 3
            assert not child.check_health()
        # Even an unverified child must retain its private shutdown channel.
        child.request("prepare_shutdown", 1)
        assert receive(events, "shutdown_ready")["request_id"] == 1
        child.request("shutdown", 2)
        assert receive(events, "stopped")["request_id"] == 2
        assert child.process.wait(timeout=10) == 0
    finally:
        if child.alive:
            child.process.terminate()  # Hardware-free fixture only.
            child.process.wait(timeout=10)


@pytest.mark.parametrize("malformed", ["chunked", "length"])
def test_browser_health_failure_allows_reopen(health_server, malformed):
    server = health_server
    server.modes = [malformed, "valid"]
    app, _requests, statuses, _button = launcher_fixture()
    app.host.port = server.port
    app.host.host_id = server.host_id
    app.host.check_health = lambda: verify_health(server.port, server.host_id, server.version)
    opened = []
    app.browser_open = lambda url: opened.append(url) or True

    app.open_browser()
    owner, event = app.events.get(timeout=5)
    assert owner is app.host
    app.handle_event(event)
    assert statuses[-1] == "identity_error"
    assert opened == []
    app.open_browser()
    owner, event = app.events.get(timeout=5)
    assert owner is app.host
    app.handle_event(event)
    assert statuses[-1] == "running"
    assert opened == [f"http://127.0.0.1:{server.port}"]


def test_late_verified_ready_preserves_return_after_control_timeout():
    app, requests, statuses, _button = launcher_fixture(ready=False)
    app._launch_browser = lambda: pytest.fail("Do not open a browser while stopping")
    app._startup_timeout()
    app.quit()
    app._control_timeout()
    app.host.port, app.host.host_id = 8030, "fixture"
    app.handle_event({"event": "ready"})
    app.resume()
    assert requests == [("prepare_shutdown", 1), ("check_control", 1)]
    app.handle_event({"event": "shutdown_ready", "request_id": 1, "warnings": []})
    assert requests[-1] == ("resume", 2)
    assert not any(command == "shutdown" for command, _ in requests)
    app.handle_event({"event": "resumed", "request_id": 2})
    assert app.phase == "running" and statuses[-1] == "running"
    actions = []
    app._destroy = lambda: actions.append("destroy")
    app._show_fallback = lambda: actions.append("fallback")
    # Return abandoned the startup retry. The next ordinary Quit exits.
    app.quit()
    app.handle_event({"event": "shutdown_ready", "request_id": 3, "warnings": []})
    assert requests[-1] == ("shutdown", 4)
    app.handle_event({"event": "stopped", "request_id": 4})
    app.handle_event({"event": "exited", "returncode": 0})
    assert actions == ["destroy"]


@pytest.mark.parametrize("ready_timing", ["never", "pending", "not_received"])
def test_failed_startup_retry_returns_to_port_controls_after_owned_exit(monkeypatch, ready_timing):
    monkeypatch.setattr("wavegen_tool_webui.launcher.messagebox.showerror", lambda *args, **kwargs: None)
    app, requests, statuses, _button = launcher_fixture(ready=False)
    actions = []
    app._startup_failure = None
    app._show_fallback = lambda: actions.append("fallback")
    app._destroy = lambda: actions.append("destroy")
    app._launch_browser = lambda: pytest.fail("Startup retry must not open a browser")
    app._startup_timeout()
    app.quit()
    if ready_timing == "not_received":
        app._control_timeout()
        app.quit()
        app.handle_event({"event": "control_not_received", "request_id": 1})
        assert app.pending is None
    if ready_timing != "never":
        app.host.port, app.host.host_id = 8030, "fixture"
        app.handle_event({"event": "ready"})
    if ready_timing == "not_received":
        assert app.phase == "incomplete"
        app.quit()
    prepare_id = app.pending[1]
    app.handle_event({"event": "shutdown_ready", "request_id": prepare_id, "warnings": []})
    assert requests[-1] == ("shutdown", prepare_id + 1)
    app.handle_event({"event": "stopped", "request_id": prepare_id + 1})
    app.handle_event({"event": "exited", "returncode": 0})
    assert actions == ["fallback"]
    assert statuses[-1] == "startup_failed"


@pytest.mark.parametrize("language", ["en", "zh-TW"])
@pytest.mark.parametrize("port,auto", [(8030, True), (65534, True), (8030, False)])
def test_port_failure_opens_manual_controls_and_one_dialog(monkeypatch, language, port, auto):
    # Real Launcher methods with lightweight widgets; no display or real
    # hardware needed. The child exit must precede the fallback and modal.
    app, _requests, statuses, _button = launcher_fixture(ready=False)
    dialogs, starts = [], []

    class Variable:
        def __init__(self, value):
            self.value = value

        def get(self):
            return self.value

        def set(self, value):
            self.value = value

    class Widget:
        def __init__(self):
            self.state = "disabled"

        def configure(self, **kwargs):
            if "state" in kwargs:
                self.state = kwargs["state"]

        def grid(self):
            pass

    app.default = Variable(port == 8030)
    app.port = Variable(str(port))
    app.url = Variable("")
    app.config = Widget()
    app.start_button = Widget()
    app.default_box = Widget()
    app.port_entry = Widget()
    app.url_link = Widget()
    app.root.update_idletasks = lambda: None
    app.root.lift = lambda: None
    app.language = language
    app.t = LauncherApp.t.__get__(app)
    app._attempt_ports = candidate_ports(port, auto)
    app._attempt_auto = auto
    app._startup_failure = None
    app._show_running = lambda: None
    app._launch_browser = lambda: None
    app._show_fallback = LauncherApp._show_fallback.__get__(app)
    app.host_command = lambda selected, automatic: [str(selected), str(automatic)]
    app.version = "fixture"

    def factory(argv, allowed_ports, _version, _events):
        starts.append((argv, list(allowed_ports)))
        return SimpleNamespace(alive=True, port=9001, host_id="fixture")

    app.host_factory = factory

    def dialog(title, message, **_kwargs):
        assert not app.host.alive or title == app.t("invalid_port_title")
        dialogs.append((title, message))

    monkeypatch.setattr("wavegen_tool_webui.launcher.messagebox.showerror", dialog)
    app.handle_event({"event": "startup_failed", "code": "port_unavailable"})
    assert dialogs == []
    app.host.alive = False
    app.handle_event({"event": "exited", "returncode": 1})
    assert app.phase == "idle"
    assert not app.default.get()
    assert app.port_entry.state == "normal"
    assert app.start_button.state == "normal"
    assert len(dialogs) == 1
    if auto:
        assert dialogs[0][0] == app.t("port_range_title")
        assert f"{port}..{min(65535, port + 99)}" in dialogs[0][1]
        assert statuses[-1] == "port_range"
    else:
        assert dialogs[0][0] == app.t("port_fixed_title")
        assert str(port) in dialogs[0][1]
        assert statuses[-1] == "port_fixed"

    app.port.set("65536")
    app.start()
    assert len(dialogs) == 2 and dialogs[-1][0] == app.t("invalid_port_title")
    assert starts == []
    app.port.set("9001")
    app.update_url()
    assert app.url.get() == "http://127.0.0.1:9001"
    app.start()
    assert starts == [(["9001", "False"], [9001])]
    app.handle_event({"event": "ready"})
    assert app.phase == "running"
    assert app.url.get() == "http://127.0.0.1:9001"
    assert app.port.get() == "9001"
    assert len(dialogs) == 2


def test_core_cleanup_unconfirmed_is_distinct_from_retryable_cleanup(monkeypatch):
    app, requests, statuses, button = launcher_fixture()
    dialogs = []
    monkeypatch.setattr("wavegen_tool_webui.launcher.messagebox.showerror",
                        lambda title, message, **_kwargs: dialogs.append((title, message)))
    app.quit()
    app.handle_event({"event": "shutdown_incomplete", "request_id": 1,
                      "code": "core_cleanup_unconfirmed"})
    assert app._core_cleanup_unconfirmed
    assert app.phase == "incomplete"
    assert statuses[-1] == "core_cleanup_unconfirmed"
    assert dialogs == [("shutdown_incomplete_title", "core_cleanup_unconfirmed")]
    assert button["state"] == "normal"
    app.resume()
    assert requests[-1] == ("resume", 2)
    app.handle_event({"event": "resumed", "request_id": 2})
    assert app.phase == "running"
    assert app._core_cleanup_unconfirmed
    assert not any(command == "shutdown" for command, _ in requests)

@pytest.mark.parametrize("slow", ["slow-headers", "slow-body"])
def test_health_deadline_bounds_continuous_slow_reply_and_recovers(health_server, monkeypatch, slow):
    from wavegen_tool_webui import launcher

    server = health_server
    monkeypatch.setattr(launcher, "HEALTH_TIMEOUT_S", 0.4)
    server.modes = [slow, "valid"]
    started = time.monotonic()
    assert not verify_health(server.port, server.host_id, server.version)
    assert time.monotonic() - started < 1.5
    assert verify_health(server.port, server.host_id, server.version)
