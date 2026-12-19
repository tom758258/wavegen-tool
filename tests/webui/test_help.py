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


def _render(body, title="Title", path="docs/cli/USER_GUIDE.md"):
    """Render one synthetic guide page through the Help generator."""
    import importlib.util

    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location(
        "generate_help", root / "scripts/generate_help.py"
    )
    generator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(generator)
    template = (root / "docs/help/template.html").read_text(encoding="utf-8")
    source = f"# {title}\n\n## Section\n\n{body}\n"
    return generator.render(source, path, generator.source_map("cli"), template)


def test_titled_links_are_rewritten_with_title_preserved():
    import pytest

    cases = [
        # Double-quoted, single-quoted, and reference-style titles.
        ('[x](../core/supported-models.md "Models")',
         '<a href="supported-models.html" title="Models">x</a>'),
        ("[x](../core/supported-models.md 'Models')",
         '<a href="supported-models.html" title="Models">x</a>'),
        ('[x][ref]\n\n[ref]: ../core/supported-models.md "Models"',
         '<a href="supported-models.html" title="Models">x</a>'),
        # Fragment and non-bundled document (online reference) targets.
        ('[x](../core/supported-models.md#section "Models")',
         '<a href="supported-models.html#section" title="Models">x</a>'),
        ('[x](../core/README.md "Core")',
         '<a href="https://github.com/tom758258/wavegen-tool/blob/main/'
         'docs/core/README.md" title="Core">x</a>'),
        # External links keep href and title; title text stays escaped.
        ('[x](https://example.com "A & B")',
         '<a href="https://example.com" title="A &amp; B">x</a>'),
    ]
    for body, expected in cases:
        page, _ = _render(body)
        assert expected in page, body
    # Unsupported schemes and parenthesized titles (which Python-Markdown
    # leaves inside the href) fail closed instead of emitting bad links.
    for body in ('[x](javascript:alert(1) "T")',
                 '[x](../core/supported-models.md (Models))'):
        with pytest.raises(ValueError):
            _render(body)


def test_raw_html_is_rejected_except_explicit_anchors():
    import pytest

    rejected = [
        "<script>alert(1)</script>",
        "<style>body {}</style>",
        '<iframe src="https://example.com"></iframe>',
        '<form action="https://example.com"></form>',
        '<meta http-equiv="refresh" content="0;url=https://example.com">',
        '<link rel="stylesheet" href="https://example.com/x.css">',
        '<img src="x.png" onerror="alert(1)">',
        '<p onclick="alert(1)">x</p>',
        "<a href='../core/supported-models.md'>x</a>",
        "<a href=../core/supported-models.md>x</a>",
        '<A HREF="../core/supported-models.md">x</A>',
        '<a href = "../core/supported-models.md">x</a>',
        '<img srcset="x.png 1x">',
        '<video poster="x.png"></video>',
        '<object data="x.swf"></object>',
        '<p style="background:url(https://example.com/x.png)">x</p>',
        "<!-- comment -->",
        "<?php echo 1; ?>",
        # A marked section must not smuggle active markup past the check:
        # browsers read <![CDATA[> as a bogus comment, so what follows it
        # would become real markup in the offline page.
        "<![CDATA[>\n\n<script>alert(1)</script>",
        "<![CDATA[>\n\n<img src=x onerror=alert(1)>",
        '<![CDATA[> <a href="javascript:alert(1)">x</a>',
        "<div><p>unclosed",
        # Explicit-anchor variants outside the one allowed form.
        "<a id='custom'></a>",
        '<a id="custom" class="x"></a>',
        '<A ID="custom"></A>',
        '<a id = "custom"></a>',
        '<a name="custom"></a>',
        '<a id="custom">',
        "</a>",
        '<a id="section"></a>',  # duplicates the generated heading ID
    ]
    for body in rejected:
        with pytest.raises(ValueError):
            _render(body)
    # The one allowed form renders and registers its ID for link checks.
    page, ids = _render('<a id="custom-anchor"></a>\n\n[x](#custom-anchor)')
    assert '<a id="custom-anchor"></a>' in page
    assert "custom-anchor" in ids
    # Code samples and comparisons are text, not raw HTML.
    page, _ = _render("Use `<script>` when a < b and c > d.")
    assert "&lt;script&gt;" in page and "a &lt; b" in page
    page, _ = _render("```html\n<script>alert(1)</script>\n```")
    assert "&lt;script&gt;" in page
    # Fence languages containing +, #, or . generate normally.
    for language in ("c++", "c#", "f#", "python3.11"):
        page, _ = _render(f"```{language}\ncode\n```")
        assert f'class="language-{language}"' in page, language


def test_explicit_anchor_entities_are_normalized_like_fragments():
    import html

    import pytest

    # Anchor IDs and link fragments get the same unescaping, so every
    # entity spelling of an ID matches the same fragment however the
    # link itself is spelled.
    spellings = {
        "a&amp;b": "a&b",
        "a&lt;b": "a<b",
        "a&gt;b": "a>b",
        "a&quot;b": 'a"b',
        "a&#38;b": "a&b",
        "a&#x26;b": "a&b",
    }
    for spelling, normalized in spellings.items():
        page, ids = _render(f'<a id="{spelling}"></a>\n\n[x](#{spelling})')
        assert normalized in ids, spelling
        assert f'href="#{html.escape(normalized, quote=True)}"' in page, spelling
    # Cross-spelling and unencoded fragments resolve to the same anchor.
    for fragment in ("a&b", "a&#38;b", "a&#x26;b"):
        _, ids = _render(f'<a id="a&amp;b"></a>\n\n[x](#{fragment})')
        assert "a&b" in ids, fragment
    # A cross-page link to an entity anchor rewrites to the bundled page
    # with the normalized fragment the target page registers.
    page, _ = _render("[x](../core/supported-models.md#a&amp;b)")
    assert 'href="supported-models.html#a&amp;b"' in page
    _, target_ids = _render(
        '<a id="a&amp;b"></a>', path="docs/core/supported-models.md"
    )
    assert "a&b" in target_ids
    # Duplicates are detected after normalization, between two explicit
    # anchors and against a generated heading ID.
    for body in (
        '<a id="a&amp;b"></a>\n\n<a id="a&#38;b"></a>',
        '<a id="caf&#233;"></a>\n\n## Café',
    ):
        with pytest.raises(ValueError, match="Duplicate Help anchor"):
            _render(body)


def test_markdown_images_are_rejected():
    import pytest

    # The offline bundle contains no image resources, so local, remote,
    # data:, and titled images all fail instead of referencing files
    # that are not shipped.
    for body in ("![alt](pic.png)", "![alt](https://example.com/x.png)",
                 "![alt](data:image/png;base64,xx)", '![alt](pic.png "T")'):
        with pytest.raises(ValueError):
            _render(body)


def test_template_placeholders_in_title_are_not_substituted():
    page, _ = _render("Body.", title="{{navigation}}")
    assert "<title>{{navigation}}</title>" in page
    assert page.count('href="#section"') == 1
