"""Build and verify Windows artifacts using the repository's locked environment."""

from __future__ import annotations

import argparse
import configparser
import email
import tarfile
import time
from importlib.metadata import version
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import sysconfig
import tempfile
import zipfile
import uuid
import xml.etree.ElementTree as ET

from release_artifacts import (
    create_windows_zip, extract_windows_zip, installed_project_metadata, linked, release_names, safe_output,
    sha256_file, verify_assets, write_checksums,
)
from release_test_evidence import (
    clean_source, invalidate_local_evidence, select_evidence, validate_attempt, validate_evidence,
    verify_node_report,
)
from windows_artifact_smoke import CLI, HOST, LAUNCHER, frozen_smoke, installed_smoke, require

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / ".tmp_tests"
DIST = ROOT / "dist"
BUNDLE = DIST / "wavegen-tool"
DESKTOP = DIST / "desktop/win-unpacked"
RELEASE_ROOT = ROOT / "release"
ACCEPTANCE_ROOT = WORK / "release_acceptance"
PYTHON = sys.executable
SOURCE_ICON = ROOT / "desktop/assets/wavegen-icon.ico"
ACCEPTANCE_CHECKS = (
    "clean_commit", "locked_tools", "versions", "tests", "build", "hashes",
    "isolated_python_install", "extracted_windows_apps", "preflight_plan_only",
    "same_revision_and_hashes",
)


def run(*command, cwd=ROOT, capture=False, env=None, timeout=1800):
    print("+", Path(command[0]).name, " ".join(str(item) for item in command[1:3]), flush=True)
    invoked = command
    if os.name == "nt" and command[0] == "npm":
        invoked = [os.environ.get("ComSpec", "cmd.exe"), "/d", "/c", "npm.cmd", *command[1:]]
    env = dict(os.environ if env is None else env)
    env.pop("WAVEGEN_RELEASE_CI_TOKEN", None)
    result = subprocess.run(invoked, cwd=cwd, check=True, text=True, encoding="utf-8",
                            stdout=subprocess.PIPE if capture else None, timeout=timeout, env=env)
    return result.stdout.strip() if capture else None


def clean_head():
    revision = run("git", "rev-parse", "HEAD", capture=True)
    clean_source(revision)
    return revision


def hash_file(file):
    return sha256_file(file)


