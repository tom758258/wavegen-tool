"""Focused hardware-free acceptance gate and versioned archive contracts."""

from contextlib import nullcontext
from importlib.metadata import version as distribution_version
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import tarfile
from pathlib import Path
from unittest.mock import Mock
import xml.etree.ElementTree as ET
import zipfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import packaging_acceptance as acceptance  # noqa: E402
from packaging_acceptance import (  # noqa: E402
    required_test_env, verify_node_report, verify_pytest_report, windows_zip,
)
import windows_artifact_smoke as smoke  # noqa: E402
from windows_artifact_smoke import fake_idn_resource  # noqa: E402
from wavegen_tool_core.visa import identify_instrument  # noqa: E402

# Cases that reach the real version records must follow the installed
# distribution instead of a fixed release number; isolated fixtures below
# keep their own simulated version.
APP_VERSION = distribution_version("wavegen-tool")


@pytest.mark.parametrize(("version", "root"), [(None, "wavegen-tool"), ("0.1.0", "wavegen-tool-0.1.0")])
def test_windows_archive_root_matches_mode(tmp_path, version, root):
    folder = tmp_path / "bundle"
    folder.mkdir()
    (folder / "Wavegen Tool.exe").write_bytes(b"fixture")
    (folder / "_internal").mkdir()
    (folder / "_internal" / "data").write_bytes(b"fixture")
    archive = tmp_path / "bundle.zip"
    windows_zip(folder, archive, version)
    with zipfile.ZipFile(archive) as packaged:
        assert set(packaged.namelist()) == {
            f"{root}/Wavegen Tool.exe",
            f"{root}/_internal/data",
        }


@pytest.mark.parametrize(("counts", "case", "valid"), [
    ('tests="1" failures="0" errors="0" skipped="0"', "<testcase/>", True),
    ('tests="1" failures="0" errors="0" skipped="1"', "<testcase><skipped/></testcase>", False),
    ('tests="1" failures="1" errors="0" skipped="0"', "<testcase><failure/></testcase>", False),
    ('tests="2" failures="0" errors="0" skipped="0"', "<testcase/>", False),
    ('tests="0" failures="0" errors="0" skipped="0"', "", False),
])
def test_required_pytest_gate(tmp_path, counts, case, valid):
    report = tmp_path / "report.xml"
    report.write_text(f"<testsuites><testsuite {counts}>{case}</testsuite></testsuites>")
    if valid:
        verify_pytest_report(report)
    else:
        with pytest.raises(RuntimeError):
            verify_pytest_report(report)


def test_missing_pytest_report_fails(tmp_path):
    with pytest.raises(FileNotFoundError):
        verify_pytest_report(tmp_path / "missing.xml")


@pytest.mark.parametrize(("passed", "skipped", "valid"), [(2, 0, True), (1, 1, False)])
def test_required_node_gate(passed, skipped, valid):
    report = f"# tests 2\n# pass {passed}\n# fail 0\n# cancelled 0\n# skipped {skipped}\n# todo 0"
    if valid:
        verify_node_report(report)
    else:
        with pytest.raises(RuntimeError):
            verify_node_report(report)


def test_missing_node_report_fails():
    with pytest.raises(RuntimeError):
        verify_node_report("")


