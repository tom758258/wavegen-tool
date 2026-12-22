"""Reject unexpected deselection during formal, hardware-free release acceptance.

Only hardware tests and, on Windows, POSIX-only tests may be deselected.
"""

import sys

import pytest


def pytest_deselected(items):
    unexpected = [
        item for item in items
        if item.get_closest_marker("hardware") is None
        and not (sys.platform == "win32" and item.get_closest_marker("posix_only") is not None)
    ]
    if unexpected:
        raise pytest.UsageError("Required release tests must not be deselected")
