"""Run the browser transport contract in Node, without hardware or a browser."""

import runpy
import shutil
import subprocess
from pathlib import Path

import pytest

verify_node_report = runpy.run_path(str(
    Path(__file__).resolve().parents[2] / "scripts/release_test_evidence.py"
))["verify_node_report"]


def _run_frontend_tests(script):
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is required for frontend_node tests")
    completed = subprocess.run(
        [node, "--test", "--test-reporter=tap", str(script)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    verify_node_report(completed.stdout)


@pytest.mark.frontend_node
def test_frontend_runtime():
    _run_frontend_tests(Path(__file__).with_name("frontend.test.cjs"))


@pytest.mark.frontend_node
@pytest.mark.parametrize("directive", ["skip", "todo"])
def test_frontend_runtime_rejects_incomplete_node_report(tmp_path, directive):
    script = tmp_path / "frontend.test.cjs"
    script.write_text(
        "const test = require('node:test');\n"
        "test('passed', () => {});\n"
        f"test.{directive}('incomplete', () => {{}});\n",
        encoding="utf-8",
    )
    with pytest.raises(RuntimeError, match="Required Node tests"):
        _run_frontend_tests(script)
