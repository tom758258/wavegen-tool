"""Use real subprocesses to include CPython's shutdown flush in exit checks."""

import json
import os
import socket
import subprocess
import sys

import pytest


_CLI = [
    sys.executable, "-E", "-s", "-c",
    "import sys; sys.path.insert(0, 'src'); from wavegen_tool_cli.cli import main; sys.exit(main())",
]


def _run(*args, broken="stderr"):
    reader, writer = os.pipe()
    os.close(reader)
    with os.fdopen(writer, "wb") as pipe:
        return subprocess.run(
            [*_CLI, *args],
            stdout=pipe if broken == "stdout" else subprocess.PIPE,
            stderr=pipe if broken == "stderr" else subprocess.PIPE,
            timeout=10,
        )


def test_broken_stderr_preserves_usage_exit():
    result = _run("configure-sine", "--model", "invalid")
    assert result.returncode == 2 and result.stdout == b""


def test_broken_stderr_preserves_worker_startup_error():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        result = _run("worker", "--mode", "simulate", "--control-port",
                      str(listener.getsockname()[1]))
    assert result.returncode == 3
    error, summary = map(json.loads, result.stdout.splitlines())
    assert error["event"] == "error" and error["fatal"] is True
    assert summary["event"] == "summary" and summary["exit_code"] == 3


def test_broken_stdout_prevents_worker_startup():
    assert _run("worker", "--mode", "simulate", broken="stdout").returncode == 3


@pytest.mark.posix_only
@pytest.mark.skipif(os.name != "posix", reason="requires a nonblocking POSIX pipe")
@pytest.mark.parametrize("unbuffered", [False, True])
def test_full_stdout_pipe_cannot_report_ready(unbuffered):
    reader, writer = os.pipe()
    with os.fdopen(reader, "rb"), os.fdopen(writer, "wb") as pipe:
        os.set_blocking(writer, False)
        with pytest.raises(BlockingIOError):
            while True:
                os.write(writer, b"x" * 4096)
        command = [*_CLI, "worker", "--mode", "simulate"]
        if unbuffered:
            command.insert(1, "-u")
        result = subprocess.run(command, stdout=pipe, stderr=subprocess.PIPE, timeout=10)
    assert result.returncode == 3