def version_info(source=ROOT):
    import tomllib

    project = tomllib.loads((source / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    app_version = project["version"]
    installed_project_metadata(Path(sysconfig.get_path("purelib")), app_version)
    package = json.loads((source / "desktop/package.json").read_text(encoding="utf-8"))
    lock = json.loads((source / "desktop/package-lock.json").read_text(encoding="utf-8"))
    require(app_version == package["version"] == lock["version"]
            == lock["packages"][""]["version"],
            "Python and Desktop package versions differ")
    return app_version


def need_windows():
    require(sys.platform == "win32" and sys.version_info[:2] == (3, 13)
            and struct.calcsize("P") == 8 and os.environ.get("PROCESSOR_ARCHITECTURE") == "AMD64",
            "Use Windows x64 with 64-bit Python 3.13")
    safe_output(WORK, ROOT, allow_root=False).mkdir(exist_ok=True)


def locked_tools():
    require(Path(sys.prefix).resolve() == (ROOT / ".venv").resolve(),
            "Run acceptance using the project .venv Python")
    require(not sys.flags.optimize and os.environ.get("PYTHONOPTIMIZE") in (None, "", "0")
            and not os.environ.get("PYTHONPATH"), "Disable optimization and external import paths")
    for command in (("git", "--version"), ("uv", "--version"), ("node", "--version"),
                    ("npm", "--version"), ("powershell.exe", "-NoProfile", "-Command",
                    "$PSVersionTable.PSVersion.ToString()"),
                    ("pwsh", "-NoProfile", "-Command", "$PSVersionTable.PSVersion.ToString()"),
                    (PYTHON, "-m", "PyInstaller", "--version"),
                    (PYTHON, "-c", "import tkinter")):
        run(*command, capture=True)
    try:
        run("uv", "sync", "--check", "--locked", "--all-extras", "--python", PYTHON)
    except subprocess.CalledProcessError:
        print("Synchronize the project environment: uv sync --python 3.13 --all-extras "
              "--locked --link-mode=copy", file=sys.stderr)
        raise


def bundle_files():
    return {f"{entry}.exe" for entry in (CLI, LAUNCHER, HOST)} | {
        "LICENSE", "THIRD_PARTY_NOTICES.txt", "_internal",
    }



def verify_icons(icon_file):
    png = icon_file.with_suffix(".png").read_bytes()
    require(png[:8] == b"\x89PNG\r\n\x1a\n" and png[12:16] == b"IHDR",
            "The desktop PNG icon must be valid PNG")
    width, height, depth, color = struct.unpack_from(">IIBB", png, 16)
    require(width == height and width >= 256 and (depth, color) == (8, 6),
            "The desktop PNG icon must be square RGBA at 256 pixels or larger")
    ico = icon_file.read_bytes()
    reserved, kind, count = struct.unpack_from("<HHH", ico)
    require((reserved, kind) == (0, 1) and count >= 2, "The ICO must contain several frames")
    sizes = set()
    for index in range(count):
        width, height, _, _, _, depth, length, offset = struct.unpack_from(
            "<BBBBHHII", ico, 6 + 16 * index,
        )
        size = width or 256
        require((height or 256) == size and depth == 32 and offset + length <= len(ico),
                "The ICO must contain valid 32-bit square images")
        frame = ico[offset:offset + length]
        if frame.startswith(b"\x89PNG"):
            require(struct.unpack_from(">IIBB", frame, 16) == (size, size, 8, 6),
                    "The embedded PNG must match its ICO entry and retain alpha")
        else:
            header, w, h, planes, bits = struct.unpack_from("<IiiHH", frame)
            pixels = frame[header:header + size * size * 4]
            alpha = pixels[3::4]
            require((w, h, planes, bits) == (size, size * 2, 1, 32)
                    and 0 in alpha and 255 in alpha, "The DIB icon must retain transparent and opaque pixels")
        sizes.add(size)
    require({16, 32, 256} <= sizes, "The ICO must include 16, 32 and 256 pixel frames")


def verify_bundle(folder, app_version, *, desktop=False):
    present = {entry.name for entry in folder.iterdir()}
    require(bundle_files() <= present, "Windows bundle is missing expected executables or notices")
    internal = folder / "_internal"
    require(list(folder.rglob("_internal")) == [internal], "Expected one shared _internal folder")
    require(not {".git", ".venv", ".tmp_tests", "private", "node_modules", "artifacts"} &
            {entry.name for entry in folder.rglob("*")}, "Bundle contains development or private data")
    required_runtime = (
        internal / "_tcl_data/init.tcl", internal / "_tk_data/tk.tcl",
        internal / "_tcl_data/license.terms", internal / "_tk_data/license.terms",
        internal / "third_party/PyInstaller/COPYING.txt",
        internal / f"wavegen_tool-{app_version}.dist-info/METADATA",
        internal / "zeroconf-0.154.1.dist-info/licenses/COPYING",
        internal / "ifaddr-0.2.0.dist-info/METADATA",
        internal / "wavegen_tool_webui/static/wavegen-icon.ico",
    )
    missing = [entry.relative_to(folder).as_posix() for entry in required_runtime if not entry.is_file()]
    require(not missing, "Bundle is missing required files: " + ", ".join(missing))
    for surface, runtime in (
        ("cli", "wavegen_tool_cli/help"),
        ("webui", "wavegen_tool_webui/static/help"),
    ):
        for name in (f"{surface}.html", f"{surface}.zh-TW.html",
                     "supported-models.html", "supported-models.zh-TW.html", "help.css", "help.js"):
            require((internal / runtime / name).is_file(), f"Bundle is missing Help: {runtime}/{name}")
    for pattern in ("python313.dll", "tcl*.dll", "tk*.dll", "psutil/*.pyd", "zeroconf/**/*.pyd"):
        require(any(internal.glob(pattern)), f"Bundle is missing {pattern}")
    installed_icon = internal / "wavegen_tool_webui/static/wavegen-icon.ico"
    verify_icons(installed_icon)
    for suffix in (".ico", ".png"):
        require(hash_file(installed_icon.with_suffix(suffix)) == hash_file(SOURCE_ICON.with_suffix(suffix)),
                f"Bundled {suffix} icon differs from the desktop source")
    require(any((internal / "third_party/Python").glob("LICENSE*")), "Missing Python runtime license")
    # LGPL Python sources must remain replaceable beside the compiled modules.
    require((internal / "zeroconf/__init__.py").is_file(), "zeroconf must be externally replaceable")
    required = bundle_files()
    if desktop:
        required |= {"Wavegen Tool.exe", "LICENSE.electron.txt", "LICENSES.chromium.html", "resources"}
        require((folder / "resources/app.asar").is_file(), "Missing Electron application archive")
    else:
        require(present == required, "Unexpected entries in shared Python bundle")
    require(required <= present, "Windows desktop files or license notices are missing")


def build_bundle(source=ROOT):
    need_windows()
    app_version = version_info(source)
    verify_icons(source / "desktop/assets/wavegen-icon.ico")
    dist = safe_output(source / "dist", source)
    work = safe_output(source / ".tmp_tests/pyinstaller", source)
    bundle = safe_output(dist / "wavegen-tool", source)
    require(version("zeroconf") == "0.154.1", "Review the zeroconf notices for the installed version")
    import tkinter
    root = tkinter.Tk()
    root.withdraw()
    tcl_version = str(root.tk.call("info", "patchlevel"))
    root.destroy()
    run(PYTHON, "-m", "PyInstaller", "--noconfirm", "--clean", "--distpath", dist,
        "--workpath", work, source / "scripts/wavegen-tool-windows.spec", cwd=source,
        env={**os.environ, "PYTHONPATH": str(source / "src")})
    shutil.copy2(source / "LICENSE", bundle)
    shutil.copy2(source / "THIRD_PARTY_NOTICES.txt", bundle)
    tcl_license = bundle / "_internal/_tcl_data/license.terms"
    if not tcl_license.is_file():
        require(re.fullmatch(r"8\.6\.(12|13|14|15|16|17)", tcl_version),
                f"Supply the verified upstream Tcl license for Tcl {tcl_version}")
        shutil.copy2(source / "scripts/licenses/tcl-8.6.license.terms", tcl_license)
    verify_bundle(bundle, app_version)


def build_desktop(source=ROOT):
    build_bundle(source)
    desktop = safe_output(source / "dist/desktop/win-unpacked", source)
    safe_output(source / "desktop/node_modules", source)
    run("npm", "ci", "--no-audit", "--no-fund", cwd=source / "desktop")
    env = {**os.environ, "CSC_IDENTITY_AUTO_DISCOVERY": "false"}
    run("npm", "run", "dist:win", cwd=source / "desktop", env=env)
    for child in (source / "dist/wavegen-tool").iterdir():
        destination = desktop / child.name
        if child.is_dir():
            shutil.copytree(child, destination)
        else:
            shutil.copy2(child, destination)
    verify_bundle(desktop, version_info(source), desktop=True)
    return desktop


def build_distributions(destination, source=ROOT):
    run("uv", "lock", "--check", cwd=source)
    run("uv", "build", "--no-sources", "--no-create-gitignore",
        "--build-constraints", source / "scripts/build-constraints.txt", "--out-dir", destination,
        cwd=source)


def snapshot(destination):
    # Copy only committed source paths, not ignored build outputs or developer files.
    raw = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT)
    for name in filter(None, raw.decode("utf-8").split("\0")):
        source = ROOT / name
        require(source.resolve().is_relative_to(ROOT) and not any(
            linked(p) for p in (source, *source.parents)), "Unsafe tracked source path")
        require(source.is_file(), "Missing tracked source file")
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)


