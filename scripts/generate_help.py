"""Generate bilingual offline Help from the canonical guides and model matrix."""
from __future__ import annotations

import argparse
from pathlib import Path
import posixpath
import re

ROOT = Path(__file__).resolve().parents[1]
REPO_URL = "https://github.com/tom758258/wavegen-tool/blob/main/"
HELP = "docs/help/"
RUNTIMES = {
    "cli": "src/wavegen_tool_cli/help",
    "webui": "src/wavegen_tool_webui/static/help",
}
TOKEN = re.compile(r"\x60([^\x60\n]+)\x60|\[([^\]\n]+)\]\(([^)\n]+)\)|\*\*([^*\n]+)\*\*")
HEADING = re.compile(r"^(#{1,3}) (.+)$")
FENCE = re.compile(r"^\x60{3}[\w-]*$")
END_FENCE = "\x60" * 3


def esc(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def source_map(surface: str) -> dict[str, str]:
    return {
        f"docs/{surface}/USER_GUIDE.md": f"{surface}.html",
        f"docs/{surface}/USER_GUIDE.zh-TW.md": f"{surface}.zh-TW.html",
        "docs/core/supported-models.md": "supported-models.html",
        "docs/core/supported-models.zh-TW.md": "supported-models.zh-TW.html",
    }


def render(source: str, path: str, targets: dict[str, str], template: str) -> tuple[str, set[str]]:
    output = targets[path]
    zh = ".zh-TW." in output
    ids: set[str] = set()
    headings: list[tuple[str, str, int]] = []
    body: list[str] = []
    title = ""

    def link(href: str) -> str:
        if href.startswith("#") or href.startswith(("https://", "http://")):
            return href
        if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:|^/", href):
            raise ValueError(f"Unsupported Help link: {href}")
        name, sep, fragment = href.partition("#")
        resolved = posixpath.normpath(posixpath.join(posixpath.dirname(path), name))
        if resolved == ".." or resolved.startswith("../"):
            raise ValueError(f"Help link escapes repository: {href}")
        return targets.get(resolved, REPO_URL + resolved) + (sep + fragment if sep else "")

    def inline(value: str) -> str:
        parts = []
        offset = 0
        for match in TOKEN.finditer(value):
            parts.append(esc(value[offset:match.start()]))
            code, label, href, strong = match.groups()
            if code is not None:
                parts.append(f"<code>{esc(code)}</code>")
            elif label is not None:
                parts.append(f'<a href="{esc(link(href))}">{esc(label)}</a>')
            else:
                parts.append(f"<strong>{esc(strong)}</strong>")
            offset = match.end()
        parts.append(esc(value[offset:]))
        return "".join(parts)

    def cells(row: str) -> list[str]:
        return [cell.strip() for cell in row.strip()[1:-1].split("|")]

    def is_block(line: str) -> bool:
        return bool(HEADING.match(line) or FENCE.match(line) or line.startswith(("- ", "|")))

    lines = source.strip().splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if not line.strip():
            continue
        heading = HEADING.match(line)
        if heading:
            level = len(heading[1])
            label = heading[2]
            slug = re.sub(r"[^\w\s-]", "", label.lower()).strip()
            slug = re.sub(r"\s+", "-", slug) or "section"
            anchor = slug
            n = 1
            while anchor in ids:
                anchor = f"{slug}-{n}"
                n += 1
            ids.add(anchor)
            body.append(f'<h{level} id="{esc(anchor)}">{inline(label)}</h{level}>')
            if level == 1:
                if title:
                    raise ValueError(f"Multiple H1 titles: {path}")
                title = label
            else:
                headings.append((anchor, label, level))
        elif FENCE.match(line):
            code = []
            while i < len(lines) and lines[i] != END_FENCE:
                code.append(lines[i])
                i += 1
            if i == len(lines):
                raise ValueError(f"Unclosed code fence: {path}")
            i += 1
            body.append("<pre><code>" + esc("\n".join(code)) + "\n</code></pre>")
        elif line.startswith("|"):
            header = cells(line)
            if i >= len(lines) or not re.fullmatch(r"\|(?:\s*:?-+:?\s*\|)+", lines[i]):
                raise ValueError(f"Invalid table: {path}")
            i += 1
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                row = cells(lines[i])
                i += 1
                if len(row) != len(header):
                    raise ValueError(f"Table width: {path}")
                rows.append("<tr>" + "".join(f"<td>{inline(cell)}</td>" for cell in row) + "</tr>")
            head = "".join(f"<th>{inline(cell)}</th>" for cell in header)
            body.append("<table><thead><tr>" + head + "</tr></thead><tbody>" + "\n".join(rows) + "</tbody></table>")
        elif line.startswith("- "):
            items = [line[2:]]
            while i < len(lines) and lines[i].startswith("- "):
                items.append(lines[i][2:])
                i += 1
            body.append("<ul>" + "\n".join(f"<li>{inline(item)}</li>" for item in items) + "</ul>")
        else:
            para = [line]
            while i < len(lines) and lines[i].strip() and not is_block(lines[i]):
                para.append(lines[i])
                i += 1
            body.append("<p>" + inline(" ".join(para)) + "</p>")
    if not title or not headings:
        raise ValueError(f"Help requires title and sections: {path}")
    suffix = ".zh-TW" if zh else ""
    guide = next(name for name in targets.values() if name.startswith(("cli.", "webui.")) and name.endswith(suffix + ".html") and (".zh-TW." in name) == zh)
    model = f"supported-models{suffix}.html"
    other = model if output == guide else guide
    other_label = ("支援型號" if zh else "Supported Models") if output == guide else ("使用指南" if zh else "User Guide")
    nav = [f'      <a href="{other}">{other_label}</a>']
    for anchor, label, level in headings:
        cls = ' class="level-3"' if level == 3 else ""
        nav.append(f'      <a href="#{esc(anchor)}"{cls}>{esc(label)}</a>')
    if output == model:
        body.insert(0, "<p>" + ("其他儲存庫文件連結為選用的線上參考；本頁可離線閱讀。" if zh else "Additional repository links are optional online references; this page can be read offline.") + "</p>")
    values = {
        "lang": "zh-TW" if zh else "en",
        "title": esc(title),
        "contents": "章節導覽" if zh else "Contents",
        "navigation": "\n".join(nav),
        "content": "\n".join(body),
    }
    return re.sub(r"\{\{(lang|title|contents|navigation|content)\}\}", lambda m: values[m[1]], template), ids


def assets(surface: str) -> dict[str, str]:
    targets = source_map(surface)
    template = (ROOT / HELP / "template.html").read_text(encoding="utf-8")
    pages = {}
    anchors = {}
    for path, output in targets.items():
        pages[output], anchors[output] = render(
            (ROOT / path).read_text(encoding="utf-8"), path, targets, template
        )
    for page, content in pages.items():
        for href in re.findall(r'href="([^"]+)"', content):
            if href == "help.css" or href.startswith(("https://", "http://")):
                continue
            target, _, fragment = href.partition("#")
            target = target or page
            if target not in anchors or (fragment and fragment not in anchors[target]):
                raise ValueError(f"Broken Help link: {page} -> {href}")
    pages["help.css"] = (ROOT / HELP / "help.css").read_text(encoding="utf-8")
    pages["help.js"] = (ROOT / RUNTIMES["webui"] / "help.js").read_text(encoding="utf-8")
    return pages


def generate(output: Path, *, write: bool = False, check: bool = False) -> None:
    for surface, runtime in RUNTIMES.items():
        directory = ROOT / runtime if write or check else output / surface
        expected = assets(surface)
        if check:
            if {file.name for file in directory.iterdir() if file.is_file()} != set(expected):
                raise ValueError(f"Unexpected Help assets: {directory}")
            for name, content in expected.items():
                if (directory / name).read_text(encoding="utf-8") != content:
                    raise ValueError(f"Outdated Help: {directory / name}")
        else:
            directory.mkdir(parents=True, exist_ok=True)
            for name, content in expected.items():
                (directory / name).write_text(content, encoding="utf-8", newline="\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--output-dir", type=Path, default=ROOT / ".tmp_tests/generated_help")
    group.add_argument("--write", action="store_true", help="Refresh bundled assets.")
    group.add_argument("--check", action="store_true", help="Verify bundled assets.")
    args = parser.parse_args()
    generate(args.output_dir, write=args.write, check=args.check)


if __name__ == "__main__":
    main()
