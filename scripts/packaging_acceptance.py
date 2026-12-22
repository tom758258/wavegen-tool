"""Build and verify Windows artifacts using the repository's locked environment.

Formal release acceptance always runs the complete Windows no-hardware pytest suite
and the Desktop Node tests in the current run, then builds once from a source
snapshot bound to the checked committed HEAD. Results from earlier runs are
never consulted. Only the artifacts built and verified by that same run are
staged for upload or an optional main-only Draft Release.
"""

from __future__ import annotations

import argparse
import configparser
from email.parser import Parser
import hashlib
from importlib.metadata import version
import io
import json
import math
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import time
import zipfile
import uuid
import xml.etree.ElementTree as ET

from windows_artifact_smoke import (
    CLI, HOST, LAUNCHER, basic_frozen_smoke, frozen_smoke, installed_smoke, require,
)

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / ".tmp_tests"
DIST = ROOT / "dist"
BUNDLE = DIST / "wavegen-tool"
DESKTOP = DIST / "desktop/win-unpacked"
RELEASE_ROOT = ROOT / "release"
ACCEPTANCE_ROOT = WORK / "release_acceptance"
PYTHON = sys.executable
SOURCE_ICON = ROOT / "desktop/assets/wavegen-icon.ico"
# Existing hardware-free PlanOnly fixture resource; it is never opened.
PLAN_ONLY_TARGET = "keysight-33521b"
PLAN_ONLY_RESOURCE = "USB0::0x0957::0x0000::SYNTHETIC123::INSTR"
ACCEPTANCE_CHECKS = (
    "clean_commit", "locked_tools", "tests", "build", "hashes",
    "isolated_python_install", "extracted_windows_apps", "plan_only",
    "same_revision_and_hashes",
)


def run(*command, cwd=ROOT, capture=False, env=None, timeout=1800):
    print("+", Path(command[0]).name, " ".join(str(item) for item in command[1:3]), flush=True)
    invoked = command
    if os.name == "nt" and command[0] == "npm":
        invoked = [os.environ.get("ComSpec", "cmd.exe"), "/d", "/c", "npm.cmd", *command[1:]]
    result = subprocess.run(invoked, cwd=cwd, check=True, text=True, encoding="utf-8",
                            stdout=subprocess.PIPE if capture else None, timeout=timeout, env=env)
    return result.stdout.strip() if capture else None


def packaging_env():
    """Environment for packaging subprocesses, without import-path shadowing.

    A PYTHONPATH pointing at a source tree that contains ``*.egg-info``
    (left by an earlier wheel/sdist build, with PKG-INFO but no METADATA)
    can shadow the installed distribution metadata that PyInstaller copies
    into the bundle. The spec file's pathex already covers source imports,
    so PYTHONPATH is never needed here.
    """
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    env.pop("PYTHONSTARTUP", None)
    return env


def is_link(path):
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def require_no_links(path, stop):
    """Reject a link at path or any ancestor down to and including stop."""
    path, stop = Path(path).absolute(), Path(stop).absolute()
    for candidate in (path, *path.parents):
        require(not (os.path.lexists(candidate) and is_link(candidate)),
                f"Refusing to traverse a link: {candidate.name}")
        if candidate == stop:
            return
    raise RuntimeError(f"Path is outside its allowed root: {path.name}")


def require_owned(path, root):
    """Require path to resolve inside root without traversing links."""
    path, root = Path(path).absolute(), Path(root).absolute()
    require(path.resolve().is_relative_to(root.resolve()),
            f"Path resolves outside its allowed root: {path.name}")
    require_no_links(path, root)
    return path


def remove_owned_tree(path, root):
    """Delete an owned tree after validating every ancestor link first.

    The whole tree is scanned before anything is deleted. Links inside the
    tree (symbolic links and Windows junctions alike) are removed
    themselves and never descended into, so a linked directory cannot cause
    deletion outside the allowed root. ``os.walk`` must not be used here:
    its descent check only sees symbolic links, not junctions.
    """
    path = require_owned(path, root)
    require(path != Path(root).absolute(), "Refusing to delete the allowed root itself")
    if not os.path.lexists(path):
        return
    require(not is_link(path), "Refusing to delete through a link")
    entries = []
    stack = [path]
    while stack:
        current = stack.pop()
        entries.append(current)
        if current.is_dir() and not is_link(current):
            stack.extend(current.iterdir())
    for entry in reversed(entries):
        if entry.is_symlink():
            entry.unlink()
        elif getattr(entry, "is_junction", lambda: False)():
            entry.rmdir()
        elif entry.is_dir():
            entry.rmdir()
        else:
            entry.unlink()


def checked_output(*args):
    # Source checks must cover the same checkout as the release build.
    return subprocess.check_output(args, cwd=ROOT, text=True).strip()