def check_distribution_metadata(directory, app_version):
    import tomllib
    from packaging.markers import Marker
    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name

    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    extras = project.get("optional-dependencies", {})
    expected = {Requirement(raw) for raw in project.get("dependencies", [])}
    for extra, dependencies in extras.items():
        for raw in dependencies:
            requirement = Requirement(raw)
            marker = f'extra == "{canonicalize_name(extra)}"'
            if requirement.marker:
                marker = f"({requirement.marker}) and {marker}"
            requirement.marker = Marker(marker)
            expected.add(requirement)
    _, wheel, sdist, _ = release_names(app_version)
    with zipfile.ZipFile(directory / wheel) as archive:
        prefix = f"wavegen_tool-{app_version}.dist-info/"
        wheel_metadata = email.message_from_bytes(archive.read(prefix + "METADATA"))
        entries = configparser.ConfigParser(interpolation=None)
        entries.read_string(archive.read(prefix + "entry_points.txt").decode("utf-8"))
        require(dict(entries["console_scripts"]) == project["scripts"], "Wheel entry points mismatch")
        names = set(archive.namelist())
        require(all(any(name.startswith(package + "/") for name in names)
                    for package in ("wavegen_tool_core", "wavegen_tool_cli", "wavegen_tool_webui")),
                "Wheel import packages missing")
        require(all(name in names for name in (
            "wavegen_tool_cli/help/cli.html", "wavegen_tool_cli/help/cli.zh-TW.html",
            "wavegen_tool_webui/static/help/webui.html",
            "wavegen_tool_webui/static/help/webui.zh-TW.html",
            "wavegen_tool_webui/static/wavegen-icon.ico",
            "wavegen_tool_webui/static/wavegen-icon.png",
        )), "Wheel package data missing")
    with tarfile.open(directory / sdist, "r:gz") as archive:
        member = archive.getmember(f"wavegen_tool-{app_version}/PKG-INFO")
        require(member.isfile(), "Invalid sdist metadata member")
        with archive.extractfile(member) as stream:
            sdist_metadata = email.message_from_binary_file(stream)
    for info in (wheel_metadata, sdist_metadata):
        require(info["Name"] == project["name"] and info["Version"] == app_version
                and info["Requires-Python"] == project["requires-python"], "Distribution metadata mismatch")
        require({Requirement(raw) for raw in info.get_all("Requires-Dist", [])} == expected,
                "Distribution dependency metadata mismatch")
        require({canonicalize_name(extra) for extra in info.get_all("Provides-Extra", [])}
                == {canonicalize_name(extra) for extra in extras}, "Distribution extras mismatch")


