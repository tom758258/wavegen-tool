"""Release artifact checks shared by Wavegen release tooling."""

from __future__ import annotations

import hashlib
from importlib.metadata import Distribution
import ntpath
import re
import shutil
import stat
import zipfile
from pathlib import Path, PureWindowsPath


def release_names(version: str) -> tuple[str, str, str, str]:
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)+(?:[a-zA-Z0-9.+-]*)", version):
        raise ValueError("Invalid release version")
    return (
        f"wavegen-tool-{version}-windows-x64.zip",
        f"wavegen_tool-{version}-py3-none-any.whl",
        f"wavegen_tool-{version}.tar.gz",
        "checksums.txt",
    )


def installed_project_metadata(site_packages: Path, version: str) -> Path:
    """Select the installed dist-info, never a source tree's generated egg-info."""
    release_names(version)
    directory = site_packages / f"wavegen_tool-{version}.dist-info"
    if not directory.is_dir() or not (directory / "METADATA").is_file():
        raise RuntimeError("Installed Wavegen dist-info missing; synchronize the project .venv")
    metadata = Distribution.at(directory)
    if metadata.metadata["Name"] != "wavegen-tool" or metadata.version != version:
        raise RuntimeError("Installed Wavegen distribution metadata does not match the project")
    return directory


def sha256_file(path: Path) -> str:
    with path.open("rb") as stream:
        return _hash(stream)


def _hash(stream) -> str:
    digest = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(block)
    return digest.hexdigest()


def linked(path: Path) -> bool:
    try:
        info = path.lstat()
    except (FileNotFoundError, NotADirectoryError):
        return False
    # Windows exposes junctions through lstat even before Python 3.12.
    return (stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_reparse_tag", 0) == getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", -1))


def safe_output(path: Path, root: Path, *, allow_root=False) -> Path:
    """Reject linked ancestors and destinations outside the intended output root."""
    path = path.absolute()
    root = root.absolute()
    if (not path.is_relative_to(root) or not path.resolve().is_relative_to(root.resolve())
            or (path.resolve() == root.resolve() and not allow_root)
            or any(linked(p) for p in (path, *path.parents))):
        raise ValueError("Unsafe release output path")
    return path


def _exact_files(directory: Path, names: tuple[str, ...]) -> None:
    if any(linked(p) for p in (directory, *directory.parents)) or not directory.is_dir():
        raise ValueError("Expected a regular release directory")
    entries = list(directory.iterdir())
    if {entry.name for entry in entries} != set(names) or any(
        linked(entry) or not entry.is_file() or entry.stat().st_size == 0 for entry in entries
    ):
        raise ValueError("Release directory must contain exactly the expected regular files")


def write_checksums(directory: Path, version: str) -> dict[str, str]:
    names = release_names(version)
    _exact_files(directory, names[:-1])
    hashes = {name: sha256_file(directory / name) for name in names[:-1]}
    with (directory / names[-1]).open("x", encoding="utf-8", newline="\n") as stream:
        stream.writelines(f"{hashes[name]}  {name}\n" for name in sorted(hashes))
    return verify_assets(directory, version)


def verify_assets(
    directory: Path, version: str, *, accepted_hashes: dict[str, str] | None = None
) -> dict[str, str]:
    names = release_names(version)
    _exact_files(directory, names)
    entries: dict[str, str] = {}
    for line in (directory / names[-1]).read_text(encoding="utf-8").splitlines():
        match = re.fullmatch(r"([0-9a-fA-F]{64})  (.+)", line)
        if not match or match[2] not in names[:-1] or match[2] in entries:
            raise ValueError("Malformed, duplicate, or unexpected checksum entry")
        entries[match[2]] = match[1].lower()
    actual = {name: sha256_file(directory / name) for name in names}
    if entries != {name: actual[name] for name in names[:-1]}:
        raise ValueError("Release SHA-256 mismatch")
    if accepted_hashes is not None and actual != accepted_hashes:
        raise ValueError("Release files differ from acceptance report")
    return actual


def _reserved_windows_name(part: str) -> bool:
    if hasattr(ntpath, "isreserved"):
        return ntpath.isreserved(part)
    return PureWindowsPath(part).is_reserved()