@pytest.mark.parametrize("outcome", [
    "pass", "skip", "todo", "fail", "missing_files", "missing_node",
    "pytest_fail", "pytest_skip", "pytest_missing", "timeout",
])
def test_required_desktop_node_suite(tmp_path, monkeypatch, outcome):
    if acceptance.shutil.which("node") is None:
        pytest.skip("Node.js is required for Desktop release tests")
    desktop = tmp_path / "desktop"
    desktop.mkdir()
    if outcome != "missing_files":
        (desktop / "first.test.cjs").write_text(
            "require('node:test').test('first', () => {});\n", encoding="utf-8",
        )
        directive = {"skip": ".skip", "todo": ".todo"}.get(outcome, "")
        body = "throw new Error('private diagnostic');" if outcome == "fail" else ""
        (desktop / "second.test.cjs").write_text(
            f"require('node:test').test{directive}('second', () => {{ {body} }});\n"
            "console.error('private stderr');\n", encoding="utf-8",
        )

    def run(*args, **kwargs):
        assert args[0] == acceptance.PYTHON
        assert args[1:13] == ("-E", "-s", "-m", "pytest", "tests", "-q", "-rs",
                              "-m", "not hardware and not posix_only", "--strict-markers",
                              "-p", "no:cacheprovider")
        assert args[13:15] == ("-p", "scripts._required_pytest")
        assert Path(args[args.index("--basetemp") + 1]).name == "pytest-no-hardware"
        report = Path(args[args.index("--junitxml") + 1])
        assert report.name == "release-pytest.xml"
        if outcome == "pytest_fail":
            raise subprocess.CalledProcessError(1, args)
        if outcome != "pytest_missing":
            counts, case = ('skipped="1"', "<testcase><skipped/></testcase>") if (
                outcome == "pytest_skip"
            ) else ('skipped="0"', "<testcase/>")
            report.write_text(
                f'<testsuite tests="1" failures="0" errors="0" {counts}>'
                f'{case}</testsuite>', encoding="utf-8",
            )

    monkeypatch.setattr(acceptance, "ROOT", tmp_path)
    monkeypatch.setattr(acceptance, "run", run)
    if outcome == "missing_node":
        monkeypatch.setattr(acceptance.shutil, "which", lambda _: None)
    if outcome == "timeout":
        def timeout(command, **kwargs):
            assert kwargs["check"] and kwargs["timeout"] == 1800
            kwargs["stdout"].write("partial TAP\n")
            kwargs["stderr"].write("partial diagnostic\n")
            raise subprocess.TimeoutExpired(command, kwargs["timeout"])
        monkeypatch.setattr(acceptance.subprocess, "run", timeout)

    checks, results = {}, {}
    errors = {
        "fail": subprocess.CalledProcessError, "pytest_fail": subprocess.CalledProcessError,
        "pytest_missing": FileNotFoundError, "timeout": subprocess.TimeoutExpired,
    }
    if outcome == "pass":
        acceptance.run_required_tests(tmp_path, checks, results)
    else:
        with pytest.raises(errors.get(outcome, RuntimeError)):
            acceptance.run_required_tests(tmp_path, checks, results)
    pytest_failed = outcome.startswith("pytest_")
    if not pytest_failed:
        assert results["pytest"] == dict(tests=1, failures=0, errors=0, skipped=0, passed=1)
    if outcome == "pass":
        assert results["desktop_node"]["tests"] == results["desktop_node"]["pass"] == 2
    assert checks == {
        "pytest": "failed" if pytest_failed else "passed",
        "desktop_node": "not_run" if pytest_failed else "passed" if outcome == "pass" else "failed",
    }
    node_log = tmp_path / "release-node.txt"
    stderr_log = tmp_path / "release-node.stderr.txt"
    if pytest_failed or outcome in {"missing_files", "missing_node"}:
        assert not node_log.exists() and not stderr_log.exists()
    elif outcome == "timeout":
        assert "partial TAP" in node_log.read_text(encoding="utf-8")
        assert "partial diagnostic" in stderr_log.read_text(encoding="utf-8")
    else:
        output = node_log.read_text(encoding="utf-8")
        assert "# tests 2" in output
        assert "private stderr" in output + stderr_log.read_text(encoding="utf-8")
        if outcome == "fail":
            assert "private diagnostic" in output
            assert "# fail 1" in output


def test_loopback_vxi11_identify():
    # Exercise the locked real @py session and fake peer before Windows builds.
    with fake_idn_resource() as resource:
        result = identify_instrument(resource, "@py")
        assert result.backend == "@py"
        assert result.identity.canonical_model_id == "keysight-33521b"


def test_required_collection_cannot_be_filtered(tmp_path, monkeypatch):
    keys = ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTEST_DISABLE_PLUGIN_AUTOLOAD", "NODE_OPTIONS")
    for key in keys:
        monkeypatch.setenv(key, "external-setting")
    env = required_test_env()
    assert all(key not in env for key in keys)
    cases = tmp_path / "test_required.py"
    cases.write_text(
        "import pytest\n"
        "def test_selected(): pass\n"
        "def test_other(): pass\n"
        "@pytest.mark.hardware\ndef test_hardware(): pass\n"
        "@pytest.mark.posix_only\ndef test_posix(): pass\n",
        encoding="utf-8")
    command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
               "-p", "scripts._required_pytest", "--basetemp", str(tmp_path / "nested"),
               str(cases)]
    report = tmp_path / "cases.xml"
    command.extend(["--strict-markers", "--junitxml", str(report)])
    windows_filter = ["-m", "not hardware and not posix_only"]
    required = {"test_selected", "test_other"}
    for extra, expected in (
        (["-m", "not hardware"], required | {"test_posix"}),
        (windows_filter, required if sys.platform == "win32" else None),
        (["-k", "selected"], None),
        (["-m", "not hardware", "-k", "selected"], None),
        (windows_filter + ["-k", "selected"], None),
    ):
        result = subprocess.run(command + extra, cwd=Path(__file__).resolve().parents[2],
                                env=env, capture_output=True, text=True, timeout=30)
        if expected is None:
            assert result.returncode == pytest.ExitCode.USAGE_ERROR, result.stdout + result.stderr
        else:
            assert result.returncode == 0, result.stdout + result.stderr
            assert {case.attrib["name"] for case in ET.parse(report).iter("testcase")} == expected


@pytest.mark.parametrize("failure", ["startup", "health", "close_timeout", None])
def test_native_cleanup(failure, monkeypatch):
    process = Mock()
    process.poll.side_effect = [None, None if failure in {"startup", "close_timeout"} else 0]
    process.wait.side_effect = (
        [subprocess.TimeoutExpired("app", 35), 1] if failure == "close_timeout"
        else [1 if failure == "startup" else 0]
    )
    request_close = Mock(return_value=failure != "startup")
    connections = Mock(return_value=[])
    monkeypatch.setattr(smoke.psutil, "net_connections", connections)

    def exercise():
        with smoke.native_test_cleanup(process, 8030, request_close):
            if failure in {"startup", "health"}:
                raise TimeoutError(failure)

    if failure:
        with pytest.raises((TimeoutError, RuntimeError, subprocess.TimeoutExpired)):
            exercise()
    else:
        exercise()
    request_close.assert_called_once_with()
    assert process.terminate.called == (failure in {"startup", "close_timeout"})
    assert process.wait.call_args_list[-1].kwargs["timeout"] == (
        10 if process.terminate.called else 35
    )
    connections.assert_called_once_with(kind="tcp4")