def release_folder(app_version):
    return RELEASE_ROOT / app_version


def windows_zip(folder, archive, app_version=None):
    create_windows_zip(folder, archive, app_version)


def build_release(folder=None, *, use_snapshot=False):
    need_windows()
    app_version = version_info()
    formal = folder is not None
    folder = safe_output(folder if formal else release_folder(app_version),
                         WORK if formal else RELEASE_ROOT)
    require(not folder.exists(), "Move the existing versioned release directory before rebuilding")
    folder.mkdir(parents=True)
    if formal or use_snapshot:
        with tempfile.TemporaryDirectory(prefix="source-", dir=WORK) as temporary:
            source = Path(temporary)
            revision = clean_head()
            snapshot(source)
            require(clean_head() == revision, "Source changed while preparing snapshot")
            build_distributions(folder, source)
            desktop = build_desktop(source)
            windows_zip(desktop, folder / release_names(app_version)[0], app_version)
            require(clean_head() == revision, "Source changed during snapshot build")
    else:
        desktop = build_desktop()
        build_distributions(folder)
        windows_zip(desktop, folder / release_names(app_version)[0], app_version)
    check_distribution_metadata(folder, app_version)
    write_checksums(folder, app_version)


def install_distributions(folder, work, checks=None):
    dependency_lock = work / "requirements.txt"
    run("uv", "export", "--locked", "--no-dev", "--no-default-groups", "--extra", "webui",
        "--no-emit-project", "--format", "requirements-txt", "--output-file", dependency_lock,
        capture=True)
    for index, artifact in enumerate(sorted([*folder.glob("*.whl"), *folder.glob("*.tar.gz")])):
        venv = work / f"installed {index + 1}"
        run("uv", "venv", "--python", PYTHON, venv)
        env_python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        run("uv", "pip", "sync", "--require-hashes", "--python", env_python, dependency_lock, cwd=work)
        run("uv", "pip", "install", "--no-deps", "--build-constraints",
            ROOT / "scripts/build-constraints.txt", "--python", env_python, artifact, cwd=work)
        kind = "wheel" if artifact.suffix == ".whl" else "sdist"
        installed_smoke(venv, version_info(), work, None if checks is None else checks[kind])


def verify_release(folder, app_version):
    try:
        return verify_assets(folder, app_version)
    except (OSError, ValueError) as error:
        raise RuntimeError("Release checksums did not match or artifact layout is invalid") from error


