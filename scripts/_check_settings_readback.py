"""Internal Full Preflight check: configure and query the same simulator."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
import math
from pathlib import Path
import sys
from unittest.mock import patch

from wavegen_tool_cli import cli
from wavegen_tool_core.simulator import Simulated33521BState, SimulatedResourceManagerFactory


def _matches(actual, expected):
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(
            key in actual and _matches(actual[key], value) for key, value in expected.items()
        )
    if isinstance(expected, list):
        return isinstance(actual, list) and len(actual) == len(expected) and all(
            _matches(a, b) for a, b in zip(actual, expected)
        )
    if isinstance(expected, bool):
        return actual is expected
    if isinstance(expected, (int, float)):
        return type(actual) in (int, float) and math.isclose(
            actual, expected, rel_tol=1e-4, abs_tol=1e-12
        )
    return actual == expected


def check(model_id, intent):
    state = Simulated33521BState(model_id=model_id)
    factory = SimulatedResourceManagerFactory(state)

    def run(arguments):
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            code = cli.main([*arguments, "--model", model_id, "--simulate", "--json"])
        payload = json.loads(stdout.getvalue())
        if code != 0 or payload.get("success") is not True:
            raise RuntimeError(f"Simulator command failed: {arguments[0]}")
        return payload

    checks = 0
    with patch.object(cli, "_simulated_target", return_value=(factory.resource_name, factory)):
        for step in intent["steps"]:
            run(step["arguments"])
            for key in ("settings_expected", "advanced_expected"):
                if key not in step:
                    continue
                expected = dict(step[key])
                command = expected.pop("command", "readback-advanced")
                arguments = [command]
                if command != "readback-sync":
                    arguments += ["--channel", str(intent["channel"])]
                before = deepcopy(state.__dict__)
                result = run(arguments)
                if not _matches(result, expected):
                    raise RuntimeError(f"Independent simulator settings mismatch: {command}")
                if before != state.__dict__:
                    raise RuntimeError(f"Readback modified simulator state: {command}")
                checks += 1
    return checks


if __name__ == "__main__":
    count = check(sys.argv[1], json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")))
    print(json.dumps({"success": True, "checks": count}))
