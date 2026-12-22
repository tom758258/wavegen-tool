from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]
PREFLIGHT_SCRIPT = REPO_ROOT / "scripts" / "preflight-cli.ps1"
LIVE_SCRIPT = REPO_ROOT / "scripts" / "live-cli-check.ps1"
POWERSHELL = shutil.which("powershell")
USB_SERIAL = "SYNTHETIC123"
USB_RESOURCE = f"USB0::0x0957::0x0000::{USB_SERIAL}::INSTR"
TCPIP_HOST = "synthetic.invalid"
TCPIP_RESOURCE = f"TCPIP0::{TCPIP_HOST}::inst0::INSTR"


@pytest.fixture
def artifact_root() -> Path:
    root = REPO_ROOT / ".tmp_tests" / f"validation_scripts_{uuid.uuid4().hex}"
    root.mkdir(parents=True)
    try:
        yield root
    finally:
        shutil.rmtree(root, ignore_errors=True)


@pytest.fixture
def fake_git(monkeypatch):
    root = REPO_ROOT / ".tmp_tests" / f"fake_git_{uuid.uuid4().hex}"
    root.mkdir(parents=True)
    head = "a" * 40

    def configure(*, dirty=False, head_exit=0, status_exit=0):
        (root / "git.cmd").write_text(
            '@echo off\nif "%~3"=="rev-parse" (\n'
            f'  echo {head}\n  exit /b {head_exit}\n)\n'
            'if "%~3"=="status" (\n'
            + ('  echo  M tracked-source.py\n' if dirty else '')
            + f'  exit /b {status_exit}\n)\nexit /b 1\n',
            encoding="utf-8",
        )
        return head

    configure()
    monkeypatch.setenv("PATH", str(root) + os.pathsep + os.environ["PATH"])
    try:
        yield configure
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _run_script(
    script: Path,
    artifact_root: Path,
    *arguments: str,
    python: str | Path = sys.executable,
    stdin: str | None = None,
) -> subprocess.CompletedProcess[str]:
    if POWERSHELL is None:
        pytest.skip("Windows PowerShell is unavailable")
    return subprocess.run(
        [
            POWERSHELL,
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script),
            *arguments,
            "-Python",
            str(python),
            "-OutputRoot",
            str(artifact_root),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        input=stdin,
        check=False,
        timeout=180,
    )


def _only_run(artifact_root: Path) -> Path:
    runs = sorted(path for path in artifact_root.iterdir() if path.name.startswith("run_"))
    assert len(runs) == 1
    return runs[0]


def _read_report(run_root: Path, visibility: str = "shareable") -> dict[str, object]:
    return json.loads(
        (run_root / visibility / "report.json").read_text(encoding="utf-8")
    )


def test_preflight_all_uses_capability_driven_channel_coverage(
    artifact_root: Path,
) -> None:
    result = _run_script(PREFLIGHT_SCRIPT, artifact_root, "-Target", "all")

    assert result.returncode == 0, result.stdout + result.stderr
    run_root = _only_run(artifact_root)
    report = _read_report(run_root)
    target_results = {
        item["expected_model"]: item for item in report["target_results"]
    }
    assert report["suite"] == "smoke"
    assert report["status"] == "PASS"
    assert report["targets"] == [
        "keysight-33510b",
        "keysight-33512b",
        "keysight-33521b",
    ]
    assert target_results["keysight-33510b"]["channel_count"] == 2
    assert target_results["keysight-33510b"]["channels_tested"] == [1, 2]
    assert target_results["keysight-33512b"]["channel_count"] == 2
    assert target_results["keysight-33512b"]["channels_tested"] == [1, 2]
    assert target_results["keysight-33521b"]["channel_count"] == 1
    assert target_results["keysight-33521b"]["channels_tested"] == [1]
    case_names = {case["name"] for case in report["cases"]}
    for model_id, channels in {
        "keysight-33510b": (1, 2),
        "keysight-33512b": (1, 2),
        "keysight-33521b": (1,),
    }.items():
        for channel in channels:
            assert f"{model_id}/ch{channel}-sine-dry-run" in case_names
            assert f"{model_id}/ch{channel}-sine-simulate" in case_names
    assert report["validation_mode"] == "no-hardware-cli-preflight"
    assert report["hardware_touched"] is False
    assert report["visa_io_performed"] is False
    assert "detected_model" not in report
    assert (run_root / "shareable" / "report.json").is_file()
    shareable = _read_report(run_root, "shareable")
    assert shareable["target_results"][0]["channels_tested"] == [1, 2]
    assert shareable["private_raw_artifacts_retained"] is False
    assert not (run_root / "private").exists()
    assert {file.name for file in (run_root / "shareable").iterdir()} == {"report.json", "summary.md"}


def test_preflight_unknown_target_fails_closed(artifact_root: Path) -> None:
    result = _run_script(
        PREFLIGHT_SCRIPT,
        artifact_root,
        "-Target",
        "keysight-unknown",
    )

    assert result.returncode == 2
    assert "Unsupported target" in result.stderr
    assert list(artifact_root.iterdir()) == []


def test_preflight_capability_failure_marks_channel_stages_na(
    artifact_root: Path,
) -> None:
    missing_python = artifact_root / "missing-python.exe"
    result = _run_script(
        PREFLIGHT_SCRIPT,
        artifact_root,
        "-Target",
        "keysight-33521b",
        python=missing_python,
    )

    assert result.returncode == 1
    report = _read_report(_only_run(artifact_root))
    statuses = {case["name"]: case["status"] for case in report["cases"]}
    assert statuses["keysight-33521b/capabilities"] == "FAIL"
    assert statuses["keysight-33521b/channel-sine-dry-run"] == "N/A"
    assert statuses["keysight-33521b/channel-sine-simulate"] == "N/A"
    assert not any("/ch1-" in name for name in statuses)
    assert report["target_results"][0]["channel_count"] is None


@pytest.mark.parametrize(
    ("model_id", "expected_channels", "unexpected_case"),
    [
        ("keysight-33512b", [1, 2], None),
        ("keysight-33521b", [1], "ch2/sine-config"),
    ],
)
def test_live_plan_only_is_hardware_free_and_capability_driven(
    artifact_root: Path,
    model_id: str,
    expected_channels: list[int],
    unexpected_case: str | None,
) -> None:
    result = _run_script(
        LIVE_SCRIPT,
        artifact_root,
        "-Target",
        model_id,
        "-Connection",
        "usb",
        "-Resource",
        USB_RESOURCE,
        "-PlanOnly",
    )

    assert result.returncode == 0, result.stdout + result.stderr
    run_root = _only_run(artifact_root)
    report = _read_report(run_root)
    assert report["suite"] == "smoke"
    assert report["status"] == "PASS"
    assert report["validation_mode"] == "live-plan-only"
    assert report["hardware_touched"] is False
    assert report["visa_io_performed"] is False
    assert report["channels_planned"] == expected_channels
    assert report["channels_tested"] == []
    assert "detected_model" not in report
    assert "Wavegen Tool Live CLI Validation" in result.stdout
    assert f"Target: {model_id}" in result.stdout
    assert "Connection: usb" in result.stdout
    assert "Backend: system" in result.stdout
    assert "Resource: <redacted-resource>" in result.stdout
    assert "The runner commands each exercised channel OFF after validation." in result.stdout
    assert "Best-effort OFF cleanup is attempted after failures." in result.stdout
    assert f"Channels: {', '.join(map(str, expected_channels))}" in result.stdout
    assert "Validation cases:" in result.stdout
    assert "identity" in result.stdout
    assert "baseline-error-drain" in result.stdout
    assert "Representative waveform:" in result.stdout
    assert "Frequency: 1000 Hz" in result.stdout
    assert "Amplitude: 0.1 Vpp" in result.stdout
    assert "Offset: 0 V" in result.stdout
    assert "Phase: 0 deg" in result.stdout
    assert "Load: 50 ohm" in result.stdout
    assert "Output ON will not be used" in result.stdout
    assert "No reset, preset or recall is performed" in result.stdout
    assert "Coupling or tracking is not changed automatically" in result.stdout
    assert "hardware_touched=false" in result.stdout
    assert "visa_io_performed=false" in result.stdout
    assert "Result: PLANNED" in result.stdout
    assert "Shareable report:" in result.stdout
    assert "Shareable summary:" in result.stdout
    for channel in expected_channels:
        assert f"ch{channel}/sine-config" in report["planned_cases"]
        assert f"ch{channel}/sine-config" in result.stdout
        assert f"ch{channel}/sine-readback" in result.stdout
    if unexpected_case is not None:
        assert unexpected_case not in report["planned_cases"]
    shareable_root = run_root / "shareable"
    assert (shareable_root / "report.json").is_file()
    assert str(shareable_root / "report.json") in result.stdout
    assert str(shareable_root / "summary.md") in result.stdout
    shareable_text = "\n".join(
        path.read_text(encoding="utf-8", errors="replace")
        for path in shareable_root.rglob("*")
        if path.is_file()
    )
    assert USB_RESOURCE not in shareable_text
    assert "SYNTHETIC123" not in shareable_text
    shareable = _read_report(run_root, "shareable")
    assert shareable["channels_planned"] == expected_channels
    assert shareable["candidate_evidence_only"] is True
    assert shareable["promotes_live_support"] is False


def test_live_redirected_stdin_cannot_authorize_hardware(
    artifact_root: Path,
) -> None:
    result = _run_script(
        LIVE_SCRIPT,
        artifact_root,
        "-Target",
        "keysight-33512b",
        "-Connection",
        "usb",
        "-Resource",
        USB_RESOURCE,
        stdin="\n",
    )

    assert result.returncode == 2, result.stdout + result.stderr
    assert "redirected stdin is rejected" in result.stdout
    assert "Wavegen Tool Live CLI Validation" in result.stdout
    assert "Target: keysight-33512b" in result.stdout
    assert "Connection: usb" in result.stdout
    assert "Backend: system" in result.stdout
    assert "Channels: 1, 2" in result.stdout
    assert "Validation cases:" in result.stdout
    assert "ch1/sine-config" in result.stdout
    assert "ch2/sine-readback" in result.stdout
    assert "Frequency: 1000 Hz" in result.stdout
    assert "Amplitude: 0.1 Vpp" in result.stdout
    assert "Output ON will not be used" in result.stdout
    assert "Resource: " + USB_RESOURCE in result.stdout
    assert "Resource: <redacted-resource>" not in result.stdout
    assert "The runner commands each exercised channel OFF after validation." in result.stdout
    assert "Best-effort OFF cleanup is attempted after failures." in result.stdout
    assert "No reset, preset or recall is performed" in result.stdout
    assert "Coupling or tracking is not changed automatically" in result.stdout
    assert "Result: CANCELLED" in result.stdout
    assert "Shareable report:" in result.stdout
    assert "Shareable summary:" in result.stdout
    run_root = _only_run(artifact_root)
    report = _read_report(run_root)
    assert report["status"] == "CANCELLED"
    assert report["hardware_touched"] is False
    assert report["visa_io_performed"] is False
    assert (run_root / "shareable" / "report.json").is_file()
    assert str(run_root / "shareable" / "report.json") in result.stdout
    assert str(run_root / "shareable" / "summary.md") in result.stdout
    assert not (run_root / "private").exists()


@pytest.mark.parametrize(
    ("arguments", "expected_error"),
    [
        (
            [
                "-Target",
                "all",
                "-Connection",
                "usb",
                "-Resource",
                USB_RESOURCE,
                "-PlanOnly",
            ],
            "single canonical target",
        ),
        (
            [
                "-Target",
                "keysight-33512b",
                "-Suite",
                "full",
                "-Connection",
                "usb",
                "-Resource",
                TCPIP_RESOURCE,
                "-PlanOnly",
            ],
            "does not match",
        ),
        (
            [
                "-Target",
                "keysight-33512b",
                "-Suite",
                "full",
                "-Connection",
                "tcpip",
                "-Resource",
                USB_RESOURCE,
                "-PlanOnly",
            ],
            "does not match",
        ),
    ],
)
def test_live_usage_failures_are_rejected_before_hardware(
    artifact_root: Path,
    arguments: list[str],
    expected_error: str,
) -> None:
    result = _run_script(LIVE_SCRIPT, artifact_root, *arguments)

    assert result.returncode == 2
    assert expected_error in result.stderr
    assert list(artifact_root.iterdir()) == []


@pytest.mark.parametrize("script", [PREFLIGHT_SCRIPT, LIVE_SCRIPT])
def test_invalid_suite_fails_before_artifacts(script, artifact_root):
    arguments = ["-Target", "keysight-33521b", "-Suite", "unknown"]
    if script == LIVE_SCRIPT:
        arguments += ["-Connection", "usb", "-Resource", USB_RESOURCE, "-PlanOnly"]
    result = _run_script(script, artifact_root, *arguments)
    assert result.returncode != 0
    assert not list(artifact_root.iterdir())


def test_explicit_smoke(artifact_root, fake_git):
    fake_git(dirty=True)
    result = _run_script(
        LIVE_SCRIPT, artifact_root, "-Target", "keysight-33521b", "-Suite", "smoke",
        "-Connection", "usb", "-Resource", USB_RESOURCE, "-PlanOnly",
    )
    assert result.returncode == 0, result.stdout + result.stderr
    report = _read_report(_only_run(artifact_root))
    assert report["suite"] == "smoke"
    assert "ch1/sine-config" in report["planned_cases"]
    assert "Output ON will not be used" in result.stdout



def _preflight_diagnostics(artifact_root: Path) -> str:
    # Only sanitized, shareable failure reasons enter CI assertion output.
    reports = sorted((artifact_root / "_preflight").glob("run_*/shareable/report.json"))
    if not reports:
        return " (no preflight shareable report)"
    report = json.loads(reports[-1].read_text(encoding="utf-8"))
    failures = [
        {"name": case["name"], "failure_reasons": case.get("failure_reasons", [])}
        for case in report["cases"] if case["status"] != "PASS"
    ]
    return " preflight failures=" + json.dumps(failures[:16], ensure_ascii=False)


@pytest.fixture
def no_visa_guard(artifact_root, monkeypatch):
    # This integration checks inventory, command execution, cleanup and evidence,
    # not elapsed wall-clock time. Preserve declared waits and results, using a
    # no-op sleep only in one-shot simulated software-sequence processes.
    # Dedicated sequence/workflow timing and cancellation checks are unaffected.
    # Any unexpected attempt to construct VISA fails the subprocess and leaves a marker.
    guard = artifact_root / "guard"
    guard.mkdir()
    marker = guard / "visa-attempt"
    (guard / "sitecustomize.py").write_text(
        "import pyvisa\nfrom pathlib import Path\n"
        "def forbidden(*args, **kwargs):\n"
        f"    Path({str(marker)!r}).touch()\n"
        "    raise AssertionError('VISA forbidden in PlanOnly')\n"
        "pyvisa.ResourceManager = forbidden\n"
        "import sys, time\n"
        "if 'run-software-sequence' in sys.argv and '--simulate' in sys.argv:\n"
        "    time.sleep = lambda seconds: None\n", encoding="utf-8",
    )
    monkeypatch.setenv("PYTHONPATH", str(guard))
    return marker


def _assert_full_plan_report(
    artifact_root, result, model, channels, connection, resource, private_token, *, complete,
    backend="system",
):
    assert result.returncode == 0, result.stdout + result.stderr + _preflight_diagnostics(artifact_root)
    run = _only_run(artifact_root)
    report = _read_report(run)
    assert report["suite"] == "full"
    assert report["status"] == "PASS"
    assert report["git_head"] == "a" * 40
    assert report["git_clean"] is True
    assert report["expected_model"] == f"keysight-{model}"
    assert report["hardware_touched"] is False
    assert report["visa_io_performed"] is False
    assert report["channels_planned"] == channels
    assert report["channels_tested"] == []
    assert report["connection"] == connection
    assert report["backend"] == backend
    assert report["resource"] == "<redacted-resource>"
    assert "Windows PowerShell" in report["reference_environment"]
    assert f"explicit {connection.upper()} resource" in report["reference_environment"]
    assert f"Backend {backend}" in report["reference_environment"]
    wrapper = "@ivi" if backend == "system" else "@py"
    assert f"explicit VISA wrapper {wrapper}" in report["reference_environment"]
    assert f"Backend: {backend}" in result.stdout
    # The authorization prompt describes actual Real Full behavior.
    assert "reset clears residual Tracking, Coupling, or Combine" in result.stdout
    assert "previous instrument settings are not restored" in result.stdout
    assert "Coupling or tracking is not changed automatically" not in result.stdout
    if len(channels) == 2:
        assert "Dual-channel safe-off uses Group OFF" in result.stdout
    else:
        assert "Dual-channel safe-off uses Group OFF" not in result.stdout
    inventory = report["full_inventory"]
    assert len(report["planned_cases"]) == len(inventory) + 5 + 2 * len(channels)
    assert {case["name"] for case in inventory} <= set(report["planned_cases"])
    assert all(case["required"] for case in inventory)
    assert {case["channel"] for case in inventory} == set(channels)
    assert {case["name"] for case in inventory if case["observation"]}.isdisjoint(
        case["name"] for case in report["cases"]
    )
    text = "\n".join(path.read_text(encoding="utf-8") for path in (run / "shareable").rglob("*") if path.is_file())
    for private in (resource, private_token, str(REPO_ROOT), str(run)):
        assert private not in text
    assert resource not in result.stdout
    assert private_token not in result.stdout
    assert _read_report(run, "shareable")["promotes_live_support"] is False
    preflight = next((artifact_root / "_preflight").glob("run_*/shareable/report.json"))
    # Established artifact layout: no extra layer between _preflight and
    # the run directory.
    assert preflight.parent.parent.parent.name == "_preflight"
    assert preflight.parent.parent.name.startswith("run_")
    readiness = json.loads(preflight.read_text(encoding="utf-8"))
    assert readiness["suite"] == "full" and readiness["status"] == "PASS"
    assert readiness["hardware_touched"] is False
    assert readiness["visa_io_performed"] is False
    assert readiness["git_head"] == report["git_head"]
    assert readiness["git_clean"] is True
    assert report["complete_mode_selection"] is complete
    assert readiness["complete_mode_selection"] is complete
    assert readiness["selected_modes"] == report["selected_modes"]
    return report, readiness