def smoke_folder(folder, *, desktop=False):
    need_windows()
    app_version = version_info()
    verify_bundle(folder, app_version, desktop=desktop)
    download = safe_output(DIST / "download", ROOT)
    download.mkdir(exist_ok=True)
    mode = "desktop" if desktop else "bundle"
    archive = download / f"wavegen-tool-{mode}-windows-x64.zip"
    safe_output(archive, download)
    archive.unlink(missing_ok=True)
    windows_zip(folder, archive)
    with tempfile.TemporaryDirectory(prefix="Windows 測試 ", dir=WORK) as path:
        extract_smoke(archive, app_version, Path(path), desktop=desktop, versioned=False, basic=True)


def extract_smoke(archive, app_version, work, checks=None, *, desktop=True, versioned=True, basic=False):
    extracted = extract_windows_zip(archive, work / "extracted", app_version if versioned else None)
    verify_bundle(extracted, app_version, desktop=desktop)
    executables = [f"{entry}.exe" for entry in (CLI, LAUNCHER, HOST)]
    if desktop:
        executables.append("Wavegen Tool.exe")
    env = {**os.environ, "WAVEGEN_CHECK_EXES": json.dumps(
        [str(extracted / exe) for exe in executables]
    )}
    metadata = run(
        "powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
        "$ErrorActionPreference = 'Stop'; "
        "foreach ($file in (ConvertFrom-Json $env:WAVEGEN_CHECK_EXES)) { "
        "(Get-Item -LiteralPath $file).VersionInfo.ProductVersion }",
        env=env, capture=True,
    ).splitlines()
    require(len(metadata) == len(executables), "Missing Windows product version")
    for exe, product_version in zip(executables, metadata, strict=True):
        require(product_version in {app_version, app_version + ".0"},
                f"Unexpected Windows product version for {exe}")
    frozen_smoke(extracted, app_version, work, desktop=desktop, basic=basic, checks=checks)


def required_test_env():
    env = os.environ.copy()
    for key in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTEST_DISABLE_PLUGIN_AUTOLOAD", "NODE_OPTIONS"):
        env.pop(key, None)
    return env


def verify_pytest_report(report_path):
    # Pytest can exit zero with skipped cases. Required release checks must all run.
    report = ET.parse(report_path).getroot()
    suites = [report] if report.tag == "testsuite" else list(report.findall("testsuite"))
    require(bool(suites), "Missing pytest suite")
    for suite in suites:
        cases = suite.findall("testcase")
        require(bool(cases) and int(suite.attrib["tests"]) == len(cases)
                and all(int(suite.attrib[key]) == 0 for key in ("failures", "errors", "skipped"))
                and not any(case.find(kind) is not None for case in cases
                            for kind in ("failure", "error", "skipped")),
                "Required pytest cases failed, were skipped or were missing")


def run_required_tests(run_dir, checks=None):
    checks = {} if checks is None else checks
    checks.update(pytest="not_run", desktop_node="not_run")
    checks["pytest"] = "failed"
    junit = run_dir / "release-pytest.xml"
    env = required_test_env()
    run(PYTHON, "-m", "pytest", "-q", "-rs", "--strict-markers", "-p", "no:cacheprovider",
        "-p", "scripts._required_pytest",
        "--basetemp", run_dir / "pytest", "--junitxml", junit, env=env)
    verify_pytest_report(junit)
    checks["pytest"] = "passed"
    checks["desktop_node"] = "failed"
    desktop = ROOT / "desktop"
    node = shutil.which("node")
    files = sorted(file.name for file in desktop.glob("*.test.cjs"))
    require(node is not None and bool(files), "Required Desktop Node tests are missing")
    command = [str(Path(node).resolve()), "--test", "--test-reporter=tap", *files]
    print("+", Path(node).name, "--test --test-reporter=tap", flush=True)
    # Keep raw diagnostics local, including output produced before a failure or timeout.
    node_log = run_dir / "release-node.txt"
    with node_log.open("w", encoding="utf-8") as stdout, (
        run_dir / "release-node.stderr.txt"
    ).open("w", encoding="utf-8") as stderr:
        subprocess.run(command, cwd=desktop, check=True, stdout=stdout, stderr=stderr,
                       timeout=1800, env=env)
    verify_node_report(node_log.read_text(encoding="utf-8"))
    checks["desktop_node"] = "passed"


def new_run_directory(output_root):
    output_root = safe_output(output_root, WORK)
    run_dir = output_root / ("run-" + uuid.uuid4().hex)
    run_dir.mkdir(parents=True, exist_ok=False)
    return run_dir