def _member_parts(name: str) -> tuple[str, ...]:
    parts = tuple(name.removesuffix("/").split("/"))
    for part in parts:
        if (
            not part
            or part in {".", ".."}
            or part[-1] in ". "
            or re.search(r'[<>:"\\|?*\x00-\x1f]', part)
            or _reserved_windows_name(part)
        ):
            raise ValueError(f"Unsafe ZIP member: {name!r}")
    return parts


def _tree_manifest(root: Path) -> tuple[dict[str, str], set[str]]:
    if linked(root) or not root.is_dir():
        raise ValueError("Expected a regular build directory")
    files: dict[str, str] = {}
    dirs: set[str] = set()
    for path in sorted(root.rglob("*")):
        name = path.relative_to(root).as_posix()
        _member_parts(name)
        if linked(path):
            raise ValueError(f"Linked build output: {name}")
        if path.is_dir():
            dirs.add(name)
        elif path.is_file():
            files[name] = sha256_file(path)
        else:
            raise ValueError(f"Unexpected build output: {name}")
    return files, dirs


def _zip_manifest(archive: zipfile.ZipFile, version: str | None):
    root = f"wavegen-tool-{version}" if version is not None else "wavegen-tool"
    files: dict[str, str] = {}
    dirs: set[str] = set()
    index: dict[str, tuple[str, bool]] = {}
    explicit: set[str] = set()
    members = []
    for member in archive.infolist():
        parts = _member_parts(member.orig_filename)
        if parts[0] != root:
            raise ValueError("ZIP must contain only the versioned root")
        mode = stat.S_IFMT(member.external_attr >> 16)
        directory = member.is_dir()
        if mode not in (0, stat.S_IFDIR if directory else stat.S_IFREG):
            raise ValueError("Unexpected ZIP member type")
        if len(parts) == 1 and not directory:
            raise ValueError("Versioned ZIP root must be a directory")
        full = "/".join(parts)
        if full.casefold() in explicit:
            raise ValueError("Duplicate ZIP member")
        explicit.add(full.casefold())
        for count in range(1, len(parts) + 1):
            name = "/".join(parts[:count])
            is_dir = count < len(parts) or directory
            value = (name, is_dir)
            if index.setdefault(name.casefold(), value) != value:
                raise ValueError("Conflicting ZIP member paths")
            if is_dir and count > 1:
                dirs.add("/".join(parts[1:count]))
        relative = "/".join(parts[1:])
        if not directory:
            with archive.open(member) as stream:
                files[relative] = _hash(stream)
        members.append((member, parts))
    return files, dirs, members


def create_windows_zip(source: Path, destination: Path, version: str | None) -> None:
    if version is not None:
        release_names(version)
    expected = _tree_manifest(source)
    root = f"wavegen-tool-{version}" if version is not None else "wavegen-tool"
    with zipfile.ZipFile(destination, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.write(source, root)
        for path in sorted(source.rglob("*")):
            archive.write(path, f"{root}/{path.relative_to(source).as_posix()}")
    with zipfile.ZipFile(destination) as archive:
        files, dirs, _ = _zip_manifest(archive, version)
    if (files, dirs) != expected:
        raise ValueError("ZIP differs from the built Desktop directory")


def extract_windows_zip(path: Path, destination: Path, version: str | None) -> Path:
    if version is not None:
        release_names(version)
    with zipfile.ZipFile(path) as archive:
        files, dirs, members = _zip_manifest(archive, version)
        if any(linked(p) for p in (destination, *destination.parents)):
            raise ValueError("Unsafe ZIP extraction destination")
        destination.mkdir(parents=False, exist_ok=True)
        if any(destination.iterdir()):
            raise ValueError("ZIP extraction requires a fresh regular directory")
        for member, parts in members:
            target = destination.joinpath(*parts)
            if member.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(member) as source, target.open("xb") as output:
                    shutil.copyfileobj(source, output)
    root = destination / (f"wavegen-tool-{version}" if version is not None else "wavegen-tool")
    if _tree_manifest(root) != (files, dirs):
        raise ValueError("Extracted files differ from ZIP contents")
    return root
