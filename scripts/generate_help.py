"""Generate the offline WebUI Help from its two canonical Markdown guides.

The guide format is deliberately small: headings, paragraphs, unordered lists
and inline code. No raw HTML or external Markdown renderer is used.
"""
from __future__ import annotations

import argparse
from html import escape
from pathlib import Path
import re
import shutil

ROOT = Path(__file__).resolve().parents[1]


def inline(text: str) -> str:
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", escape(text))


def render(source: str, template: str, language: str) -> str:
    content: list[str] = []
    links: list[str] = []
    title = ""
    for block in source.strip().split("\n\n"):
        if block.startswith("# "):
            if title:
                raise ValueError("Multiple guide titles")
            title = block[2:]
            content.append(f"<h1>{inline(title)}</h1>")
        elif block.startswith("## "):
            heading = block[3:]
            anchor = f"section-{len(links) + 1}"
            links.append(f'<li><a href="#{anchor}">{inline(heading)}</a></li>')
            content.append(f'<h2 id="{anchor}">{inline(heading)}</h2>')
        elif block.startswith("- "):
            lines = block.splitlines()
            if any(not line.startswith("- ") for line in lines):
                raise ValueError("Guide lists require one item per line")
            content.append("<ul>" + "".join(f"<li>{inline(line[2:])}</li>" for line in lines) + "</ul>")
        else:
            content.append(f"<p>{inline(' '.join(block.splitlines()))}</p>")
    if not title or not links:
        raise ValueError("Guide requires a title and sections")
    label = "目錄" if language == "zh-TW" else "Contents"
    values = {
        "lang": language, "title": escape(title), "toc_label": label,
        "toc_heading": label, "toc": "<ul>" + "".join(links) + "</ul>",
        "content": "\n    ".join(content),
    }
    for key, value in values.items():
        template = template.replace("{{" + key + "}}", value)
    return template


def generate(output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    template = (ROOT / "docs/help/template.html").read_text(encoding="utf-8")
    for suffix, language in (("", "en"), (".zh-TW", "zh-TW")):
        source = (ROOT / f"docs/webui/USER_GUIDE{suffix}.md").read_text(encoding="utf-8")
        html = render(source, template, language)
        (output / f"webui{suffix}.html").write_text(html, encoding="utf-8", newline="\n")
    for asset in ("help.css", "help.js"):
        shutil.copyfile(ROOT / "docs/help" / asset, output / asset)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / ".tmp_tests/generated_help")
    generate(parser.parse_args().output_dir)


if __name__ == "__main__":
    main()