def runtime_checks():
    return {
        **{kind: dict.fromkeys(("cli", "imports_and_help", "worker", "launcher", "host"), "not_run")
           for kind in ("wheel", "sdist")},
        "windows": dict.fromkeys(("cli", "worker", "host", "launcher", "desktop"), "not_run"),
    }


def acceptance(test_mode="Auto", output_root=ACCEPTANCE_ROOT):
    run_dir = new_run_directory(output_root)
    report = {
        "status": "failed", "hardware_touched": False,
        "test_mode": test_mode, "test_evidence": None,
        "test_attempt": dict(source="unknown", status="not_run", fallback=False, failure_kind=None),
        "checks": dict.fromkeys(ACCEPTANCE_CHECKS, "not_run"),
        "local_test_checks": dict(pytest="not_run", desktop_node="not_run"),
        "manual_native_review": "not_run",
        "real_instrument_validation": "not_run",
        "artifacts": {},
        "stages": {},
        "runtime_checks": runtime_checks(),
        "plan_checks": {"preflight": "not_run", "plan_only": "not_run"},
    }

    def check(name, operation):
        report["checks"][name] = "failed"
        stage = report["stages"][name] = {"exit_code": 1}
        started = time.monotonic()
        try:
            result = operation()
            report["checks"][name] = "passed"
            stage["exit_code"] = 0
            return result
        except Exception as error:
            stage["failure_kind"] = type(error).__name__
            if isinstance(error, subprocess.CalledProcessError):
                stage["exit_code"] = error.returncode
            raise
        finally:
            stage["duration_seconds"] = round(time.monotonic() - started, 3)

    try:
        if test_mode == "Full" and os.environ.get("GITHUB_ACTIONS") != "true":
            invalidate_local_evidence(run_dir)
        revision = check("clean_commit", clean_head)
        report["commit"] = revision

        def tools():
            need_windows()
            locked_tools()

        check("locked_tools", tools)
        app_version = check("versions", version_info)
        report["version"] = app_version

        report["test_evidence"] = check(
            "tests", lambda: select_evidence(
                revision, test_mode, run_dir,
                lambda directory: run_required_tests(directory, report["local_test_checks"]),
                report["test_attempt"],
            ),
        )
        folder = run_dir / "release" / app_version
        check("build", lambda: build_release(folder))
        hashes = check("hashes", lambda: verify_release(folder, app_version))
        report["artifacts"] = hashes
        with tempfile.TemporaryDirectory(prefix="Acceptance 驗收 ", dir=WORK) as path:
            work = Path(path)
            check("isolated_python_install", lambda: install_distributions(
                folder, work, report["runtime_checks"]))
            archive = next(folder.glob("*.zip"))
            check("extracted_windows_apps", lambda: extract_smoke(
                archive, app_version, work, report["runtime_checks"]["windows"]))

        check("preflight_plan_only", lambda: preflight_plan_only(
            run_dir, revision, report["plan_checks"]))

        def compare():
            require(clean_head() == revision, "Checkout changed during acceptance")
            require(verify_release(folder, app_version) == hashes, "Artifacts changed during acceptance")
        check("same_revision_and_hashes", compare)
        report["status"] = "passed"
    except Exception as error:
        # Exception messages and child logs may contain local paths or tokens.
        report["failure_kind"] = type(error).__name__
        raise
    finally:
        (run_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        summary = [
            "# Wavegen Tool Release Acceptance", "", f"Result: {report['status']}",
            f"Commit: {report.get('commit', 'unavailable')}",
            f"Version: {report.get('version', 'unavailable')}",
            "Hardware touched: false", f"Test mode: {test_mode}",
            f"Test evidence: {(report['test_evidence'] or {}).get('source', 'unavailable')}",
            f"Test source: {report['test_attempt']['source']}",
            f"Test result: {report['test_attempt']['status']}",
            f"Fallback: {report['test_attempt']['fallback']}",
            f"Test failure: {report['test_attempt']['failure_kind'] or 'none'}",
            *(f"CI {key}: {report['test_attempt'][key]}" for key in ("run_id", "job")
              if key in report["test_attempt"]),
            "", "| Check | Result |", "| --- | --- |",
            *(f"| {name} | {result} |" for name, result in report["checks"].items()),
            "", "Stage details: see report.json.",
            *([f"Failure category: {report['failure_kind']}"] if "failure_kind" in report else []),
            "", "## Local tests in this run", "", "| Check | Result |", "| --- | --- |",
            *(f"| {name} | {result} |" for name, result in report["local_test_checks"].items()),
        ]
        for kind, checks in {**report["runtime_checks"], "plan": report["plan_checks"]}.items():
            summary.extend(["", f"## {kind}", "", "| Check | Result |", "| --- | --- |",
                            *(f"| {name} | {result} |" for name, result in checks.items())])
        (run_dir / "summary.md").write_text("\n".join(summary) + "\n", encoding="utf-8")
        print(f"Acceptance report: {run_dir / 'report.json'}", flush=True)


def preflight_plan_only(run_dir, revision, checks):
    # PlanOnly already invokes Preflight and fails if it does not pass.
    output = run_dir / "plan-only"
    checks["preflight"] = "failed"
    plan = {}
    try:
        run("powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
            "-File", ROOT / "scripts/live-cli-check.ps1", "-Target", "keysight-33521b",
            "-Connection", "usb", "-Resource", "USB0::0x0000::0x0000::RELEASE-PLAN::INSTR",
            "-Backend", "system", "-Suite", "smoke", "-PlanOnly", "-Python", PYTHON,
            "-OutputRoot", output)
    finally:
        reports = list(output.glob("*/shareable/report.json"))
        if len(reports) == 1:
            plan = json.loads(reports[0].read_text(encoding="utf-8-sig"))
            preflight = [case for case in plan.get("cases", []) if case.get("name") == "preflight"]
            if len(preflight) == 1 and preflight[0].get("status") == "PASS":
                checks["preflight"] = "passed"
                checks["plan_only"] = "failed"
    require(checks["preflight"] == "passed" and plan.get("status") == "PASS"
            and plan.get("validation_mode") == "live-plan-only"
            and plan.get("git_head") == revision
            and plan.get("target") == "keysight-33521b" and plan.get("suite") == "smoke"
            and plan.get("hardware_touched") is False and plan.get("visa_io_performed") is False
            and plan.get("resource_scan_performed") is False
            and plan.get("resource_guess_performed") is False,
            "Missing complete hardware-free Preflight/PlanOnly evidence")
    checks["plan_only"] = "passed"


def locate_report(output_root):
    output_root = safe_output(output_root, WORK)
    runs = list(output_root.glob("run-*"))
    require(len(runs) == 1 and runs[0].is_dir() and not linked(runs[0]),
            "Expected exactly one acceptance run")
    require(all((runs[0] / name).is_file() and not linked(runs[0] / name)
                for name in ("report.json", "summary.md")), "Acceptance evidence is incomplete")
    return runs[0]


def verify_accepted(folder, report_path, expected_mode=None):
    app_version = version_info()
    require(report_path.is_file() and not any(linked(p) for p in (report_path, *report_path.parents)),
            "Acceptance report must be a regular file")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    required = set(ACCEPTANCE_CHECKS)
    require(report["status"] == "passed" and report["hardware_touched"] is False
            and report.get("manual_native_review") == report.get("real_instrument_validation") == "not_run"
            and set(report["checks"]) == required
            and all(result == "passed" for result in report["checks"].values()),
            "The complete hardware-free acceptance report is required")
    stages = report.get("stages", {})
    require(set(stages) == required and all(stage.get("exit_code") == 0
                and type(stage.get("duration_seconds")) in (int, float)
                and stage["duration_seconds"] >= 0 for stage in stages.values()),
            "Missing complete acceptance stage details")
    expected_runtime = {kind: dict.fromkeys(checks, "passed")
                        for kind, checks in runtime_checks().items()}
    require(report.get("runtime_checks") == expected_runtime
            and report.get("plan_checks") == {"preflight": "passed", "plan_only": "passed"},
            "Missing complete runtime or PlanOnly checks")
    require(report["commit"] == clean_head() and report["version"] == app_version,
            "Acceptance revision or version mismatch")
    require(expected_mode is None or report.get("test_mode") == expected_mode,
            "Acceptance TestMode mismatch")
    validate_evidence(report.get("test_evidence"), report["commit"], report.get("test_mode"))
    validate_attempt(report.get("test_attempt"), report["test_evidence"], report["test_mode"],
                     fresh_actions=os.environ.get("GITHUB_ACTIONS") == "true")
    expected = "not_run" if report["test_evidence"]["reused"] else "passed"
    require(report.get("local_test_checks") == dict(pytest=expected, desktop_node=expected),
            "Missing or inconsistent local test checks")
    require(report["artifacts"] == verify_release(folder, app_version), "Acceptance hashes do not match")


def stage_artifacts(mode, destination, output_root, expected_mode):
    destination = safe_output(destination, WORK)
    require(not destination.exists(), "Artifact staging must be fresh")
    app_version = version_info()
    if mode == "release-acceptance":
        run_dir = locate_report(output_root)
        report = run_dir / "report.json"
        source = run_dir / "release" / app_version
        verify_accepted(source, report, expected_mode)
        names = release_names(app_version)
    elif mode == "release":
        source = release_folder(app_version)
        verify_release(source, app_version)
        names = release_names(app_version)
    else:
        source = DIST / "download"
        names = (f"wavegen-tool-{mode}-windows-x64.zip",)
    destination.mkdir(parents=True)
    hashes = {}
    for name in names:
        file = source / name
        require(file.is_file() and not any(linked(p) for p in (file, *file.parents))
                and file.stat().st_size > 0, "Missing or linked staged artifact")
        hashes[name] = hash_file(file)
        shutil.copy2(file, destination / name)
    require({name: hash_file(destination / name) for name in names} == hashes,
            "Artifact changed during staging")
    if mode == "release-acceptance":
        verify_accepted(destination, report, expected_mode)
    elif mode == "release":
        verify_release(destination, app_version)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("build-bundle", "build-desktop", "build-release",
                                          "acceptance", "smoke-bundle", "smoke-desktop", "smoke-release",
                                          "smoke-python", "verify-acceptance", "test-evidence", "stage", "locate-report"))
    parser.add_argument("--folder", type=Path)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--expected-mode", choices=("Auto", "Full"))
    parser.add_argument("--mode", choices=("bundle", "desktop", "release", "release-acceptance"))
    parser.add_argument("--basic", action="store_true")
    parser.add_argument("--snapshot", action="store_true")
    parser.add_argument("--test-mode", choices=("Auto", "Full"), default="Auto")
    parser.add_argument("--output-root", type=Path, default=ACCEPTANCE_ROOT)
    args = parser.parse_args()
    match args.action:
        case "build-bundle":
            build_bundle()
        case "build-desktop":
            build_desktop()
        case "build-release":
            build_release(use_snapshot=args.snapshot)
        case "acceptance":
            acceptance(args.test_mode, args.output_root)
        case "test-evidence":
            run_dir = new_run_directory(args.output_root)
            if os.environ.get("GITHUB_ACTIONS") != "true":
                invalidate_local_evidence(run_dir)
            need_windows()
            revision = clean_head()
            locked_tools()
            select_evidence(revision, "Full", run_dir, run_required_tests)
        case "smoke-bundle":
            smoke_folder(BUNDLE)
        case "smoke-desktop":
            smoke_folder(DESKTOP, desktop=True)
        case "smoke-release":
            need_windows()
            app_version = version_info()
            folder = release_folder(app_version)
            verify_release(folder, app_version)
            with tempfile.TemporaryDirectory(prefix="Release 驗證 ", dir=WORK) as path:
                work = Path(path)
                if not args.basic:
                    install_distributions(folder, work)
                extract_smoke(next(folder.glob("*.zip")), app_version, work, basic=args.basic)
        case "smoke-python":
            WORK.mkdir(exist_ok=True)
            with tempfile.TemporaryDirectory(prefix="Python 安裝 ", dir=WORK) as path:
                work = Path(path)
                distributions = work / "packages"
                build_distributions(distributions)
                install_distributions(distributions, work)
        case "verify-acceptance":
            require(args.folder is not None and args.report is not None,
                    "Verification requires the exact release folder and report")
            verify_accepted(args.folder, args.report, args.expected_mode)
        case "locate-report":
            print(locate_report(args.output_root))
        case "stage":
            require(args.folder is not None and args.mode is not None, "Stage requires mode and folder")
            stage_artifacts(args.mode, args.folder, args.output_root, args.expected_mode)


if __name__ == "__main__":
    main()
