"""Generated Help matches its editable bilingual sources and local assets."""
from pathlib import Path
import re
import subprocess
import sys


def test_offline_help_bundle_matches_sources(tmp_path):
    root = Path(__file__).resolve().parents[2]
    generator = root / "scripts/generate_help.py"
    subprocess.run([sys.executable, str(generator), "--output-dir", str(tmp_path)],
                   check=True, cwd=root)
    subprocess.run([sys.executable, str(generator), "--check"], check=True, cwd=root)
    for surface, runtime in (
        ("cli", "src/wavegen_tool_cli/help"),
        ("webui", "src/wavegen_tool_webui/static/help"),
    ):
        expected = {
            f"{surface}.html", f"{surface}.zh-TW.html",
            "supported-models.html", "supported-models.zh-TW.html", "help.css", "help.js",
        }
        actual = root / runtime
        assert {file.name for file in (tmp_path / surface).iterdir()} == expected
        assert {file.name for file in actual.iterdir()} == expected
        for name in expected:
            assert (actual / name).read_text(encoding="utf-8") == (
                tmp_path / surface / name
            ).read_text(encoding="utf-8")
        for name in expected - {"help.css", "help.js"}:
            html = (actual / name).read_text(encoding="utf-8")
            lang = "zh-TW" if ".zh-TW." in name else "en"
            assert f'<html lang="{lang}"' in html
            assert 'href="help.css"' in html and 'src="help.js"' in html
            assert "<script>" not in html
            assert 'href="#' in html and '<h2 id="' in html
            for target in re.findall(r'href="([^"#?]+\.html)(?:[?#][^"]*)?"', html):
                if not target.startswith(("http://", "https://")):
                    assert (".zh-TW." in target) == (lang == "zh-TW"), (name, target)
            if name.startswith(("cli", "supported-models")):
                assert "<table>" in html
            if name.startswith("cli"):
                assert re.search(r"<pre><code[ >]", html)
            # Every local link and section anchor resolves within the bundle,
            # and generated heading IDs are unique per page.
            ids = re.findall(r'<h[1-6] id="([^"]+)"', html)
            assert len(ids) == len(set(ids)), name
            for href in re.findall(r'href="([^"]+)"', html):
                if href == "help.css" or href.startswith(("http://", "https://")):
                    continue
                target, _, fragment = href.partition("#")
                target_html = html if not target else (
                    actual / target).read_text(encoding="utf-8")
                if fragment:
                    assert f'id="{fragment}"' in target_html, (name, href)

def test_localized_document_navigation():
    root = Path(__file__).resolve().parents[2]
    pairs = [
        root / "README.md",
        *(root / "docs").rglob("README.zh-TW.md"),
        *(root / "docs").rglob("USER_GUIDE.zh-TW.md"),
        root / "docs/core/supported-models.md",
    ]
    english = {path.with_name(path.name.replace(".zh-TW.", ".")) for path in pairs}
    localized = {
        path: path.with_name(path.stem + ".zh-TW.md") for path in english
    }
    all_pages = english | set(localized.values())
    for path in all_pages:
        assert path.is_file(), path
        links = re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf-8"))
        targets = {
            (path.parent / link.split("#", 1)[0]).resolve()
            for link in links
            if not link.startswith(("#", "http://", "https://"))
        }
        is_zh = ".zh-TW." in path.name
        opposite = english if is_zh else set(localized.values())
        if path.parent == root:
            sibling = root / ("README.md" if is_zh else "README.zh-TW.md")
            assert sibling in targets
            opposite = opposite - {sibling}
        assert not (targets & opposite), (path, targets & opposite)
