"""Focused hardware-free acceptance gate and versioned archive contracts."""

from contextlib import nullcontext
from importlib.metadata import distribution
import io
import json
import socket
import subprocess
import sys
import tarfile
from pathlib import Path
from unittest.mock import Mock
import zipfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import packaging_acceptance as acceptance  # noqa: E402
import release_test_evidence as test_evidence  # noqa: E402
from release_artifacts import extract_windows_zip, installed_project_metadata, safe_output  # noqa: E402
from packaging_acceptance import (  # noqa: E402
    required_test_env, verify_node_report, verify_pytest_report, windows_zip,
)
import windows_artifact_smoke as smoke  # noqa: E402
from windows_artifact_smoke import fake_idn_resource  # noqa: E402
from wavegen_tool_core.visa import identify_instrument  # noqa: E402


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
        assert {member.filename for member in packaged.infolist() if not member.is_dir()} == {
            f"{root}/Wavegen Tool.exe",
            f"{root}/_internal/data",
        }
    extracted = extract_windows_zip(archive, tmp_path / "extract", version)
    assert (extracted / "_internal/data").read_bytes() == b"fixture"


@pytest.mark.parametrize("name", ["../escape", "C:/escape", "wavegen-tool/../escape",
                                  "wavegen-tool/CON.txt", "wavegen-tool/data:stream",
                                  "wavegen-tool/trailing. ", "wavegen-tool/dir\\\\file"])
def test_windows_archive_rejects_unsafe_members(tmp_path, name):
    archive = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(archive, "w") as package:
        info = zipfile.ZipInfo(name)
        info.filename = name  # Keep deliberately unsafe Windows separators in the archive.
        package.writestr(info, b"fixture")
    with pytest.raises(ValueError):
        extract_windows_zip(archive, tmp_path / "extract", None)
    assert not (tmp_path / "extract").exists()


def test_windows_archive_rejects_case_collision(tmp_path):
    archive = tmp_path / "collision.zip"
    with zipfile.ZipFile(archive, "w") as package:
        package.writestr("wavegen-tool/Data/file", b"fixture")
        package.writestr("wavegen-tool/data/other", b"fixture")
    with pytest.raises(ValueError, match="Conflicting"):
        extract_windows_zip(archive, tmp_path / "extract", None)


def test_release_output_rejects_path_escape(tmp_path):
    root = tmp_path / "output"
    root.mkdir()
    with pytest.raises(ValueError):
        safe_output(root / ".." / "escape", root)
    assert safe_output(root / "run", root) == root / "run"


@pytest.mark.parametrize("formal", [False, True])
def test_release_build_uses_common_tracked_source(tmp_path, monkeypatch, formal):
    root = tmp_path / "repo"
    root.mkdir()
    work = root / ".tmp_tests"
    work.mkdir()
    release = root / "release"
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    tracked = root / "tracked.txt"
    tracked.write_text("original", encoding="utf-8")
    subprocess.run(["git", "add", "tracked.txt"], cwd=root, check=True)
    tracked.write_text("working copy", encoding="utf-8")
    (root / "untracked.txt").write_text("not included", encoding="utf-8")
    monkeypatch.setattr(acceptance, "ROOT", root)
    monkeypatch.setattr(acceptance, "WORK", work)
    monkeypatch.setattr(acceptance, "RELEASE_ROOT", release)
    monkeypatch.setattr(acceptance, "need_windows", lambda: None)
    monkeypatch.setattr(acceptance, "version_info", lambda: "0.1.0")
    revisions = []
    builds = []

    def clean_head():
        revisions.append("a" * 40)
        return revisions[-1]

    def distributions(destination, source):
        builds.append(("python", source))
        assert (source / "tracked.txt").read_text(encoding="utf-8") == "working copy"
        assert not (source / "untracked.txt").exists()
        assert destination.is_dir()

    def desktop(source):
        builds.append(("desktop", source))
        assert (source / "tracked.txt").read_text(encoding="utf-8") == "working copy"
        return source / "desktop"

    monkeypatch.setattr(acceptance, "clean_head", clean_head)
    monkeypatch.setattr(acceptance, "build_distributions", distributions)
    monkeypatch.setattr(acceptance, "build_desktop", desktop)
    monkeypatch.setattr(acceptance, "windows_zip", lambda *args: None)
    monkeypatch.setattr(acceptance, "check_distribution_metadata", lambda *args: None)
    monkeypatch.setattr(acceptance, "write_checksums", lambda *args: None)
    if formal:
        acceptance.build_release(work / "run" / "release" / "0.1.0")
    else:
        acceptance.build_release()
    assert [kind for kind, _ in builds] == ["python", "desktop"]
    source = builds[0][1]
    assert source == builds[1][1] and source != root and source.parent == work
    assert not source.exists()
    assert len(revisions) == (3 if formal else 0)


