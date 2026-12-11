"""Reject deselection during formal, hardware-free release acceptance."""

import pytest


def pytest_deselected(items):
    if items:
        raise pytest.UsageError("Required release tests must not be deselected")
