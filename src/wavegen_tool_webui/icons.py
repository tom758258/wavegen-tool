"""Locate application icons in the source checkout or installed package."""
from pathlib import Path


def icon_path(name: str) -> Path:
    package = Path(__file__).resolve().parent
    installed = package / "static" / name
    if installed.is_file():
        return installed
    root = package.parent.parent
    if package.parent.name == "src" and (root / "pyproject.toml").is_file():
        return root / "desktop" / "assets" / name
    return installed
