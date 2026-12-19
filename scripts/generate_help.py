"""Generate bilingual offline Help from the canonical guides and model matrix."""
from __future__ import annotations

import argparse
import html
from html.parser import HTMLParser
from pathlib import Path
import posixpath
import re

import markdown
from markdown.extensions.toc import TocExtension, slugify_unicode

ROOT = Path(__file__).resolve().parents[1]
REPO_URL = "https://github.com/tom758258/wavegen-tool/blob/main/"
HELP = "docs/help/"
RUNTIMES = {
    "cli": "src/wavegen_tool_cli/help",
    "webui": "src/wavegen_tool_webui/static/help",
}
HEADING = re.compile(r'<h([1-6]) id="([^"]+)">(.*?)</h\1>', re.DOTALL)
# Python-Markdown emits links as <a href="..."> or with a title attribute;
# the title value is already attribute-escaped and is preserved verbatim.
LINK = re.compile(r'<a href="([^"]+)"( title="[^"]*")?>')
# Raw HTML in a source is rejected (fail closed) except an explicit anchor
# in exactly this form. Python-Markdown stashes raw HTML separately from
# the tags it generates, so code spans/fences and comparisons are not
# mistaken for raw HTML; its generated fenced-code blocks and character
# references also pass through that stash and are allowed as-is.
ANCHOR = re.compile(r'<a id="([^\s"\'<>=/]+)"></a>\n?')
ANCHOR_OPEN = re.compile(r'<a id="([^\s"\'<>=/]+)">')
FENCED_CODE = re.compile(
    r'<pre><code(?: class="language-[^"<]*")?>[^<]*</code></pre>\n?', re.DOTALL
)
ENTITY = re.compile(r"&(?:#\d+|#[xX][0-9a-fA-F]+|[a-zA-Z][a-zA-Z0-9]+);")


def esc(value: str) -> str:
    return html.escape(value, quote=True)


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

    def link(href: str) -> str:
        href = html.unescape(href)
        if any(character.isspace() for character in href):
            raise ValueError(f"Unsupported Help link: {href}")
        if href.startswith("#") or href.startswith(("https://", "http://")):
            return href
        if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:|^/", href):
            raise ValueError(f"Unsupported Help link: {href}")
        name, sep, fragment = href.partition("#")
        resolved = posixpath.normpath(posixpath.join(posixpath.dirname(path), name))
        if resolved == ".." or resolved.startswith("../"):
            raise ValueError(f"Help link escapes repository: {href}")
        # Bundled pages stay offline in the same language; other repository
        # documents become optional online references.
        return targets.get(resolved, REPO_URL + resolved) + (sep + fragment if sep else "")

    converter = markdown.Markdown(
        extensions=[
            "fenced_code",
            "tables",
            "sane_lists",
            TocExtension(slugify=slugify_unicode),
        ]
    )
    body = converter.convert(source)
    # Reject raw HTML from the source; only explicit anchors are allowed.
    # The offline bundle carries no image resources, so Markdown images
    # (which would reference missing or remote files) are rejected too.
    explicit_ids: list[str] = []
    anchor_opens = anchor_closes = 0
    for raw in converter.htmlStash.rawHtmlBlocks:
        if ENTITY.fullmatch(raw) or FENCED_CODE.fullmatch(raw):
            continue
        if match := ANCHOR.fullmatch(raw):
            # Register the ID unescaped, the same normalization heading IDs
            # and parsed link fragments get, so entity spellings such as
            # id="a&amp;b" match a #a&b fragment and duplicate detection
            # compares normalized values.
            explicit_ids.append(html.unescape(match[1]))
            anchor_opens += 1
            anchor_closes += 1
        elif match := ANCHOR_OPEN.fullmatch(raw):
            explicit_ids.append(html.unescape(match[1]))
            anchor_opens += 1
        elif raw == "</a>":
            anchor_closes += 1
        else:
            raise ValueError(
                f'Unsupported raw HTML in Help source {path}: {raw.strip()[:80]}'
                ' (only explicit <a id="..."></a> anchors are allowed)'
            )
    if anchor_opens != anchor_closes:
        raise ValueError(f"Unbalanced explicit anchor in Help source {path}")
    if "<img" in body:
        raise ValueError(
            f"Unsupported image in Help source {path}:"
            " the offline Help bundle contains no image resources"
        )
    body = LINK.sub(
        lambda match: f'<a href="{esc(link(match[1]))}"{match[2] or ""}>', body
    )

    # Navigation and anchor validation use the IDs Python-Markdown generated.
    ids: set[str] = set()
    headings: list[tuple[str, str, int]] = []
    title = ""
    for level, anchor, label_html in HEADING.findall(body):
        anchor = html.unescape(anchor)
        label = html.unescape(re.sub(r"<[^>]+>", "", label_html)).strip()
        ids.add(anchor)
        if level == "1":
            if title:
                raise ValueError(f"Multiple H1 titles: {path}")
            title = label
        elif level in {"2", "3"}:
            headings.append((anchor, label, int(level)))
    if not title or not headings:
        raise ValueError(f"Help requires title and sections: {path}")
    for anchor in explicit_ids:
        if anchor in ids:
            raise ValueError(f"Duplicate Help anchor: {path} -> {anchor}")
        ids.add(anchor)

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
        intro = "<p>" + ("其他儲存庫文件連結為選用的線上參考；本頁可離線閱讀。" if zh else "Additional repository links are optional online references; this page can be read offline.") + "</p>"
        body = intro + "\n" + body
    values = {
        "lang": "zh-TW" if zh else "en",
        "title": esc(title),
        "contents": "章節導覽" if zh else "Contents",
        "navigation": "\n".join(nav),
        "content": body,
    }
    return re.sub(r"\{\{(lang|title|contents|navigation|content)\}\}", lambda m: values[m[1]], template), ids


def _hrefs(content: str) -> list[str]:
    """Collect href attribute values with a parser, so link titles and
    code samples mentioning href="..." are not mistaken for links."""

    class Collector(HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self.hrefs: list[str] = []

        def handle_starttag(self, tag, attrs):
            self.hrefs.extend(value for name, value in attrs if name == "href" and value)

    collector = Collector()
    collector.feed(content)
    return collector.hrefs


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
        for href in _hrefs(content):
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