@pytest.mark.parametrize("escape", [False, True])
def test_smoke_python_respects_output_root(tmp_path, monkeypatch, escape):
    root = tmp_path / "repo"
    root.mkdir()
    work = tmp_path / "outside" if escape else root / ".tmp_tests"
    monkeypatch.setattr(acceptance, "ROOT", root)
    monkeypatch.setattr(acceptance, "WORK", work)
    monkeypatch.setattr(sys, "argv", ["packaging_acceptance.py", "smoke-python"])
    calls = []
    monkeypatch.setattr(acceptance, "build_distributions", lambda path: calls.append(path))
    monkeypatch.setattr(acceptance, "install_distributions", lambda path, _: calls.append(path))
    if escape:
        with pytest.raises(ValueError, match="Unsafe release output path"):
            acceptance.main()
        assert not work.exists() and not calls
    else:
        acceptance.main()
        assert len(calls) == 2 and calls[0] == calls[1]
        assert calls[0].parent.parent == work and not calls[0].parent.exists()


@pytest.mark.parametrize("hardware", [False, True])
def test_acceptance_plan_only_consumes_existing_preflight(tmp_path, monkeypatch, hardware):
    commit = "a" * 40
    calls = []

    def invoke(*args, **kwargs):
        calls.append(args)
        assert "-PlanOnly" in args
        assert "-DebugArtifacts" not in args
        output = Path(args[args.index("-OutputRoot") + 1]) / "run-fixture/shareable"
        output.mkdir(parents=True)
        (output / "report.json").write_text(json.dumps({
            "status": "PASS", "validation_mode": "live-plan-only",
            "git_head": commit, "target": "keysight-33521b", "suite": "smoke",
            "hardware_touched": hardware, "visa_io_performed": False,
            "resource_scan_performed": False, "resource_guess_performed": False,
            "cases": [{"name": "preflight", "status": "PASS"}],
        }), encoding="utf-8")

    monkeypatch.setattr(acceptance, "run", invoke)
    checks = {"preflight": "not_run", "plan_only": "not_run"}
    if hardware:
        with pytest.raises(RuntimeError, match="hardware-free"):
            acceptance.preflight_plan_only(tmp_path, commit, checks)
        assert checks == {"preflight": "passed", "plan_only": "failed"}
    else:
        acceptance.preflight_plan_only(tmp_path, commit, checks)
        assert checks == {"preflight": "passed", "plan_only": "passed"}
    assert len(calls) == 1


@pytest.mark.parametrize("stale", [False, True])
def test_locked_environment_check_does_not_synchronize(tmp_path, monkeypatch, stale):
    monkeypatch.setattr(acceptance, "ROOT", tmp_path)
    monkeypatch.setattr(sys, "prefix", str(tmp_path / ".venv"))
    monkeypatch.delenv("PYTHONOPTIMIZE", raising=False)
    monkeypatch.delenv("PYTHONPATH", raising=False)
    calls = []

    def invoke(*args, **kwargs):
        calls.append(args)
        if args[:2] == ("uv", "sync"):
            assert "--check" in args and "--locked" in args
            if stale:
                raise subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(acceptance, "run", invoke)
    if stale:
        with pytest.raises(subprocess.CalledProcessError):
            acceptance.locked_tools()
    else:
        acceptance.locked_tools()
    assert sum(args[:2] == ("uv", "sync") for args in calls) == 1