def test_loopback_port_closure_requires_no_listener():
    # Check a real disposable loopback listener, not an ambiguous connect timeout.
    with socket.create_server(("127.0.0.1", 0)) as listener:
        port = listener.getsockname()[1]
        assert not smoke.loopback_port_closed(port)
    smoke.wait_for(lambda: smoke.loopback_port_closed(port), "Test listener still present", 5)


@pytest.mark.parametrize("desktop", [True, False])
@pytest.mark.parametrize("has_main", [True, False])
def test_native_smoke_distinguishes_main_window_from_same_title_dialog(
    desktop, has_main, monkeypatch, tmp_path,
):
    title, main_class = ("Wavegen Tool", "Chrome_WidgetWin_1") if desktop else (
        "Wavegen Tool WebUI Launcher", "TkTopLevel"
    )
    classes = {1: "#32770"}
    if has_main:
        classes[2] = main_class
    process = Mock(pid=321)
    process.poll.return_value = None
    user = Mock()
    user.EnumWindows.side_effect = lambda visit, _: [visit(hwnd, 0) for hwnd in classes]
    user.GetWindowThreadProcessId.side_effect = lambda _, pid: setattr(pid._obj, "value", 321)
    user.IsWindowVisible.return_value = True
    user.GetWindowTextW.side_effect = lambda _, buffer, size: setattr(buffer, "value", title)
    user.GetClassNameW.side_effect = lambda hwnd, buffer, size: setattr(buffer, "value", classes[hwnd])
    monkeypatch.setattr(smoke.ct, "WinDLL", lambda *args, **kwargs: user, raising=False)
    monkeypatch.setattr(smoke.ct, "WINFUNCTYPE", lambda *_: lambda callback: callback, raising=False)
    monkeypatch.setattr(smoke.subprocess, "Popen", Mock(return_value=process))
    monkeypatch.setattr(smoke, "free_port", lambda: 8030)
    # Cleanup has its own error-path tests; isolate the actual window selection.
    monkeypatch.setattr(smoke, "native_test_cleanup", lambda *_: nullcontext())
    health = Mock(return_value={"application": smoke.APPLICATION, "version": "0.1.0"})
    monkeypatch.setattr(smoke, "health", health)

    def check_once(check, message, *_):
        result = check()
        if not result:
            raise TimeoutError(message)
        return result

    monkeypatch.setattr(smoke, "wait_for", check_once)
    exe = tmp_path / (title + ".exe")
    if has_main:
        smoke.native_window_smoke(exe, "0.1.0", tmp_path, desktop=desktop)
        health.assert_called_once_with(8030)
        if desktop:
            user.SetWindowPos.assert_called_once_with(2, None, 0, 0, 860, 620, 0x0016)
    else:
        with pytest.raises(TimeoutError, match="No native window"):
            smoke.native_window_smoke(exe, "0.1.0", tmp_path, desktop=desktop)
        health.assert_not_called()
        user.SetWindowPos.assert_not_called()



def make_link(link, target):
    """Create a directory link, forcing a junction on Windows.

    Junctions are the Windows reparse-point case that link handling must
    not descend into, so Windows runs must exercise them even where
    creating a symbolic link would also succeed.
    """
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)],
                       check=True, capture_output=True, text=True)
    else:
        link.symlink_to(target, target_is_directory=True)


