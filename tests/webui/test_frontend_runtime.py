"""Run the browser transport contract in Node, without hardware or a browser."""

import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.frontend_node
def test_frontend_runtime():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is required for frontend_node tests")
    script = Path(__file__).with_name("frontend.test.cjs")
    completed = subprocess.run(
        [node, "--test", str(script)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