def test_installed_project_metadata_ignores_snapshot_egg_info(tmp_path, monkeypatch):
    site_packages = tmp_path / "site-packages"
    installed = site_packages / "wavegen_tool-0.1.0.dist-info"
    installed.mkdir(parents=True)
    (installed / "METADATA").write_text(
        "Metadata-Version: 2.4\nName: wavegen-tool\nVersion: 0.1.0\n"
        "Requires-Dist: pyvisa>=1.14\n", encoding="utf-8",
    )
    source = tmp_path / "snapshot/src"
    egg = source / "wavegen_tool.egg-info"
    egg.mkdir(parents=True)
    (egg / "PKG-INFO").write_text(
        "Metadata-Version: 2.4\nName: wavegen-tool\nVersion: 0.1.0\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(site_packages))
    monkeypatch.syspath_prepend(str(source))
    # Normal discovery sees the source metadata first, as in the failed build.
    assert distribution("wavegen-tool").read_text("METADATA") is None
    assert installed_project_metadata(site_packages, "0.1.0") == installed
    (installed / "METADATA").unlink()
    with pytest.raises(RuntimeError, match="Installed Wavegen dist-info missing"):
        installed_project_metadata(site_packages, "0.1.0")


def test_distribution_metadata_checks_conditional_dependencies(tmp_path, monkeypatch):
    monkeypatch.setattr(acceptance, "ROOT", tmp_path)
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "wavegen-tool"\nversion = "0.1.0"\nrequires-python = ">=3.10"\n'
        'dependencies = ["base>=1"]\n[project.optional-dependencies]\n'
        "dev = [\"win-build>=1; sys_platform == 'win32'\"]\n"
        '[project.scripts]\nwavegen-tool = "wavegen_tool_cli.cli:main"\n',
        encoding="utf-8",
    )
    metadata = (
        "Metadata-Version: 2.4\nName: wavegen-tool\nVersion: 0.1.0\n"
        "Requires-Python: >=3.10\nRequires-Dist: base>=1\nProvides-Extra: dev\n"
        'Requires-Dist: win-build>=1; sys_platform == "win32" and extra == "dev"\n\n'
    )
    prefix = "wavegen_tool-0.1.0.dist-info/"
    wheel = tmp_path / "wavegen_tool-0.1.0-py3-none-any.whl"
    sdist = tmp_path / "wavegen_tool-0.1.0.tar.gz"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr(prefix + "METADATA", metadata)
        archive.writestr(prefix + "entry_points.txt",
                         "[console_scripts]\nwavegen-tool = wavegen_tool_cli.cli:main\n")
        for member in (
            "wavegen_tool_core/__init__.py", "wavegen_tool_cli/help/cli.html",
            "wavegen_tool_cli/help/cli.zh-TW.html", "wavegen_tool_webui/static/help/webui.html",
            "wavegen_tool_webui/static/help/webui.zh-TW.html",
            "wavegen_tool_webui/static/wavegen-icon.ico",
            "wavegen_tool_webui/static/wavegen-icon.png",
        ):
            archive.writestr(member, "fixture")

    def source_archive(info):
        payload = info.encode("utf-8")
        with tarfile.open(sdist, "w:gz") as archive:
            member = tarfile.TarInfo("wavegen_tool-0.1.0/PKG-INFO")
            member.size = len(payload)
            archive.addfile(member, io.BytesIO(payload))

    source_archive(metadata)
    acceptance.check_distribution_metadata(tmp_path, "0.1.0")
    source_archive(metadata.replace(
        'Requires-Dist: win-build>=1; sys_platform == "win32" and extra == "dev"\n', ""))
    with pytest.raises(RuntimeError, match="dependency metadata mismatch"):
        acceptance.check_distribution_metadata(tmp_path, "0.1.0")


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
        report = Path(args[args.index("--junitxml") + 1])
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

    checks = {}
    errors = {
        "fail": subprocess.CalledProcessError, "pytest_fail": subprocess.CalledProcessError,
        "pytest_missing": FileNotFoundError, "timeout": subprocess.TimeoutExpired,
    }
    if outcome == "pass":
        acceptance.run_required_tests(tmp_path, checks)
    else:
        with pytest.raises(errors.get(outcome, RuntimeError)):
            acceptance.run_required_tests(tmp_path, checks)
    pytest_failed = outcome.startswith("pytest_")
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
    cases.write_text("def test_selected(): pass\ndef test_other(): pass\n", encoding="utf-8")
    command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
               "-p", "scripts._required_pytest", "--basetemp", str(tmp_path / "nested"),
               str(cases)]
    for extra, expected in (([], 0), (["-k", "selected"], 4)):
        result = subprocess.run(command + extra, cwd=Path(__file__).resolve().parents[2],
                                env=env, capture_output=True, text=True, timeout=30)
        assert result.returncode == expected, result.stdout + result.stderr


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