def test_full_plan_inventory_and_privacy(artifact_root, fake_git, no_visa_guard):
    # The broadest registered profile covers shared Full recipes, CH2 parity
    # and joint operations in an actual runner. Other profiles retain exact
    # inventory checks and representative real CLI subprocess integration.
    model = "33512b"
    result = _run_script(
        LIVE_SCRIPT, artifact_root, "-Target", f"keysight-{model}", "-Suite", "full",
        "-Connection", "usb", "-Resource", USB_RESOURCE, "-PlanOnly",
    )
    assert not no_visa_guard.exists()
    report, readiness = _assert_full_plan_report(
        artifact_root, result, model, [1, 2], "usb", USB_RESOURCE, USB_SERIAL, complete=True,
    )
    _assert_full_inventory(report["full_inventory"], model, [1, 2])
    _assert_full_recipe_details(report, readiness)
    _assert_basic_workflow_details(report, readiness)


def _assert_full_inventory(inventory, model, channels):
    expected_primary = {
        "status",
        "static-sine", "static-square", "static-ramp", "static-triangle",
        "static-pulse", "static-dc", "static-noise", "static-prbs",
        "static-prbs-pn7", "static-prbs-pn11", "static-prbs-pn15",
        "static-prbs-pn20", "static-prbs-pn23",
        "modulation-am", "modulation-am-dssc", "modulation-fm", "modulation-pm",
        "modulation-fsk", "modulation-bpsk", "modulation-pwm", "modulation-sum",
        "modulation-am-square", "modulation-fm-ramp", "modulation-pm-triangle",
        "modulation-fsk-square", "modulation-bpsk-triangle", "modulation-pwm-pulse",
        "modulation-sum-pulse",
        "burst-immediate", "burst-bus", "burst-timer", "burst-external", "burst-gated",
        "burst-external-negative", "burst-gated-inverted",
        "burst-counted-start-phase", "burst-gated-start-phase",
        "burst-square", "burst-ramp", "burst-triangle", "burst-prbs",
        "sweep-sine-linear", "sweep-sine-logarithmic", "sweep-sine-bus", "sweep-sine-timer",
        "sweep-square-linear", "sweep-ramp-linear", "sweep-triangle-linear",
        "sweep-square-logarithmic", "sweep-ramp-logarithmic", "sweep-triangle-logarithmic",
        "sweep-external-positive", "sweep-external-negative",
        "list-transition-cw-recovery", "list-bus-trigger", "configure-output", "output-control",
        "sync-configuration", "sync-control",
        "software-sequence-basic", "software-sequence-advanced",
        "timed-output", "amplitude-ramp", "output-cycle", "waveform-sequence",
        "frequency-step", "quick-output-preset",
        "amplitude-ramp-descending", "frequency-step-descending",
        "quick-output-preset-sine", "quick-output-preset-triangle",
    }
    expected_parity = {
        "status", "static-sine", "modulation-am", "burst-immediate",
        "sweep-sine-linear", "list-transition-cw-recovery", "configure-output", "output-control",
        "sync-configuration", "software-sequence-advanced",
    }
    if model != "33510b":
        expected_primary |= {
            "arbitrary-upload-configure", "arbitrary-clear", "arbitrary-builtin-select",
            "sequence-bus", "sequence-bus-functional", "sequence-external",
            "sequence-external-negative", "software-sequence-arbitrary",
        }
        expected_primary |= {
            f"arbitrary-builtin-{name}" for name in (
                "cardiac", "exp-rise", "exp-fall", "gaussian", "haversine",
                "lorentz", "d-lorentz", "neg-ramp",
            )
        }
        if model == "33512b":
            expected_parity |= {"arbitrary-upload-configure", "sequence-bus"}
    if 2 in channels:
        expected_primary |= {"software-sequence-dual-channel"} | {
            f"dual-channel-{name}" for name in (
                "phase-output", "bus-trigger", "frequency-ratio-offset", "voltage-coupling",
                "tracking-on", "tracking-invert", "modulation-am", "modulation-fm",
                "modulation-pm", "modulation-pwm", "modulation-sum", "combine-ch1", "combine-ch2",
            )
        }
    else:
        expected_primary.add("static-phase-sync")
    primary = [case for case in inventory if case["channel"] == 1]
    secondary = [case for case in inventory if case["channel"] == 2]
    assert {case["name"] for case in primary} == {f"ch1/{name}" for name in expected_primary}
    assert {case["name"] for case in secondary} == (
        {f"ch2/{name}" for name in expected_parity} if 2 in channels else set()
    )
    pulse = next(case for case in primary if case["name"] == "ch1/static-pulse")["steps"][0]["arguments"]
    assert pulse[pulse.index("--leading-edge-s") + 1] == "0.00000004"
    assert pulse[pulse.index("--trailing-edge-s") + 1] == "0.00000006"
    assert "--edge-time-s" not in pulse
    pulse_settings = next(case for case in primary if case["name"] == "ch1/static-pulse")["steps"][0]["settings_expected"]
    assert pulse_settings["command"] == "readback-waveform"
    assert pulse_settings["settings"]["leading_edge_s"] == pytest.approx(4e-8)
    assert pulse_settings["settings"]["trailing_edge_s"] == pytest.approx(6e-8)
    output_steps = next(case for case in primary if case["name"] == "ch1/configure-output")["steps"]
    retained = output_steps[-1]["settings_expected"]["settings"]
    assert retained["voltage_limits_enabled"] is False
    assert retained["voltage_limit_low"] == -1
    assert retained["voltage_limit_high"] == 1
    assert output_steps[-2]["settings_expected"]["settings"]["voltage_limits_enabled"] is True
    pwm = next(case for case in primary if case["name"] == "ch1/modulation-pwm")["steps"][0]["arguments"]
    assert pwm[pwm.index("--edge-time-s") + 1] == "0.00000005"
    assert "--leading-edge-s" not in pwm and "--trailing-edge-s" not in pwm
    assert {case["channel"] for case in inventory} == set(channels)
    assert len({case["name"] for case in inventory}) == len(inventory)
    assert all(case["required"] for case in inventory)
    assert "readback-advanced" not in {case["name"] for case in inventory}
    for case in inventory:
        for step in case["steps"]:
            if "--verify-readback" in step["arguments"]:
                assert step["advanced_expected"]["advanced_mode"] != "CW"
    assert next(
        case for case in inventory
        if case["name"] == "ch1/list-transition-cw-recovery"
    )["steps"][-1]["advanced_expected"]["advanced_mode"] == "CW"
    transition = next(case for case in inventory if case["name"] == "ch1/list-transition-cw-recovery")
    assert [step["arguments"][0] for step in transition["steps"]] == [
        "configure-sine-list-sweep", "configure-square-list-sweep",
        "configure-ramp-list-sweep", "configure-triangle-list-sweep", "configure-sine",
    ]
    list_bus = next(case for case in primary if case["name"] == "ch1/list-bus-trigger")
    list_bus_args = list_bus["steps"][0]["arguments"]
    assert list_bus_args[list_bus_args.index("--frequencies-hz") + 1] == "2,5,8"
    assert sum(step["arguments"][0] == "trigger" for step in list_bus["steps"]) == 3
    sweep_names = {
        "sweep-sine-linear", "sweep-sine-logarithmic", "sweep-sine-bus",
        "sweep-sine-timer", "sweep-square-linear", "sweep-ramp-linear",
        "sweep-triangle-linear", "sweep-external-positive", "sweep-external-negative",
        "sweep-square-logarithmic", "sweep-ramp-logarithmic", "sweep-triangle-logarithmic",
    }
    for case in primary:
        if case["name"].split("/", 1)[1] in sweep_names:
            args = case["steps"][0]["arguments"]
            assert args[args.index("--start-frequency-hz") + 1] == "2"
            assert args[args.index("--stop-frequency-hz") + 1] == "8"
    holds = {
        "ch1/burst-bus": 5, "ch1/burst-timer": 14,
        "ch1/sweep-sine-bus": 7, "ch1/sweep-sine-timer": 7, "ch1/list-bus-trigger": 4,
    }
    if model != "33510b":
        holds["ch1/sequence-bus-functional"] = 8
    assert {case["name"]: case["hold_seconds"] for case in inventory if case.get("hold_seconds")} == holds
    for case in inventory:
        turns_on = any(
            step["arguments"][:3] == ["output", "--state", "on"]
            or step.get("sequence_intent", {}).get("output_on") is True
            or step.get("workflow_intent", {}).get("output_on") is True
            for step in case["steps"]
        )
        assert case["allow_output_on"] is turns_on
    observed = {case["name"] for case in inventory if case["observation"]}
    assert observed == {
        "ch1/burst-external", "ch1/burst-external-negative", "ch1/burst-gated",
        "ch1/burst-gated-inverted", "ch1/sweep-external-positive", "ch1/sweep-external-negative",
    } | ({"ch1/sequence-external", "ch1/sequence-external-negative"} if model != "33510b" else set())


def test_full_inventory_for_other_capability_profiles(artifact_root):
    # Reuse the production inventory/filter helpers in one PowerShell process.
    # No synthetic PASS reports, CLI replay or change to the actual Full suite.
    from wavegen_tool_core.capabilities import capabilities_for_model_id

    profiles = {}
    for model, channels in (("33521b", [1]), ("33510b", [1, 2])):
        capability = capabilities_for_model_id(f"keysight-{model}")
        assert capability is not None
        assert capability.channel_count == len(channels)
        profiles[model] = {
            "channel_count": capability.channel_count,
            "max_arbitrary_sample_rate_hz": capability.max_arbitrary_sample_rate_hz,
        }
    result = _run_powershell_test(artifact_root, r'''
$profiles = 'PROFILES_JSON' | ConvertFrom-Json
$root = 'ARTIFACT_ROOT'
$inventories = @{}
foreach ($entry in $profiles.PSObject.Properties) {
    $capability = $entry.Value
    $modes = @(Get-ApplicableValidationModes -Modes $script:FullValidationModes -Capabilities $capability)
    $directory = Join-Path $root $entry.Name
    $fixtures = if ($null -ne $capability.max_arbitrary_sample_rate_hz) {
        New-ArbitraryValidationFixtures -Directory $directory
    } else { $null }
    $inventories[$entry.Name] = @(Get-FullValidationInventory -Channels @(1..($capability.channel_count)) `
        -Modes $modes -ArbitraryFixtures $fixtures -SequenceFixtureDirectory $directory)
}
Write-Output ('RESULT:' + ($inventories | ConvertTo-Json -Depth 12 -Compress))
'''.replace("PROFILES_JSON", json.dumps(profiles)).replace(
        "ARTIFACT_ROOT", str(artifact_root).replace("'", "''"),
    ))
    assert set(result) == set(profiles)
    _assert_full_inventory(result["33521b"], "33521b", [1])
    _assert_full_inventory(result["33510b"], "33510b", [1, 2])


def _assert_full_recipe_details(report, readiness):
    # Reuse the complete dual-channel run for recipe-level assertions. Subset
    # selection itself is covered by the inventory helper and representative runners.
    recipes = {recipe["name"]: recipe for recipe in report["full_inventory"]}
    for name, phase in (
        ("ch1/burst-immediate", 0),
        ("ch1/burst-counted-start-phase", 90),
        ("ch1/burst-gated-start-phase", 45.1),
    ):
        recipe = recipes[name]
        configure, = recipe["steps"]
        assert recipe["observation"] is None
        assert configure["result"]["burst_start_phase_deg"] == phase
        assert configure["advanced_expected"]["settings"]["phase_deg"] == phase
        assert "--verify-readback" in configure["arguments"]

    cases = {case["name"].split("/", 1)[1]: case["status"] for case in readiness["cases"]}
    assert cases["ch1/burst-invalid-start-phase-dry-run"] == "PASS"
    for name in ("ch1/burst-counted-start-phase", "ch1/burst-gated-start-phase"):
        assert cases[f"{name}/step1-dry-run"] == "PASS"
        assert cases[f"{name}/step1-simulate"] == "PASS"

    assert {"sync/initial-safe-off", "sync/final-safe-off"} <= set(report["planned_cases"])
    control = next(x for x in report["full_inventory"] if x["name"] == "ch1/sync-control")
    assert [step["arguments"] for step in control["steps"]] == [
        ["sync-output", "--state", "on"], ["sync-output", "--state", "off"],
    ]

    sync_stages = {
        case["name"].split("/", 1)[1]: case["status"]
        for case in readiness["cases"] if "/ch1/sync-" in case["name"]
    }
    assert sync_stages == {
        **{
            f"ch1/sync-configuration/step{step}-{execution}": "PASS"
            for step in (1, 2, 3) for execution in ("dry-run", "simulate")
        },
        "ch1/sync-configuration/independent-readback-simulate": "PASS",
        "ch1/sync-control/step1-simulate": "PASS",
        "ch1/sync-control/step2-simulate": "PASS",
    }

    for slope, idle in (("positive", "low"), ("negative", "high")):
        name = f"ch1/sweep-external-{slope}"
        recipe = next(case for case in report["full_inventory"] if case["name"] == name)
        configure, output = recipe["steps"]
        assert recipe["required"] is True
        assert recipe["observation"]["input"] == "external-trigger"
        assert recipe["observation"]["idle"] == idle
        assert configure["arguments"][0] == "configure-sine-sweep"
        assert configure["advanced_expected"]["settings"]["trigger_slope"] == slope
        assert output["arguments"] == ["output", "--state", "on"]
        assert {
            case["name"].split("/", 1)[1]: case["status"]
            for case in readiness["cases"] if f"/{name}/" in case["name"]
        } == {
            f"{name}/step1-dry-run": "PASS",
            f"{name}/step1-simulate": "PASS",
            f"{name}/step2-simulate": "PASS",
            f"{name}/independent-readback-simulate": "PASS",
        }

    recipes = {
        recipe["name"]: recipe for recipe in report["full_inventory"]
        if recipe["family"] == "software-sequence"
    }
    assert set(recipes) == {
        "ch1/software-sequence-basic", "ch1/software-sequence-advanced",
        "ch1/software-sequence-arbitrary", "ch1/software-sequence-dual-channel",
        "ch2/software-sequence-advanced",
    }
    for recipe in recipes.values():
        step, = recipe["steps"]
        assert step["arguments"][:2] == ["run-software-sequence", "--file"]
    basic, = recipes["ch1/software-sequence-basic"]["steps"]
    assert basic["sequence_intent"]["output_on"] is True
    assert recipes["ch1/software-sequence-basic"]["observation"] is None
    assert recipes["ch1/software-sequence-basic"]["allow_output_on"]
    arbitrary, = recipes["ch1/software-sequence-arbitrary"]["steps"]
    assert arbitrary["sequence_intent"]["upload_count"] == 1
    assert arbitrary["sequence_intent"]["output_on"] is False

    cases = {case["name"]: case["status"] for case in readiness["cases"]}
    for name in recipes:
        for execution_mode in ("dry-run", "simulate"):
            assert cases[f"{report['expected_model']}/{name}/step1-{execution_mode}"] == "PASS"

    negative = next(
        case for case in report["full_inventory"] if case["name"] == "ch1/sequence-external-negative"
    )
    assert negative["observation"]["input"] == "external-trigger"
    assert negative["observation"]["idle"] == "high"
    assert negative["steps"][2]["result"]["trigger_slope"] == "negative"
    clear = next(x for x in report["full_inventory"] if x["name"] == "ch1/arbitrary-clear")
    assert any(step["arguments"][0] == "clear-arbitrary-memory" and
               "--confirm-clear" in step["arguments"] for step in clear["steps"])



def test_smoke_rejects_modes_before_artifacts(artifact_root):
    for script in (PREFLIGHT_SCRIPT, LIVE_SCRIPT):
        args = ["-Target", "keysight-33521b", "-Modes", "static"]
        if script == LIVE_SCRIPT:
            args += ["-Connection", "usb", "-Resource", USB_RESOURCE, "-PlanOnly"]
        result = _run_script(script, artifact_root, *args)
        assert result.returncode == 2, result.stdout + result.stderr
        assert "-Modes requires -Suite full" in result.stderr
        assert not list(artifact_root.iterdir())


def _assert_static_preflight_report(report):
    assert report["status"] == "PASS"
    assert report["hardware_touched"] is False
    assert report["visa_io_performed"] is False
    assert report["selected_modes"] in ("static", ["static"])
    assert report["complete_mode_selection"] is False
    cases = {case["name"]: case["status"] for case in report["cases"]}
    for mode in ("dry-run", "simulate"):
        assert cases[f"keysight-33521b/ch1/static-sine/step1-{mode}"] == "PASS"
        assert cases[f"keysight-33521b/ch1/static-phase-sync/step1-{mode}"] == "PASS"
    assert not any("/ch1/arbitrary-" in name for name in cases)
    assert cases["keysight-33521b/ch1/static-sine/independent-readback-simulate"] == "PASS"
    assert cases["keysight-33521b/ch1/static-pulse/independent-readback-simulate"] == "PASS"


def _assert_basic_workflow_details(report, readiness):
    recipes = {
        recipe["name"]: recipe for recipe in report["full_inventory"]
        if recipe["family"] == "basic-workflows"
    }
    assert set(recipes) == {f"ch1/{name}" for name in (
        "timed-output", "amplitude-ramp", "output-cycle",
        "waveform-sequence", "frequency-step", "quick-output-preset",
        "amplitude-ramp-descending", "frequency-step-descending",
        "quick-output-preset-sine", "quick-output-preset-triangle",
    )}
    for name, recipe in recipes.items():
        step, = recipe["steps"]
        turns_on = not name.startswith("ch1/quick-output-preset")
        assert step["workflow_intent"]["output_on"] is turns_on
        assert recipe["observation"] is None
        assert recipe["allow_output_on"] is turns_on
    cases = {case["name"]: case["status"] for case in readiness["cases"]}
    for name in recipes:
        for execution_mode in ("dry-run", "simulate"):
            assert cases[f"{report['expected_model']}/{name}/step1-{execution_mode}"] == "PASS"
    assert cases[f"{report['expected_model']}/basic-workflows-worker-lifecycle"] == "PASS"


