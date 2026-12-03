"""Generated Help must match its editable bilingual source and local assets."""
from pathlib import Path
import subprocess
import sys


def test_offline_help_bundle_matches_sources(tmp_path):
    root = Path(__file__).resolve().parents[2]
    subprocess.run(
        [sys.executable, str(root / "scripts/generate_help.py"), "--output-dir", str(tmp_path)],
        check=True, cwd=root,
    )
    actual = root / "src/wavegen_tool_webui/static/help"
    expected = {"webui.html", "webui.zh-TW.html", "help.css", "help.js"}
    assert {file.name for file in tmp_path.iterdir()} == expected
    assert {file.name for file in actual.iterdir()} == expected
    for name in expected:
        # Git on Windows may translate checked-in text line endings.
        assert (actual / name).read_text(encoding="utf-8") == (
            tmp_path / name
        ).read_text(encoding="utf-8")
    for page, lang in (("webui.html", "en"), ("webui.zh-TW.html", "zh-TW")):
        html = (actual / page).read_text(encoding="utf-8")
        assert f'<html lang="{lang}"' in html
        assert 'href="help.css"' in html and 'src="help.js"' in html
        assert "<script>" not in html and "https://" not in html
        assert 'href="#section-1"' in html and 'id="section-1"' in html
