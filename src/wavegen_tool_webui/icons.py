"""Locate application icons in the source checkout or installed package."""
from pathlib import Path


def icon_path(name: str) -> Path:
    package = Path(__file__).resolve().parent
    root = package.parent.parent
    if package.parent.name == "src" and (root / "pyproject.toml").is_file():
        return root / "desktop" / "assets" / name
    return package / "static" / name