@pytest.mark.parametrize(
    "model,channels,connection,backend,resource,private_token,mode,expected,unexpected", [
        ("33510b", [1, 2], "usb", "system", USB_RESOURCE, USB_SERIAL,
         "burst,output", "ch1/burst-bus", "ch1/static-sine"),
        ("33521b", [1], "tcpip", "system", TCPIP_RESOURCE, TCPIP_HOST,
         "arbitrary", "ch1/arbitrary-builtin-select", "ch1/sequence-bus"),
        ("33521b", [1], "tcpip", "@py", TCPIP_RESOURCE, TCPIP_HOST,
         "static", "ch1/static-sine", "ch1/arbitrary-builtin-select"),
    ],
)
def test_full_plan_filters_modes_and_propagates_to_preflight(
    artifact_root, fake_git, no_visa_guard, model, channels, connection, backend, resource,
    private_token, mode, expected, unexpected,
):
    # Exercise the admitted backend/transport combinations with representative
    # mode selections, without repeating the complete Full inventory.
    extra_args = ("-DebugArtifacts",) if mode == "arbitrary" else ()
    result = _run_script(
        LIVE_SCRIPT, artifact_root, "-Target", f"keysight-{model}",
        "-Suite", "full", "-Modes", mode, "-Connection", connection,
        "-Backend", backend, "-Resource", resource, "-PlanOnly", *extra_args,
    )
    assert not no_visa_guard.exists()
    report, readiness = _assert_full_plan_report(
        artifact_root, result, model, channels, connection, resource, private_token,
        complete=False, backend=backend,
    )
    assert expected in report["planned_cases"]
    assert unexpected not in report["planned_cases"]
    assert report["selected_modes"] in (mode, mode.split(","))
    if mode == "burst,output":
        assert {
            "ch1/burst-counted-start-phase", "ch1/burst-gated-start-phase",
            "ch1/sync-control", "ch1/sync-configuration", "ch1/output-control",
            "ch1/configure-output", "ch2/configure-output", "ch2/output-control",
        } <= set(report["planned_cases"])
        assert not any(case["family"] in {"arbitrary", "sequence"} for case in report["full_inventory"])
    if mode == "arbitrary":
        assert {"ch1/arbitrary-upload-configure", "ch1/arbitrary-clear"} <= set(report["planned_cases"])
        private_report = _read_report(_only_run(artifact_root), "private")
        builtin = next(x for x in private_report["full_inventory"] if x["name"] == expected)
        load, catalog, reuse = builtin["steps"]
        assert load["arguments"] == reuse["arguments"] and "--load-builtin" in load["arguments"]
        assert load["result"]["builtin_loaded"] is True
        assert catalog["arguments"] == ["list-arbitrary-memory"]
        assert catalog["result"]["builtin_catalog"] == {
            "name": "SINC", "path": r"INT:\BUILTIN\SINC.ARB",
        }
        assert "names" not in catalog["result"]
        assert reuse["result"]["builtin_loaded"] is False
        assert reuse["readback"]["output_state"] == "off"
        for recipe in private_report["full_inventory"]:
            if not recipe["name"].startswith("ch1/arbitrary-builtin-") or recipe is builtin:
                continue
            select, catalog = recipe["steps"]
            name = select["result"]["name"]
            assert select["readback"]["output_state"] == "off"
            assert catalog["result"]["builtin_catalog"] == {
                "name": name, "path": rf"INT:\BUILTIN\{name}.ARB",
            }
    case_names = {case["name"] for case in readiness["cases"]}
    assert any(name.startswith(f"keysight-{model}/{expected}/") for name in case_names)
    assert not any(name.startswith(f"keysight-{model}/{unexpected}/") for name in case_names)
    if mode == "static":
        _assert_static_preflight_report(readiness)
    if mode == "burst,output":
        assert f"keysight-{model}/ch1/sync-control/step2-simulate" in case_names
    if mode == "arbitrary":
        cases = {case["name"]: case["status"] for case in readiness["cases"]}
        for step in (1, 3):
            for execution in ("dry-run", "simulate"):
                assert cases[f"keysight-{model}/ch1/arbitrary-builtin-select/step{step}-{execution}"] == "PASS"


def test_invalid_full_modes_fail_without_artifacts(artifact_root, fake_git):
    for modes in ("bogus", ",", "static,bogus", " "):
        args = ["-Target", "keysight-33521b", "-Suite", "full", "-Modes", modes]
        result = _run_script(PREFLIGHT_SCRIPT, artifact_root, *args)
        assert result.returncode == 2, result.stdout + result.stderr
        assert not list(artifact_root.iterdir())


@pytest.mark.parametrize("model,mode,label", [
    ("keysight-33510b", "arbitrary", "Arbitrary"),
    ("keysight-33510b", "sequence", "Sequence"),
    ("keysight-33521b", "dual-channel", "dual-channel"),
])
def test_single_unsupported_arbitrary_mode_is_refused(
    artifact_root, fake_git, model, mode, label,
):
    # Another run's same-target failure report already sits in the shared
    # _preflight directory; this run must report only its own reason.
    other = artifact_root / "_preflight" / "run_other" / "shareable"
    other.mkdir(parents=True)
    (other / "report.json").write_text(json.dumps({
        "kind": "cli-preflight", "status": "FAIL", "target": model,
        "cases": [{"name": "other", "status": "FAIL",
                   "failure_reasons": ["Other run reason must not be cited."]}],
    }), encoding="utf-8")
    result = _run_script(
        LIVE_SCRIPT, artifact_root, "-Target", model,
        "-Suite", "full", "-Modes", mode, "-Connection", "usb",
        "-Resource", USB_RESOURCE, "-PlanOnly",
    )
    assert result.returncode != 0
    report = _read_report(_only_run(artifact_root))
    preflight = next(case for case in report["cases"] if case["name"] == "preflight")
    reason = f"The selected model {model} does not support {label} validation."
    assert preflight["status"] == "FAIL"
    assert preflight["failure_reasons"] == [reason]
    assert reason in result.stdout
    assert "Other run reason must not be cited." not in result.stdout
    assert "Other run reason must not be cited." not in json.dumps(report)
    assert USB_SERIAL not in json.dumps(report)
    assert report["hardware_touched"] is False
    assert report["visa_io_performed"] is False
    # This run's report sits beside the historical one in the established
    # _preflight/run_*/shareable layout, findable by the old glob.
    own = [path for path in
           (artifact_root / "_preflight").glob("run_*/shareable/report.json")
           if path.parent.parent.name != "run_other"]
    assert len(own) == 1
    assert own[0].parent.parent.parent.name == "_preflight"



def test_preflight_output_unavailable_falls_back_to_exit_code_reason(
    artifact_root, fake_git,
):
    # _preflight cannot be enumerated or created under: the live run must
    # still publish its FAIL evidence with the exit-code reason instead of
    # aborting before publication.
    (artifact_root / "_preflight").write_text("not a directory", encoding="utf-8")
    result = _run_script(
        LIVE_SCRIPT, artifact_root, "-Target", "keysight-33510b",
        "-Suite", "full", "-Modes", "arbitrary", "-Connection", "usb",
        "-Resource", USB_RESOURCE, "-PlanOnly",
    )
    assert result.returncode == 1, result.stdout + result.stderr
    report = _read_report(_only_run(artifact_root))
    preflight = next(case for case in report["cases"] if case["name"] == "preflight")
    assert preflight["status"] == "FAIL"
    assert len(preflight["failure_reasons"]) == 1
    assert preflight["failure_reasons"][0].startswith("Preflight exited with code ")
    assert report["hardware_touched"] is False
    assert report["visa_io_performed"] is False


@pytest.mark.parametrize("connection,resource,backend,plan_only", [
    ("usb", USB_RESOURCE, "@py", True),
    ("usb", USB_RESOURCE, "@py", False),
    ("tcpip", TCPIP_RESOURCE, "@bt", True),
    ("usb", USB_RESOURCE, "@bt", True),
    ("tcpip", TCPIP_RESOURCE, "unknown", True),
    ("tcpip", TCPIP_RESOURCE, "@PY", True),
])
def test_full_reference_environment_fails_closed(
    artifact_root, connection, resource, backend, plan_only,
):
    result = _run_script(
        LIVE_SCRIPT, artifact_root, "-Target", "keysight-33521b", "-Suite", "full",
        "-Connection", connection, "-Backend", backend, "-Resource", resource,
        *(["-PlanOnly"] if plan_only else []),
    )
    assert result.returncode == 2
    assert "Full supports Backend system for usb or tcpip, or @py for tcpip only." in result.stderr
    assert not list(artifact_root.iterdir())


@pytest.mark.parametrize("script", [PREFLIGHT_SCRIPT, LIVE_SCRIPT])
@pytest.mark.parametrize("failure", ["dirty", "head-unavailable", "status-failed"])
def test_full_git_provenance_rejects_before_artifacts(artifact_root, fake_git, script, failure):
    fake_git(
        dirty=failure == "dirty",
        head_exit=1 if failure == "head-unavailable" else 0,
        status_exit=1 if failure == "status-failed" else 0,
    )
    arguments = ["-Target", "keysight-33521b", "-Suite", "full"]
    if script == LIVE_SCRIPT:
        # Omit PlanOnly: rejection must also happen before interactive/live execution.
        arguments += ["-Connection", "usb", "-Backend", "system", "-Resource", USB_RESOURCE]
    result = _run_script(script, artifact_root, *arguments)
    assert result.returncode == 2
    assert "Full requires" in result.stderr and "Git" in result.stderr
    assert not list(artifact_root.iterdir())
    assert "Press Enter" not in result.stdout