@pytest.mark.parametrize(("source", "test_passed"), [
    ("local", True), ("local", False), ("fallback", True), ("fallback", False),
    ("github", True), ("github", False), ("full", True), ("full", False),
    ("reused", True), ("preflight", False),
])
def test_acceptance_requires_tests_before_build(tmp_path, monkeypatch, source, test_passed):
    work = tmp_path / ".tmp_tests"
    work.mkdir()
    output = work / "acceptance"
    commit = "a" * 40
    calls = []
    monkeypatch.setattr(acceptance, "WORK", work)
    monkeypatch.setattr(acceptance, "need_windows", lambda: None)
    monkeypatch.setattr(acceptance, "clean_head", lambda: commit)
    monkeypatch.setattr(acceptance, "version_info", lambda: "0.1.0")
    monkeypatch.setattr(acceptance, "run", lambda *args, **kwargs: None)
    monkeypatch.setattr(acceptance, "locked_tools", lambda: None)
    monkeypatch.setattr(test_evidence, "clean_source", lambda revision: None)
    monkeypatch.setattr(test_evidence, "environment", lambda: "b" * 64)
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/wavegen-tool")
    mode = "Full" if source == "full" else "Auto"
    if source in {"reused", "full"}:
        output.mkdir()
        (output / "test-evidence.json").write_text(json.dumps(test_evidence.evidence(
            commit, "local", test_evidence.LOCAL_PROFILE, environment="b" * 64,
        )), encoding="utf-8")
    if source == "preflight":
        def reject_environment():
            raise RuntimeError("private diagnostic")
        monkeypatch.setattr(test_evidence, "environment", reject_environment)
    if source not in {"fallback", "github"}:
        monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    else:
        monkeypatch.setenv("GITHUB_ACTIONS", "true")

    def cloud(revision, token):
        if source != "github":
            return None
        calls.append("ci")
        if not test_passed:
            raise test_evidence.CiFailure("private diagnostic", 42, test_evidence.FULL_TEST_JOB)
        return test_evidence.evidence(
            revision, "github", test_evidence.CI_PROFILE, reused=True,
            repository="owner/wavegen-tool", run_id=42, run_attempt=1, job_id=10,
        )

    def tests(directory, checks):
        calls.append("tests")
        checks["pytest"] = "passed" if test_passed or source == "full" else "failed"
        if checks["pytest"] == "passed":
            checks["desktop_node"] = "passed" if test_passed else "failed"
        if not test_passed:
            raise RuntimeError("private diagnostic")

    def build(folder):
        calls.append("build")
        folder.mkdir(parents=True)
        names = sorted(("wavegen-tool-0.1.0-windows-x64.zip",
                        "wavegen_tool-0.1.0-py3-none-any.whl", "wavegen_tool-0.1.0.tar.gz"))
        for name in names:
            (folder / name).write_bytes(b"fixture")
        (folder / "checksums.txt").write_text(
            "".join(f"{acceptance.hash_file(folder / name)}  {name}\n" for name in names),
            encoding="ascii",
        )

    monkeypatch.setattr(test_evidence, "cloud_evidence", cloud)
    monkeypatch.setattr(acceptance, "run_required_tests", tests)
    monkeypatch.setattr(acceptance, "build_release", build)
    def install(_folder, _work, checks):
        calls.append("install")
        for kind in ("wheel", "sdist"):
            checks[kind].update(dict.fromkeys(checks[kind], "passed"))

    def extracted(_archive, _version, _work, checks):
        calls.append("smoke")
        checks.update(dict.fromkeys(checks, "passed"))

    def plan(_run_dir, _revision, checks):
        calls.append("plan")
        checks.update(preflight="passed", plan_only="passed")

    monkeypatch.setattr(acceptance, "install_distributions", install)
    monkeypatch.setattr(acceptance, "extract_smoke", extracted)
    monkeypatch.setattr(acceptance, "preflight_plan_only", plan)
    expected = [] if source in {"reused", "preflight"} else ["ci" if source == "github" else "tests"]
    if test_passed:
        acceptance.acceptance(mode, output)
        assert calls == expected + ["build", "install", "smoke", "plan"]
    else:
        with pytest.raises(RuntimeError, match="private diagnostic"):
            acceptance.acceptance(mode, output)
        assert calls == expected
    run_dir, = output.glob("run-*")
    report_path = run_dir / "report.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["status"] == ("passed" if test_passed else "failed")
    assert report["test_attempt"]["source"] == ("github" if source == "github" else "local")
    assert report["test_attempt"]["status"] == report["status"]
    assert report["test_attempt"]["fallback"] is (source == "fallback")
    assert report["test_attempt"]["failure_kind"] == (
        None if test_passed else "ci_failure" if source == "github" else
        "environment_failure" if source == "preflight" else "test_failure"
    )
    assert report["checks"]["build"] == ("passed" if test_passed else "not_run")
    assert (output / "test-evidence.json").exists() is (test_passed and source not in {"github", "fallback"})
    summary = (run_dir / "summary.md").read_text(encoding="utf-8")
    assert "private diagnostic" not in summary + report_path.read_text(encoding="utf-8")
    if source in {"github", "reused", "preflight"}:
        expected_checks = dict(pytest="not_run", desktop_node="not_run")
    elif test_passed:
        expected_checks = dict(pytest="passed", desktop_node="passed")
    elif source == "full":
        expected_checks = dict(pytest="passed", desktop_node="failed")
    else:
        expected_checks = dict(pytest="failed", desktop_node="not_run")
    assert report["local_test_checks"] == expected_checks
    for name, result in expected_checks.items():
        assert f"| {name} | {result} |" in summary
    if test_passed:
        assert report["test_evidence"]["reused"] is (source in {"github", "reused"})
    if not test_passed:
        assert report["test_evidence"] is None
        assert all(report["checks"][name] == "not_run" for name in (
            "build", "hashes", "isolated_python_install", "extracted_windows_apps",
            "same_revision_and_hashes",
        ))
        if source == "github":
            assert report["test_attempt"]["run_id"] == 42
            assert report["test_attempt"]["job"] == test_evidence.FULL_TEST_JOB
        return

    folder = run_dir / "release" / "0.1.0"
    acceptance.verify_accepted(folder, report_path, mode)
    other_mode = "Full" if mode == "Auto" else "Auto"
    with pytest.raises(RuntimeError, match="TestMode mismatch"):
        acceptance.verify_accepted(folder, report_path, other_mode)
    staged = work / "stage"
    acceptance.stage_artifacts("release-acceptance", staged, output, mode)
    assert {p.name: p.read_bytes() for p in staged.iterdir()} == {
        p.name: p.read_bytes() for p in folder.iterdir()
    }
    # The same report verifier protects both artifact upload and Draft Release.
    opposite = "passed" if expected_checks["pytest"] == "not_run" else "not_run"
    for invalid in (
        dict(expected_checks, pytest="failed"), dict(expected_checks, desktop_node="failed"),
        dict(pytest=opposite, desktop_node=opposite), {"pytest": expected_checks["pytest"]},
        dict(expected_checks, unexpected="passed"), None, [],
    ):
        report["local_test_checks"] = invalid
        report_path.write_text(json.dumps(report), encoding="utf-8")
        with pytest.raises(RuntimeError, match="inconsistent local test checks"):
            acceptance.verify_accepted(folder, report_path)
    del report["local_test_checks"]
    report_path.write_text(json.dumps(report), encoding="utf-8")
    with pytest.raises(RuntimeError, match="inconsistent local test checks"):
        acceptance.verify_accepted(folder, report_path)
    report["local_test_checks"] = expected_checks
    if source == "fallback":
        report["test_evidence"]["reused"] = True
        report_path.write_text(json.dumps(report), encoding="utf-8")
        with pytest.raises(RuntimeError, match="Fresh Actions"):
            acceptance.verify_accepted(folder, report_path)
        report["test_evidence"]["reused"] = False
    report["test_attempt"]["status"] = "failed"
    report_path.write_text(json.dumps(report), encoding="utf-8")
    with pytest.raises(RuntimeError, match="inconsistent"):
        acceptance.verify_accepted(folder, report_path)
    report["test_attempt"]["status"] = "passed"
    report["test_evidence"]["commit_sha"] = "c" * 40
    report_path.write_text(json.dumps(report), encoding="utf-8")
    with pytest.raises(RuntimeError, match="matching no-hardware test evidence"):
        acceptance.verify_accepted(folder, report_path)
    report["test_evidence"]["commit_sha"] = commit
    report_path.write_text(json.dumps(report), encoding="utf-8")
    (folder / "wavegen-tool-0.1.0-windows-x64.zip").write_bytes(b"changed")
    with pytest.raises(RuntimeError, match="checksums did not match"):
        acceptance.verify_accepted(folder, report_path)
    # Even a replacement accompanied by newly computed checksums is not accepted.
    names = sorted(name for name in report["artifacts"] if name != "checksums.txt")
    (folder / "checksums.txt").write_text(
        "".join(f"{acceptance.hash_file(folder / name)}  {name}\n" for name in names),
        encoding="ascii",
    )
    with pytest.raises(RuntimeError, match="Acceptance hashes do not match"):
        acceptance.verify_accepted(folder, report_path)
    with pytest.raises(RuntimeError, match="Acceptance hashes do not match"):
        acceptance.stage_artifacts("release-acceptance", work / "tampered", output, mode)
    assert not (work / "tampered").exists()
    assert acceptance.new_run_directory(output) != run_dir


