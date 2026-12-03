"""Real owned Host lifecycle over local pipes; no instrument access."""
import errno
from importlib.metadata import version
from queue import Queue
import socket
import time

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("tkinter")

from wavegen_tool_webui import host  # noqa: E402
from wavegen_tool_webui.launcher import (  # noqa: E402
    OwnedHost, candidate_ports, source_host_command, verify_health,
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
            child.request("resume", 2)
            assert receive(events, "resumed")["request_id"] == 2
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