@pytest.mark.parametrize("suite", ["full", "smoke"])
@pytest.mark.parametrize("environment", ["non-windows", "core"])
def test_preflight_reference_environment_is_full_only(artifact_root, monkeypatch, suite, environment):
    if POWERSHELL is None:
        pytest.skip("Windows PowerShell is unavailable")
    if environment == "non-windows":
        monkeypatch.setenv("OS", "SyntheticNonWindows")
        result = _run_script(PREFLIGHT_SCRIPT, artifact_root, "-Target", "keysight-33521b", "-Suite", suite)
    else:
        def quote(value):
            return "'" + str(value).replace("'", "''") + "'"

        command = "$PSVersionTable.PSEdition = 'Core'; & " + quote(PREFLIGHT_SCRIPT)
        command += f" -Target keysight-33521b -Suite {suite} -Python " + quote(sys.executable)
        command += " -OutputRoot " + quote(artifact_root) + "; exit $LASTEXITCODE"
        result = subprocess.run(
            [POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", command],
            cwd=REPO_ROOT, capture_output=True, text=True, check=False, timeout=180,
        )
    if suite == "full":
        assert result.returncode == 2
        assert "Full requires Windows PowerShell Desktop on Windows" in result.stderr
        assert not list(artifact_root.iterdir())
    else:
        assert result.returncode == 0, result.stdout + result.stderr
        assert _read_report(_only_run(artifact_root))["status"] == "PASS"


@pytest.fixture(scope="module")
def batched_harness_root():
    root = REPO_ROOT / ".tmp_tests" / f"validation_harness_{uuid.uuid4().hex}"
    root.mkdir(parents=True)
    try:
        yield root
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _run_powershell_cases(artifact_root, bodies):
    """One PowerShell process per related group, separate script scope per case."""
    if POWERSHELL is None:
        pytest.skip("Windows PowerShell is unavailable")
    artifact_root.mkdir(parents=True, exist_ok=True)
    # Windows PowerShell 5.1 needs a BOM for generated non-ASCII script text.
    paths = []
    for index, body in enumerate(bodies):
        directory = artifact_root if len(bodies) == 1 else artifact_root / f"case-{index}"
        directory.mkdir(exist_ok=True)
        harness = directory / "harness.ps1"
        harness.write_text(
            "$ErrorActionPreference = 'Stop'\n"
            ". ./scripts/_validation_helpers.ps1\n"
            "$tokens = $null; $errors = $null\n"
            "$ast = [System.Management.Automation.Language.Parser]::ParseFile("
            "(Join-Path (Get-Location) 'scripts/live-cli-check.ps1'), [ref]$tokens, [ref]$errors)\n"
            "if ($errors.Count) { throw 'Parse errors' }\n"
            "foreach ($node in $ast.EndBlock.Statements) {\n"
            "  if ($node -is [System.Management.Automation.Language.FunctionDefinitionAst]) {\n"
            "    . ([scriptblock]::Create($node.Extent.Text))\n"
            "  }\n}\n" + body,
            encoding="utf-8-sig",
        )
        paths.append(harness)
    if len(paths) == 1:
        driver = paths[0]
    else:
        driver = artifact_root / "run-cases.ps1"
        quoted_paths = ["'" + str(path).replace("'", "''") + "'" for path in paths]
        driver.write_text(
            "$ErrorActionPreference = 'Stop'\n"
            + "foreach ($file in @(" + ", ".join(quoted_paths) + ")) {\n"
            + "  $result = @(& $file | Where-Object { $_ -is [string] -and $_.StartsWith('RESULT:') })\n"
            + "  if ($result.Count -ne 1) { throw \"Missing or duplicate case result: $file\" }\n"
            + "  Write-Output $result[0]\n}\n",
            encoding="utf-8-sig",
        )
    result = subprocess.run(
        [POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(driver)],
        cwd=REPO_ROOT, capture_output=True, text=True, check=False, timeout=180,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    payloads = [json.loads(line.removeprefix("RESULT:")) for line in result.stdout.splitlines()
                if line.startswith("RESULT:")]
    assert len(payloads) == len(bodies), result.stdout + result.stderr
    return payloads


def _run_powershell_test(artifact_root, body):
    return _run_powershell_cases(artifact_root, [body])[0]


def test_generated_powershell_scripts_support_unicode_paths(artifact_root):
    directory = artifact_root / "Source \u9a57\u6536's"
    directory.mkdir()
    marker = directory / "marker.txt"
    marker.touch()
    quoted = str(marker).replace("'", "''")

    def body(case):
        return (
            f"$found = Test-Path -LiteralPath '{quoted}' -PathType Leaf\n"
            f"Write-Output ('RESULT:' + (@{{case = {case}; found = $found}} | ConvertTo-Json -Compress))\n"
        )

    assert _run_powershell_test(directory / "single", body(1)) == {"case": 1, "found": True}
    assert _run_powershell_cases(directory / "batch", [body(1), body(2)]) == [
        {"case": 1, "found": True},
        {"case": 2, "found": True},
    ]


def test_full_publish_provenance_failure_retains_shareable_evidence(artifact_root, fake_git):
    # Main and child preflight start clean; only the final publication sees dirty Git.
    # One Full mode exercises the same publication gate without replaying all recipes.
    harness = artifact_root / "publish-provenance.ps1"
    script_path = str(LIVE_SCRIPT).replace("'", "''")
    harness.write_text(
        "param([string]$Python, [string]$OutputRoot)\n"
        "function global:git {\n"
        "    $global:LASTEXITCODE = 0\n"
        "    if ($args[2] -eq 'rev-parse') { 'a' * 40 }\n"
        "    elseif ($args[2] -eq 'status' -and (Get-PSCallStack).FunctionName -contains 'Publish-LiveArtifacts') {\n"
        "        ' M tracked-source.py'\n"
        "    }\n"
        "}\n"
        f"& '{script_path}' -Target keysight-33521b -Suite full -Modes list-sweep -Connection usb "
        f"-Backend system -Resource '{USB_RESOURCE}' -PlanOnly -DebugArtifacts -Python $Python -OutputRoot $OutputRoot\n"
        "exit $LASTEXITCODE\n",
        encoding="utf-8-sig",
    )
    result = _run_script(harness, artifact_root)
    assert result.returncode == 1, result.stdout + result.stderr
    run = _only_run(artifact_root)
    for visibility in ("private", "shareable"):
        report = _read_report(run, visibility)
        assert report["status"] == "FAIL"
        assert report["git_clean"] is False
        assert report["git_head"] == "a" * 40
        assert "artifact_error" not in report
        failures = [case for case in report["cases"] if case["status"] == "FAIL"]
        assert len(failures) == 1 and failures[0]["name"] == "git-provenance"
        assert failures[0]["failure_reasons"] == ["Full requires a clean Git working tree."]
        assert report["summary_counts"] == {
            "passed": len(report["cases"]) - 1, "failed": 1,
            "not_applicable": 0, "total": len(report["cases"]),
        }
        assert "git-provenance" not in report["planned_cases"]
    nested = next((artifact_root / "_preflight").glob("run_*/private/report.json"))
    assert nested.parent.parent.parent.name == "_preflight"
    assert json.loads(nested.read_text(encoding="utf-8"))["artifact_mode"] == "debug"
    assert (run / "private" / "capabilities" / "stdout.json").is_file()
    assert (run / "shareable" / "capabilities" / "stdout.json").is_file()
    summary = run / "shareable" / "summary.md"
    assert "Full requires a clean Git working tree." in summary.read_text(encoding="utf-8")
    assert "Result: FAIL" in result.stdout
    assert str(run / "shareable" / "report.json") in result.stdout
    assert str(summary) in result.stdout
    assert "unavailable" not in result.stdout.lower()


def test_full_git_revision_must_remain_unchanged(artifact_root, fake_git):
    result = _run_powershell_test(artifact_root, r'''
$head = Assert-FullGitRevision -ProjectRoot (Get-Location).Path -ExpectedHead ('a' * 40)
$changedRejected = $false
try { $null = Assert-FullGitRevision -ProjectRoot (Get-Location).Path -ExpectedHead ('b' * 40) } catch {
    $changedRejected = $_.Exception.Message -like '*HEAD*unchanged*'
}
Write-Output ('RESULT:' + (@{ head = $head; changed_rejected = $changedRejected } | ConvertTo-Json -Compress))
''')
    assert result == {"head": "a" * 40, "changed_rejected": True}


def _use_fake_reset_visa(artifact_root, monkeypatch, *, output_on_after_reset, backend, resource):
    # Shadow PyVISA in the child process so this test cannot open a real backend.
    package = artifact_root / "pyvisa"
    package.mkdir()
    trace = artifact_root / "reset-sessions.txt"
    (package / "constants.py").write_text(
        "class RENLineOperation:\n    address_gtl = object()\n", encoding="utf-8",
    )
    post_reset_output = "1" if output_on_after_reset else "0"
    expected_library = "@py" if backend == "@py" else "@ivi"
    expected_args = (expected_library,)
    (package / "__init__.py").write_text(f'''
import os
from pathlib import Path

class Session:
    reset = False

    def write(self, command):
        assert command in ("OUTPut:SYNC OFF", "*RST"), command
        if command == "*RST":
            self.reset = True

    def query(self, command):
        if command == "OUTPut2?" and self.reset:
            return {post_reset_output!r}
        return {{
            "*IDN?": "Keysight Technologies,33512B,{USB_SERIAL},1.00",
            "OUTPut1?": "0", "OUTPut2?": "0", "OUTPut:SYNC?": "0", "*OPC?": "1",
        }}[command]

    def control_ren(self, mode):
        pass

    def close(self):
        pass

class ResourceManager:
    def __init__(self, *args):
        assert args == {expected_args!r}, args
        assert os.environ.get("PYVISA_LIBRARY") == {expected_library!r}

    def open_resource(self, resource):
        assert resource == {resource!r}, resource
        with Path({str(trace)!r}).open("a", encoding="utf-8") as log:
            print("opened", file=log)
        return Session()

    def close(self):
        pass
''', encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", str(artifact_root))
    return trace


FAILURE_BACKENDS = [
    (failure, "system") for failure in (
        "none", "command", "cleanup", "case-dirty", "dirty", "limit", "na", "reset",
        "reset-empty-report", "reset-main-on-before", "reset-main-on-after", "reset-unreported",
        "before-timeout", "queue-timeout", "off-timeout", "termination-unconfirmed",
    )
] + [("none", "@py"), ("reset-main-on-after", "@py")]


def _failure_gate_body(failure, backend, use_reset_subprocess, resource):
    return (r'''
$failure = 'FAILURE'
$useResetSubprocess = USE_RESET_SUBPROCESS
$Suite = 'full'
$cases = [System.Collections.ArrayList]::new()
$channelsTested = [System.Collections.ArrayList]::new()
$targetCapabilityModel = '33512B'
$backendName = 'TEST_BACKEND'
$fullVisaLibrary = Get-FullVisaLibrary -Backend $backendName
$liveCommon = @('--json', '--backend', $backendName)
$repoRoot = (Get-Location).Path
$run = [pscustomobject]@{ Private = $PSScriptRoot }
$Python = 'mock-python'
$Resource = 'synthetic-resource'
if ($useResetSubprocess) {
    $Python = 'PROJECT_PYTHON'
    $Resource = 'TEST_RESOURCE'
    Set-Location -LiteralPath $PSScriptRoot
    [Environment]::CurrentDirectory = $PSScriptRoot
}
$expectedModel = 'keysight-33512b'
$DebugArtifacts = $false
$script:state = 'off'
$script:offCalls = 0
$script:onCalls = 0
$script:resetCalls = 0
$script:finalOffAttempts = @()
$script:caseOffAttempts = @()
$inventory = @(Get-FullValidationInventory -Channels @(2))
$script:casesUnderTest = @($inventory | Where-Object family -eq 'output-control') +
    @($inventory | Where-Object name -eq 'ch2/status')
$fullInventory = @($script:casesUnderTest)
function Invoke-WavegenJson {
    param($Name, $CliArguments, $ArtifactDirectory, $VisaLibrary)
    $expectedLibrary = if ($backendName -ceq 'system') { '@ivi' } else { '@py' }
    if ($VisaLibrary -cne $expectedLibrary) { throw 'Wrong VISA wrapper used!' }
    $command = $CliArguments[0]
    $backendIndex = [array]::IndexOf($CliArguments, '--backend')
    if ($backendIndex -lt 0 -or $CliArguments[$backendIndex + 1] -cne $backendName) {
        throw 'Wrong backend used!'
    }
    if ($Name -eq 'sync/final-safe-off' -or $Name -eq 'ch2/final-safe-off-command') {
        $script:finalOffAttempts += $Name
    }
    if ($Name -like '*/cleanup-command' -or $Name -like '*/cleanup-sync') {
        $script:caseOffAttempts += $command
        if ($failure -like 'reset-main-on-*') { throw [TimeoutException]::new("$command OFF timed out.") }
    }
    if ($command -eq 'sync-output') {
        if ('--channel' -in $CliArguments -or $CliArguments[2] -ne 'off') { throw 'Unexpected Sync control' }
        $payload = [pscustomobject]@{
            success = $true; action = $command; model = '33512B'
            sync_state = 'off'; readback_verified = $true
        }
        return [pscustomobject]@{ Process = @{ exit_code = 0 }; ParseError = $null; Payload = $payload }
    }
    if ($command -ne 'read-errors' -and '--channel' -in $CliArguments) {
        $index = [array]::IndexOf($CliArguments, '--channel')
        if ($CliArguments[$index + 1] -ne '2') { throw 'Wrong channel used!' }
    }
    if (($failure -eq 'before-timeout' -and $Name -like '*step1') -or
        ($failure -eq 'queue-timeout' -and $script:state -eq 'on' -and $command -eq 'read-errors') -or
        ($failure -eq 'off-timeout' -and $command -eq 'output' -and $CliArguments[2] -eq 'off' -and
         ($Name -like '*step3' -or $Name -like '*cleanup-command' -or $Name -like '*final-safe-off-command'))) {
        throw [TimeoutException]::new("$Name timed out")
    }
    if ($command -eq 'output') {
        $script:state = $CliArguments[2]
        if ($script:state -eq 'off') { $script:offCalls++ } else { $script:onCalls++ }
        if ($failure -eq 'command' -and $script:state -eq 'on') { throw 'Injected failure after enabling output' }
        if ($failure -eq 'termination-unconfirmed' -and $script:state -eq 'on') {
            $timeout = [TimeoutException]::new('Output ON timed out. Subprocess termination could not be confirmed.')
            $timeout.Data['TerminationUnconfirmed'] = $true
            throw $timeout
        }
        if ($failure -eq 'cleanup' -and $Name -like '*cleanup-command') { throw 'Injected cleanup failure' }
    }
    $payload = [pscustomobject]@{
        success = $true; action = $command; model = '33512B'; channel = 2
        output_state = $script:state; function = 'SIN'; frequency_hz = 1000
        amplitude = 0.1; amplitude_unit = 'VPP'; offset_v = 0; load = '50'
        has_errors = (($failure -eq 'dirty' -and $Name -eq 'final-error-queue') -or ($failure -eq 'case-dirty' -and $Name -like '*step2-errors'))
        empty_confirmed = -not ($failure -eq 'limit' -and $Name -eq 'final-error-queue')
        limit_reached = ($failure -eq 'limit' -and $Name -eq 'final-error-queue')
    }
    return [pscustomobject]@{ Process = @{ exit_code = 0 }; ParseError = $null; Payload = $payload }
}
if (-not $useResetSubprocess) {
    function Invoke-CapturedCommand {
        param($Name, $FilePath, $Arguments, $StdOutPath, $StdErrPath, $WorkingDirectory, [switch]$CaptureInMemory, $TimeoutSeconds, $VisaLibrary)
        $expectedLibrary = if ($backendName -ceq 'system') { '@ivi' } else { '@py' }
        if ($VisaLibrary -cne $expectedLibrary) { throw 'Wrong reset VISA wrapper used!' }
        $script:resetCalls++
        if ($failure -eq 'reset') {
            return @{ exit_code = 1; stdout_text = '{"before_reset":true,"after_reset":false,"failure_cleanup":true}'; stderr_text = $Resource }
        }
        if ($failure -eq 'reset-unreported') {
            return @{ exit_code = 0; stdout_text = ''; stderr_text = '' }
        }
        if ($failure -eq 'reset-empty-report') {
            return @{ exit_code = 1; stdout_text = '{}'; stderr_text = $Resource }
        }
        if ($failure -eq 'reset-main-on-before') {
            $script:state = 'on'
            return @{ exit_code = 1; stdout_text = '{"main_output_on_channel":2,"main_output_on_after_reset":false}'; stderr_text = $Resource }
        }
        return @{ exit_code = 0; stdout_text = '{"before_reset":true,"after_reset":true}'; stderr_text = '' }
    }
}
Invoke-FullLiveCases -Channels @(2) -CanRun ($failure -ne 'na')
$finalReasons = @()
try { Assert-FullErrorQueue -Name 'final-error-queue' } catch { $finalReasons += $_.Exception.Message }
Add-LiveCase -Cases $cases -Name 'final-error-queue' -Status $(if ($finalReasons.Count) { 'FAIL' } else { 'PASS' }) -FailureReasons $finalReasons
$pass = Test-FullValidationPass -Cases @($cases) -RequiredNames @('ch2/initial-safe-off', 'ch2/output-control', 'ch2/final-safe-off', 'final-error-queue')
Write-Output ('RESULT:' + (@{
    pass = $pass; state = $script:state; off_calls = $script:offCalls; on_calls = $script:onCalls
    reset_calls = $script:resetCalls; final_off_attempts = $script:finalOffAttempts; cases = @($cases)
    case_off_attempts = $script:caseOffAttempts
} | ConvertTo-Json -Depth 10 -Compress))
'''.replace("FAILURE", failure)
        .replace("USE_RESET_SUBPROCESS", "$true" if use_reset_subprocess else "$false")
        .replace("PROJECT_PYTHON", sys.executable.replace("'", "''"))
        .replace("TEST_BACKEND", backend)
        .replace("TEST_RESOURCE", resource))


@pytest.fixture(scope="module")
def mocked_failure_gate_results(batched_harness_root):
    cases = [(failure, backend) for failure, backend in FAILURE_BACKENDS
             if failure not in {"none", "reset-main-on-after"}]
    bodies = ["$env:PYVISA_LIBRARY = '@py'\n" + _failure_gate_body(
        failure, backend, False, USB_RESOURCE,
    ) for failure, backend in cases]
    return dict(zip(cases, _run_powershell_cases(
        batched_harness_root / "mocked-failure-gates", bodies,
    ), strict=True))


@pytest.mark.parametrize("failure,backend", FAILURE_BACKENDS)
def test_full_failure_gate_and_best_effort_off(artifact_root, monkeypatch, failure, backend, request):
    if POWERSHELL is None:
        pytest.skip("Windows PowerShell is unavailable")
    use_reset_subprocess = failure in {"none", "reset-main-on-after"}
    resource = TCPIP_RESOURCE if backend == "@py" else USB_RESOURCE
    monkeypatch.setenv("PYVISA_LIBRARY", "@ivi" if backend == "@py" else "@py")
    if use_reset_subprocess:
        reset_trace = _use_fake_reset_visa(
            artifact_root, monkeypatch, output_on_after_reset=failure == "reset-main-on-after",
            backend=backend, resource=resource,
        )

    if use_reset_subprocess:
        # These four cases install a different fake VISA environment and
        # launch a real reset subprocess, so keep their process isolation.
        result = _run_powershell_test(artifact_root, _failure_gate_body(
            failure, backend, True, resource,
        ))
    else:
        result = request.getfixturevalue("mocked_failure_gate_results")[failure, backend]
    assert result["pass"] is (failure == "none")
    # Immediate safe-off retries confirm OFF even when the first cleanup
    # and final OFF attempts time out; their FAIL evidence is retained.
    assert result["state"] == "off"
    assert result["off_calls"] >= 2
    reset_failure = failure.startswith("reset")
    assert result["on_calls"] == (0 if reset_failure or failure in {"na", "before-timeout"} else 1)
    if use_reset_subprocess:
        assert reset_trace.is_file(), result["cases"]
        reset_calls = len(reset_trace.read_text(encoding="utf-8").splitlines())
    else:
        reset_calls = result["reset_calls"]
    assert reset_calls == (0 if failure == "na" else 2 if failure in {"none", "dirty", "limit"} else 1)
    statuses = {case["name"]: case["status"] for case in result["cases"]}
    case = next(case for case in result["cases"] if case["name"] == "ch2/output-control")
    if failure == "reset":
        assert case["sync_reset_off"] == {
            "before_reset": "confirmed", "after_reset": "unconfirmed",
            "failure_cleanup": "confirmed",
        }
        assert "synthetic-resource" not in json.dumps(case)
    elif failure == "reset-unreported":
        assert case["sync_reset_off"] == {
            "before_reset": "unreported", "after_reset": "unreported", "failure_cleanup": "unreported",
        }
        assert statuses["ch2/status"] == "N/A"
    elif failure in {"reset-empty-report", "reset-main-on-before", "reset-main-on-after"}:
        phase = failure.rsplit("-", 1)[-1]
        expected_sync = "confirmed" if phase == "after" else "not-run"
        assert case["sync_reset_off"] == {
            "before_reset": expected_sync, "after_reset": expected_sync, "failure_cleanup": "not-run",
        }
        assert statuses["ch2/status"] == "N/A"
        assert "Full validation reset failed (exit code 1)" in case["failure_reasons"][0]
        assert (resource if use_reset_subprocess else "synthetic-resource") not in json.dumps(case)
        if failure.startswith("reset-main-on-"):
            assert f"CH2 output was ON {phase}" in case["failure_reasons"][0]
            assert result["case_off_attempts"] == ["output", "sync-output"]
            assert case["cleanup_status"] == "FAIL"
            assert any("output OFF timed out" in reason for reason in case["failure_reasons"])
            assert any("sync-output OFF timed out" in reason for reason in case["failure_reasons"])
            assert statuses["ch2/final-safe-off"] == statuses["sync/final-safe-off"] == "PASS"
    elif failure == "none":
        assert case["sync_reset_off"] == {
            "before_reset": "confirmed", "after_reset": "confirmed", "failure_cleanup": "not-run",
        }
    if reset_failure or failure in {"command", "cleanup", "case-dirty"}:
        assert statuses["ch2/output-control"] == "FAIL"
    if failure == "na":
        assert statuses["ch2/output-control"] == "N/A"
    if failure in {"dirty", "limit"}:
        assert statuses["final-error-queue"] == "FAIL"
    if failure.endswith("-timeout") or failure == "termination-unconfirmed":
        assert case["status"] == "FAIL"
        assert any("timed out" in reason for reason in case["failure_reasons"])
        assert statuses["ch2/status"] == "N/A"
        if failure in {"off-timeout", "termination-unconfirmed"}:
            assert case["cleanup_status"] == "FAIL"
            assert statuses["ch2/final-safe-off"] == "FAIL"
            assert any("unconfirmed" in reason or "not confirmed" in reason
                       for reason in case["failure_reasons"])
        else:
            assert case["cleanup_status"] == "PASS"
    if failure == "off-timeout":
        # The cleanup retry confirmed OFF, so final Sync precedes the
        # final channel recheck; that recheck times out, retries
        # immediately, and its FAIL evidence is retained.
        assert result["final_off_attempts"] == ["sync/final-safe-off", "ch2/final-safe-off-command"]
        assert statuses["sync/final-safe-off"] == "PASS"


EXTERNAL_CASES = [
    *[(answer, "burst-external") for answer in ("Yes", "No", "", "skip", "interrupted", "status-timeout", "missing-definition")],
    ("Yes", "sweep-external-negative"),
    ("Yes", "burst-gated"),
    ("Yes", "sequence-external"),
    ("missing-definition", "burst-gated"),
    ("missing-definition", "sweep-external-negative"),
    ("removed-definition", "sequence-external"),
    ("incomplete-definition", "burst-gated"),
]


@pytest.fixture(scope="module")
def external_observation_results(batched_harness_root):
    template = r'''
$script:operatorAnswer = 'ANSWER'
$cases = [System.Collections.ArrayList]::new()
$channelsTested = [System.Collections.ArrayList]::new()
$targetCapabilityModel = '33512B'
$script:outputs = @{ 1 = 'off'; 2 = 'off' }
$script:outputOnCalls = 0
$script:mainOffAtSyncCleanup = $false
$recipeName = 'ch1/RECIPE'
$isSweep = $recipeName -like '*/sweep-*'
$isGate = $recipeName -like '*/burst-gated*'
$isNative = $recipeName -like '*/sequence-*'
$fixtures = New-ArbitraryValidationFixtures -Directory (Join-Path $PSScriptRoot 'fixtures')
$fullInventory = @(Get-FullValidationInventory -Channels @(1, 2) -ArbitraryFixtures $fixtures | Where-Object name -eq $recipeName)
if ($script:operatorAnswer -eq 'missing-definition') { $fullInventory[0].observation = $null }
if ($script:operatorAnswer -eq 'removed-definition') { $fullInventory[0].PSObject.Properties.Remove('observation') }
if ($script:operatorAnswer -eq 'incomplete-definition') { $fullInventory[0].observation.Remove('action') }
$fullInventory += @(Get-FullValidationInventory -Channels @(1) -Modes output | Where-Object name -eq 'ch1/status')
function Read-LiveConfirmation {
    if ($script:outputs[1] -ne 'off') { throw 'Output must be off during preparation' }
    return $script:operatorAnswer -ne 'skip'
}
function Start-Sleep {
    if ($script:outputs[1] -ne 'on') { throw 'Output must be on during observation' }
    if ($script:operatorAnswer -eq 'interrupted') { throw 'Interrupted observation' }
}
function Read-Host {
    if ($script:outputs[1] -ne 'off') { throw 'Output must be off before answering' }
    return $script:operatorAnswer
}
function Invoke-FullCommand {
    param($Name, $Arguments, [int]$Channel)
    $command = $Arguments[0]
    if ($command -eq 'sync-output') {
        if ($Channel -ne 0 -or $Arguments[2] -ne 'off') { throw 'Unexpected Sync control' }
        if ($Name -like '*/cleanup-sync') { $script:mainOffAtSyncCleanup = $script:outputs[1] -eq 'off' }
        return [pscustomobject]@{ sync_state = 'off'; readback_verified = $true }
    }
    if ($command -eq 'trigger') { throw 'External case must use a physical trigger' }
    if ($command -eq 'upload-arbitrary') { return [pscustomobject]@{ sample_count = 16; output_state = 'off' } }
    if ($command -eq 'readback-advanced') {
        if ($isSweep) {
            return [pscustomobject]@{
                advanced_mode = 'SWEEP'
                settings = [pscustomobject]@{
                    spacing = 'linear'; start_frequency_hz = 2; stop_frequency_hz = 8
                    sweep_time_s = 1; hold_time_s = 0.2; return_time_s = 0.2
                    trigger_source = 'external'; trigger_slope = 'negative'
                }
            }
        }
        if ($isGate) {
            return [pscustomobject]@{
                advanced_mode = 'BURST'
                settings = [pscustomobject]@{ burst_mode = 'gated'; gate_polarity = 'normal'; phase_deg = 0 }
            }
        }
        return [pscustomobject]@{
            advanced_mode = 'BURST'
            settings = [pscustomobject]@{
                burst_mode = 'counted'; count = 3; phase_deg = 0
                trigger_source = 'external'; trigger_slope = 'positive'
            }
        }
    }
    if ($script:operatorAnswer -eq 'status-timeout' -and $command -eq 'status' -and $script:outputs[1] -eq 'on') {
        throw [TimeoutException]::new('Status query timed out.')
    }
    if ($command -eq 'output') {
        if ($Arguments[2] -eq 'on') {
            if ($Channel -ne 1) { throw 'Wrong output was enabled' }
            $script:outputOnCalls++
        }
        if ('all' -in $Arguments) {
            $script:outputs[1] = $script:outputs[2] = $Arguments[2]
            return [pscustomobject]@{
                output_state = $Arguments[2]
                output_states = [pscustomobject]@{ '1' = $Arguments[2]; '2' = $Arguments[2] }
                function = 'SIN'; frequency_hz = 1000; amplitude = 0.1; load = '50'
                readback_verified = $true
                has_errors = $false; empty_confirmed = $true; limit_reached = $false
            }
        }
        $script:outputs[$Channel] = $Arguments[2]
    }
    return [pscustomobject]@{
        output_state = $script:outputs[$Channel]
        function = if ($isNative) { 'ARB' } elseif ($isSweep) { 'SIN' } else { 'PULS' }
        frequency_hz = 1
        amplitude = 0.1; amplitude_unit = 'VPP'; offset_v = 0; load = '50'
        sample_rate_hz = 1600; step_count = 2
        burst_mode = if ($isGate) { 'gated' } else { 'counted' }
        burst_count = 3; burst_trigger_source = 'external'; burst_trigger_slope = 'positive'; burst_gate_polarity = 'normal'
        spacing = 'linear'; trigger_source = 'external'
        trigger_slope = if ($isSweep) { 'negative' } else { 'positive' }
        readback_verified = $true
        has_errors = $false; empty_confirmed = $true; limit_reached = $false
    }
}
function Invoke-FullValidationReset {
    param($Name)
    if ($script:outputs[1] -ne 'off' -or $script:outputs[2] -ne 'off') {
        throw 'Reset requires all outputs OFF'
    }
}
Invoke-FullLiveCases -Channels @(1, 2) -CanRun $true
$case = $cases | Where-Object name -eq $recipeName
$pass = Test-FullValidationPass -Cases @($cases) -RequiredNames @($recipeName)
Write-Output ('RESULT:' + (@{
    pass = $pass; case = $case; outputOnCalls = $script:outputOnCalls
    next = ($cases | Where-Object name -eq 'ch1/status').status
    mainOffAtSyncCleanup = $script:mainOffAtSyncCleanup
    ch1 = $script:outputs[1]; ch2 = $script:outputs[2]
} | ConvertTo-Json -Depth 8 -Compress))
'''
    bodies = [template.replace("ANSWER", answer).replace("RECIPE", recipe)
              for answer, recipe in EXTERNAL_CASES]
    return dict(zip(EXTERNAL_CASES, _run_powershell_cases(
        batched_harness_root / "external_observation_results", bodies,
    ), strict=True))


@pytest.mark.parametrize(("answer", "recipe"), EXTERNAL_CASES)
def test_full_external_observation_requires_confirmation_and_safe_off(external_observation_results, answer, recipe):
    result = external_observation_results[answer, recipe]
    assert result["pass"] is (answer == "Yes"), result["case"]
    assert result["ch1"] == result["ch2"] == "off"
    assert result["mainOffAtSyncCleanup"] is True
    definition_invalid = answer.endswith("-definition")
    assert result["outputOnCalls"] == (0 if answer == "skip" or definition_invalid else 1)
    case = result["case"]
    if definition_invalid:
        assert result["next"] == "N/A"
        assert case["verification_method"] == "operator-observed-output"
        assert case["status"] == "FAIL"
        assert any("observation definition" in reason for reason in case["failure_reasons"])
    assert case["cleanup_status"] == "PASS"
    assert case["manual_observation"]["response"] == (
        answer.lower() if answer in {"Yes", "No"} else "not-completed"
    )
    assert case["evidence_level"] == ("live-functional" if answer == "Yes" else None)


SYNC_FAILURES = [
    "none", "initial-off", "after-on", "termination-unconfirmed", "case-off",
    "unexpected-main-on", "final-off",
    "initial-termination", "cleanup-termination",
]


@pytest.fixture(scope="module")
def sync_case_results(batched_harness_root):
    template = r'''
$failure = 'FAILURE'
$cases = [System.Collections.ArrayList]::new()
$channelsTested = [System.Collections.ArrayList]::new()
$script:syncState = 'on'
$script:resetCalls = 0
$script:syncOffAttempts = @()
$script:syncOnAttempts = 0
$script:mainOffAttempts = @()
$script:caseOffOrder = @()
$channels = if ($failure -eq 'unexpected-main-on') { @(1, 2) } else { @(1) }
$fullInventory = @(Get-FullValidationInventory -Channels $channels -Modes output | Where-Object family -eq 'sync-control')
function Invoke-FullValidationReset {
    param($Name)
    $script:resetCalls++
}
function Invoke-FullCommand {
    param($Name, $Arguments, [int]$Channel)
    switch ($Arguments[0]) {
        'sync-output' {
            if ($Channel -ne 0) { throw 'Sync is global.' }
            if ($Arguments[2] -eq 'off') { $script:syncOffAttempts += $Name }
            else { $script:syncOnAttempts++ }
            if ($failure -eq 'unexpected-main-on' -and $Name -like '*/cleanup-sync') {
                $script:caseOffOrder += 'sync'
                throw [TimeoutException]::new('Sync OFF timed out during case cleanup.')
            }
            if (($failure -eq 'initial-termination' -and $Name -eq 'sync/initial-safe-off') -or
                ($failure -eq 'cleanup-termination' -and $Name -like '*/cleanup-sync')) {
                $timeout = [TimeoutException]::new(
                    'Sync OFF timed out. Subprocess termination could not be confirmed.')
                $timeout.Data['TerminationUnconfirmed'] = $true
                throw $timeout
            }
            if (($failure -eq 'initial-off' -and $Name -eq 'sync/initial-safe-off') -or
                ($failure -eq 'case-off' -and $Name -like '*/cleanup-sync') -or
                ($failure -eq 'final-off' -and $Name -eq 'sync/final-safe-off')) {
                return [pscustomobject]@{ sync_state = 'on'; readback_verified = $true }
            }
            $script:syncState = $Arguments[2]
            if ($failure -eq 'after-on' -and $script:syncState -eq 'on') { throw 'Lost connection after ON.' }
            if ($failure -eq 'termination-unconfirmed' -and $script:syncState -eq 'on') {
                $timeout = [TimeoutException]::new('Sync ON timed out. Subprocess termination could not be confirmed.')
                $timeout.Data['TerminationUnconfirmed'] = $true
                throw $timeout
            }
            return [pscustomobject]@{ sync_state = $script:syncState; readback_verified = $true }
        }
        'output' {
            if ($Arguments[2] -ne 'off') { throw 'Main output must remain off.' }
            $script:mainOffAttempts += $Name
            $isGroup = 'all' -in $Arguments
            if ($Name -like '*/cleanup*-command') {
                $script:caseOffOrder += if ($isGroup) { 'group' } else { "ch$Channel" }
                if ($failure -eq 'unexpected-main-on' -and ($isGroup -or $Channel -eq 2)) {
                    throw [TimeoutException]::new('CH2 OFF timed out during case cleanup.')
                }
            }
            if ($isGroup) {
                return [pscustomobject]@{
                    output_state = 'off'
                    output_states = [pscustomobject]@{ '1' = 'off'; '2' = 'off' }
                }
            }
            return [pscustomobject]@{ output_state = 'off' }
        }
        'status' {
            $state = if ($failure -eq 'unexpected-main-on' -and $Name -like '*/step1-other-ch2') {
                'on'
            } else { 'off' }
            return [pscustomobject]@{ output_state = $state }
        }
        'read-errors' { return [pscustomobject]@{ has_errors = $false; empty_confirmed = $true; limit_reached = $false } }
        default { throw "Unexpected command: $($Arguments[0])" }
    }
}
Invoke-FullLiveCases -Channels $channels -CanRun $true
$pass = Test-FullValidationPass -Cases @($cases) -RequiredNames @('sync/initial-safe-off', 'ch1/sync-control', 'sync/final-safe-off')
$summary = Get-ValidationSummary -Report ([pscustomobject]@{
    cases = @($cases); status = $(if ($pass) { 'PASS' } else { 'FAIL' })
    hardware_touched = $false; visa_io_performed = $false
    suite = 'full'; selected_modes = @('output'); applicable_modes = @('output')
    validation_mode = 'live'; expected_model = 'keysight-33521b'; git_head = ('a' * 40)
    connection = 'usb'; backend = 'system'; resource = '<redacted-resource>'
})
Write-Output ('RESULT:' + (@{
    pass = $pass; syncState = $script:syncState; resetCalls = $script:resetCalls
    syncOffAttempts = $script:syncOffAttempts; syncOnAttempts = $script:syncOnAttempts
    mainOffAttempts = $script:mainOffAttempts
    caseOffOrder = $script:caseOffOrder
    initial = ($cases | Where-Object name -eq 'sync/initial-safe-off')
    case = ($cases | Where-Object name -eq 'ch1/sync-control')
    final = ($cases | Where-Object name -eq 'sync/final-safe-off')
    mainFinal = ($cases | Where-Object name -eq 'ch1/final-safe-off')
    otherMainFinal = ($cases | Where-Object name -eq 'ch2/final-safe-off')
    summary = $summary
} | ConvertTo-Json -Depth 8 -Compress))
'''
    bodies = [template.replace("FAILURE", failure) for failure in SYNC_FAILURES]
    return dict(zip(SYNC_FAILURES, _run_powershell_cases(
        batched_harness_root / "sync_case_results", bodies,
    ), strict=True))


@pytest.mark.parametrize("failure", SYNC_FAILURES)
def test_full_sync_case_attempts_off_and_fails_if_off_is_unconfirmed(sync_case_results, failure):
    result = sync_case_results[failure]
    assert result["pass"] is (failure == "none")
    assert result["syncState"] == "off"
    assert "sync/final-safe-off" in result["syncOffAttempts"]
    final_attempt = ("group/final-safe-off-command"
                     if failure == "unexpected-main-on"
                     else "ch1/final-safe-off-command")
    assert final_attempt in result["mainOffAttempts"]
    if failure in {"initial-off", "initial-termination"}:
        assert result["initial"]["status"] == "FAIL"
        assert result["case"]["status"] == "N/A"
        assert result["resetCalls"] == result["syncOnAttempts"] == 0
        # A general initial failure can be confirmed OFF at final; an
        # unconfirmed termination cannot, even though final OFF succeeds.
        assert result["final"]["status"] == (
            "FAIL" if failure == "initial-termination" else "PASS")
        assert result["mainFinal"]["status"] == "PASS"
        return
    assert result["resetCalls"] == result["syncOnAttempts"] == 1
    if failure == "unexpected-main-on":
        # Cleanup Group OFF and its immediate retry both fail, so Sync
        # cleanup is deferred; only the final Sync OFF runs.
        assert "ch1/sync-control/cleanup-sync" not in result["syncOffAttempts"]
    else:
        assert "ch1/sync-control/cleanup-sync" in result["syncOffAttempts"]
    cleanup_name = ("ch1/sync-control/cleanup-group-command"
                    if failure == "unexpected-main-on"
                    else "ch1/sync-control/cleanup-command")
    assert cleanup_name in result["mainOffAttempts"]
    unconfirmed = failure in {
        "case-off", "termination-unconfirmed", "unexpected-main-on",
        "cleanup-termination",
    }
    assert result["case"]["sync_cleanup_status"] == ("unconfirmed" if unconfirmed else "confirmed")
    assert result["case"]["cleanup_status"] == ("FAIL" if unconfirmed else "PASS")
    assert result["final"]["status"] == (
        "FAIL" if failure in {"final-off", "termination-unconfirmed",
                              "cleanup-termination"} else "PASS"
    )
    if failure in {"termination-unconfirmed", "cleanup-termination"}:
        assert result["mainFinal"]["status"] == "PASS"
        assert "Case Sync OFF cleanup: unconfirmed." in result["summary"]
        for case_name in ("case", "final"):
            assert any(
                "Sync OFF remains unconfirmed" in reason
                for reason in result[case_name]["failure_reasons"]
            )
    if failure == "unexpected-main-on":
        assert result["caseOffOrder"] == ["group", "group"]
        assert result["case"]["status"] == "FAIL"
        assert result["otherMainFinal"]["status"] == "PASS"
        assert any("CH2 OFF timed out" in reason for reason in result["case"]["failure_reasons"])
        assert any("deferred until after the final" in reason
                   for reason in result["case"]["failure_reasons"])


def test_trigger_product_live_and_contributor_guard_for_33510b(monkeypatch, capsys):
    from wavegen_tool_cli.cli import main
    from wavegen_tool_core import visa
    from wavegen_tool_core.simulator import Simulated33521BState, SimulatedResourceManager

    writes = []
    def factory(backend):
        manager = SimulatedResourceManager(Simulated33521BState(model_id="keysight-33510b"))
        original_open = manager.open_resource
        def open_resource(resource):
            assert resource == USB_RESOURCE
            session = original_open(manager.state.resource_name)
            original_write = session.write
            def write(command):
                writes.append(command)
                return original_write(command)
            session.write = write
            return session
        manager.open_resource = open_resource
        return manager
    monkeypatch.setattr(visa, "create_resource_manager", factory)
    common = ["trigger", "--resource", USB_RESOURCE, "--json"]
    # Product Live no longer needs the contributor flag for 33510B.
    assert main(common) == 0
    assert writes == ["*TRG"]
    capsys.readouterr()
    writes.clear()
    assert main(common + ["--validation-allow-pending-live-support", "--model", "keysight-33512b"]) != 0
    assert writes == []
    capsys.readouterr()
    assert main(common + ["--validation-allow-pending-live-support", "--model", "keysight-33510b"]) == 0
    assert writes == ["*TRG"]
    assert json.loads(capsys.readouterr().out)["model"] == "33510B"


@pytest.fixture(scope="module")
def full_readback_results(batched_harness_root):
    return _run_powershell_cases(batched_harness_root / "readback", [
        r'''
foreach ($pair in @(@('SIN', 'SINUSOID'), @('SQU', 'SQUARE'), @('PULS', 'PULSE'), @('NOIS', 'NOISE'), @('TRI', 'TRIANGLE'), @('ARB', 'ARB'))) {
    foreach ($spelling in $pair) {
        Assert-FullReadback -Payload ([pscustomobject]@{ function = $spelling }) -Expected @{ function = $pair[0] }
    }
}
$rejected = $false
try { Assert-FullReadback -Payload ([pscustomobject]@{ function = 'RAMP' }) -Expected @{ function = 'SQU' } } catch { $rejected = $true }
Write-Output ('RESULT:' + (@{ rejected = $rejected } | ConvertTo-Json -Compress))
''',
        r'''
$path = 'INT:\BUILTIN\SINC.ARB'
$expected = @{ names = @($path); builtin_loaded = $false }
Assert-FullReadback -Payload ([pscustomobject]@{ names = @('WAVE', $path.ToLowerInvariant()); builtin_loaded = $false }) -Expected $expected
$rejected = 0
foreach ($payload in @(
    [pscustomobject]@{ names = @('SINC'); builtin_loaded = $false },
    [pscustomobject]@{ names = @($path); builtin_loaded = $true }
)) {
    try { Assert-FullReadback -Payload $payload -Expected $expected } catch { $rejected++ }
}
Write-Output ('RESULT:' + (@{ rejected = $rejected } | ConvertTo-Json -Compress))
''',
        r'''
$path = 'INT:\BUILTIN\SINC.ARB'
$expected = @{ builtin_catalog = @{ name = 'SINC'; path = $path }; builtin_loaded = $false }
foreach ($payload in @(
    [pscustomobject]@{ names = @('SINC'); catalog_truncated = $false; builtin_loaded = $false },
    [pscustomobject]@{ names = @('sinc'); catalog_truncated = $false; builtin_loaded = $false },
    [pscustomobject]@{ names = @($path); catalog_truncated = $false; builtin_loaded = $false },
    [pscustomobject]@{ names = @('WAVE', $path.ToLowerInvariant()); catalog_truncated = $false; builtin_loaded = $false },
    [pscustomobject]@{ names = @('WAVE', 'SINC'); catalog_truncated = $false; builtin_loaded = $false }
)) {
    Assert-FullReadback -Payload $payload -Expected $expected
}
$rejected = 0
foreach ($payload in @(
    [pscustomobject]@{ names = @('SINC'); catalog_truncated = $true; builtin_loaded = $false },
    [pscustomobject]@{ names = @('SINC'); builtin_loaded = $false },
    [pscustomobject]@{ names = @('SINC'); catalog_truncated = 'false'; builtin_loaded = $false },
    [pscustomobject]@{ catalog_truncated = $false; builtin_loaded = $false },
    [pscustomobject]@{ names = @('WAVE'); catalog_truncated = $false; builtin_loaded = $false },
    [pscustomobject]@{ names = @('USB:\Other\SINC.ARB'); catalog_truncated = $false; builtin_loaded = $false },
    [pscustomobject]@{ names = @('SINC.seq'); catalog_truncated = $false; builtin_loaded = $false },
    [pscustomobject]@{ names = @('SINC', $path); catalog_truncated = $false; builtin_loaded = $false }
)) {
    try { Assert-FullReadback -Payload $payload -Expected $expected } catch { $rejected++ }
}
Write-Output ('RESULT:' + (@{ rejected = $rejected } | ConvertTo-Json -Compress))
''',
    ])


def test_full_readback_accepts_instrument_function_spellings(full_readback_results):
    assert full_readback_results[0]["rejected"] is True


def test_full_builtin_readback_requires_catalog_entry_and_reuse(full_readback_results):
    assert full_readback_results[1]["rejected"] == 2


def test_full_builtin_catalog_readback_accepts_short_or_full_and_rejects_conflicts(
    full_readback_results,
):
    assert full_readback_results[2]["rejected"] == 8


@pytest.mark.parametrize("model,accepted", [("keysight-33512b", True), ("keysight-33521b", False)])
def test_full_output_config_channel_uses_detected_capabilities(monkeypatch, capsys, model, accepted):
    from wavegen_tool_cli.cli import main
    from wavegen_tool_core import visa
    from wavegen_tool_core.simulator import Simulated33521BState, SimulatedResourceManager

    manager = SimulatedResourceManager(Simulated33521BState(model_id=model))
    original_open = manager.open_resource
    manager.open_resource = lambda resource: original_open(manager.state.resource_name)
    monkeypatch.setattr(visa, "create_resource_manager", lambda backend: manager)
    result = main([
        "configure-output", "--resource", USB_RESOURCE, "--channel", "2",
        "--load", "50", "--json", "--validation-allow-pending-live-support", "--model", model,
    ])
    payload = json.loads(capsys.readouterr().out)
    assert (result == 0) is accepted
    assert payload["success"] is accepted
    if accepted:
        assert payload["channel"] == 2 and payload["model"] == "33512B"


def test_arbitrary_clear_refusal_never_executes_clear(artifact_root):
    result = _run_powershell_test(artifact_root, r'''
$cases = [System.Collections.ArrayList]::new()
$channelsTested = [System.Collections.ArrayList]::new()
$targetCapabilityModel = '33521B'
$script:clearCalls = 0
$fullInventory = @([pscustomobject]@{
    name = 'ch1/arbitrary-clear'; family = 'arbitrary'; channel = 1; required = $true
    observation = $null
    steps = @([pscustomobject]@{
        arguments = @('clear-arbitrary-memory', '--confirm-clear')
        readback = @{}; result = @{}
    })
})
function Set-FullSafeOff { param($Name, $Channel) }
function Assert-FullErrorQueue { param($Name) }
function Invoke-FullValidationReset { param($Name) }
function Invoke-FullCommand {
    param($Name, $Arguments, [int]$Channel)
    if ($Arguments[0] -eq 'sync-output') {
        return [pscustomobject]@{ sync_state = 'off'; readback_verified = $true }
    }
    if ($Arguments[0] -eq 'clear-arbitrary-memory') { $script:clearCalls++ }
    return [pscustomobject]@{ output_state = 'off' }
}
Invoke-FullLiveCases -Channels @(1) -CanRun $true
$entry = $cases | Where-Object name -eq 'ch1/arbitrary-clear'
Write-Output ('RESULT:' + (@{
    clear_calls = $script:clearCalls; status = $entry.status
    cleanup_status = $entry.cleanup_status
} | ConvertTo-Json -Compress))
''')
    assert result["clear_calls"] == 0
    assert result["status"] == "FAIL"
    assert result["cleanup_status"] == "PASS"


SEQUENCE_OUTPUT_CASES = ["authorized", "unauthorized", "wrong-state"]


@pytest.fixture(scope="module")
def sequence_output_results(batched_harness_root):
    template = r'''
Set-StrictMode -Version Latest
$script:scenario = 'SCENARIO'
$script:sequenceCalls = 0
$script:cleanupCalled = $false
$cases = [System.Collections.ArrayList]::new()
$channelsTested = [System.Collections.ArrayList]::new()
$targetCapabilityModel = '33521B'
$recipeName = 'ch1/software-sequence-basic'
$fullInventory = @(Get-FullValidationInventory -Channels @(1) -Modes software-sequence -SequenceFixtureDirectory $PSScriptRoot | Where-Object name -eq $recipeName)
if ($script:scenario -eq 'unauthorized') { $fullInventory[0].allow_output_on = $false }
function Read-LiveConfirmation { throw 'Automatic sequence prompted for preparation.' }
function Read-Host { throw 'Automatic sequence prompted for observation.' }
function Invoke-FullValidationReset {
    param($Name, $SyncOff, $Channels)
    $SyncOff.before_reset = 'confirmed'
    $SyncOff.after_reset = 'confirmed'
}
function Invoke-FullCommand {
    param($Name, $Arguments, [int]$Channel)
    if ($Arguments[0] -eq 'run-software-sequence') {
        if ($Channel -ne 0) { throw 'Sequence gets its channel from the document' }
        $script:sequenceCalls++
        return [pscustomobject]@{
            executed = $true; status = 'completed'; channels = @(1); step_count = 4
            loop_count = 1; execution_units = 4; completed_loops = 1
            completed_step_executions = 4; total_wait_seconds = 3
            results = @(
                [pscustomobject]@{ action = 'configure-sine' }
                [pscustomobject]@{ action = 'output'; output_state = $(if ($script:scenario -eq 'wrong-state') { 'off' } else { 'on' }) }
                [pscustomobject]@{ action = 'wait'; seconds = 3 }
                [pscustomobject]@{ action = 'output'; output_state = 'off' }
            )
            cleanup = @{ attempted_channels = @(1); confirmed_off_channels = @(1); errors = @() }
        }
    }
    if ($Name -like '*/cleanup-command') {
        $script:cleanupCalled = $Arguments[0] -eq 'output' -and $Arguments[2] -eq 'off'
    }
    return [pscustomobject]@{
        output_state = 'off'; function = 'SIN'; frequency_hz = 1000; amplitude = 0.1; load = '50'
        sync_state = 'off'; readback_verified = $true
        has_errors = $false; empty_confirmed = $true; limit_reached = $false
    }
}
Invoke-FullLiveCases -Channels @(1) -CanRun $true
$case = $cases | Where-Object name -eq $recipeName
Write-Output ('RESULT:' + (@{
    case = $case; sequenceCalls = $script:sequenceCalls; cleanupCalled = $script:cleanupCalled
} | ConvertTo-Json -Depth 8 -Compress))
'''
    bodies = [template.replace("SCENARIO", scenario) for scenario in SEQUENCE_OUTPUT_CASES]
    return dict(zip(SEQUENCE_OUTPUT_CASES, _run_powershell_cases(
        batched_harness_root / "sequence_output_results", bodies,
    ), strict=True))


@pytest.mark.parametrize("scenario", SEQUENCE_OUTPUT_CASES)
def test_full_software_sequence_checks_authorization_and_output_readback(sequence_output_results, scenario):
    result = sequence_output_results[scenario]
    assert result["cleanupCalled"] is True
    assert result["sequenceCalls"] == (0 if scenario == "unauthorized" else 1)
    case = result["case"]
    assert case["status"] == ("PASS" if scenario == "authorized" else "FAIL")
    assert case["manual_observation"] is None
    assert case["verification_method"] == "cli-result-and-instrument-status"
    assert case["evidence_level"] == ("live-functional" if scenario == "authorized" else None)
    assert case["cleanup_status"] == "PASS"


@pytest.mark.parametrize("expected_low,success", [(-1, True), (-2, False)])
def test_independent_settings_preflight_detects_retained_limit_mismatch(
    artifact_root, expected_low, success,
):
    intent = {
        "channel": 1,
        "steps": [
            {
                "arguments": [
                    "configure-output", "--voltage-limit-low", "-1",
                    "--voltage-limit-high", "1", "--voltage-limits", "on",
                ],
                "settings_expected": {
                    "command": "readback-output",
                    "settings": {"voltage_limits_enabled": True},
                },
            },
            {
                "arguments": ["configure-output", "--voltage-limits", "off"],
                "settings_expected": {
                    "command": "readback-output",
                    "settings": {
                        "voltage_limits_enabled": False,
                        "voltage_limit_low": expected_low, "voltage_limit_high": 1,
                    },
                },
            },
        ],
    }
    fixture = artifact_root / "readback-intent.json"
    fixture.write_text(json.dumps(intent), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "_check_settings_readback.py"),
         "keysight-33521b", str(fixture)],
        cwd=REPO_ROOT, capture_output=True, text=True, encoding="utf-8",
        check=False, timeout=30,
    )
    if success:
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout) == {"success": True, "checks": 2}
    else:
        assert result.returncode != 0


