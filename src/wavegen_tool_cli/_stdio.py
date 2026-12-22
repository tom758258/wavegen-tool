"""Keep failed process streams from overriding the CLI exit status."""

import io
import os
import sys
from typing import TextIO


def discard_failed_buffer(stream: TextIO) -> None:
    # CPython retries buffered writes at shutdown (possibly exiting with 120).
    # Redirect only the failed original process descriptor, never a caller's stream.
    if stream is None or (stream is not sys.__stdout__ and stream is not sys.__stderr__):
        return
    try:
        fd = stream.fileno()
        if fd in (1, 2):
            with open(os.devnull, "wb") as sink:
                os.dup2(sink.fileno(), fd)
    except (OSError, ValueError):
        pass


def diagnostic(message: str) -> None:
    stream = sys.stderr
    if stream is not None:
        try:
            stream.write(message)
            stream.flush()
        except (OSError, ValueError):
            discard_failed_buffer(stream)


def write_event(line: str) -> None:
    stream = sys.stdout
    if stream is None:
        raise BrokenPipeError("Worker stdout is unavailable.")
    # With python -u, TextIOWrapper silently ignores short raw writes and EAGAIN.
    raw = getattr(stream, "buffer", None)
    if isinstance(raw, io.FileIO):
        data = (line + os.linesep).encode(stream.encoding, stream.errors)
        if raw.write(data) != len(data):
            raise BlockingIOError("Incomplete Worker event write.")
    else:
        print(line, file=stream, flush=True)
