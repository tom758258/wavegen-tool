"""Build and verify Windows artifacts using the repository's locked environment."""

from __future__ import annotations

import argparse
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
import uuid
import xml.etree.ElementTree as ET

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


def run(*command, cwd=ROOT, capture=False, env=None, timeout=1800):
    print("+", Path(command[0]).name, " ".join(str(item) for item in command[1:3]), flush=True)
    invoked = command
    if os.name == "nt" and command[0] == "npm":
        invoked = [os.environ.get("ComSpec", "cmd.exe"), "/d", "/c", "npm.cmd", *command[1:]]
    result = subprocess.run(invoked, cwd=cwd, check=True, text=True, encoding="utf-8",
                            stdout=subprocess.PIPE if capture else None, timeout=timeout, env=env)
    return result.stdout.strip() if capture else None


def clean_head():
    revision = run("git", "rev-parse", "HEAD", capture=True)
    clean_source(revision)
    return revision


def hash_file(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def version_info():
    app_version = version("wavegen-tool")
    package = json.loads((ROOT / "desktop/package.json").read_text(encoding="utf-8"))
    lock = json.loads((ROOT / "desktop/package-lock.json").read_text(encoding="utf-8"))
    require(app_version == package["version"] == lock["version"] == lock["packages"][""]["version"],
            "Python and Desktop package versions differ")
    return app_version


def need_windows():
    require(sys.platform == "win32" and sys.version_info[:2] == (3, 13)
            and struct.calcsize("P") == 8 and os.environ.get("PROCESSOR_ARCHITECTURE") == "AMD64",
            "Use Windows x64 with 64-bit Python 3.13")
    WORK.mkdir(exist_ok=True)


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
    require(all(entry.is_file() for entry in (
        internal / "_tcl_data/init.tcl", internal / "_tk_data/tk.tcl",
        internal / "_tcl_data/license.terms", internal / "_tk_data/license.terms",
        internal / "third_party/PyInstaller/COPYING.txt",
        internal / f"wavegen_tool-{app_version}.dist-info/METADATA",
        internal / "zeroconf-0.154.1.dist-info/licenses/COPYING",
        internal / "ifaddr-0.2.0.dist-info/METADATA",
        internal / "wavegen_tool_webui/static/wavegen-icon.ico",
    )), "Bundle is missing runtime data, application metadata, offline Help or licenses")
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


def build_bundle():
    need_windows()
    app_version = version_info()
    verify_icons(SOURCE_ICON)
    require(version("zeroconf") == "0.154.1", "Review the zeroconf notices for the installed version")
    import tkinter
    root = tkinter.Tk()
    root.withdraw()
    tcl_version = str(root.tk.call("info", "patchlevel"))
    root.destroy()
    run(PYTHON, "-m", "PyInstaller", "--noconfirm", "--clean", "--distpath", DIST,
        "--workpath", WORK / "pyinstaller", ROOT / "scripts/wavegen-tool-windows.spec")
    shutil.copy2(ROOT / "LICENSE", BUNDLE)
    shutil.copy2(ROOT / "THIRD_PARTY_NOTICES.txt", BUNDLE)
    tcl_license = BUNDLE / "_internal/_tcl_data/license.terms"
    if not tcl_license.is_file():
        require(re.fullmatch(r"8\.6\.(12|13|14|15|16|17)", tcl_version),
                f"Supply the verified upstream Tcl license for Tcl {tcl_version}")
        shutil.copy2(ROOT / "scripts/licenses/tcl-8.6.license.terms", tcl_license)
    verify_bundle(BUNDLE, app_version)


def build_desktop():
    build_bundle()
    run("npm", "ci", "--no-audit", "--no-fund", cwd=ROOT / "desktop")
    env = {**os.environ, "CSC_IDENTITY_AUTO_DISCOVERY": "false"}
    run("npm", "run", "dist:win", cwd=ROOT / "desktop", env=env)
    for child in BUNDLE.iterdir():
        destination = DESKTOP / child.name
        if child.is_dir():
            shutil.copytree(child, destination)
        else:
            shutil.copy2(child, destination)
    verify_bundle(DESKTOP, version_info(), desktop=True)


def build_distributions(destination):
    run("uv", "lock", "--check")
    run("uv", "build", "--no-sources", "--no-create-gitignore",
        "--build-constraints", ROOT / "scripts/build-constraints.txt", "--out-dir", destination)


def release_folder(app_version):
    return RELEASE_ROOT / app_version


def windows_zip(folder, archive, app_version=None):
    root_name = f"wavegen-tool-{app_version}" if app_version is not None else "wavegen-tool"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as package:
        for file in sorted(folder.rglob("*")):
            if file.is_file():
                package.write(file, Path(root_name) / file.relative_to(folder))


def files_for_release(folder, app_version):
    names = set()
    patterns = (
        f"wavegen-tool-{app_version}-windows-x64.zip",
        f"wavegen_tool-{app_version}-*.whl",
        f"wavegen_tool-{app_version}.tar.gz",
    )
    for pattern in patterns:
        found = sorted(folder.glob(pattern))
        require(len(found) == 1, f"Release staging must contain one {pattern}")
        names.add(found[0].name)
    return sorted(names)


def build_release(folder=None):
    app_version = version_info()
    folder = folder if folder is not None else release_folder(app_version)
    require(not folder.exists(), "Move the existing versioned release directory before rebuilding")
    folder.mkdir(parents=True)
    build_desktop()
    build_distributions(folder)
    windows_zip(DESKTOP, folder / f"wavegen-tool-{app_version}-windows-x64.zip", app_version)
    files = files_for_release(folder, app_version)
    (folder / "checksums.txt").write_text(
        "".join(f"{hash_file(folder / name)}  {name}\n" for name in files),
        encoding="ascii", newline="\n",
    )


def install_distributions(folder, work):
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
        installed_smoke(venv, version_info(), work)


def verify_release(folder, app_version):
    names = files_for_release(folder, app_version)
    hashes = {name: hash_file(folder / name) for name in names}
    require({entry.name for entry in folder.iterdir()} == set(names) | {"checksums.txt"},
            "Release bundle has unexpected files")
    require((folder / "checksums.txt").read_text(encoding="ascii") == "".join(
        f"{hashes[name]}  {name}\n" for name in names
    ), "Release checksums did not match")
    hashes["checksums.txt"] = hash_file(folder / "checksums.txt")
    return hashes


def smoke_folder(folder, *, desktop=False):
    need_windows()
    app_version = version_info()
    verify_bundle(folder, app_version, desktop=desktop)
    download = DIST / "download"
    download.mkdir(exist_ok=True)
    mode = "desktop" if desktop else "bundle"
    archive = download / f"wavegen-tool-{mode}-windows-x64.zip"
    windows_zip(folder, archive)
    with tempfile.TemporaryDirectory(prefix="Windows 測試 ", dir=WORK) as path:
        extract_smoke(archive, app_version, Path(path), desktop=desktop, versioned=False)


def extract_smoke(archive, app_version, work, *, desktop=True, versioned=True):
    root_name = f"wavegen-tool-{app_version}" if versioned else "wavegen-tool"
    with zipfile.ZipFile(archive) as packaged:
        for entry in packaged.infolist():
            name = Path(entry.filename)
            require(not name.is_absolute() and bool(name.parts) and name.parts[0] == root_name
                    and ".." not in name.parts, "Unexpected archive path")
        packaged.extractall(work)
    extracted = work / root_name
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
    frozen_smoke(extracted, app_version, work, desktop=desktop)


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
    output_root = output_root.absolute()
    # Release evidence is local, ignored, and must not traverse links.
    require(output_root.resolve() != WORK.resolve() and output_root.resolve().is_relative_to(WORK.resolve()),
            "Acceptance output must be below .tmp_tests")
    for ancestor in (output_root, *output_root.parents):
        require(not ancestor.is_symlink() and not getattr(ancestor, "is_junction", lambda: False)(),
                "Acceptance output cannot traverse links")
        if ancestor == WORK:
            break
    run_dir = output_root / ("run-" + uuid.uuid4().hex)
    run_dir.mkdir(parents=True)
    return run_dir


def acceptance(test_mode="Auto", output_root=ACCEPTANCE_ROOT):
    run_dir = new_run_directory(output_root)
    report = {
        "status": "failed", "hardware_touched": False,
        "test_mode": test_mode, "test_evidence": None,
        "test_attempt": dict(source="unknown", status="not_run", fallback=False, failure_kind=None),
        "checks": {name: "not_run" for name in (
            "clean_commit", "locked_tools", "tests", "build", "hashes",
            "isolated_python_install", "extracted_windows_apps", "same_revision_and_hashes",
        )},
        "local_test_checks": dict(pytest="not_run", desktop_node="not_run"),
        "manual_native_review": "not_run",
        "real_instrument_validation": "not_run",
        "artifacts": {},
    }

    def check(name, operation):
        report["checks"][name] = "failed"
        result = operation()
        report["checks"][name] = "passed"
        return result

    try:
        if test_mode == "Full":
            invalidate_local_evidence(run_dir)
        need_windows()
        revision = check("clean_commit", clean_head)
        app_version = version_info()
        report.update({"commit": revision, "version": app_version})
        check("locked_tools", lambda: run("uv", "sync", "--python", "3.13", "--all-extras",
                                          "--locked", "--link-mode", "copy"))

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
        with tempfile.TemporaryDirectory(prefix="Acceptance 驗收 ", dir=WORK) as path:
            work = Path(path)
            check("isolated_python_install", lambda: install_distributions(folder, work))
            archive = next(folder.glob("*.zip"))
            check("extracted_windows_apps", lambda: extract_smoke(archive, app_version, work))

        def compare():
            require(clean_head() == revision, "Checkout changed during acceptance")
            require(verify_release(folder, app_version) == hashes, "Artifacts changed during acceptance")
        check("same_revision_and_hashes", compare)
        report["artifacts"] = hashes
        report["status"] = "passed"
    finally:
        (run_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        summary = [
            "# Wavegen Tool Release Acceptance", "", f"Result: {report['status']}",
            f"Commit: {report.get('commit', 'unavailable')}",
            f"Version: {report.get('version', 'unavailable')}",
            "Hardware touched: false",
            f"Test evidence: {(report['test_evidence'] or {}).get('source', 'unavailable')}",
            f"Test source: {report['test_attempt']['source']}",
            f"Test result: {report['test_attempt']['status']}",
            f"Fallback: {report['test_attempt']['fallback']}",
            f"Test failure: {report['test_attempt']['failure_kind'] or 'none'}",
            *(f"CI {key}: {report['test_attempt'][key]}" for key in ("run_id", "job")
              if key in report["test_attempt"]),
            "", "| Check | Result |", "| --- | --- |",
            *(f"| {name} | {result} |" for name, result in report["checks"].items()),
            "", "## Local tests in this run", "", "| Check | Result |", "| --- | --- |",
            *(f"| {name} | {result} |" for name, result in report["local_test_checks"].items()),
        ]
        (run_dir / "summary.md").write_text("\n".join(summary) + "\n", encoding="utf-8")
        print(f"Acceptance report: {run_dir / 'report.json'}", flush=True)


def verify_accepted(folder, report_path):
    app_version = version_info()
    report = json.loads(report_path.read_text(encoding="utf-8"))
    required = {"clean_commit", "locked_tools", "tests", "build", "hashes",
                "isolated_python_install", "extracted_windows_apps", "same_revision_and_hashes"}
    require(report["status"] == "passed" and report["hardware_touched"] is False
            and set(report["checks"]) == required
            and all(result == "passed" for result in report["checks"].values()),
            "The complete hardware-free acceptance report is required")
    require(report["commit"] == clean_head() and report["version"] == app_version,
            "Acceptance revision or version mismatch")
    validate_evidence(report.get("test_evidence"), report["commit"], report.get("test_mode"))
    validate_attempt(report.get("test_attempt"), report["test_evidence"], report["test_mode"],
                     fresh_actions=os.environ.get("GITHUB_ACTIONS") == "true")
    expected = "not_run" if report["test_evidence"]["reused"] else "passed"
    require(report.get("local_test_checks") == dict(pytest=expected, desktop_node=expected),
            "Missing or inconsistent local test checks")
    require(report["artifacts"] == verify_release(folder, app_version), "Acceptance hashes do not match")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("build-bundle", "build-desktop", "build-release",
                                          "acceptance", "smoke-bundle", "smoke-desktop", "smoke-release",
                                          "smoke-python", "verify-acceptance", "test-evidence"))
    parser.add_argument("--folder", type=Path)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--test-mode", choices=("Auto", "Full"), default="Auto")
    parser.add_argument("--output-root", type=Path, default=ACCEPTANCE_ROOT)
    args = parser.parse_args()
    match args.action:
        case "build-bundle":
            build_bundle()
        case "build-desktop":
            build_desktop()
        case "build-release":
            build_release()
        case "acceptance":
            acceptance(args.test_mode, args.output_root)
        case "test-evidence":
            run_dir = new_run_directory(args.output_root)
            invalidate_local_evidence(run_dir)
            need_windows()
            select_evidence(clean_head(), "Full", run_dir, run_required_tests)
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
                install_distributions(folder, work)
                extract_smoke(next(folder.glob("*.zip")), app_version, work)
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
            verify_accepted(args.folder, args.report)


if __name__ == "__main__":
    main()