@pytest.mark.parametrize(("entry", "step"), [
    ("acceptance", "need_windows"), ("acceptance", "clean_head"),
    ("acceptance", "version_info"), ("acceptance", "locked_tools"),
    ("test-evidence", "need_windows"), ("test-evidence", "clean_head"),
])
def test_full_preflight_failure_invalidates_cache(tmp_path, monkeypatch, entry, step):
    work = tmp_path / ".tmp_tests"
    output = work / "acceptance"
    output.mkdir(parents=True)
    cache = output / "test-evidence.json"
    commit = "a" * 40
    fingerprint = "b" * 64
    cache.write_text(json.dumps(test_evidence.evidence(
        commit, "local", test_evidence.LOCAL_PROFILE, environment=fingerprint,
    )), encoding="utf-8")
    monkeypatch.setattr(acceptance, "WORK", work)
    monkeypatch.setattr(acceptance, "need_windows", lambda: None)
    monkeypatch.setattr(acceptance, "clean_head", lambda: commit)
    monkeypatch.setattr(acceptance, "version_info", lambda: "0.1.0")
    monkeypatch.setattr(acceptance, "run", lambda *args, **kwargs: None)
    monkeypatch.setattr(acceptance, "locked_tools", lambda: None)
    monkeypatch.setattr(test_evidence, "clean_source", lambda revision: None)
    monkeypatch.setattr(test_evidence, "environment", lambda: fingerprint)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    calls = []
    monkeypatch.setattr(acceptance, "run_required_tests", lambda *_: calls.append("tests"))
    monkeypatch.setattr(acceptance, "build_release", lambda *_: calls.append("build"))

    def fail(*args, **kwargs):
        raise RuntimeError("fixture preflight failure")

    with monkeypatch.context() as patch:
        patch.setattr(acceptance, step, fail)
        patch.setattr(sys, "argv", ["packaging_acceptance.py", entry, "--output-root",
                                    str(output), "--test-mode", "Full"])
        with pytest.raises(RuntimeError, match="fixture preflight failure"):
            acceptance.main()
    assert not cache.exists() and not calls
    if entry == "acceptance":
        run_dir, = output.glob("run-*")
        report = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
        assert report["status"] == "failed" and report["test_evidence"] is None
        assert report["local_test_checks"] == dict(pytest="not_run", desktop_node="not_run")
        assert report["checks"]["build"] == "not_run"
    run_dir = acceptance.new_run_directory(output)
    result = test_evidence.select_evidence(commit, "Auto", run_dir, calls.append)
    assert result["reused"] is False and calls == [run_dir]
    assert cache.exists()
