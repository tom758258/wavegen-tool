"""Compact Tkinter launcher for the owned local Wavegen WebUI Host."""
from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from http.client import HTTPConnection, HTTPException
from http.cookies import CookieError, SimpleCookie
from importlib.metadata import version
import json
import os
from pathlib import Path
from queue import Empty, Queue
import socket
import subprocess
import sys
from tempfile import NamedTemporaryFile
import threading
import time
import tkinter as tk
from tkinter import messagebox
import webbrowser

from wavegen_tool_webui.icons import icon_path

HOST = "127.0.0.1"
DEFAULT_PORT = 8030
AUTO_PORT_ATTEMPTS = 100
APPLICATION = "wavegen-tool-webui"
STARTUP_TIMEOUT_MS = 12000
STARTUP_HEALTH_ATTEMPTS = 3
HEALTH_TIMEOUT_S = 1.0
CONTROL_TIMEOUT_MS = 15000
MAX_EVENT_BYTES = 8192
THEMES = ("system", "light", "dark")


def _preferences_directory() -> Path:
    if sys.platform == "win32":
        directory = os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming"
        return Path(directory) / "wavegen-tool"
    directory = Path(os.environ.get("XDG_CONFIG_HOME", ""))
    if not directory.is_absolute():
        directory = Path.home() / ".config"
    return directory / "wavegen-tool"


def _read_preference(path: Path, choices: tuple[str, ...], previous: object) -> str:
    try:
        value = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        value = previous
    except (OSError, ValueError):
        return choices[0]
    return value if isinstance(value, str) and value in choices else choices[0]