def clean_source(commit):
    if (checked_output("git", "rev-parse", "HEAD") != commit
            or checked_output("git", "status", "--porcelain", "--untracked-files=all")):
        raise RuntimeError("Release acceptance requires the same clean committed HEAD")
    sparse = checked_output("git", "config", "--bool", "--default", "false", "--get",
                            "core.sparseCheckout")
    entries = checked_output("git", "ls-files", "-v", "-z").split("\0")
    # Sparse checkout, skip-worktree and assume-unchanged can hide missing or changed files.
    if sparse != "false" or any(not entry.startswith("H ") for entry in entries if entry):
        raise RuntimeError("Release acceptance requires a complete Git checkout "
                           "without hidden index flags")


def clean_head():
    revision = checked_output("git", "rev-parse", "HEAD")
    clean_source(revision)
    return revision


def hash_file(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def version_info(source=ROOT, *, strict_lock=False):
    """Require version records to agree, read dynamically from metadata.

    The default is the original installed/Desktop agreement check used by
    the shared builder, ordinary modes and daily CI. Formal acceptance and
    artifact handover explicitly pass ``strict_lock=True`` to also parse
    ``pyproject.toml`` and ``uv.lock``; that strict check stays out of the
    daily path so daily CI keeps its original verification depth.
    """
    app_version = version("wavegen-tool")
    package = json.loads((source / "desktop/package.json").read_text(encoding="utf-8"))
    lock = json.loads((source / "desktop/package-lock.json").read_text(encoding="utf-8"))
    require(app_version == package["version"] == lock["version"]
            == lock["packages"][""]["version"],
            "Python and Desktop package versions differ")
    if strict_lock:
        import tomllib  # Python 3.11+; formal acceptance runs on Python 3.13.

        project = tomllib.loads(
            (source / "pyproject.toml").read_text(encoding="utf-8"))["project"]
        uv_lock = tomllib.loads((source / "uv.lock").read_text(encoding="utf-8"))
        locked = [entry["version"] for entry in uv_lock.get("package", [])
                  if entry.get("name") == "wavegen-tool"]
        require(project["name"] == "wavegen-tool" and len(locked) == 1
                and app_version == project["version"] == locked[0],
                "Python, Desktop and lockfile package versions differ")
    return app_version


def need_windows():
    require(sys.platform == "win32" and sys.version_info[:2] == (3, 13)
            and struct.calcsize("P") == 8 and os.environ.get("PROCESSOR_ARCHITECTURE") == "AMD64",
            "Use Windows x64 with 64-bit Python 3.13")
    require_no_links(WORK, ROOT)
    WORK.mkdir(exist_ok=True)
    require_no_links(WORK, ROOT)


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


def verify_bundled_metadata(internal, app_version):
    """Require exactly one dist-info with matching METADATA, no egg-info.

    An ``*.egg-info`` directory (PKG-INFO only, no METADATA) shadowing the
    installed distribution is how a bundle ends up with missing metadata
    and an unknown version; reject it explicitly instead of relying on
    whichever metadata a later lookup happens to find first.
    """
    dist_infos = sorted(entry.name for entry in internal.glob("wavegen_tool-*.dist-info")
                        if entry.is_dir())
    require(dist_infos == [f"wavegen_tool-{app_version}.dist-info"],
            "Bundle must contain exactly the matching wavegen-tool dist-info")
    require(not any(internal.glob("*.egg-info")),
            "Bundle must not contain egg-info metadata")
    metadata = Parser().parsestr(
        (internal / dist_infos[0] / "METADATA").read_text(encoding="utf-8"))
    require(metadata["Name"] == "wavegen-tool"
            and metadata["Version"] == app_version,
            "Bundled distribution metadata name or version mismatch")


def verify_bundle(folder, app_version, *, desktop=False, source=ROOT,
                  strict_metadata=False):
    require(not is_link(folder)
            and not any(is_link(entry) for entry in folder.rglob("*")),
            "Windows bundle must not contain links")
    present = {entry.name for entry in folder.iterdir()}
    require(bundle_files() <= present, "Windows bundle is missing expected executables or notices")
    internal = folder / "_internal"
    require(list(folder.rglob("_internal")) == [internal], "Expected one shared _internal folder")
    if strict_metadata:
        # Formal acceptance only: daily/ordinary bundle checks keep the
        # original structure and required-file depth.
        verify_bundled_metadata(internal, app_version)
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
    source_icon = source / "desktop/assets/wavegen-icon.ico"
    for suffix in (".ico", ".png"):
        require(hash_file(installed_icon.with_suffix(suffix)) == hash_file(source_icon.with_suffix(suffix)),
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


def build_bundle(source=ROOT, work=WORK):
    need_windows()
    app_version = version_info(source)
    dist, bundle = source / "dist", source / "dist/wavegen-tool"
    # PyInstaller --clean deletes these owned outputs; validate links first.
    require_owned(bundle, source)
    require_no_links(work / "pyinstaller", work)
    verify_icons(source / "desktop/assets/wavegen-icon.ico")
    require(version("zeroconf") == "0.154.1", "Review the zeroconf notices for the installed version")
    import tkinter
    root = tkinter.Tk()
    root.withdraw()
    tcl_version = str(root.tk.call("info", "patchlevel"))
    root.destroy()
    run(PYTHON, "-m", "PyInstaller", "--noconfirm", "--clean", "--distpath", dist,
        "--workpath", work / "pyinstaller", source / "scripts/wavegen-tool-windows.spec",
        cwd=source, env=packaging_env())
    shutil.copy2(source / "LICENSE", bundle)
    shutil.copy2(source / "THIRD_PARTY_NOTICES.txt", bundle)
    tcl_license = bundle / "_internal/_tcl_data/license.terms"
    if not tcl_license.is_file():
        require(re.fullmatch(r"8\.6\.(12|13|14|15|16|17)", tcl_version),
                f"Supply the verified upstream Tcl license for Tcl {tcl_version}")
        shutil.copy2(source / "scripts/licenses/tcl-8.6.license.terms", tcl_license)
    verify_bundle(bundle, app_version, source=source)


def build_desktop(source=ROOT, work=WORK):
    build_bundle(source, work)
    bundle = source / "dist/wavegen-tool"
    desktop = source / "dist/desktop/win-unpacked"
    # npm ci and electron-builder clean these owned outputs; validate first.
    require_no_links(source / "desktop/node_modules", source)
    require_owned(source / "dist/desktop", source)
    run("npm", "ci", "--no-audit", "--no-fund", cwd=source / "desktop")
    env = {**os.environ, "CSC_IDENTITY_AUTO_DISCOVERY": "false"}
    run("npm", "run", "dist:win", cwd=source / "desktop", env=env)
    require_owned(desktop, source)
    for child in bundle.iterdir():
        destination = desktop / child.name
        require(not is_link(child)
                and not (os.path.lexists(destination) and is_link(destination)),
                "Refusing to copy through a link into the desktop bundle")
        if child.is_dir():
            shutil.copytree(child, destination)
        else:
            shutil.copy2(child, destination)
    verify_bundle(desktop, version_info(source), desktop=True, source=source)


def build_distributions(destination, source=ROOT):
    destination = Path(destination).absolute()
    if destination.is_relative_to(ROOT):
        require_no_links(destination, ROOT)
    else:
        require(not is_link(destination), "Distribution output must not be a link")
    run("uv", "lock", "--check", cwd=source)
    run("uv", "build", "--no-sources", "--no-create-gitignore",
        "--build-constraints", source / "scripts/build-constraints.txt",
        "--out-dir", destination, cwd=source)


def release_folder(app_version):
    return RELEASE_ROOT / app_version


def windows_zip(folder, archive, app_version=None):
    require(not is_link(folder) and not is_link(archive),
            "Refusing to archive through a link")
    root_name = f"wavegen-tool-{app_version}" if app_version is not None else "wavegen-tool"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as package:
        for file in sorted(folder.rglob("*")):
            require(not is_link(file), "Windows bundle must not contain links")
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


def build_release(folder=None, source=ROOT, work=WORK):
    app_version = version_info(source)
    folder = Path(folder).absolute() if folder is not None else release_folder(app_version)
    require(not os.path.lexists(folder),
            "Move the existing versioned release directory before rebuilding")
    if folder.is_relative_to(ROOT):
        require_no_links(folder, ROOT)
    else:
        require_no_links(folder, folder.parent)
    folder.mkdir(parents=True)
    build_desktop(source, work)
    build_distributions(folder, source)
    windows_zip(source / "dist/desktop/win-unpacked",
                folder / f"wavegen-tool-{app_version}-windows-x64.zip", app_version)
    files = files_for_release(folder, app_version)
    (folder / "checksums.txt").write_text(
        "".join(f"{hash_file(folder / name)}  {name}\n" for name in files),
        encoding="ascii", newline="\n",
    )


def check_distribution_metadata(folder, app_version):
    """Statically verify wheel/sdist names, metadata and entry points."""
    import tomllib  # Python 3.11+; formal acceptance runs on Python 3.13.

    names = files_for_release(folder, app_version)
    wheel_name = f"wavegen_tool-{app_version}-py3-none-any.whl"
    sdist_name = f"wavegen_tool-{app_version}.tar.gz"
    require(wheel_name in names and sdist_name in names,
            "Release must contain the exact wheel and source distribution")
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    dist_info = f"wavegen_tool-{app_version}.dist-info"
    with zipfile.ZipFile(folder / wheel_name) as wheel:
        members = wheel.namelist()
        require(len(members) == len(set(members)), "Wheel contains duplicate members")
        metadata = Parser().parsestr(wheel.read(f"{dist_info}/METADATA").decode("utf-8"))
        require(metadata["Name"] == "wavegen-tool" and metadata["Version"] == app_version,
                "Wheel metadata name or version mismatch")
        entries = configparser.ConfigParser(interpolation=None)
        entries.optionxform = str
        entries.read_string(wheel.read(f"{dist_info}/entry_points.txt").decode("utf-8"))
        require(entries.has_section("console_scripts")
                and dict(entries["console_scripts"]) == project["scripts"],
                "Wheel entry points differ from pyproject.toml")
        wheel_meta = Parser().parsestr(wheel.read(f"{dist_info}/WHEEL").decode("utf-8"))
        require(wheel_meta.get_all("Tag") == ["py3-none-any"],
                "Wheel tag must be py3-none-any")
        require(f"{dist_info}/RECORD" in members, "Wheel is missing RECORD")
    root = f"wavegen_tool-{app_version}"
    with tarfile.open(folder / sdist_name, "r:gz") as sdist:
        members = sdist.getmembers()
        names_in_sdist = [member.name for member in members]
        require(len(names_in_sdist) == len(set(names_in_sdist)),
                "Source distribution contains duplicate members")
        for member in members:
            parts = Path(member.name).parts
            require(member.isfile() or member.isdir(),
                    "Source distribution must not contain links or special files")
            require(parts and parts[0] == root and ".." not in parts
                    and not Path(member.name).is_absolute(),
                    "Unexpected source distribution path")
        pkg_info = sdist.extractfile(f"{root}/PKG-INFO")
        require(pkg_info is not None, "Source distribution is missing PKG-INFO")
        metadata = Parser().parsestr(pkg_info.read().decode("utf-8"))
        require(metadata["Name"] == "wavegen-tool" and metadata["Version"] == app_version,
                "Source distribution metadata name or version mismatch")
        required = {
            f"{root}/pyproject.toml", f"{root}/README.md", f"{root}/LICENSE",
            f"{root}/setup.py", f"{root}/MANIFEST.in",
            f"{root}/desktop/assets/wavegen-icon.ico",
            f"{root}/desktop/assets/wavegen-icon.png",
            f"{root}/src/wavegen_tool_core/__init__.py",
            f"{root}/src/wavegen_tool_cli/cli.py",
            f"{root}/src/wavegen_tool_webui/__init__.py",
        }
        require(required <= set(names_in_sdist),
                "Source distribution is missing required source files")


def install_distributions(folder, work):
    """Install this run's wheel and sdist in two clean, separate environments."""
    # Shared with the cross-platform smoke-python entry (Python 3.10 floor);
    # formal paths run the strict locked-version check before this.
    app_version = version_info()
    folder, work = Path(folder).absolute(), Path(work).absolute()
    dependency_lock = work / "requirements.txt"
    run("uv", "export", "--locked", "--no-dev", "--no-default-groups", "--extra", "webui",
        "--no-emit-project", "--format", "requirements-txt", "--output-file", dependency_lock,
        capture=True)
    artifacts = [
        folder / f"wavegen_tool-{app_version}-py3-none-any.whl",
        folder / f"wavegen_tool-{app_version}.tar.gz",
    ]
    for index, artifact in enumerate(artifacts):
        require(artifact.is_file() and not is_link(artifact),
                f"Missing distribution artifact: {artifact.name}")
        venv = work / f"installed {index + 1}"
        require(not os.path.lexists(venv), "Isolated install environment must be fresh")
        run("uv", "venv", "--python", PYTHON, venv)
        env_python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        run("uv", "pip", "sync", "--require-hashes", "--python", env_python, dependency_lock, cwd=work)
        run("uv", "pip", "install", "--no-deps", "--build-constraints",
            ROOT / "scripts/build-constraints.txt", "--python", env_python, artifact, cwd=work)
        installed_smoke(venv, app_version, work)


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


def smoke_folder(folder, *, desktop=False, basic=False):
    need_windows()
    app_version = version_info()
    verify_bundle(folder, app_version, desktop=desktop)
    download = DIST / "download"
    require_no_links(download, ROOT)
    download.mkdir(exist_ok=True)
    mode = "desktop" if desktop else "bundle"
    archive = download / f"wavegen-tool-{mode}-windows-x64.zip"
    windows_zip(folder, archive)
    with tempfile.TemporaryDirectory(prefix="Windows 測試 ", dir=WORK) as path:
        extract_smoke(archive, app_version, Path(path), desktop=desktop,
                      versioned=False, basic=basic)


def extract_smoke(archive, app_version, work, *, desktop=True, versioned=True,
                  basic=False, strict_metadata=False):
    root_name = f"wavegen-tool-{app_version}" if versioned else "wavegen-tool"
    with zipfile.ZipFile(archive) as packaged:
        for entry in packaged.infolist():
            name = Path(entry.filename)
            require(not name.is_absolute() and bool(name.parts) and name.parts[0] == root_name
                    and ".." not in name.parts, "Unexpected archive path")
        packaged.extractall(work)
    extracted = work / root_name
    verify_bundle(extracted, app_version, desktop=desktop,
                  strict_metadata=strict_metadata)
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
    if basic:
        basic_frozen_smoke(extracted, app_version, work)
    else:
        frozen_smoke(extracted, app_version, work, desktop=desktop)


def required_test_env():
    env = os.environ.copy()
    for key in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTEST_DISABLE_PLUGIN_AUTOLOAD",
                "NODE_OPTIONS", "PYTHONPATH", "PYTHONSTARTUP"):
        env.pop(key, None)
    return env


def verify_pytest_report(report_path):
    # Pytest can exit zero with skipped cases. Required release checks must all run.
    report = ET.parse(report_path).getroot()
    suites = [report] if report.tag == "testsuite" else list(report.findall("testsuite"))
    require(bool(suites), "Missing pytest suite")
    counts = dict(tests=0, failures=0, errors=0, skipped=0)
    for suite in suites:
        cases = suite.findall("testcase")
        require(bool(cases) and int(suite.attrib["tests"]) == len(cases)
                and all(int(suite.attrib[key]) == 0 for key in ("failures", "errors", "skipped"))
                and not any(case.find(kind) is not None for case in cases
                            for kind in ("failure", "error", "skipped")),
                "Required pytest cases failed, were skipped or were missing")
        for key in counts:
            counts[key] += int(suite.attrib[key])
    counts["passed"] = counts["tests"] - counts["skipped"]
    return counts


def verify_node_report(output):
    counts = dict(re.findall(r"^# (tests|pass|fail|cancelled|skipped|todo) (\d+)\s*$",
                             output, re.M))
    require(set(counts) == {"tests", "pass", "fail", "cancelled", "skipped", "todo"}
            and int(counts["tests"]) > 0 and counts["tests"] == counts["pass"]
            and all(counts[key] == "0" for key in ("fail", "cancelled", "skipped", "todo")),
            "Required Node tests failed, were skipped or were missing")
    return {key: int(value) for key, value in counts.items()}


def run_required_tests(run_dir, checks=None, results=None):
    """Run the fixed Windows no-hardware pytest suite once, then Desktop Node tests."""
    checks = {} if checks is None else checks
    results = {} if results is None else results
    checks.update(pytest="not_run", desktop_node="not_run")
    checks["pytest"] = "failed"
    junit = run_dir / "release-pytest.xml"
    env = required_test_env()
    run(PYTHON, "-E", "-s", "-m", "pytest", "tests", "-q", "-rs",
        "-m", "not hardware and not posix_only",
        "--strict-markers", "-p", "no:cacheprovider", "-p", "scripts._required_pytest",
        "--basetemp", run_dir / "pytest-no-hardware", "--junitxml", junit, env=env)
    results["pytest"] = verify_pytest_report(junit)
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
    results["desktop_node"] = verify_node_report(node_log.read_text(encoding="utf-8"))
    checks["desktop_node"] = "passed"


def verify_locked_environment():
    """Verify the actual Python 3.13 environment, tools, lockfile and versions."""
    require(not os.environ.get("PYTHONPATH"),
            "Release acceptance requires PYTHONPATH to be unset or empty")
    require(not sys.flags.optimize
            and os.environ.get("PYTHONOPTIMIZE") in (None, "", "0"),
            "Release acceptance requires Python optimization to be disabled")
    require(Path(sys.prefix).resolve() == (ROOT / ".venv").resolve()
            and (ROOT / ".venv/pyvenv.cfg").is_file(),
            "Release acceptance must run from the project .venv environment")
    ps_version = ("-NoProfile", "-NonInteractive", "-Command",
                  "$PSVersionTable.PSVersion.ToString()")
    for tool, args in (("git", ("--version",)), ("uv", ("--version",)),
                       ("node", ("--version",)), ("npm", ("--version",)),
                       ("powershell.exe", ps_version), ("pwsh", ps_version)):
        path = shutil.which(tool)
        require(path is not None, f"Release acceptance requires {tool}")
        # npm is a .cmd shim on Windows; run() routes it through cmd.exe.
        run(tool if tool == "npm" else str(Path(path).resolve()), *args, capture=True)
    run("uv", "lock", "--check")
    # Bind uv to the verified environment: an inherited
    # UV_PROJECT_ENVIRONMENT could otherwise make the check pass against a
    # different, already-synced venv than the one acceptance runs from.
    env = {**os.environ, "UV_PROJECT_ENVIRONMENT": str(Path(sys.prefix).resolve())}
    run("uv", "sync", "--check", "--locked", "--all-extras", "--python", PYTHON, env=env)
    return version_info(strict_lock=True)


def extract_snapshot_archive(data, destination, expected_files):
    """Extract a git archive without following links or escaping destination."""
    destination = Path(destination).absolute()
    require(not os.path.lexists(destination), "Source snapshot must be fresh")
    destination.mkdir(parents=True)
    extracted = set()
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as archive:
        for member in archive.getmembers():
            parts = Path(member.name).parts
            require(parts and ".." not in parts and not Path(member.name).is_absolute()
                    and (member.isfile() or member.isdir()),
                    "Source snapshot contains an unsafe entry")
            target = destination.joinpath(*parts)
            require(target.resolve().is_relative_to(destination.resolve()),
                    "Source snapshot entry escapes its destination")
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            require(member.name not in extracted, "Source snapshot contains duplicates")
            stream = archive.extractfile(member)
            require(stream is not None, "Source snapshot entry is unreadable")
            target.parent.mkdir(parents=True, exist_ok=True)
            require_no_links(target.parent, destination)
            target.write_bytes(stream.read())
            extracted.add(member.name)
    require(extracted == set(expected_files),
            "Source snapshot does not match the committed HEAD tree")
    return destination


def source_snapshot(revision, destination):
    """Create a disposable source snapshot bound to the committed HEAD."""
    destination = Path(destination).absolute()
    if destination.is_relative_to(WORK):
        require_no_links(destination, WORK)
    expected = checked_output("git", "ls-tree", "-r", "--name-only", "-z", revision)
    archive = subprocess.run(["git", "archive", "--format=tar", revision], cwd=ROOT,
                             check=True, stdout=subprocess.PIPE, timeout=300)
    return extract_snapshot_archive(
        archive.stdout, destination, [name for name in expected.split("\0") if name])


def plan_only_smoke(run_dir):
    """Run the existing PlanOnly path (with its built-in Preflight), no hardware."""
    output_root = run_dir / "plan-only"
    powershell = shutil.which("powershell.exe")
    require(powershell is not None, "PlanOnly requires Windows PowerShell")
    result = subprocess.run(
        [str(Path(powershell).resolve()), "-NoProfile", "-NonInteractive",
         "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "scripts/live-cli-check.ps1"),
         "-Target", PLAN_ONLY_TARGET, "-Connection", "usb",
         "-Resource", PLAN_ONLY_RESOURCE, "-Backend", "system", "-PlanOnly",
         "-Python", PYTHON, "-OutputRoot", str(output_root)],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=1800)
    require(result.returncode == 0, "PlanOnly validation failed")
    require("hardware_touched=false" in result.stdout
            and "visa_io_performed=false" in result.stdout,
            "PlanOnly did not report hardware-free execution")
    reports = sorted(output_root.glob("run_*/shareable/report.json"))
    require(len(reports) == 1, "PlanOnly must produce exactly one shareable report")
    report = json.loads(reports[0].read_text(encoding="utf-8"))
    require(report.get("status") == "PASS"
            and report.get("validation_mode") == "live-plan-only"
            and report.get("hardware_touched") is False
            and report.get("visa_io_performed") is False,
            "PlanOnly report does not confirm hardware-free execution")
    shareable = reports[0].parent
    for file in shareable.iterdir():
        if file.is_file():
            require(PLAN_ONLY_RESOURCE not in file.read_text(encoding="utf-8", errors="replace"),
                    "PlanOnly shareable report leaked the fixture resource")


def new_run_directory(output_root):
    output_root = Path(output_root).absolute()
    # Acceptance output is local, ignored, and must not traverse links.
    require(output_root.resolve() != WORK.resolve()
            and output_root.resolve().is_relative_to(WORK.resolve()),
            "Acceptance output must be below .tmp_tests")
    require_no_links(output_root, WORK)
    run_dir = output_root / ("run-" + uuid.uuid4().hex)
    run_dir.mkdir(parents=True)
    return run_dir


def acceptance(output_root=ACCEPTANCE_ROOT):
    run_dir = new_run_directory(output_root)
    report = {
        "status": "failed", "hardware_touched": False, "visa_io_performed": False,
        "commit": None, "version": None,
        "checks": {name: "not_run" for name in ACCEPTANCE_CHECKS},
        "stages": [{"name": name, "status": "not_run", "duration_seconds": None}
                   for name in ACCEPTANCE_CHECKS],
        "local_test_checks": dict(pytest="not_run", desktop_node="not_run"),
        "test_results": {},
        "manual_native_review": "not_run",
        "real_instrument_validation": "not_run",
        "artifacts": {},
    }

    def check(name, operation):
        stage = next(item for item in report["stages"] if item["name"] == name)
        report["checks"][name] = stage["status"] = "failed"
        started = time.monotonic()
        try:
            result = operation()
        finally:
            stage["duration_seconds"] = round(time.monotonic() - started, 3)
        report["checks"][name] = stage["status"] = "passed"
        return result

    try:
        def source_check():
            need_windows()
            return clean_head()

        revision = check("clean_commit", source_check)
        report["commit"] = revision
        app_version = check("locked_tools", verify_locked_environment)
        report["version"] = app_version

        def tests():
            run_required_tests(run_dir, report["local_test_checks"], report["test_results"])
            require(clean_head() == revision, "Checkout changed during tests")

        check("tests", tests)
        folder = run_dir / "release" / app_version

        def build():
            snapshot = source_snapshot(revision, run_dir / "source")
            build_release(folder, source=snapshot, work=run_dir / "build-work")

        check("build", build)

        def hashes():
            verified = verify_release(folder, app_version)
            check_distribution_metadata(folder, app_version)
            return verified

        verified_hashes = check("hashes", hashes)
        report["artifacts"] = verified_hashes
        with tempfile.TemporaryDirectory(prefix="Acceptance 驗收 ", dir=WORK) as path:
            work = Path(path)
            check("isolated_python_install", lambda: install_distributions(folder, work))
            archive = folder / f"wavegen-tool-{app_version}-windows-x64.zip"
            check("extracted_windows_apps",
                  lambda: extract_smoke(archive, app_version, work,
                                        strict_metadata=True))
        check("plan_only", lambda: plan_only_smoke(run_dir))

        def compare():
            run("git", "diff", "--check", capture=True)
            run("git", "diff", "--cached", "--check", capture=True)
            require(clean_head() == revision, "Checkout changed during acceptance")
            require(verify_release(folder, app_version) == verified_hashes,
                    "Artifacts changed during acceptance")

        check("same_revision_and_hashes", compare)
        report["status"] = "passed"
    finally:
        (run_dir / "report.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8")
        summary = [
            "# Wavegen Tool Release Acceptance", "", f"Result: {report['status']}",
            f"Commit: {report.get('commit') or 'unavailable'}",
            f"Version: {report.get('version') or 'unavailable'}",
            "Hardware touched: false",
            "VISA I/O performed: false",
            "", "## Tests in this run", "", "| Check | Result |", "| --- | --- |",
            *(f"| {name} | {result} |" for name, result in report["local_test_checks"].items()),
            *(f"- {name}: {counts}" for name, counts in report["test_results"].items()),
            "", "## Stages", "", "| Stage | Result | Duration (s) |", "| --- | --- | --- |",
            *(f"| {stage['name']} | {stage['status']} | "
              f"{stage['duration_seconds'] if stage['duration_seconds'] is not None else 'not run'} |"
              for stage in report["stages"]),
            "", "## Artifacts (SHA-256)", "",
            *(f"- {name}: {digest}" for name, digest in report["artifacts"].items()),
        ]
        (run_dir / "summary.md").write_text("\n".join(summary) + "\n", encoding="utf-8")
        print(f"Acceptance report: {run_dir / 'report.json'}", flush=True)


def validate_report(report, app_version, commit):
    require(isinstance(report, dict)
            and report.get("status") == "passed"
            and report.get("hardware_touched") is False
            and report.get("visa_io_performed") is False
            and report.get("commit") == commit
            and report.get("version") == app_version,
            "Acceptance report does not pass for this commit and version")
    require(report.get("checks") == {name: "passed" for name in ACCEPTANCE_CHECKS},
            "Acceptance checks are incomplete")
    stages = report.get("stages")
    require(isinstance(stages, list) and len(stages) == len(ACCEPTANCE_CHECKS)
            and all(isinstance(stage, dict) and stage.get("name") == name
                    and stage.get("status") == "passed"
                    and isinstance(stage.get("duration_seconds"), (int, float))
                    and not isinstance(stage.get("duration_seconds"), bool)
                    and math.isfinite(stage["duration_seconds"])
                    and stage["duration_seconds"] >= 0
                    for stage, name in zip(stages, ACCEPTANCE_CHECKS, strict=True)),
            "Acceptance stages are incomplete")
    require(report.get("local_test_checks") == dict(pytest="passed", desktop_node="passed"),
            "Acceptance tests did not both pass in the acceptance run")
    results = report.get("test_results")
    require(isinstance(results, dict) and set(results) == {"pytest", "desktop_node"},
            "Acceptance test results are missing")
    def exact_counts(counts, keys):
        # bool is an int subclass and 2.0 == 2, so equality alone would
        # accept malformed counts in a handover report.
        return (isinstance(counts, dict) and set(counts) == set(keys)
                and all(type(counts[key]) is int for key in keys))

    pytest_counts = results["pytest"]
    require(exact_counts(pytest_counts,
                         ("tests", "passed", "failures", "errors", "skipped"))
            and pytest_counts["tests"] > 0
            and pytest_counts["passed"] == pytest_counts["tests"]
            and all(pytest_counts[key] == 0
                    for key in ("failures", "errors", "skipped")),
            "Acceptance pytest result is not a complete pass")
    node_counts = results["desktop_node"]
    require(exact_counts(node_counts,
                         ("tests", "pass", "fail", "cancelled", "skipped", "todo"))
            and node_counts["tests"] > 0
            and node_counts["pass"] == node_counts["tests"]
            and all(node_counts[key] == 0
                    for key in ("fail", "cancelled", "skipped", "todo")),
            "Acceptance Desktop Node result is not a complete pass")
    artifacts = report.get("artifacts")
    expected = {
        f"wavegen-tool-{app_version}-windows-x64.zip",
        f"wavegen_tool-{app_version}-py3-none-any.whl",
        f"wavegen_tool-{app_version}.tar.gz",
        "checksums.txt",
    }
    require(isinstance(artifacts, dict) and set(artifacts) == expected
            and all(isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest)
                    for digest in artifacts.values()),
            "Acceptance artifact hashes are missing")
    return artifacts