SAFE_OFF_SCENARIOS = [
    "residual-tracking", "residual-coupling", "residual-combine",
    "group-fail", "reset-on", "case-fail", "cleanup-fail",
    "queue-dirty", "single",
    "initial-termination", "before-termination", "cleanup-termination",
    "final-termination", "before-general-fail",
    "dual-normal", "dual-before-termination", "dual-cleanup-termination",
    "single-cleanup-termination", "reset-unconfirmed", "final-general-fail",
    "initial-queue-unconfirmed", "cleanup-queue-unconfirmed",
    "initial-status-on", "before-status-on", "before-status-ch2-on",
    "before-status-error", "before-status-unconfirmed",
    "before-command-both-on", "cleanup-status-on", "final-status-on",
    "before-queue-unconfirmed", "step-queue-unconfirmed",
    "baseline-queue-unconfirmed", "final-queue-unconfirmed",
    "initial-queue-dirty", "cleanup-queue-dirty", "baseline-queue-dirty",
    "single-before-on", "single-initial-queue-unconfirmed",
    "reset-queue-unconfirmed", "before-status-ch2-unconfirmed",
    "initial-status-ch2-on", "cleanup-status-ch2-on", "final-status-ch2-on",
    "cleanup-command-on", "cleanup-command-ch2-on",
    "final-command-on", "final-command-ch2-on",
    "cleanup-retry-fail", "cleanup-status-unconfirmed",
    "cleanup-status-ch2-unconfirmed",
    "single-cleanup-on", "single-cleanup-retry-fail", "single-final-on",
    "single-step-on-cleanup-retry-fail",
]


