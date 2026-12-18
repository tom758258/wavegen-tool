# Help Maintenance

The bundled offline Help is generated from the canonical bilingual guides and
Supported Models documents. Do not edit generated HTML by hand.

## Canonical Sources

- [CLI User Guide](../cli/USER_GUIDE.md) and [CLI 使用指南](../cli/USER_GUIDE.zh-TW.md)
- [WebUI / Desktop User Guide](../webui/USER_GUIDE.md) and [WebUI / Desktop 使用指南](../webui/USER_GUIDE.zh-TW.md)
- [Supported Models](../core/supported-models.md) and [支援型號](../core/supported-models.zh-TW.md)

- Keep the Markdown operator-facing.
- The shared HTML template and CSS live here; the theme script is maintained in `src/wavegen_tool_webui/static/help/help.js` and copied to the CLI bundle.
- Generation uses Python-Markdown from the locked development environment
  (`uv sync --all-extras --locked`); it is a development-only dependency, and
  the shipped product reads the generated Help without it.

- The root README pair is the repository's language entry point. Do not add cross-language navigation to component READMEs or User Guides.
- WebUI and Desktop open Help in the current UI language; CLI uses `user-guide --lang en` or `--lang zh-TW` (default: `en`). Both language bundles remain available.
- Keep guide-to-Supported Models navigation and the return link in the same language.
- In Traditional Chinese guides, use the existing Chinese UI labels followed by their English counterparts where useful; leave literal commands, options and machine identifiers unchanged.

## Generate And Check

From the repository root:

```powershell
uv run python scripts/generate_help.py --write
uv run python scripts/generate_help.py --check
```

- Use `--output-dir .tmp_tests/generated_help` to inspect separate `cli/` and `webui/` bundles without changing tracked assets.
- Do not edit generated HTML or CSS by hand.
- The generator renders the sources with Python-Markdown (`fenced_code`,
  `tables`, `sane_lists` and `toc` with Unicode slugs); section navigation
  references the generated heading IDs.
- Required operator pages are bundled; links to other repository documents are optional online references.
- Runtime JavaScript and CSS are local; preserve CSP and theme preference.
- The Desktop shell only opens the four same-origin bundled Help pages in the system default browser, passing the current theme.
- External repository references are optional online links in that browser.

## Verification

Run `uv run python -m pytest tests/webui/test_help.py` and the affected CLI and Desktop tests from the root. Verify both language variants and Supported Models in the installed distribution. See [Testing Guidelines](../testing-guidelines.md).