def make_release(folder, version="0.1.0", *, entry_points=None, wheel_version=None,
                 sdist_version=None):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"wavegen-tool-{version}-windows-x64.zip").write_bytes(b"fixture-zip")
    scripts = entry_points or {
        "wavegen-tool": "wavegen_tool_cli.cli:main",
        "wavegen-tool-webui": "wavegen_tool_webui.server:main",
        "wavegen-tool-webui-launcher": "wavegen_tool_webui.launcher:main",
    }
    dist_info = f"wavegen_tool-{version}.dist-info"
    with zipfile.ZipFile(folder / f"wavegen_tool-{version}-py3-none-any.whl", "w") as wheel:
        wheel.writestr(f"{dist_info}/METADATA",
                       f"Metadata-Version: 2.1\nName: wavegen-tool\n"
                       f"Version: {wheel_version or version}\n")
        wheel.writestr(f"{dist_info}/entry_points.txt",
                       "[console_scripts]\n" + "".join(
                           f"{name} = {target}\n" for name, target in scripts.items()))
        wheel.writestr(f"{dist_info}/WHEEL",
                       "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
        wheel.writestr(f"{dist_info}/RECORD", "")
        wheel.writestr("wavegen_tool_cli/cli.py", "")
    root = f"wavegen_tool-{version}"
    members = {
        f"{root}/PKG-INFO": (f"Metadata-Version: 2.1\nName: wavegen-tool\n"
                             f"Version: {sdist_version or version}\n").encode(),
        f"{root}/pyproject.toml": b"", f"{root}/README.md": b"",
        f"{root}/LICENSE": b"", f"{root}/setup.py": b"", f"{root}/MANIFEST.in": b"",
        f"{root}/desktop/assets/wavegen-icon.ico": b"",
        f"{root}/desktop/assets/wavegen-icon.png": b"",
        f"{root}/src/wavegen_tool_core/__init__.py": b"",
        f"{root}/src/wavegen_tool_cli/cli.py": b"",
        f"{root}/src/wavegen_tool_webui/__init__.py": b"",
    }
    with tarfile.open(folder / f"wavegen_tool-{version}.tar.gz", "w:gz") as sdist:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            sdist.addfile(info, io.BytesIO(data))
    names = sorted((f"wavegen-tool-{version}-windows-x64.zip",
                    f"wavegen_tool-{version}-py3-none-any.whl",
                    f"wavegen_tool-{version}.tar.gz"))
    (folder / "checksums.txt").write_text(
        "".join(f"{acceptance.hash_file(folder / name)}  {name}\n" for name in names),
        encoding="ascii")
    return folder


def passed_report(commit="a" * 40, version="0.1.0", artifacts=None):
    return {
        "status": "passed", "hardware_touched": False, "visa_io_performed": False,
        "commit": commit, "version": version,
        "checks": {name: "passed" for name in acceptance.ACCEPTANCE_CHECKS},
        "stages": [{"name": name, "status": "passed", "duration_seconds": 0.1}
                   for name in acceptance.ACCEPTANCE_CHECKS],
        "local_test_checks": dict(pytest="passed", desktop_node="passed"),
        "test_results": {
            "pytest": dict(tests=10, passed=10, failures=0, errors=0, skipped=0),
            "desktop_node": dict(tests=2, fail=0, cancelled=0, skipped=0, todo=0, **{"pass": 2}),
        },
        "artifacts": artifacts or {},
    }


@pytest.mark.parametrize("outcome", [
    "pass", "pytest_fail", "node_fail", "build_fail", "install_fail",
    "extract_fail", "plan_fail", "final_mismatch",
])
def test_acceptance_runs_tests_once_before_single_build(tmp_path, monkeypatch, outcome):
    work = tmp_path / ".tmp_tests"
    work.mkdir()
    output = work / "acceptance"
    commit = "a" * 40
    calls = []
    monkeypatch.setattr(acceptance, "WORK", work)
    monkeypatch.setattr(acceptance, "need_windows", lambda: None)
    monkeypatch.setattr(acceptance, "clean_head", lambda: commit)
    monkeypatch.setattr(acceptance, "verify_locked_environment", lambda: APP_VERSION)
    monkeypatch.setattr(acceptance, "run", lambda *args, **kwargs: None)

    def tests(directory, checks, results):
        calls.append("tests")
        checks["pytest"] = "failed" if outcome == "pytest_fail" else "passed"
        if outcome == "pytest_fail":
            raise RuntimeError("fixture pytest failure")
        results["pytest"] = dict(tests=10, passed=10, failures=0, errors=0, skipped=0)
        checks["desktop_node"] = "failed" if outcome == "node_fail" else "passed"
        if outcome == "node_fail":
            raise RuntimeError("fixture node failure")
        results["desktop_node"] = dict(tests=2, **{"pass": 2}, fail=0,
                                       cancelled=0, skipped=0, todo=0)

    def snapshot(revision, destination):
        calls.append("snapshot")
        assert revision == commit
        destination.mkdir(parents=True)
        return destination

    def build(folder, source=None, work=None):
        calls.append("build")
        assert source.name == "source" and work.name == "build-work"
        if outcome == "build_fail":
            raise RuntimeError("fixture build failure")
        make_release(folder, version=APP_VERSION)

    def stage(name):
        def operation(*args, **kwargs):
            calls.append(name)
            if outcome == f"{name}_fail":
                raise RuntimeError(f"fixture {name} failure")
        return operation

    monkeypatch.setattr(acceptance, "run_required_tests", tests)
    monkeypatch.setattr(acceptance, "source_snapshot", snapshot)
    monkeypatch.setattr(acceptance, "build_release", build)
    monkeypatch.setattr(acceptance, "install_distributions", stage("install"))
    monkeypatch.setattr(acceptance, "extract_smoke", stage("extract"))
    monkeypatch.setattr(acceptance, "plan_only_smoke", stage("plan"))
    if outcome == "final_mismatch":
        heads = iter([commit, commit, "b" * 40])
        monkeypatch.setattr(acceptance, "clean_head", lambda: next(heads))

    expected = ["tests"]
    if outcome not in {"pytest_fail", "node_fail"}:
        expected += ["snapshot", "build"]
    if outcome not in {"pytest_fail", "node_fail", "build_fail"}:
        expected += ["install"]
    if outcome in {"pass", "extract_fail", "plan_fail", "final_mismatch"}:
        expected += ["extract"]
    if outcome in {"pass", "plan_fail", "final_mismatch"}:
        expected += ["plan"]
    if outcome == "pass":
        acceptance.acceptance(output)
    else:
        with pytest.raises(RuntimeError, match="fixture|Checkout changed"):
            acceptance.acceptance(output)
    assert calls == expected
    run_dir, = output.glob("run-*")
    report = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
    assert report["status"] == ("passed" if outcome == "pass" else "failed")
    assert report["commit"] == commit and report["version"] == APP_VERSION
    assert report["hardware_touched"] is False and report["visa_io_performed"] is False
    assert "test_evidence" not in report and "test_mode" not in report
    stages = {stage["name"]: stage for stage in report["stages"]}
    assert [stage["name"] for stage in report["stages"]] == list(acceptance.ACCEPTANCE_CHECKS)
    failed_at = {"pytest_fail": "tests", "node_fail": "tests", "build_fail": "build",
                 "install_fail": "isolated_python_install",
                 "extract_fail": "extracted_windows_apps", "plan_fail": "plan_only",
                 "final_mismatch": "same_revision_and_hashes"}.get(outcome)
    for name in acceptance.ACCEPTANCE_CHECKS:
        if outcome == "pass" or acceptance.ACCEPTANCE_CHECKS.index(name) < (
                acceptance.ACCEPTANCE_CHECKS.index(failed_at) if failed_at else 99):
            assert stages[name]["status"] == "passed"
            assert stages[name]["duration_seconds"] >= 0
        elif name == failed_at:
            assert stages[name]["status"] == "failed"
        else:
            assert stages[name]["status"] == "not_run"
            assert stages[name]["duration_seconds"] is None
    summary = (run_dir / "summary.md").read_text(encoding="utf-8")
    assert commit in summary and APP_VERSION in summary
    if outcome == "pass":
        folder = run_dir / "release" / APP_VERSION
        assert set(report["artifacts"]) == {
            f"wavegen-tool-{APP_VERSION}-windows-x64.zip",
            f"wavegen_tool-{APP_VERSION}-py3-none-any.whl",
            f"wavegen_tool-{APP_VERSION}.tar.gz", "checksums.txt",
        }
        for name, digest in report["artifacts"].items():
            assert digest == acceptance.hash_file(folder / name)
            assert digest in summary
        acceptance.verify_accepted(folder, run_dir / "report.json")
        staging = work / "staging"
        acceptance.stage_accepted(folder, run_dir / "report.json", staging)
        assert {entry.name for entry in staging.iterdir()} == set(report["artifacts"])
        acceptance.verify_accepted(folder, run_dir / "report.json", staging=staging)


def test_verify_accepted_rejects_wrong_commit_failed_missing_and_tampered(
        tmp_path, monkeypatch):
    work = tmp_path / ".tmp_tests"
    work.mkdir()
    folder = make_release(tmp_path / "release", version=APP_VERSION)
    monkeypatch.setattr(acceptance, "WORK", work)
    monkeypatch.setattr(acceptance, "clean_head", lambda: "a" * 40)
    artifacts = acceptance.verify_release(folder, APP_VERSION)
    report = passed_report(version=APP_VERSION, artifacts=artifacts)
    report["test_results"]["desktop_node"] = dict(
        tests=2, fail=0, cancelled=0, skipped=0, todo=0, **{"pass": 2})
    report_path = tmp_path / "report.json"
    report_path.write_text(json.dumps(report), encoding="utf-8")
    acceptance.verify_accepted(folder, report_path)

    for reason, mutate in (
        ("report does not pass", lambda r: r.update(commit="b" * 40)),
        ("report does not pass", lambda r: r.update(status="failed")),
        ("report does not pass", lambda r: r.update(version="9.9.9")),
        ("checks are incomplete", lambda r: r["checks"].update(tests="not_run")),
        ("tests did not both pass", lambda r: r["local_test_checks"].update(pytest="not_run")),
        ("pytest result", lambda r: r["test_results"]["pytest"].update(skipped=1, passed=9)),
        # Malformed types must not pass by equality: bool is an int
        # subclass, 2.0 == 2, and an infinite duration is not a duration.
        ("pytest result", lambda r: r["test_results"]["pytest"].update(tests=True, passed=True)),
        ("pytest result", lambda r: r["test_results"]["pytest"].update(failures=False)),
        ("Desktop Node result", lambda r: r["test_results"]["desktop_node"].update(
            tests=2.0, **{"pass": 2.0})),
        ("stages are incomplete", lambda r: r["stages"][0].update(duration_seconds=float("inf"))),
    ):
        candidate = json.loads(json.dumps(report))
        mutate(candidate)
        report_path.write_text(json.dumps(candidate), encoding="utf-8")
        with pytest.raises(RuntimeError, match=reason):
            acceptance.verify_accepted(folder, report_path)
        with pytest.raises(RuntimeError, match=reason):
            acceptance.stage_accepted(folder, report_path, work / "staging-x")
        assert not (work / "staging-x").exists()
    report_path.write_text(json.dumps(report), encoding="utf-8")

    wheel = folder / f"wavegen_tool-{APP_VERSION}-py3-none-any.whl"
    original = wheel.read_bytes()
    wheel.write_bytes(b"tampered")
    with pytest.raises(RuntimeError, match="checksums did not match"):
        acceptance.verify_accepted(folder, report_path)
    wheel.write_bytes(original)
    checksums = (folder / "checksums.txt").read_bytes()
    (folder / "checksums.txt").unlink()
    with pytest.raises(RuntimeError, match="artifact is missing"):
        acceptance.verify_accepted(folder, report_path)
    (folder / "checksums.txt").write_bytes(checksums)
    staging = work / "staging"
    acceptance.stage_accepted(folder, report_path, staging)
    (staging / "checksums.txt").write_text("tampered\n", encoding="ascii")
    with pytest.raises(RuntimeError, match="checksums did not match"):
        acceptance.verify_accepted(folder, report_path, staging=staging)
    with pytest.raises(RuntimeError, match="fresh"):
        acceptance.stage_accepted(folder, report_path, staging)


@pytest.mark.parametrize("kwargs", [
    {}, {"wheel_version": "9.9.9"}, {"sdist_version": "9.9.9"},
    {"entry_points": {"wavegen-tool": "wavegen_tool_cli.cli:main"}},
])
def test_distribution_metadata(tmp_path, kwargs):
    folder = make_release(tmp_path / "release", **kwargs)
    if kwargs:
        with pytest.raises((RuntimeError, KeyError)):
            acceptance.check_distribution_metadata(folder, "0.1.0")
    else:
        acceptance.check_distribution_metadata(folder, "0.1.0")


def test_install_distributions_uses_two_fresh_environments(tmp_path, monkeypatch):
    folder = make_release(tmp_path / "release", version=APP_VERSION)
    work = tmp_path / "work"
    work.mkdir()
    commands, smokes = [], []
    monkeypatch.setattr(acceptance, "run",
                        lambda *args, **kwargs: commands.append(args))
    monkeypatch.setattr(acceptance, "installed_smoke",
                        lambda venv, version, cwd: smokes.append((venv.name, version)))
    acceptance.install_distributions(folder, work)
    installs = [args for args in commands if args[:3] == ("uv", "pip", "install")]
    assert [Path(args[-1]).name for args in installs] == [
        f"wavegen_tool-{APP_VERSION}-py3-none-any.whl",
        f"wavegen_tool-{APP_VERSION}.tar.gz"]
    venvs = [args[-1] for args in commands if args[:2] == ("uv", "venv")]
    assert len(set(venvs)) == 2
    assert smokes == [("installed 1", APP_VERSION), ("installed 2", APP_VERSION)]


def test_manifest_smoke_validates_packaged_cli(tmp_path, monkeypatch):
    monkeypatch.setattr(smoke, "run", lambda command, cwd: json.dumps({
        "event": "tool_manifest", "tool_id": "wavegen", "tool_version": "0.1.0"}))
    smoke.manifest_smoke("wavegen-tool", "0.1.0", tmp_path)
    monkeypatch.setattr(smoke, "run", lambda command, cwd: json.dumps({
        "event": "tool_manifest", "tool_id": "wavegen", "tool_version": "9.9.9"}))
    with pytest.raises(RuntimeError, match="manifest"):
        smoke.manifest_smoke("wavegen-tool", "0.1.0", tmp_path)


def test_basic_frozen_smoke_keeps_daily_ci_scope(tmp_path, monkeypatch):
    """Daily smoke keeps the original CLI/help checks, without new gates."""
    commands, native = [], []

    def fake_run(command, *, cwd, expected=0):
        commands.append((Path(command[0]).name, *command[1:], expected))
        if command[1:] == ["user-guide", "--help"]:
            return "--lang zh-TW"
        if command[1:] == ["--version"]:
            return f"{smoke.LAUNCHER} 0.1.0"
        return ""

    monkeypatch.setattr(smoke, "run", fake_run)
    monkeypatch.setattr(smoke, "native_window_smoke",
                        lambda *args, **kwargs: native.append((args, kwargs)))
    smoke.basic_frozen_smoke(tmp_path, "0.1.0", tmp_path)
    assert commands == [
        (f"{smoke.CLI}.exe", "--help", 0),
        (f"{smoke.CLI}.exe", "user-guide", "--help", 0),
        (f"{smoke.CLI}.exe", "user-guide", "--lang", "invalid", 2),
        (f"{smoke.LAUNCHER}.exe", "--version", 0),
    ]
    assert len(native) == 2


def test_plan_only_smoke_requires_hardware_free_report(tmp_path, monkeypatch):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    commands = []

    def fake_run(command, **kwargs):
        commands.append(command)
        output = Path(command[command.index("-OutputRoot") + 1])
        shareable = output / "run_fixture" / "shareable"
        shareable.mkdir(parents=True)
        (shareable / "report.json").write_text(json.dumps({
            "status": "PASS", "validation_mode": "live-plan-only",
            "hardware_touched": False, "visa_io_performed": False,
        }), encoding="utf-8")
        (shareable / "summary.md").write_text("planned\n", encoding="utf-8")
        return subprocess.CompletedProcess(
            command, 0, stdout="hardware_touched=false\nvisa_io_performed=false\n",
            stderr="")

    monkeypatch.setattr(acceptance.shutil, "which", lambda _: "powershell.exe")
    monkeypatch.setattr(acceptance.subprocess, "run", fake_run)
    acceptance.plan_only_smoke(run_dir)
    command = commands[0]
    assert "-PlanOnly" in command
    assert command[command.index("-Resource") + 1] == acceptance.PLAN_ONLY_RESOURCE
    assert command[command.index("-Target") + 1] == acceptance.PLAN_ONLY_TARGET


def test_snapshot_extraction_rejects_links_traversal_and_mismatch(tmp_path):
    def archive(members):
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w") as tar:
            for name, kind, data in members:
                info = tarfile.TarInfo(name)
                info.type = kind
                info.size = len(data)
                if kind == tarfile.SYMTYPE:
                    info.linkname = "../outside"
                tar.addfile(info, io.BytesIO(data))
        return buffer.getvalue()

    good = archive([("a.txt", tarfile.REGTYPE, b"a"), ("dir/b.txt", tarfile.REGTYPE, b"b")])
    destination = acceptance.extract_snapshot_archive(
        good, tmp_path / "snapshot", ["a.txt", "dir/b.txt"])
    assert (destination / "dir/b.txt").read_bytes() == b"b"
    for members, expected in (
        ([("../evil.txt", tarfile.REGTYPE, b"x")], ["../evil.txt"]),
        ([("link", tarfile.SYMTYPE, b"")], ["link"]),
        ([("a.txt", tarfile.REGTYPE, b"a")], ["a.txt", "missing.txt"]),
    ):
        with pytest.raises(RuntimeError):
            acceptance.extract_snapshot_archive(
                archive(members), tmp_path / f"bad-{len(list(tmp_path.iterdir()))}", expected)


def test_linked_ancestor_cannot_delete_or_stage_outside(tmp_path, monkeypatch):
    outside = tmp_path / "outside"
    outside.mkdir()
    sentinel = outside / "sentinel.txt"
    sentinel.write_text("keep", encoding="utf-8")
    work = tmp_path / ".tmp_tests"
    work.mkdir()
    link = work / "linked"
    make_link(link, outside)
    monkeypatch.setattr(acceptance, "WORK", work)

    with pytest.raises(RuntimeError, match="outside its allowed root|traverse a link"):
        acceptance.remove_owned_tree(link / "sentinel.txt", work)
    assert sentinel.read_text(encoding="utf-8") == "keep"

    tree = work / "tree"
    (tree / "nested").mkdir(parents=True)
    (tree / "nested" / "owned.txt").write_text("owned", encoding="utf-8")
    make_link(tree / "escape", outside)
    make_link(tree / "nested" / "escape", outside)
    acceptance.remove_owned_tree(tree, work)
    assert not tree.exists()
    assert sentinel.read_text(encoding="utf-8") == "keep"

    folder = make_release(tmp_path / "release", version=APP_VERSION)
    artifacts = acceptance.verify_release(folder, APP_VERSION)
    report = passed_report(version=APP_VERSION, artifacts=artifacts)
    report["test_results"]["desktop_node"] = dict(
        tests=2, fail=0, cancelled=0, skipped=0, todo=0, **{"pass": 2})
    report_path = tmp_path / "report.json"
    report_path.write_text(json.dumps(report), encoding="utf-8")
    monkeypatch.setattr(acceptance, "clean_head", lambda: "a" * 40)
    with pytest.raises(RuntimeError, match="outside its allowed root|traverse a link"):
        acceptance.stage_accepted(folder, report_path, link / "staging")
    assert sentinel.read_text(encoding="utf-8") == "keep"
    assert not (outside / "staging").exists()


def test_build_release_refuses_existing_and_linked_output(tmp_path, monkeypatch):
    existing = tmp_path / "release" / "0.1.0"
    existing.mkdir(parents=True)
    marker = existing / "keep.txt"
    marker.write_text("keep", encoding="utf-8")
    monkeypatch.setattr(acceptance, "build_desktop",
                        lambda *args, **kwargs: pytest.fail("builder must not run"))
    with pytest.raises(RuntimeError, match="existing versioned"):
        acceptance.build_release(existing)
    assert marker.read_text(encoding="utf-8") == "keep"

    outside = tmp_path / "outside"
    outside.mkdir()
    sentinel = outside / "sentinel.txt"
    sentinel.write_text("keep", encoding="utf-8")
    linked_parent = tmp_path / "linked-release"
    make_link(linked_parent, outside)
    with pytest.raises(RuntimeError, match="traverse a link"):
        acceptance.build_release(linked_parent / "0.1.0")
    assert sentinel.read_text(encoding="utf-8") == "keep"
    assert not (outside / "0.1.0").exists()


def test_version_info_requires_all_records_to_agree(tmp_path):
    source = tmp_path / "source"
    (source / "desktop").mkdir(parents=True)
    (source / "pyproject.toml").write_text(
        f'[project]\nname = "wavegen-tool"\nversion = "{APP_VERSION}"\n',
        encoding="utf-8")
    (source / "uv.lock").write_text(
        f'[[package]]\nname = "wavegen-tool"\nversion = "{APP_VERSION}"\n',
        encoding="utf-8")
    (source / "desktop/package.json").write_text(
        json.dumps({"version": APP_VERSION}), encoding="utf-8")
    (source / "desktop/package-lock.json").write_text(json.dumps(
        {"version": APP_VERSION, "packages": {"": {"version": APP_VERSION}}}),
        encoding="utf-8")
    assert acceptance.version_info(source) == APP_VERSION
    assert acceptance.version_info(source, strict_lock=True) == APP_VERSION
    # Daily/ordinary paths keep the original installed/Desktop check: a
    # lockfile version mismatch is rejected only by the strict form that
    # formal acceptance and handover explicitly enable.
    (source / "uv.lock").write_text(
        '[[package]]\nname = "wavegen-tool"\nversion = "9.9.9"\n',
        encoding="utf-8")
    assert acceptance.version_info(source) == APP_VERSION
    with pytest.raises(RuntimeError, match="lockfile package versions differ"):
        acceptance.version_info(source, strict_lock=True)
    # The default form must not need the TOML records (Python 3.10 floor
    # has no tomllib).
    (source / "pyproject.toml").unlink()
    (source / "uv.lock").unlink()
    assert acceptance.version_info(source) == APP_VERSION
    (source / "desktop/package.json").write_text(
        json.dumps({"version": "9.9.9"}), encoding="utf-8")
    with pytest.raises(RuntimeError, match="versions differ"):
        acceptance.version_info(source)


def test_locked_environment_checks_actual_environment(tmp_path, monkeypatch):
    commands = []
    monkeypatch.delenv("PYTHONPATH", raising=False)
    monkeypatch.delenv("PYTHONOPTIMIZE", raising=False)
    # An inherited UV_PROJECT_ENVIRONMENT must not redirect the check to a
    # different venv than the verified sys.prefix.
    monkeypatch.setenv("UV_PROJECT_ENVIRONMENT", "/elsewhere/.venv")
    monkeypatch.setattr(acceptance.sys, "prefix", str(acceptance.ROOT / ".venv"))
    monkeypatch.setattr(acceptance.shutil, "which", lambda tool: f"/tools/{tool}")
    monkeypatch.setattr(acceptance, "run",
                        lambda *args, **kwargs: commands.append((args, kwargs)))
    assert acceptance.verify_locked_environment() == acceptance.version_info()
    assert any(args == ("uv", "lock", "--check") for args, _ in commands)
    sync = [kwargs for args, kwargs in commands
            if args[:3] == ("uv", "sync", "--check") and "--locked" in args]
    assert len(sync) == 1
    assert sync[0]["env"]["UV_PROJECT_ENVIRONMENT"] == str(
        (acceptance.ROOT / ".venv").resolve())
    monkeypatch.setenv("PYTHONPATH", "/elsewhere")
    with pytest.raises(RuntimeError, match="PYTHONPATH"):
        acceptance.verify_locked_environment()


def test_release_entry_boundaries():
    """The formal entry rejects unknown parameters and bad output roots.

    Runs in the existing Linux packaging area in daily CI and, on Windows,
    in formal acceptance's complete suite; daily CI adds no step for it.
    It never starts a full acceptance run and touches no hardware.
    """
    powershell = (shutil.which("powershell.exe") or shutil.which("powershell")
                  or shutil.which("pwsh"))
    if powershell is None:
        pytest.skip("PowerShell is required for release entry tests")
    script = Path(__file__).resolve().parents[2] / "scripts/release-acceptance.ps1"

    def invoke(*arguments):
        return subprocess.run(
            [powershell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
             "Bypass", "-File", str(script), *arguments],
            cwd=script.parents[1], capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=120)

    # Every entry must reject unknown parameters before any build or
    # acceptance work starts; without [CmdletBinding()] they would be
    # collected into $args and execution would continue.
    for entry in ("build_windows_bundle.ps1", "build_desktop.ps1",
                  "build_release.ps1", "release-acceptance.ps1"):
        result = subprocess.run(
            [powershell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
             "Bypass", "-File", str(script.parent / entry), "-BogusParameter"],
            cwd=script.parents[1], capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=60)
        assert result.returncode != 0, entry
        assert "BogusParameter" in result.stdout + result.stderr, entry
    unknown = invoke("-TestMode", "Full")
    assert unknown.returncode != 0
    assert "TestMode" in unknown.stdout + unknown.stderr
    # The output-root boundary is enforced by the Python acceptance tool;
    # it is reachable where the project Windows Python entry exists.
    if (script.parents[1] / ".venv/Scripts/python.exe").exists():
        with tempfile.TemporaryDirectory() as outside_root:
            outside = invoke("-OutputRoot", outside_root)
            assert outside.returncode != 0
            assert "Acceptance output must be below .tmp_tests" in (
                outside.stdout + outside.stderr)


def test_packaging_env_drops_pythonpath_shadowing(monkeypatch):
    monkeypatch.setenv("PYTHONPATH", "/snapshot/src")
    monkeypatch.setenv("PYTHONSTARTUP", "/snapshot/startup.py")
    env = acceptance.packaging_env()
    assert "PYTHONPATH" not in env and "PYTHONSTARTUP" not in env


@pytest.mark.parametrize("case", ["valid", "missing", "duplicate", "wrong_version",
                                  "egg_info"])
def test_bundled_metadata_rejects_egg_info_shadowing(tmp_path, case):
    internal = tmp_path / "_internal"
    internal.mkdir()
    if case != "missing":
        dist_info = internal / "wavegen_tool-0.1.0.dist-info"
        dist_info.mkdir()
        version = "0+unknown" if case == "wrong_version" else "0.1.0"
        (dist_info / "METADATA").write_text(
            f"Metadata-Version: 2.1\nName: wavegen-tool\nVersion: {version}\n",
            encoding="utf-8")
    if case == "duplicate":
        other = internal / "wavegen_tool-9.9.9.dist-info"
        other.mkdir()
        (other / "METADATA").write_text(
            "Metadata-Version: 2.1\nName: wavegen-tool\nVersion: 9.9.9\n",
            encoding="utf-8")
    if case == "egg_info":
        egg_info = internal / "wavegen_tool.egg-info"
        egg_info.mkdir()
        (egg_info / "PKG-INFO").write_text(
            "Metadata-Version: 2.1\nName: wavegen-tool\nVersion: 0.1.0\n",
            encoding="utf-8")
    if case == "valid":
        acceptance.verify_bundled_metadata(internal, "0.1.0")
    else:
        with pytest.raises(RuntimeError):
            acceptance.verify_bundled_metadata(internal, "0.1.0")