@pytest.fixture(scope="module")
def safe_off_results(batched_harness_root):
    template = r'''
$scenario = 'SCENARIO'
$cases = [System.Collections.ArrayList]::new()
$channelsTested = [System.Collections.ArrayList]::new()
$targetCapabilityModel = '33510B'
$script:residual = $scenario -like 'residual-*'
$script:groupAttempts = @()
$script:independentAttempts = @()
$script:stageAttempts = @()
$script:statusAttempts = @()
$script:resetCalls = 0
$channels = if ($scenario -like 'single*') { @(1) } else { @(1, 2) }
$recipe = @{
    name = 'ch1/static-sine'; family = 'static'; channel = 1; required = $true
    observation = $null
    steps = @([pscustomobject]@{
        arguments = @('configure-sine', '--frequency-hz', '1000')
        readback = @{}; result = @{}
    })
}
if ($scenario -like 'dual-*') {
    $recipe.name = 'ch1/dual-static'
    $recipe.dual_channel = $true
}
if ($scenario -eq 'single-step-on-cleanup-retry-fail') {
    $recipe.allow_output_on = $true
    $recipe.steps = @([pscustomobject]@{
        arguments = @('output', '--state', 'on')
        readback = @{}; result = @{}
    })
}
$fullInventory = @([pscustomobject]$recipe)
if ($scenario -eq 'reset-unconfirmed') {
    # Exercise the real reset function: its subprocess termination must be
    # annotated with every channel plus Sync.
    $run = [pscustomobject]@{ Private = $PSScriptRoot }
    $Python = 'mock-python'; $Resource = 'synthetic-resource'
    $backendName = 'system'; $expectedModel = 'keysight-33510b'
    $DebugArtifacts = $false; $fullVisaLibrary = '@ivi'
    $repoRoot = (Get-Location).Path
    function Invoke-CapturedCommand {
        param($Name, $FilePath, $Arguments, $StdOutPath, $StdErrPath,
              $WorkingDirectory, [switch]$CaptureInMemory, $TimeoutSeconds, $VisaLibrary)
        $script:resetCalls++
        $timeout = [TimeoutException]::new(
            'Reset timed out. Subprocess termination could not be confirmed.')
        $timeout.Data['TerminationUnconfirmed'] = $true
        throw $timeout
    }
} else {
    function Invoke-FullValidationReset {
        param($Name, $SyncOff, $Channels)
        $script:resetCalls++
        $SyncOff.before_reset = 'confirmed'
        $SyncOff.after_reset = 'confirmed'
        $script:residual = $false
    }
}
function Invoke-FullCommand {
    param($Name, $Arguments, [int]$Channel)
    switch ($Arguments[0]) {
        'sync-output' {
            $script:stageAttempts += $Name
            return [pscustomobject]@{ sync_state = 'off'; readback_verified = $true }
        }
        'output' {
            if ($Arguments[2] -ne 'off' -and
                $scenario -ne 'single-step-on-cleanup-retry-fail') {
                throw 'Main output must remain off.'
            }
            if ('all' -in $Arguments) {
                $script:groupAttempts += $Name
                $script:stageAttempts += $Name
                $terminationStage = switch -Wildcard ($scenario) {
                    '*initial-termination' { 'group/initial-safe-off-command' }
                    '*before-termination' { '*/before-command' }
                    '*cleanup-termination' { '*/cleanup-group-command' }
                    '*final-termination' { 'group/final-safe-off-command' }
                    default { $null }
                }
                if ($terminationStage -and $Name -like $terminationStage) {
                    $timeout = [TimeoutException]::new(
                        'Group OFF timed out. Subprocess termination could not be confirmed.')
                    $timeout.Data['TerminationUnconfirmed'] = $true
                    throw $timeout
                }
                if ($scenario -eq 'cleanup-fail' -and $Name -like '*/cleanup-group-command') {
                    throw 'Injected group cleanup failure.'
                }
                $second = if (($scenario -eq 'group-fail' -and $Name -like '*initial-safe-off*') -or
                    ($scenario -eq 'before-general-fail' -and $Name -like '*/before-command') -or
                    ($scenario -eq 'final-general-fail' -and $Name -like '*final-safe-off-command') -or
                    ($scenario -eq 'cleanup-command-ch2-on' -and $Name -like '*/cleanup-group-command') -or
                    ($scenario -eq 'final-command-ch2-on' -and $Name -eq 'group/final-safe-off-command') -or
                    ($scenario -eq 'before-command-both-on' -and $Name -like '*/before-command')) {
                    'on'
                } else { 'off' }
                $first = if (($scenario -eq 'before-command-both-on' -and
                    $Name -like '*/before-command') -or
                    ($scenario -eq 'cleanup-command-on' -and $Name -like '*/cleanup-group-command') -or
                    ($scenario -eq 'final-command-on' -and $Name -eq 'group/final-safe-off-command')) {
                    'on'
                } else { 'off' }
                return [pscustomobject]@{
                    output_state = 'off'
                    output_states = [pscustomobject]@{ '1' = $first; '2' = $second }
                }
            }
            $script:independentAttempts += $Name
            $script:stageAttempts += $Name
            if ($scenario -like '*cleanup-retry-fail' -and
                ($Name -like '*/cleanup-command' -or $Name -like '*/cleanup-retry-command')) {
                throw 'Injected single-channel cleanup failure.'
            }
            if ($scenario -eq 'single-cleanup-termination' -and $Name -like '*/cleanup-command') {
                $timeout = [TimeoutException]::new(
                    'Output OFF timed out. Subprocess termination could not be confirmed.')
                $timeout.Data['TerminationUnconfirmed'] = $true
                throw $timeout
            }
            if ($script:residual) {
                throw 'Independent channel operation rejected: channel tracking is active.'
            }
            $independentState = if ($Arguments[2] -eq 'on') { 'on' }
                elseif (($scenario -eq 'single-cleanup-on' -and
                    $Name -like '*/cleanup-command') -or
                ($scenario -eq 'single-final-on' -and
                    $Name -like '*/final-safe-off-command')) { 'on' } else { 'off' }
            return [pscustomobject]@{ output_state = $independentState }
        }
        'status' {
            $script:statusAttempts += $Name
            if ($scenario -eq 'before-status-error' -and $Name -like '*/before-ch1-status') {
                throw 'Injected status query failure.'
            }
            if (($scenario -eq 'before-status-unconfirmed' -and $Name -like '*/before-ch1-status') -or
                ($scenario -eq 'before-status-ch2-unconfirmed' -and $Name -like '*/before-ch2-status') -or
                ($scenario -eq 'cleanup-status-unconfirmed' -and $Name -like '*/cleanup-group-ch1-status') -or
                ($scenario -eq 'cleanup-status-ch2-unconfirmed' -and $Name -like '*/cleanup-group-ch2-status')) {
                $timeout = [TimeoutException]::new(
                    'Status timed out. Subprocess termination could not be confirmed.')
                $timeout.Data['TerminationUnconfirmed'] = $true
                throw $timeout
            }
            $state = if (($scenario -eq 'reset-on' -and $Name -like '*/reset-ch*') -or
                ($scenario -eq 'initial-status-on' -and $Name -eq 'group/initial-safe-off-ch1-status') -or
                ($scenario -eq 'before-status-on' -and $Name -like '*/before-ch1-status') -or
                ($scenario -eq 'before-status-ch2-on' -and $Name -like '*/before-ch2-status') -or
                ($scenario -eq 'cleanup-status-on' -and $Name -like '*/cleanup-group-ch1-status') -or
                ($scenario -eq 'initial-status-ch2-on' -and $Name -eq 'group/initial-safe-off-ch2-status') -or
                ($scenario -eq 'cleanup-status-ch2-on' -and $Name -like '*/cleanup-group-ch2-status') -or
                ($scenario -eq 'final-status-ch2-on' -and $Name -eq 'group/final-safe-off-ch2-status') -or
                ($scenario -eq 'cleanup-retry-fail' -and
                    ($Name -like '*/cleanup-group-ch1-status' -or
                     $Name -like '*/cleanup-group-retry-ch1-status')) -or
                ($scenario -eq 'final-status-on' -and $Name -eq 'group/final-safe-off-ch1-status') -or
                ($scenario -eq 'single-before-on' -and $Name -like '*/before-status')) {
                'on'
            } else { 'off' }
            return [pscustomobject]@{ output_state = $state }
        }
        'configure-sine' {
            if ($scenario -in @('case-fail', 'cleanup-fail')) {
                $script:residual = $true
                throw 'Injected case failure.'
            }
            return [pscustomobject]@{ output_state = 'off' }
        }
        'read-errors' {
            $queueStage = switch ($scenario) {
                'initial-queue-unconfirmed' { 'group/initial-safe-off-errors' }
                'single-initial-queue-unconfirmed' { 'ch1/initial-safe-off-errors' }
                'before-queue-unconfirmed' { '*/before-errors' }
                'step-queue-unconfirmed' { '*/step1-errors' }
                'reset-queue-unconfirmed' { '*/reset-errors' }
                'cleanup-queue-unconfirmed' { '*/cleanup-errors' }
                'baseline-queue-unconfirmed' { 'baseline-error-drain' }
                'final-queue-unconfirmed' { 'final-error-queue' }
                default { $null }
            }
            if ($queueStage -and $Name -like $queueStage) {
                $timeout = [TimeoutException]::new(
                    'Error queue timed out. Subprocess termination could not be confirmed.')
                $timeout.Data['TerminationUnconfirmed'] = $true
                # Invoke-FullCommand annotates the query-only error queue
                # with an explicit empty output scope at every call site.
                $timeout.Data['UnconfirmedChannels'] = @()
                $timeout.Data['SyncUnconfirmed'] = $false
                throw $timeout
            }
            $dirty = ($scenario -eq 'queue-dirty' -and $Name -eq 'final-error-queue') -or
                ($scenario -eq 'initial-queue-dirty' -and $Name -eq 'group/initial-safe-off-errors') -or
                ($scenario -eq 'cleanup-queue-dirty' -and $Name -like '*/cleanup-errors') -or
                ($scenario -eq 'baseline-queue-dirty' -and $Name -eq 'baseline-error-drain')
            return [pscustomobject]@{
                has_errors = $dirty; empty_confirmed = -not $dirty
                limit_reached = $false; errors = @()
            }
        }
        default { throw "Unexpected command: $($Arguments[0])" }
    }
}
$canRun = $true
if ($scenario -like 'baseline-*') {
    # Mirror the outer script: baseline drain is a diagnostic gate before
    # the Full cases; its failure stops cases but safe-off still runs.
    $baselineReasons = @()
    try { Assert-FullErrorQueue -Name 'baseline-error-drain' }
    catch { $baselineReasons += $_.Exception.Message; $canRun = $false }
    Add-LiveCase -Cases $cases -Name 'baseline-error-drain' `
        -Status $(if ($baselineReasons.Count) { 'FAIL' } else { 'PASS' }) `
        -FailureReasons $baselineReasons
}
Invoke-FullLiveCases -Channels $channels -CanRun $canRun
$finalReasons = @()
try { Assert-FullErrorQueue -Name 'final-error-queue' }
catch { $finalReasons += $_.Exception.Message }
Add-LiveCase -Cases $cases -Name 'final-error-queue' `
    -Status $(if ($finalReasons.Count) { 'FAIL' } else { 'PASS' }) `
    -FailureReasons $finalReasons
Write-Output ('RESULT:' + (@{
    cases = @($cases); groupAttempts = $script:groupAttempts
    independentAttempts = $script:independentAttempts
    stageAttempts = $script:stageAttempts
    statusAttempts = $script:statusAttempts
    resetCalls = $script:resetCalls
} | ConvertTo-Json -Depth 8 -Compress))
'''
    bodies = [template.replace("SCENARIO", scenario) for scenario in SAFE_OFF_SCENARIOS]
    return dict(zip(SAFE_OFF_SCENARIOS, _run_powershell_cases(
        batched_harness_root / "safe_off_results", bodies,
    ), strict=True))


