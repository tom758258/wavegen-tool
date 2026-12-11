"""Generated Help matches its editable bilingual sources and local assets."""
from pathlib import Path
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
            if name.startswith(("cli", "supported-models")):
                assert "<table>" in html
            if name.startswith("cli"):
                assert "<pre><code>" in html