def verify_accepted(folder, report_path, staging=None):
    """Verify a passed report against the original artifacts and any staging copy."""
    folder, report_path = Path(folder).absolute(), Path(report_path).absolute()
    require(not is_link(folder) and not is_link(report_path),
            "Accepted artifacts and report must not be links")
    app_version = version_info(strict_lock=True)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    artifacts = validate_report(report, app_version, clean_head())
    for name in artifacts:
        require((folder / name).is_file() and not is_link(folder / name),
                f"Accepted artifact is missing or a link: {name}")
    require(verify_release(folder, app_version) == artifacts,
            "Acceptance hashes do not match the original artifacts")
    check_distribution_metadata(folder, app_version)
    if staging is not None:
        staging = Path(staging).absolute()
        require(not is_link(staging), "Staging directory must not be a link")
        for name in artifacts:
            require((staging / name).is_file() and not is_link(staging / name),
                    f"Staged artifact is missing or a link: {name}")
        require(verify_release(staging, app_version) == artifacts,
                "Staged artifact hashes do not match the acceptance report")
        check_distribution_metadata(staging, app_version)
    return artifacts


def stage_accepted(folder, report_path, destination):
    """Copy only this run's accepted artifacts, then re-verify the staging copy."""
    artifacts = verify_accepted(folder, report_path)
    destination = require_owned(destination, WORK)
    require(destination != WORK.absolute() and not os.path.lexists(destination),
            "Artifact staging must be a fresh directory below .tmp_tests")
    destination.parent.mkdir(parents=True, exist_ok=True)
    require_no_links(destination, WORK)
    destination.mkdir()
    try:
        for name in sorted(artifacts):
            source_file = Path(folder) / name
            require(source_file.is_file() and not is_link(source_file),
                    f"Accepted artifact is missing or a link: {name}")
            shutil.copy2(source_file, destination / name)
        verify_accepted(folder, report_path, staging=destination)
    except BaseException:
        remove_owned_tree(destination, WORK)
        raise
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=(
        "build-bundle", "build-desktop", "build-release", "acceptance",
        "smoke-bundle", "smoke-desktop", "smoke-release", "smoke-release-basic",
        "smoke-python", "verify-acceptance", "stage-acceptance"))
    parser.add_argument("--folder", type=Path)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--staging", type=Path)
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
            acceptance(args.output_root)
        case "smoke-bundle":
            smoke_folder(BUNDLE)
        case "smoke-desktop":
            smoke_folder(DESKTOP, desktop=True)
        case "smoke-release" | "smoke-release-basic":
            need_windows()
            app_version = version_info()
            folder = release_folder(app_version)
            verify_release(folder, app_version)
            if args.action == "smoke-release":
                # The static metadata/entry-points gate is formal-acceptance
                # verification; daily CI keeps its original smoke scope.
                check_distribution_metadata(folder, app_version)
            with tempfile.TemporaryDirectory(prefix="Release 驗證 ", dir=WORK) as path:
                work = Path(path)
                if args.action == "smoke-release":
                    install_distributions(folder, work)
                extract_smoke(folder / f"wavegen-tool-{app_version}-windows-x64.zip",
                              app_version, work,
                              basic=args.action == "smoke-release-basic")
        case "smoke-python":
            require_no_links(WORK, ROOT)
            WORK.mkdir(exist_ok=True)
            with tempfile.TemporaryDirectory(prefix="Python 安裝 ", dir=WORK) as path:
                work = Path(path)
                distributions = work / "packages"
                build_distributions(distributions)
                install_distributions(distributions, work)
        case "verify-acceptance":
            require(args.folder is not None and args.report is not None,
                    "Verification requires the exact release folder and report")
            verify_accepted(args.folder, args.report, staging=args.staging)
        case "stage-acceptance":
            require(args.folder is not None and args.report is not None
                    and args.staging is not None,
                    "Staging requires the release folder, report and staging directory")
            stage_accepted(args.folder, args.report, args.staging)


if __name__ == "__main__":
    main()