@pytest.mark.parametrize("scenario", SAFE_OFF_SCENARIOS)
def test_full_safe_off_uses_group_off_on_dual_channel_instruments(
    safe_off_results, scenario,
):
    result = safe_off_results[scenario]
    statuses = {case["name"]: case["status"] for case in result["cases"]}
    recipe_name = "ch1/dual-static" if scenario.startswith("dual-") else "ch1/static-sine"
    case = next(c for c in result["cases"] if c["name"] == recipe_name)
    if scenario.startswith("single"):
        assert result["groupAttempts"] == []
        if scenario == "single-initial-queue-unconfirmed":
            # Query-only error-queue failure fails the initial stage and
            # stops the case, but confirmed OFF evidence stays PASS.
            assert result["independentAttempts"] == [
                "ch1/initial-safe-off-command",
                "ch1/final-safe-off-command",
            ]
            assert result["resetCalls"] == 0
            assert statuses["ch1/initial-safe-off"] == "FAIL"
            assert statuses["ch1/static-sine"] == "N/A"
            assert statuses["ch1/final-safe-off"] == "PASS"
            assert statuses["sync/final-safe-off"] == "PASS"
            return
        expected_attempts = [
            "ch1/initial-safe-off-command",
            "ch1/static-sine/before-command",
        ]
        if scenario == "single-step-on-cleanup-retry-fail":
            expected_attempts.append("ch1/static-sine/step1")
        expected_attempts.append("ch1/static-sine/cleanup-command")
        if scenario in {"single-cleanup-termination", "single-cleanup-on",
                        "single-cleanup-retry-fail",
                        "single-step-on-cleanup-retry-fail"}:
            # A failed cleanup OFF retries immediately, before Sync.
            expected_attempts.append("ch1/static-sine/cleanup-retry-command")
        expected_attempts.append("ch1/final-safe-off-command")
        if scenario == "single-final-on":
            expected_attempts.append("ch1/final-safe-off-retry-command")
        assert result["independentAttempts"] == expected_attempts
        if scenario == "single-before-on":
            # Explicit ON in the independent readback: no reset, cleanup
            # OFF runs next, later confirmed evidence passes.
            assert result["resetCalls"] == 0
            assert statuses["ch1/static-sine"] == "FAIL"
            assert case["cleanup_status"] == "PASS"
            assert statuses["ch1/final-safe-off"] == "PASS"
            assert statuses["sync/final-safe-off"] == "PASS"
            return
        assert result["resetCalls"] == 1
        if scenario == "single":
            assert statuses["ch1/static-sine"] == "PASS"
            assert statuses["ch1/final-safe-off"] == "PASS"
        elif scenario == "single-cleanup-on":
            # Main was believed OFF, so Sync cleanup already ran; once
            # cleanup discovers ON, the retry is the next stage attempt
            # and the original cleanup failure is retained.
            stages = result["stageAttempts"]
            assert stages.index("ch1/static-sine/cleanup-retry-command") == \
                stages.index("ch1/static-sine/cleanup-command") + 1
            assert statuses["ch1/static-sine"] == "FAIL"
            assert case["cleanup_status"] == "FAIL"
            assert case["sync_cleanup_status"] == "confirmed"
            assert statuses["ch1/final-safe-off"] == "PASS"
            assert statuses["sync/final-safe-off"] == "PASS"
        elif scenario == "single-step-on-cleanup-retry-fail":
            # Main output was attempted ON, so cleanup channel OFF runs
            # before Sync; when it and its retry fail, Sync cleanup is
            # deferred and recorded unconfirmed.
            assert "ch1/static-sine/cleanup-sync" not in result["stageAttempts"]
            assert case["sync_cleanup_status"] == "unconfirmed"
            stages = result["stageAttempts"]
            assert stages.index("ch1/static-sine/cleanup-retry-command") == \
                stages.index("ch1/static-sine/cleanup-command") + 1
            assert stages.index("ch1/final-safe-off-command") < \
                stages.index("sync/final-safe-off")
            assert statuses["ch1/static-sine"] == "FAIL"
            assert case["cleanup_status"] == "FAIL"
            assert statuses["ch1/final-safe-off"] == "PASS"
            assert statuses["sync/final-safe-off"] == "PASS"
        elif scenario == "single-cleanup-retry-fail":
            # Retry also fails; Sync cleanup had already run while main
            # was believed OFF, and final channel OFF precedes final Sync.
            assert case["sync_cleanup_status"] == "confirmed"
            stages = result["stageAttempts"]
            assert stages.index("ch1/final-safe-off-command") < \
                stages.index("sync/final-safe-off")
            assert statuses["ch1/static-sine"] == "FAIL"
            assert case["cleanup_status"] == "FAIL"
            assert statuses["ch1/final-safe-off"] == "PASS"
            assert statuses["sync/final-safe-off"] == "PASS"
        elif scenario == "single-final-on":
            assert statuses["ch1/static-sine"] == "PASS"
            assert statuses["ch1/final-safe-off"] == "FAIL"
            assert statuses["sync/final-safe-off"] == "PASS"
        else:
            # Unconfirmed termination of the single-channel cleanup OFF
            # keeps that channel's final evidence FAIL; Sync is unaffected.
            assert statuses["ch1/static-sine"] == "FAIL"
            assert case["cleanup_status"] == "FAIL"
            assert case["sync_cleanup_status"] == "confirmed"
            assert statuses["ch1/final-safe-off"] == "FAIL"
            assert statuses["sync/final-safe-off"] == "PASS"
        return
    # Every safe-off stage on a dual-channel instrument is one Group OFF,
    # including static-mode cases; independent OFF is never attempted.
    assert result["independentAttempts"] == []
    assert any("initial-safe-off" in name for name in result["groupAttempts"])
    assert any("final-safe-off" in name for name in result["groupAttempts"])
    if scenario.startswith("residual-") or scenario == "dual-normal":
        # Residual topology no longer blocks initial safe-off or reset, and
        # each stage runs Group OFF exactly once (initial, before-reset,
        # cleanup, final).
        assert statuses["ch1/initial-safe-off"] == "PASS"
        assert statuses["ch2/initial-safe-off"] == "PASS"
        assert statuses[recipe_name] == "PASS"
        assert result["resetCalls"] == 1
        assert result["groupAttempts"] == [
            "group/initial-safe-off-command",
            f"{recipe_name}/before-command",
            f"{recipe_name}/cleanup-group-command",
            "group/final-safe-off-command",
        ]
        # Confirmed main outputs are rechecked after final Sync OFF.
        assert result["stageAttempts"].index("sync/final-safe-off") < \
            result["stageAttempts"].index("group/final-safe-off-command")
    elif scenario == "group-fail":
        # Command readback reports CH2 ON: status queries stop at that
        # first failure, so CH1 is FAIL (never PASS) with the precise
        # command-confirmed reason, the case never runs, and a later
        # confirmed final OFF passes.
        assert statuses["ch1/initial-safe-off"] == "FAIL"
        assert statuses["ch2/initial-safe-off"] == "FAIL"
        assert not any("initial-safe-off-ch" in name
                       for name in result["statusAttempts"])
        ch1 = next(c for c in result["cases"]
                   if c["name"] == "ch1/initial-safe-off")
        assert any("command readback confirmed CH1 OFF, but independent "
                   "status confirmation was not run" in r
                   for r in ch1["failure_reasons"])
        assert statuses["ch1/static-sine"] == "N/A"
        assert result["resetCalls"] == 0
        assert statuses["ch1/final-safe-off"] == "PASS"
        assert statuses["ch2/final-safe-off"] == "PASS"
    elif scenario == "reset-on":
        assert statuses["ch1/static-sine"] == "FAIL"
        assert result["resetCalls"] == 1
        assert any("reset" in reason.lower() or "ON" in reason
                   for reason in case["failure_reasons"])
    elif scenario == "case-fail":
        # Group cleanup succeeds but the original failure is retained.
        assert statuses["ch1/static-sine"] == "FAIL"
        assert case["cleanup_status"] == "PASS"
        assert any("Injected case failure" in r for r in case["failure_reasons"])
    elif scenario == "cleanup-fail":
        assert statuses["ch1/static-sine"] == "FAIL"
        assert case["cleanup_status"] == "FAIL"
        assert any("Injected case failure" in r for r in case["failure_reasons"])
        assert any("group cleanup failure" in r for r in case["failure_reasons"])
    elif scenario == "queue-dirty":
        assert statuses["ch1/static-sine"] == "PASS"
        assert statuses["final-error-queue"] == "FAIL"
    elif scenario in {
        "initial-status-on", "before-status-on", "before-status-ch2-on",
        "before-status-error", "before-command-both-on",
        "cleanup-status-on", "final-status-on",
        "initial-status-ch2-on", "cleanup-status-ch2-on",
        "final-status-ch2-on", "cleanup-command-on",
        "cleanup-command-ch2-on", "final-command-on",
        "final-command-ch2-on", "cleanup-retry-fail",
    }:
        # Safe-off stops at the first failure: no further status query
        # delays cleanup/final action, and an unqueried channel is
        # unconfirmed FAIL, never PASS. General failures still allow a
        # later confirmed final OFF to pass.
        attempts = result["statusAttempts"]
        if scenario == "initial-status-on":
            assert "group/initial-safe-off-ch1-status" in attempts
            assert "group/initial-safe-off-ch2-status" not in attempts
            assert statuses["ch1/initial-safe-off"] == "FAIL"
            assert statuses["ch2/initial-safe-off"] == "FAIL"
            ch2 = next(c for c in result["cases"]
                       if c["name"] == "ch2/initial-safe-off")
            assert any("command readback confirmed CH2 OFF, but independent "
                       "status confirmation was not run" in r
                       for r in ch2["failure_reasons"])
            assert statuses["ch1/static-sine"] == "N/A"
            assert result["resetCalls"] == 0
        elif scenario.startswith("before-"):
            assert statuses["ch1/static-sine"] == "FAIL"
            assert case["cleanup_status"] == "PASS"
            assert result["resetCalls"] == 0
            # Cleanup Group OFF is the next stage attempt after the
            # failed before-reset Group OFF: nothing intervenes.
            stages = result["stageAttempts"]
            assert stages.index("ch1/static-sine/cleanup-group-command") == \
                stages.index("ch1/static-sine/before-command") + 1
            if scenario == "before-status-ch2-on":
                assert "ch1/static-sine/before-ch1-status" in attempts
                assert "ch1/static-sine/before-ch2-status" in attempts
            elif scenario == "before-command-both-on":
                assert not any("before-ch" in name for name in attempts)
            else:
                assert "ch1/static-sine/before-ch1-status" in attempts
                assert "ch1/static-sine/before-ch2-status" not in attempts
        elif scenario == "initial-status-ch2-on":
            # CH1 independent status confirmed OFF before CH2 read ON:
            # CH1 evidence is PASS with no filler reason.
            assert statuses["ch1/initial-safe-off"] == "PASS"
            assert statuses["ch2/initial-safe-off"] == "FAIL"
            ch1 = next(c for c in result["cases"]
                       if c["name"] == "ch1/initial-safe-off")
            assert ch1["failure_reasons"] == []
            assert statuses["ch1/static-sine"] == "N/A"
            assert result["resetCalls"] == 0
        elif scenario in {"cleanup-status-on", "cleanup-status-ch2-on",
                          "cleanup-command-on", "cleanup-command-ch2-on",
                          "cleanup-retry-fail"}:
            if scenario == "cleanup-status-on":
                assert "ch1/static-sine/cleanup-group-ch1-status" in attempts
                assert "ch1/static-sine/cleanup-group-ch2-status" not in attempts
            # The immediate retry is the next stage attempt after the
            # failed cleanup Group OFF; Sync never queues ahead of it.
            stages = result["stageAttempts"]
            assert stages.index("ch1/static-sine/cleanup-group-retry-command") == \
                stages.index("ch1/static-sine/cleanup-group-command") + 1
            if scenario == "cleanup-retry-fail":
                assert "ch1/static-sine/cleanup-sync" not in stages
                assert case["sync_cleanup_status"] == "unconfirmed"
                assert stages.index("group/final-safe-off-command") < \
                    stages.index("sync/final-safe-off")
            else:
                assert stages.index("ch1/static-sine/cleanup-sync") == \
                    stages.index("ch1/static-sine/cleanup-group-retry-command") + 1
                assert case["sync_cleanup_status"] == "confirmed"
            if scenario == "cleanup-status-ch2-on":
                # CH1 was independently confirmed; no filler reason.
                joined = " ".join(case["failure_reasons"])
                assert "CH1 was not independently confirmed" not in joined
                assert "confirmed CH1 OFF, but independent" not in joined
            assert statuses["ch1/static-sine"] == "FAIL"
            assert case["cleanup_status"] == "FAIL"
            assert result["resetCalls"] == 1
        elif scenario in {"final-status-ch2-on", "final-command-on",
                          "final-command-ch2-on"}:
            # Final failure retries immediately; first evidence retained.
            assert "group/final-safe-off-retry-command" in result["groupAttempts"]
            assert statuses["ch1/static-sine"] == "PASS"
            assert result["resetCalls"] == 1
            if scenario == "final-status-ch2-on":
                assert statuses["ch1/final-safe-off"] == "PASS"
                assert statuses["ch2/final-safe-off"] == "FAIL"
            else:
                assert statuses["ch1/final-safe-off"] == "FAIL"
                assert statuses["ch2/final-safe-off"] == "FAIL"
                other = 2 if scenario == "final-command-on" else 1
                case_other = next(
                    c for c in result["cases"]
                    if c["name"] == f"ch{other}/final-safe-off")
                assert any(
                    f"command readback confirmed CH{other} OFF, but "
                    "independent status confirmation was not run" in r
                    for r in case_other["failure_reasons"])
            assert statuses["sync/final-safe-off"] == "PASS"
            return
        else:  # final-status-on
            assert "group/final-safe-off-ch1-status" in attempts
            assert "group/final-safe-off-ch2-status" not in attempts
            assert statuses["ch1/static-sine"] == "PASS"
            assert statuses["ch1/final-safe-off"] == "FAIL"
            assert statuses["ch2/final-safe-off"] == "FAIL"
            ch2 = next(c for c in result["cases"]
                       if c["name"] == "ch2/final-safe-off")
            assert any("command readback confirmed CH2 OFF, but independent "
                       "status confirmation was not run" in r
                       for r in ch2["failure_reasons"])
            assert statuses["sync/final-safe-off"] == "PASS"
            return
        assert statuses["ch1/final-safe-off"] == "PASS"
        assert statuses["ch2/final-safe-off"] == "PASS"
        assert statuses["sync/final-safe-off"] == "PASS"
    elif scenario in {
        "initial-queue-unconfirmed", "cleanup-queue-unconfirmed",
        "before-queue-unconfirmed", "step-queue-unconfirmed",
        "reset-queue-unconfirmed",
        "baseline-queue-unconfirmed", "final-queue-unconfirmed",
        "initial-queue-dirty", "cleanup-queue-dirty",
        "baseline-queue-dirty",
    }:
        # One rule at every error-queue call site: the query-only drain
        # fails its diagnostic stage and stops further cases, but never
        # pollutes main/Sync safe-off evidence or the final order
        # (confirmed main outputs are rechecked after final Sync OFF).
        assert statuses["ch1/final-safe-off"] == "PASS"
        assert statuses["ch2/final-safe-off"] == "PASS"
        assert statuses["sync/final-safe-off"] == "PASS"
        stages = result["stageAttempts"]
        assert stages.index("sync/final-safe-off") < \
            stages.index("group/final-safe-off-command")
        if scenario.startswith("initial-queue"):
            assert statuses["ch1/initial-safe-off"] == "FAIL"
            assert statuses["ch2/initial-safe-off"] == "FAIL"
            assert statuses["ch1/static-sine"] == "N/A"
            assert result["resetCalls"] == 0
        elif scenario.startswith("cleanup-queue"):
            assert statuses["ch1/static-sine"] == "FAIL"
            assert case["cleanup_status"] == "FAIL"
            assert result["resetCalls"] == 1
        elif scenario == "before-queue-unconfirmed":
            assert statuses["ch1/static-sine"] == "FAIL"
            assert case["cleanup_status"] == "PASS"
            assert result["resetCalls"] == 0
        elif scenario in {"step-queue-unconfirmed", "reset-queue-unconfirmed"}:
            assert statuses["ch1/static-sine"] == "FAIL"
            assert case["cleanup_status"] == "PASS"
            assert result["resetCalls"] == 1
        elif scenario.startswith("baseline-queue"):
            assert statuses["baseline-error-drain"] == "FAIL"
            assert statuses["ch1/initial-safe-off"] == "PASS"
            assert statuses["ch2/initial-safe-off"] == "PASS"
            assert statuses["ch1/static-sine"] == "N/A"
            assert result["resetCalls"] == 0
        else:  # final-queue-unconfirmed
            assert statuses["ch1/static-sine"] == "PASS"
            assert statuses["final-error-queue"] == "FAIL"
    elif scenario.endswith("-termination") or scenario in {
        "before-status-unconfirmed", "before-status-ch2-unconfirmed",
        "cleanup-status-unconfirmed", "cleanup-status-ch2-unconfirmed",
    }:
        # Group OFF covers both channels: an unconfirmed subprocess
        # termination at any stage marks both channels unconfirmed, so
        # neither final evidence entry can PASS even though the final
        # Group OFF readback succeeds. Sync evidence is unaffected.
        assert statuses["ch1/final-safe-off"] == "FAIL"
        assert statuses["ch2/final-safe-off"] == "FAIL"
        assert statuses["sync/final-safe-off"] == "PASS"
        for channel in (1, 2):
            final = next(c for c in result["cases"]
                         if c["name"] == f"ch{channel}/final-safe-off")
            assert any("remains unconfirmed" in r for r in final["failure_reasons"])
        if scenario != "final-termination":
            # Unconfirmed main outputs are rechecked before final Sync OFF.
            assert result["stageAttempts"].index("group/final-safe-off-command") < \
                result["stageAttempts"].index("sync/final-safe-off")
        if scenario == "initial-termination":
            assert statuses["ch1/initial-safe-off"] == "FAIL"
            assert statuses["ch2/initial-safe-off"] == "FAIL"
            assert statuses["ch1/static-sine"] == "N/A"
            assert result["resetCalls"] == 0
            assert result["groupAttempts"] == [
                "group/initial-safe-off-command",
                "group/final-safe-off-command",
            ]
        elif scenario.endswith("before-termination") or scenario in {
            "before-status-unconfirmed", "before-status-ch2-unconfirmed",
        }:
            if scenario == "before-status-unconfirmed":
                # CH1 status termination unconfirmed: CH2 status is not
                # queried behind it, cleanup still runs immediately.
                assert "ch1/static-sine/before-ch2-status" not in result["statusAttempts"]
            assert statuses[recipe_name] == "FAIL"
            assert case["cleanup_status"] == "FAIL"
            # Sync cleanup defers behind the final Group OFF while main
            # evidence remains unconfirmed.
            assert f"{recipe_name}/cleanup-sync" not in result["stageAttempts"]
            assert case["sync_cleanup_status"] == "unconfirmed"
            assert result["resetCalls"] == 0
            assert len(result["groupAttempts"]) == 4
        elif scenario.endswith("cleanup-termination") or scenario in {
            "cleanup-status-unconfirmed", "cleanup-status-ch2-unconfirmed",
        }:
            assert statuses[recipe_name] == "FAIL"
            assert case["cleanup_status"] == "FAIL"
            assert result["resetCalls"] == 1
            # Immediate cleanup retry, then Sync deferred to final.
            assert f"{recipe_name}/cleanup-group-retry-command" in \
                result["groupAttempts"]
            assert f"{recipe_name}/cleanup-sync" not in result["stageAttempts"]
            assert case["sync_cleanup_status"] == "unconfirmed"
            assert len(result["groupAttempts"]) == 5
        elif scenario == "final-termination":
            assert statuses["ch1/static-sine"] == "PASS"
            assert result["resetCalls"] == 1
            assert "group/final-safe-off-retry-command" in result["groupAttempts"]
            assert len(result["groupAttempts"]) == 5
    elif scenario == "reset-unconfirmed":
        # Reset affects both main outputs and Sync: all final evidence
        # stays FAIL even though cleanup and final OFF readbacks succeed.
        assert statuses["ch1/static-sine"] == "FAIL"
        assert case["cleanup_status"] == "FAIL"
        assert result["resetCalls"] == 1
        assert statuses["ch1/final-safe-off"] == "FAIL"
        assert statuses["ch2/final-safe-off"] == "FAIL"
        assert statuses["sync/final-safe-off"] == "FAIL"
    elif scenario == "final-general-fail":
        # Command readback CH2 ON stops status queries: CH1 final
        # evidence is FAIL with the precise command-confirmed reason,
        # and the immediate retry runs before Sync.
        assert statuses["ch1/static-sine"] == "PASS"
        assert statuses["ch1/final-safe-off"] == "FAIL"
        assert statuses["ch2/final-safe-off"] == "FAIL"
        assert statuses["sync/final-safe-off"] == "PASS"
        assert not any("final-safe-off-ch" in name
                       for name in result["statusAttempts"])
        assert "group/final-safe-off-retry-command" in result["groupAttempts"]
    elif scenario == "before-general-fail":
        # A confirmed-termination Group OFF failure before reset fails the
        # case and blocks reset, but later confirmed OFF evidence passes.
        assert statuses["ch1/static-sine"] == "FAIL"
        assert case["cleanup_status"] == "PASS"
        assert result["resetCalls"] == 0
        assert statuses["ch1/final-safe-off"] == "PASS"
        assert statuses["ch2/final-safe-off"] == "PASS"
        assert not any("before-ch" in name for name in result["statusAttempts"])