def _read_preferences() -> tuple[str, str]:
    try:
        directory = _preferences_directory()
    except RuntimeError:
        return "en", "system"
    try:
        previous = json.loads((directory / "launcher-preferences.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, RuntimeError):
        previous = {}
    if not isinstance(previous, dict):
        previous = {}
    return (
        _read_preference(directory / "launcher-language.txt", ("en", "zh-TW"), previous.get("language")),
        _read_preference(directory / "launcher-theme.txt", THEMES, previous.get("theme")),
    )


def _save_preference(name: str, value: str) -> None:
    temporary = None
    try:
        # Independent files let simultaneous windows update different preferences.
        path = _preferences_directory() / f"launcher-{name}.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(value)
        temporary.replace(path)
    except (OSError, RuntimeError):
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


def parse_port(value: str) -> int:
    try:
        port = int(value.strip())
    except ValueError as exc:
        raise ValueError("Port must be a number.") from exc
    if not 1 <= port <= 65535:
        raise ValueError("Port must be between 1 and 65535.")
    return port


def candidate_ports(start: int, auto_port: bool) -> range:
    if type(start) is not int or not 1 <= start <= 65535:
        raise ValueError("Invalid port")
    return range(start, min(65536, start + (AUTO_PORT_ATTEMPTS if auto_port else 1)))


def local_url(port: int) -> str:
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("Invalid port")
    return f"http://{HOST}:{port}"


def _health_request(port: int, path: str, deadline: float, cookie: str = ""):
    # http.client has no proxy or redirect handling. A watchdog shuts down
    # the actual connected socket at the absolute deadline, even if a peer
    # keeps sending bytes before every individual socket timeout.
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("Host health deadline")
    connection = HTTPConnection(HOST, port, timeout=remaining)
    timer = None
    try:
        connection.connect()
        peer = connection.sock
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Host health deadline")

        def interrupt():
            try:
                peer.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

        timer = threading.Timer(remaining, interrupt)
        timer.daemon = True
        timer.start()
        connection.request("GET", path, headers={"Cookie": cookie} if cookie else {})
        with connection.getresponse() as response:
            if response.status != 200:
                raise ValueError("Host health response")
            if path == "/":
                cookies = SimpleCookie()
                for value in response.headers.get_all("Set-Cookie", []):
                    cookies.load(value)
                session = cookies.get(f"wavegen_session_{port}")
                result = session.OutputString().split(";", 1)[0] if session else ""
            else:
                data = response.read(MAX_EVENT_BYTES + 1)
                if len(data) > MAX_EVENT_BYTES or response.length not in (None, 0):
                    raise ValueError("Invalid Host health body")
                result = json.loads(data)
        if time.monotonic() >= deadline:
            raise TimeoutError("Host health deadline")
        return result
    finally:
        if timer is not None:
            timer.cancel()
        connection.close()


def verify_health(port: int, host_id: str, expected_version: str) -> bool:
    """Verify the exact child identity within one absolute local deadline."""
    if not isinstance(host_id, str) or not host_id or not expected_version:
        return False
    try:
        local_url(port)
        deadline = time.monotonic() + HEALTH_TIMEOUT_S
        cookie = _health_request(port, "/", deadline)
        payload = _health_request(port, "/api/health", deadline, cookie)
        return isinstance(payload, dict) and (
            payload.get("application") == APPLICATION
            and payload.get("host_id") == host_id
            and payload.get("version") == expected_version
            and payload.get("status") in {"ready", "busy", "stopping"}
        )
    except (OSError, HTTPException, CookieError, ValueError, TypeError):
        return False


def source_host_command(port: int, auto_port: bool) -> list[str]:
    if getattr(sys, "frozen", False):
        host = Path(sys.executable).with_name("wavegen-tool-webui-host.exe")
        if not host.is_file():
            raise OSError("Owned WebUI Host is missing")
        args = [str(host)]
    else:
        args = [sys.executable, "-m", "wavegen_tool_webui.host"]
    args += ["--port", str(port)]
    if auto_port:
        args.append("--auto-port")
    return args


class OwnedHost:
    """Only control the process started by this Launcher, via its private pipes."""

    def __init__(self, argv: Sequence[str], allowed_ports: range, expected_version: str,
                 events: Queue, health_checker: Callable = verify_health):
        self.events = events
        self.expected_version = expected_version
        self.allowed_ports = allowed_ports
        self.health_checker = health_checker
        self.port: int | None = None
        self.host_id: str | None = None
        self.process = subprocess.Popen(
            argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=None,
            bufsize=0,
        )
        self._reader = threading.Thread(target=self._read, name="wavegen-launcher-reader", daemon=True)
        self._reader.start()

    @property
    def alive(self) -> bool:
        return self.process.poll() is None

    def _emit(self, event: str, **fields) -> None:
        self.events.put((self, {"event": event, **fields}))

    def _read(self) -> None:
        assert self.process.stdout is not None
        try:
            while True:
                line = self.process.stdout.readline(MAX_EVENT_BYTES + 1)
                if not line:
                    break
                if len(line) > MAX_EVENT_BYTES or not line.endswith(b"\n"):
                    self._emit("protocol_error")
                    # Drain the malformed line without accepting any fragment as
                    # an event. Keep the private pipe available for shutdown.
                    while line and not line.endswith(b"\n"):
                        line = self.process.stdout.readline(MAX_EVENT_BYTES + 1)
                    continue
                try:
                    payload = json.loads(line)
                except (ValueError, UnicodeError):
                    self._emit("protocol_error")
                    continue
                if not isinstance(payload, dict):
                    self._emit("protocol_error")
                    continue
                if payload.get("event") == "ready":
                    port, host_id = payload.get("port"), payload.get("host_id")
                    if (self.port is not None or type(port) is not int
                            or port not in self.allowed_ports
                            or payload.get("application") != APPLICATION
                            or payload.get("version") != self.expected_version
                            or not isinstance(host_id, str) or not host_id
                            or not self.alive):
                        self._emit("identity_error")
                        continue
                    # The child emits ready only once. Retry a transient local
                    # health failure without accepting an unverified identity.
                    for attempt in range(STARTUP_HEALTH_ATTEMPTS):
                        if not self.alive:
                            break
                        if self.health_checker(port, host_id, self.expected_version) and self.alive:
                            self.port, self.host_id = port, host_id
                            break
                        if attempt + 1 < STARTUP_HEALTH_ATTEMPTS:
                            time.sleep(0.1)
                    if self.port is None:
                        self._emit("identity_error")
                        continue
                self.events.put((self, payload))
        except OSError:
            self._emit("protocol_error")
        finally:
            # A broken pipe is not proof of process exit or safe shutdown.
            self._emit("pipe_closed")
            code = self.process.wait()
            self._emit("exited", returncode=code)
            self.process.stdout.close()
            if self.process.stdin is not None:
                self.process.stdin.close()

    def request(self, command: str, request_id: int) -> None:
        if not self.alive or self.process.stdin is None:
            raise OSError("Owned Host is not running")
        message = json.dumps({"command": command, "request_id": request_id}) + "\n"
        self.process.stdin.write(message.encode("utf-8"))
        self.process.stdin.flush()

    def check_health(self) -> bool:
        port, host_id = self.port, self.host_id
        return bool(self.alive and port is not None and host_id is not None
                    and self.health_checker(port, host_id, self.expected_version) and self.alive)


_STRINGS = {
    "en": {
        "title": "Wavegen Tool WebUI Launcher", "default": "Use default port 8030",
        "port": "Port", "url": "URL", "start": "Start", "quit": "Quit",
        "ready": "Ready", "starting": "Starting on port {port}…",
        "running": "Running at {url}", "invalid_port": "Enter a port from 1 to 65535.",
        "startup_failed": "Unable to start WebUI. Check the port and try again.",
        "port_unavailable": "No available port. Select a different port and try again.",
        "port_range": "No available port was found in {first}..{last}. Enter another port and select Start.",
        "port_fixed": "Port {port} is unavailable or access is denied. Enter another port and select Start.",
        "port_range_title": "No available port", "port_fixed_title": "Port unavailable",
        "invalid_port_title": "Invalid port", "startup_failed_title": "Start failed",
        "shutdown_incomplete_title": "Shutdown incomplete",
        "startup_timeout": "Startup incomplete. The owned Host is retained.",
        "identity_error": "Host identity could not be verified. Browser was not opened.",
        "protocol_error": "Host communication failed. Shutdown is not confirmed.",
        "browser_failed": "Browser could not be opened. Select the URL to retry.",
        "checking": "Checking owned Host…", "stopping": "Stopping WebUI jobs…",
        "shutdown_incomplete": "Shutdown incomplete. The Host is retained. Retry Quit or use the context menu (F10) to return to controls.",
        "control_unconfirmed": "Host reply unconfirmed. Retry checks the previous request; it does not repeat it. Return waits for confirmation.",
        "control_not_received": "Host did not receive the previous request. Retry Quit or return to controls.",
        "cleanup_error": "Cleanup incomplete. Retry Quit or use the context menu (F10) to return to controls.",
        "core_cleanup_unconfirmed": "Core session cleanup cannot be confirmed or retried by this Host. Normal closure is blocked. Check the instrument; use the context menu (F10) to return to controls. Retry only checks the status.",
        "running_cleanup_unconfirmed": "Running at {url}. Earlier Core session cleanup remains unconfirmed; normal closure is blocked.",
        "file_cleanup_error": "Temporary file cleanup failed. Retry Quit or use the context menu (F10) to return to controls.",
        "simulated_warning": "The simulated outputs are not confirmed OFF. Closing discards the virtual state. Close anyway?",
        "shutdown_ready": "Ready to close WebUI Host.",
        "output_warning": "One or more current or previous device outputs may be ON, unknown or stale. Closing does not turn them OFF. Check the instrument. Close anyway?",
        "host_lost": "Host exited unexpectedly. Output safety is not confirmed.",
        "return": "Return to controls", "retry": "Retry Quit", "confirm": "Close WebUI",
        "language": "Language", "theme": "Theme", "system": "System",
        "light": "Light", "dark": "Dark", "open_browser": "Open Browser",
    },
    "zh-TW": {
        "title": "Wavegen Tool WebUI 啟動器", "default": "使用預設連接埠 8030",
        "port": "連接埠", "url": "網址", "start": "啟動", "quit": "關閉",
        "ready": "就緒", "starting": "正在啟動連接埠 {port}…",
        "running": "執行中：{url}", "invalid_port": "請輸入 1 至 65535 的連接埠。",
        "startup_failed": "無法啟動 WebUI。請檢查連接埠並重試。",
        "port_unavailable": "沒有可用的連接埠。請選擇其他連接埠後重試。",
        "port_range": "在 {first}..{last} 範圍內找不到可用連接埠。請輸入其他連接埠並按下啟動。",
        "port_fixed": "連接埠 {port} 無法使用或存取遭拒。請輸入其他連接埠並按下啟動。",
        "port_range_title": "沒有可用的連接埠", "port_fixed_title": "連接埠無法使用",
        "invalid_port_title": "無效的連接埠", "startup_failed_title": "啟動失敗",
        "shutdown_incomplete_title": "關閉尚未完成",
        "startup_timeout": "啟動尚未完成，保留自有 Host。",
        "identity_error": "無法確認 Host 身分，未開啟瀏覽器。",
        "protocol_error": "Host 通訊失敗，尚未確認關閉。",
        "browser_failed": "無法開啟瀏覽器。選取網址即可重試。",
        "checking": "正在確認自有 Host…", "stopping": "正在停止 WebUI 工作…",
        "shutdown_incomplete": "關閉尚未完成，保留 Host。請重試關閉或使用右鍵選單（F10）返回操作。",
        "control_unconfirmed": "尚未確認 Host 回覆。重試只查詢前一次請求，不會重送；返回操作須等待確認。",
        "control_not_received": "Host 未接收前一次請求。請重試關閉或返回操作。",
        "cleanup_error": "清理尚未完成。請重試關閉或使用右鍵選單（F10）返回操作。",
        "core_cleanup_unconfirmed": "此 Host 無法確認或重試先前的 Core Session 清理，正常關閉已阻止。請檢查儀器；使用右鍵選單（F10）返回操作。重試只會再次確認狀態。",
        "running_cleanup_unconfirmed": "執行中：{url}。先前 Core Session 清理仍未確認，無法正常關閉。",
        "file_cleanup_error": "暫存檔案清理失敗。請重試關閉或使用右鍵選單（F10）返回操作。",
        "simulated_warning": "模擬輸出尚未確認關閉。關閉會捨棄虛擬狀態。仍要關閉嗎？",
        "shutdown_ready": "WebUI Host 已可關閉。",
        "output_warning": "目前或先前裝置的輸出可能為開啟、未知或已過時。關閉程式不會關閉輸出。請檢查儀器。仍要關閉嗎？",
        "host_lost": "Host 意外結束，尚未確認輸出安全。",
        "return": "返回操作", "retry": "重試關閉", "confirm": "關閉 WebUI",
        "language": "語言", "theme": "主題", "system": "系統",
        "light": "淺色", "dark": "深色", "open_browser": "開啟瀏覽器",
    },
}


class LauncherApp:
    """Compact Tkinter window using the reference projects' normal/fallback layout."""

    def __init__(self, root: tk.Tk, expected_version: str, *, initial_port: int = DEFAULT_PORT,
                 host_command: Callable = source_host_command,
                 host_factory: Callable = OwnedHost, browser_open: Callable = webbrowser.open):
        self.root = root
        self.version = expected_version
        self.host_command = host_command
        self.host_factory = host_factory
        self.browser_open = browser_open
        self.events: Queue = Queue()
        self.host: OwnedHost | None = None
        self.language, self.theme = _read_preferences()
        self.phase = "idle"
        self.exit_code = 0
        self.request_id = 0
        self.pending: tuple[str, int] | None = None
        self._recover_to_controls = False
        self._browser_cancel: threading.Event | None = None
        self._startup_alarm = None
        self._control_alarm = None
        self._poll_alarm = None
        self._ready_seen = False
        self._retry_startup = False
        self._stopped_ack = False
        self._startup_failure: str | None = None
        self._attempt_ports = candidate_ports(initial_port, False)
        self._attempt_auto = False
        self._core_cleanup_unconfirmed = False
        self._status = ("ready", {})
        self._closed = False
        self.default = tk.BooleanVar(root, value=initial_port == DEFAULT_PORT)
        self.port = tk.StringVar(root, value=str(initial_port))
        self.url = tk.StringVar(root, value=local_url(initial_port))
        self.status = tk.StringVar(root, value=self.t("ready"))
        self.frame = tk.Frame(root, padx=16, pady=14)
        self.frame.grid(row=0, column=0, sticky="nsew")
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)
        self.frame.columnconfigure(1, weight=1)
        self.config = tk.Frame(self.frame)
        self.config.grid(row=0, column=0, columnspan=2, sticky="ew")
        self.config.columnconfigure(1, weight=1)
        self.default_box = tk.Checkbutton(self.config, variable=self.default, command=self.sync_port)
        self.default_box.grid(row=0, column=0, columnspan=2, sticky="w")
        self.port_label = tk.Label(self.config)
        self.port_label.grid(row=1, column=0, sticky="w", pady=(10, 0))
        self.port_entry = tk.Entry(self.config, textvariable=self.port, width=10)
        self.port_entry.grid(row=1, column=1, sticky="w", pady=(10, 0))
        self.url_label = tk.Label(self.frame)
        self.url_label.grid(row=1, column=0, sticky="w", pady=(10, 0))
        self.url_link = tk.Label(self.frame, textvariable=self.url, anchor="w", takefocus=1,
                                 highlightthickness=2)
        self.url_link.grid(row=1, column=1, sticky="ew", pady=(10, 0))
        for event in ("<Button-1>", "<Return>", "<space>"):
            self.url_link.bind(event, lambda _event: self.open_browser())
        self.status_label = tk.Label(self.frame, textvariable=self.status, anchor="w", justify="left")
        self.status_label.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        self.buttons = tk.Frame(self.frame)
        self.buttons.grid(row=3, column=0, columnspan=2, sticky="e", pady=(14, 0))
        self.start_button = tk.Button(self.buttons, width=10, command=self.start)
        self.start_button.grid(row=0, column=0, padx=(0, 8))
        self.quit_button = tk.Button(self.buttons, width=10, command=self.quit)
        self.quit_button.grid(row=0, column=1)
        self.menu = tk.Menu(root, tearoff=False)
        self.locale_menu = tk.Menu(self.menu, tearoff=False)
        self.theme_menu = tk.Menu(self.menu, tearoff=False)
        # Keep normal small-window layout unchanged; keyboard and context menu
        # expose presentation settings without a second settings panel.
        for event in ("<F10>", "<Shift-F10>"):
            root.bind(event, lambda _event: self.menu.tk_popup(root.winfo_rootx()+8, root.winfo_rooty()+8))
        root.bind("<Button-3>", lambda event: self.menu.tk_popup(event.x_root, event.y_root))
        self.port.trace_add("write", lambda *_args: self.update_url())
        root.protocol("WM_DELETE_WINDOW", self.quit)
        self._system_palette = {widget: self._colors(widget) for widget in self._widgets(root)}
        self.set_language(self.language, save=False)
        self.set_theme(self.theme, save=False)
        self.sync_port()
        self._poll_alarm = self.root.after(50, self.drain)

    def t(self, key: str, **values) -> str:
        return _STRINGS[self.language][key].format(**values)

    def set_status(self, key: str, **values) -> None:
        if key == "running" and self._core_cleanup_unconfirmed:
            key = "running_cleanup_unconfirmed"
        self._status = (key, values)
        # Match the reference tools' natural size for normal and port
        # fallback views. Only Wavegen-specific recovery messages wrap.
        recovery = key in {
            "startup_timeout", "control_unconfirmed", "shutdown_incomplete",
            "cleanup_error", "core_cleanup_unconfirmed", "file_cleanup_error",
            "running_cleanup_unconfirmed",
        }
        self.status_label.configure(wraplength=420 if recovery else 0)
        self.status.set(self.t(key, **values))
        self._update_minimum_size()

    def _update_minimum_size(self) -> None:
        # Use the current visible layout's requested size, not a fixed pixel
        # minimum: localized text, recovery states and fallback vary in size.
        self.root.update_idletasks()
        self.root.minsize(self.frame.winfo_reqwidth(), self.frame.winfo_reqheight())

    def set_language(self, language: str, *, save: bool = True) -> None:
        if language not in _STRINGS:
            raise ValueError("Unsupported language")
        self.language = language
        self.root.title(self.t("title"))
        for widget, key in ((self.default_box, "default"), (self.port_label, "port"),
                            (self.url_label, "url"), (self.start_button, "start"),
                            (self.quit_button, "retry" if self.phase in {"incomplete", "startup_incomplete"} else "quit")):
            widget.configure(text=self.t(key))
        self.set_status(self._status[0], **self._status[1])
        self.menu.delete(0, "end")
        self.menu.add_command(label=self.t("open_browser"), command=self.open_browser)
        self.menu.add_command(label=self.t("return"), command=self.resume)
        self.menu.add_separator()
        self.locale_menu.delete(0, "end")
        for locale, title in (("en", "English"), ("zh-TW", "繁體中文")):
            self.locale_menu.add_command(label=title, command=lambda value=locale: self.set_language(value))
        self.menu.add_cascade(label=self.t("language"), menu=self.locale_menu)
        self.theme_menu.delete(0, "end")
        for theme in THEMES:
            self.theme_menu.add_command(label=self.t(theme), command=lambda value=theme: self.set_theme(value))
        self.menu.add_cascade(label=self.t("theme"), menu=self.theme_menu)
        if save:
            _save_preference("language", language)

    @staticmethod
    def _widgets(widget):
        yield widget
        for child in widget.winfo_children():
            yield from LauncherApp._widgets(child)

    @staticmethod
    def _colors(widget):
        options = ("background", "foreground", "activebackground", "activeforeground",
                   "selectcolor", "insertbackground", "disabledforeground",
                   "disabledbackground", "highlightbackground", "highlightcolor")
        return {key: widget.cget(key) for key in options if key in widget.keys()}

    def set_theme(self, theme: str, *, save: bool = True) -> None:
        if theme not in THEMES:
            raise ValueError("Unsupported theme")
        self.theme = theme
        palettes = {
            "light": dict(background="#f0f0f0", foreground="#202020", activebackground="#e1e1e1",
                          activeforeground="#202020", selectcolor="#ffffff", insertbackground="#202020",
                          disabledforeground="#666666", disabledbackground="#e5e5e5",
                          highlightbackground="#f0f0f0", highlightcolor="#444444"),
            "dark": dict(background="#242424", foreground="#f0f0f0", activebackground="#404040",
                         activeforeground="#ffffff", selectcolor="#303030", insertbackground="#f0f0f0",
                         disabledforeground="#aaaaaa", disabledbackground="#383838",
                         highlightbackground="#242424", highlightcolor="#e0e0e0"),
        }
        for widget, original in self._system_palette.items():
            if widget.winfo_exists():
                widget.configure(**(original if theme == "system" else {k: palettes[theme][k] for k in original}))
        if save:
            _save_preference("theme", theme)

    def sync_port(self) -> None:
        if self.phase != "idle":
            return
        if self.default.get():
            self.port.set(str(DEFAULT_PORT))
        self.port_entry.configure(state="disabled" if self.default.get() else "normal")
        self.update_url()

    def update_url(self) -> None:
        if self.phase != "idle":
            return
        try:
            self.url.set(local_url(self.selected_port()))
        except ValueError:
            self.url.set(f"http://{HOST}:")
        self._update_minimum_size()

    def selected_port(self) -> int:
        return DEFAULT_PORT if self.default.get() else parse_port(self.port.get())

    def _show_running(self) -> None:
        self.config.grid_remove()
        self.start_button.grid_remove()
        self.url_link.configure(cursor="hand2" if self._ready_seen else "arrow")
        self._update_minimum_size()
        self.root.deiconify()

    def _show_fallback(self) -> None:
        self.phase = "idle"
        self.config.grid()
        self.start_button.grid()
        self.start_button.configure(state="normal")
        self.default_box.configure(state="normal")
        self.quit_button.configure(state="normal", text=self.t("quit"))
        self.url_link.configure(cursor="arrow")
        self.sync_port()
        self._update_minimum_size()
        self.root.deiconify()
        self.root.lift()

    def _show_start_failure(self) -> None:
        # This is called only after the owned child exited or spawn failed.
        # Open manual input before showing the standard error dialog.
        code = self._startup_failure or "startup_failed"
        if code == "port_unavailable":
            self.default.set(False)
            if self._attempt_auto:
                key, title = "port_range", "port_range_title"
                values = {"first": self._attempt_ports[0], "last": self._attempt_ports[-1]}
            else:
                key, title = "port_fixed", "port_fixed_title"
                values = {"port": self._attempt_ports[0]}
        else:
            key = "startup_failed"
            title = "startup_failed_title"
            values = {}
        self.set_status(key, **values)
        self._show_fallback()
        messagebox.showerror(self.t(title), self.t(key, **values), parent=self.root)

    def start(self, *, auto_port: bool = False) -> None:
        if self.phase != "idle" or (self.host is not None and self.host.alive):
            return
        try:
            port = self.selected_port()
        except ValueError:
            self.set_status("invalid_port")
            messagebox.showerror(self.t("invalid_port_title"), self.t("invalid_port"), parent=self.root)
            return
        self._attempt_ports = candidate_ports(port, auto_port)
        self._attempt_auto = auto_port
        self._core_cleanup_unconfirmed = False
        self.phase = "starting"
        self._recover_to_controls = False
        self._ready_seen = False
        self._retry_startup = False
        self._stopped_ack = False
        self._startup_failure = None
        self.default_box.configure(state="disabled")
        self.port_entry.configure(state="disabled")
        self.start_button.configure(state="disabled")
        self.set_status("starting", port=port)
        try:
            self.host = self.host_factory(self.host_command(port, auto_port),
                                          self._attempt_ports, self.version, self.events)
        except OSError:
            self.exit_code = 1
            self._show_start_failure()
            return
        self._startup_alarm = self.root.after(STARTUP_TIMEOUT_MS, self._startup_timeout)

    def _startup_timeout(self) -> None:
        self._startup_alarm = None
        if self.phase == "starting":
            self.phase = "startup_incomplete"
            self.set_status("startup_timeout")
            self._show_running()
            self.quit_button.configure(state="normal", text=self.t("retry"))

    def _clear_alarm(self, name: str) -> None:
        value = getattr(self, name)
        if value is not None:
            self.root.after_cancel(value)
            setattr(self, name, None)

    def _send(self, command: str) -> None:
        if self.host is None or not self.host.alive or self.pending is not None:
            return
        self._cancel_browser_open()
        self.request_id += 1
        self.pending = command, self.request_id
        self.quit_button.configure(state="disabled")
        self.phase = "stopping"
        self.set_status("stopping")
        try:
            self.host.request(command, self.request_id)
        except OSError:
            # A write failure can leave the outcome uncertain as well.
            self._control_timeout()
            return
        self._control_alarm = self.root.after(CONTROL_TIMEOUT_MS, self._control_timeout)

    def _control_timeout(self) -> None:
        self._clear_alarm("_control_alarm")
        if self.pending is None:
            return
        # Preserve the request ID. Recovery queries its recorded outcome;
        # it never repeats an unconfirmed mutation or terminates the child.
        self.phase = "incomplete" if self._ready_seen else "startup_incomplete"
        self.set_status("control_unconfirmed")
        self.quit_button.configure(state="normal", text=self.t("retry"))
        self.root.deiconify()

    def _check_pending(self, *, resume: bool = False) -> None:
        if self.pending is None or self.host is None or not self.host.alive:
            return
        if resume and self._ready_seen and self.pending[0] != "shutdown":
            self._recover_to_controls = True
        if self._control_alarm is not None:
            return
        self.quit_button.configure(state="disabled")
        self.set_status("checking")
        try:
            self.host.request("check_control", self.pending[1])
        except OSError:
            self._control_timeout()
            return
        self._control_alarm = self.root.after(CONTROL_TIMEOUT_MS, self._control_timeout)

    def _incomplete(self, status: str) -> None:
        self._clear_alarm("_control_alarm")
        self.pending = None
        self._recover_to_controls = False
        self.phase = "incomplete" if self._ready_seen else "startup_incomplete"
        self.set_status(status)
        self.root.deiconify()
        self.quit_button.configure(state="normal", text=self.t("retry"))

    def quit(self) -> None:
        if self.pending is not None:
            if self.phase in {"incomplete", "startup_incomplete"}:
                self._check_pending()
            return
        if self.host is None or not self.host.alive:
            if self._ready_seen and not self._stopped_ack:
                if not messagebox.askyesno(self.t("confirm"), self.t("host_lost"), parent=self.root):
                    return
            self._destroy()
            return
        if self.phase == "startup_incomplete" and not self._ready_seen:
            # Retry the failed startup only after our own child has safely
            # stopped. A normal Quit during startup still closes the window.
            self._retry_startup = True
        self._clear_alarm("_startup_alarm")
        self._send("prepare_shutdown")

    def resume(self) -> None:
        # Returning to browser controls is not startup or identity recovery.
        if not self._ready_seen or self.host is None or not self.host.alive:
            return
        if self.phase == "incomplete":
            if self.pending is not None:
                self._check_pending(resume=True)
            else:
                self._send("resume")

    def open_browser(self) -> None:
        if self.phase != "running" or self.pending is not None:
            return
        self._launch_browser()

    def _cancel_browser_open(self) -> None:
        if self._browser_cancel is not None:
            self._browser_cancel.set()
            self._browser_cancel = None

    def _launch_browser(self) -> None:
        owner = self.host
        if (not self._ready_seen or owner is None or owner.port is None
                or not owner.alive or self._browser_cancel is not None):
            return
        cancelled = threading.Event()
        self._browser_cancel = cancelled
        self.set_status("checking")

        def open_owned_browser():
            status = "identity_error"
            try:
                if owner.check_health() and not cancelled.is_set() and owner.alive:
                    status = "browser_failed"
                    if self.browser_open(local_url(owner.port)):
                        status = "running"
            except (OSError, HTTPException, webbrowser.Error):
                pass
            finally:
                # Always release the opener token, even if an unexpected
                # exception escapes. Tk ignores results from superseded owners.
                self.events.put((owner, {"event": "browser_opened", "token": cancelled, "status": status}))

        threading.Thread(target=open_owned_browser, daemon=True, name="wavegen-browser-open").start()

    def drain(self) -> None:
        self._poll_alarm = None
        while not self._closed:
            try:
                owner, event = self.events.get_nowait()
            except Empty:
                break
            if owner is self.host:
                self.handle_event(event)
        if not self._closed:
            self._poll_alarm = self.root.after(50, self.drain)

    def handle_event(self, event: dict) -> None:
        kind = event.get("event")
        if kind == "ready":
            self._clear_alarm("_startup_alarm")
            if self.host is None or self.host.port is None:
                return
            self._ready_seen = True
            if self.phase == "startup_incomplete" and (self.pending is not None or self._retry_startup):
                # Verified readiness does not erase an outstanding startup
                # retry, even if its first control request was not received.
                # Return to controls can now reconcile or resume this Host.
                self.phase = "incomplete"
            if self.host.port != DEFAULT_PORT:
                self.default.set(False)
            self.port.set(str(self.host.port))
            self.url.set(local_url(self.host.port))
            self._show_running()
            # A late readiness result does not override a shutdown request.
            if self.phase in {"starting", "startup_incomplete"} and self.pending is None:
                self.phase = "running"
                self.exit_code = 0
                self.quit_button.configure(state="normal", text=self.t("quit"))
                self.set_status("running", url=self.url.get())
                self._launch_browser()
        elif kind == "startup_failed":
            self._startup_failure = ("port_unavailable" if event.get("code") == "port_unavailable" else "startup_failed")
            self.set_status(self._startup_failure)
        elif kind in {"identity_error", "protocol_error"}:
            self._clear_alarm("_startup_alarm")
            if self.pending is not None:
                self._control_timeout()
            else:
                self._incomplete(kind)
        elif kind == "browser_opened":
            if event.get("token") is not self._browser_cancel:
                return
            self._browser_cancel = None
            if self.phase == "running" and self.pending is None:
                status = event["status"]
                self.set_status(status, **({"url": self.url.get()} if status == "running" else {}))
        elif kind == "pipe_closed":
            # The process-exit event, not EOF, decides final closure.
            if not self._stopped_ack and self._startup_failure is None:
                self.set_status("protocol_error")
        elif kind == "exited":
            self._cancel_browser_open()
            self._clear_alarm("_startup_alarm")
            self._clear_alarm("_control_alarm")
            self.pending = None
            if self._stopped_ack and event.get("returncode") == 0:
                if self._retry_startup:
                    self.exit_code = 1
                    self._show_start_failure()
                else:
                    self._destroy()
            elif self._ready_seen:
                self.exit_code = 1
                self._incomplete("host_lost")
            else:
                self.exit_code = 1
                self._show_start_failure()
        elif self.pending is not None and event.get("request_id") == self.pending[1]:
            command = self.pending[0]
            if kind == "control_unknown":
                self._control_timeout()
            elif kind == "control_not_received":
                # The ordered private pipe has confirmed that the command
                # was not processed. Require a new explicit operator action.
                self._incomplete("control_not_received")
            elif kind == "shutdown_incomplete":
                code = event.get("code")
                return_requested = self._recover_to_controls and command == "prepare_shutdown"
                if code == "core_cleanup_unconfirmed":
                    self._core_cleanup_unconfirmed = True
                status = code if code in {
                    "cleanup_error", "core_cleanup_unconfirmed", "file_cleanup_error",
                } else "shutdown_incomplete"
                self._incomplete(status)
                if return_requested and self._ready_seen:
                    self._send("resume")
                else:
                    messagebox.showerror(self.t("shutdown_incomplete_title"), self.t(status), parent=self.root)
            elif kind == "shutdown_ready" and command == "prepare_shutdown":
                warnings = event.get("warnings")
                if not isinstance(warnings, list) or any(
                    item not in ("live_output_unconfirmed", "simulated_output_unconfirmed")
                    for item in warnings
                ):
                    self._incomplete("protocol_error")
                    return
                self._clear_alarm("_control_alarm")
                self.pending = None
                self.set_status("shutdown_ready")
                warning = "output_warning" if "live_output_unconfirmed" in warnings else "simulated_warning"
                return_requested = self._recover_to_controls
                self._recover_to_controls = False
                if return_requested or (warnings and not messagebox.askyesno(
                    self.t("confirm"), self.t(warning), parent=self.root
                )):
                    self._send("resume")
                else:
                    self._send("shutdown")
            elif kind == "resumed" and command == "resume":
                self._clear_alarm("_control_alarm")
                self.pending = None
                self._recover_to_controls = False
                if self._ready_seen:
                    # Explicit Return cancels a startup retry. A subsequent
                    # ordinary Quit must close rather than restart the Launcher.
                    self._retry_startup = False
                    self.phase = "running"
                    self.quit_button.configure(state="normal", text=self.t("quit"))
                    self.set_status("running", url=self.url.get())
                else:
                    self._incomplete("identity_error")
            elif kind == "stopped" and command == "shutdown":
                self._stopped_ack = True
                # Wait for real child exit, retaining the window on timeout.

    def _destroy(self) -> None:
        self._closed = True
        self._cancel_browser_open()
        self._clear_alarm("_startup_alarm")
        self._clear_alarm("_control_alarm")
        self._clear_alarm("_poll_alarm")
        self.root.destroy()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Wavegen Tool WebUI Launcher")
    parser.add_argument("--version", action="store_true")
    parser.add_argument("--port", type=parse_port)
    parser.add_argument("--auto-port", action="store_true")
    args = parser.parse_args(argv)
    expected_version = version("wavegen-tool")
    if args.version:
        print(f"wavegen-tool-webui-launcher {expected_version}")
        return 0
    initial_port = DEFAULT_PORT if args.port is None else args.port
    root = tk.Tk()
    root.withdraw()
    icon = icon_path("wavegen-icon.ico")
    if sys.platform == "win32" and icon.is_file():
        root.iconbitmap(default=str(icon))
    app = LauncherApp(root, expected_version, initial_port=initial_port)
    root.after(0, lambda: app.start(auto_port=args.auto_port or args.port is None))
    root.mainloop()
    return app.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
