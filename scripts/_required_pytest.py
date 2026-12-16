"""Reject unexpected deselection during formal, hardware-free release acceptance.

Only cases explicitly marked ``hardware`` may be deselected by the fixed
``-m "not hardware"`` gate; every other deselection fails the run.
"""

import pytest


def pytest_deselected(items):
    unexpected = [item for item in items
                  if item.get_closest_marker("hardware") is None]
    if unexpected:
        raise pytest.UsageError("Required release tests must not be deselected")