def test_preflight_failure_reasons_come_from_new_shareable_report(artifact_root):
    # Artifacts keep the _preflight/run_*/shareable layout. Ownership is
    # proven by the pointer file in the parent run's private directory
    # plus the unique suffix in the pointed run directory name, and the
    # report is probed by exact path: the shared root is never
    # enumerated, so a root that is creatable/traversable but not
    # enumerable still yields this run's reason. A wrong target, corrupt
    # JSON, a missing/malformed/mismatched pointer, or an unreadable
    # report yields no reasons and the caller keeps the exit-code
    # message.
    suffix = "abc123def4567890"
    other_suffix = "0123456789abcdef"
    run_name = f"run_20261220_210000_000_{suffix}"

    def write_report(root, run, payload):
        shareable = root / run / "shareable"
        shareable.mkdir(parents=True)
        text = payload if isinstance(payload, str) else json.dumps(payload)
        (shareable / "report.json").write_text(text, encoding="utf-8")

    def write_pointer(name, content):
        pointer = artifact_root / f"pointer-{name}.txt"
        pointer.write_text(content, encoding="utf-8")
        return pointer

    def reason_payload(reason):
        return {
            "kind": "cli-preflight", "status": "FAIL",
            "target": "keysight-33510b",
            "cases": [{
                "name": "keysight-33510b/mode-admission", "status": "FAIL",
                "failure_reasons": [reason, reason, f"leaked {USB_RESOURCE}"],
            }],
        }

    base = reason_payload(
        "The selected model keysight-33510b does not support "
        "Arbitrary validation."
    )
    roots = {}
    for name in ("valid", "wrong", "broken", "multiple", "unreadable",
                 "shared", "nonenumerable"):
        roots[name] = artifact_root / name
    write_report(roots["valid"], run_name, base)
    write_report(roots["wrong"], run_name, {**base, "target": "keysight-33521b"})
    write_report(roots["broken"], run_name, "{not json")
    # Another run directory carries the same suffix; the pointer selects
    # exactly this run's report without enumerating the root.
    write_report(roots["multiple"], run_name, base)
    write_report(roots["multiple"], f"run_20261220_210001_000_{suffix}",
                 reason_payload("Same-suffix other run reason."))
    # Report path exists but is a directory, not a readable file.
    (roots["unreadable"] / run_name / "shareable" / "report.json").mkdir(
        parents=True)
    # Parallel parent runs share one _preflight root; each pointer plus
    # suffix selects only its own report, and a historical same-target
    # report is never cited.
    write_report(roots["shared"], run_name, base)
    write_report(roots["shared"], f"run_20261220_210000_001_{other_suffix}",
                 reason_payload("Parallel run reason."))
    write_report(roots["shared"], "run_other",
                 reason_payload("Other run reason."))
    write_report(roots["nonenumerable"], run_name, base)
    not_a_directory = artifact_root / "not-a-directory"
    not_a_directory.write_text("x", encoding="utf-8")
    pointer = write_pointer("valid", run_name)
    other_pointer = write_pointer(
        "other", f"run_20261220_210000_001_{other_suffix}")
    # name -> (root, suffix, pointer)
    calls = {
        name: (roots[name], suffix, pointer)
        for name in ("valid", "wrong", "broken", "multiple", "unreadable",
                     "shared", "nonenumerable")
    }
    calls["shared_other"] = (roots["shared"], other_suffix, other_pointer)
    calls["missing_root"] = (artifact_root / "missing", suffix, pointer)
    calls["not_a_directory"] = (not_a_directory, suffix, pointer)
    calls["missing_pointer"] = (
        roots["valid"], suffix, artifact_root / "pointer-missing.txt")
    calls["pointer_other_suffix"] = (roots["shared"], suffix, other_pointer)
    calls["pointer_historical"] = (
        roots["shared"], suffix, write_pointer("historical", "run_other"))
    calls["pointer_traversal"] = (
        roots["valid"], suffix,
        write_pointer("traversal", f"../valid/{run_name}"))
    calls["pointer_embedded_newline"] = (
        roots["valid"], suffix,
        write_pointer("newline", f"{run_name}\n{run_name}"))
    calls["pointer_empty"] = (roots["valid"], suffix, write_pointer("empty", ""))
    # Suffix validation is strict at the reading end too: control
    # characters, whitespace, and path fragments never match, even with
    # a valid pointer and report in place.
    for index, bad_suffix in enumerate(
            (suffix + "\n", suffix + "\r", suffix + "\t", " " + suffix,
             suffix + " ", "../" + suffix, suffix + "/x", "")):
        calls[f"bad_suffix_{index}"] = (roots["valid"], bad_suffix, pointer)

    def quoted(value):
        return str(value).replace("'", "''")

    lines = []
    for name, (root, run_suffix, pointer_path) in calls.items():
        # PowerShell single-quoted strings cannot carry the control
        # characters under test; build them from character codes.
        suffix_expr = "'" + quoted(run_suffix) + "'"
        for char, code in (("\n", "`n"), ("\r", "`r"), ("\t", "`t")):
            if char in run_suffix:
                head, _, tail = run_suffix.partition(char)
                suffix_expr = (
                    "'" + quoted(head) + "' + \"" + code + "\" + '"
                    + quoted(tail) + "'"
                )
        lines.append(
            f"${name} = @(Get-PreflightFailureReasons "
            f"-PreflightRoot '{quoted(root)}' "
            f"-RunSuffix ({suffix_expr}) "
            f"-RunPointerPath '{quoted(pointer_path)}' "
            f"-ExpectedModel 'keysight-33510b' -Resource '{USB_RESOURCE}')"
        )
    keys = "; ".join(f"{name} = ${name}" for name in calls)
    body = "\n".join(lines) + (
        "\nWrite-Output ('RESULT:' + (@{" + keys +
        "} | ConvertTo-Json -Depth 4 -Compress))\n"
    )
    # Creatable/traversable but not enumerable: write+execute, no read.
    # Windows ACLs differ; there the exact-path code path is the same
    # and the remaining cases cover it.
    nonenumerable = roots["nonenumerable"]
    if os.name != "nt":
        os.chmod(nonenumerable, 0o333)
    try:
        result = _run_powershell_test(artifact_root, body)
    finally:
        if os.name != "nt":
            os.chmod(nonenumerable, 0o755)
    expected = [
        "The selected model keysight-33510b does not support Arbitrary validation."
    ]
    assert result["valid"] == expected
    assert result["multiple"] == expected
    assert result["shared"] == expected
    assert result["shared_other"] == ["Parallel run reason."]
    assert result["nonenumerable"] == expected
    for name in calls:
        if name not in {"valid", "multiple", "shared", "shared_other",
                        "nonenumerable"}:
            assert result[name] == [], name


@pytest.mark.posix_only
def test_preflight_pointer_under_nonenumerable_root(artifact_root, fake_git):
    # Integration: _preflight pre-created write+execute only. Preflight
    # still creates its run directory under it, publishes, and writes
    # the pointer into the live run's private directory; the report is
    # then locatable by exact path in the established layout.
    if os.name == "nt":
        pytest.skip("POSIX directory permissions are unavailable")
    preflight_root = artifact_root / "_preflight"
    preflight_root.mkdir()
    os.chmod(preflight_root, 0o333)
    try:
        result = _run_script(
            LIVE_SCRIPT, artifact_root, "-Target", "keysight-33521b",
            "-Suite", "smoke", "-Connection", "usb",
            "-Resource", USB_RESOURCE, "-PlanOnly", "-DebugArtifacts",
        )
        assert result.returncode == 0, result.stdout + result.stderr
        run = _only_run(artifact_root)
        pointer = run / "private" / "preflight" / "run-directory.txt"
        run_name = pointer.read_text(encoding="utf-8")
        assert run_name.startswith("run_")
        report = preflight_root / run_name / "shareable" / "report.json"
        assert json.loads(report.read_text(encoding="utf-8"))["status"] == "PASS"
        private = preflight_root / run_name / "private" / "report.json"
        assert json.loads(private.read_text(encoding="utf-8"))["status"] == "PASS"
    finally:
        os.chmod(preflight_root, 0o755)
    # Established layout, findable by the old glob once enumerable again.
    own = list(preflight_root.glob("run_*/shareable/report.json"))
    assert len(own) == 1
    assert own[0].parent.parent.parent.name == "_preflight"


def test_full_command_termination_scope_matches_operation(artifact_root):
    # The throwing operation annotates what it can affect: Group OFF both
    # channels, Sync only Sync, a channel command only that channel, and
    # the query-only error queue nothing at all.
    result = _run_powershell_test(artifact_root, r'''
$liveCommon = @()
$run = [pscustomobject]@{ Private = $PSScriptRoot }
$fullVisaLibrary = '@ivi'
$targetCapabilityModel = '33510B'
function Invoke-WavegenJson {
    param($Name, $CliArguments, $ArtifactDirectory, $VisaLibrary)
    $timeout = [TimeoutException]::new(
        'Timed out. Subprocess termination could not be confirmed.')
    $timeout.Data['TerminationUnconfirmed'] = $true
    throw $timeout
}
function Get-Scope {
    param($Arguments, [int]$Channel = 0)
    try {
        Invoke-FullCommand -Name 'probe' -Arguments $Arguments -Channel $Channel
        return @{ channels = @(); sync = $false; threw = $false }
    } catch {
        return @{
            channels = @($_.Exception.Data['UnconfirmedChannels'])
            sync = [bool]$_.Exception.Data['SyncUnconfirmed']
            threw = $true
        }
    }
}
Write-Output ('RESULT:' + (@{
    queue = Get-Scope @('read-errors', '--max-reads', '20')
    group = Get-Scope @('output', '--state', 'off', '--channel', 'all')
    sync = Get-Scope @('sync-output', '--state', 'off')
    channel = Get-Scope @('output', '--state', 'off') -Channel 1
} | ConvertTo-Json -Depth 4 -Compress))
''')
    assert result["queue"] == {"channels": [], "sync": False, "threw": True}
    assert result["group"] == {"channels": [1, 2], "sync": False, "threw": True}
    assert result["sync"] == {"channels": [], "sync": True, "threw": True}
    assert result["channel"] == {"channels": [1], "sync": False, "threw": True}
