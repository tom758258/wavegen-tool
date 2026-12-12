# Offline Help

The canonical sources are the bilingual CLI and WebUI / Desktop `USER_GUIDE` files and `docs/core/supported-models*.md`. Keep the Markdown operator-facing. The shared HTML template and CSS live here; the theme script is maintained in `src/wavegen_tool_webui/static/help/help.js` and copied to the CLI bundle. No additional dependencies are required.

## Generate and check

From the repository root:

```powershell
python scripts/generate_help.py --write
python scripts/generate_help.py --check
```

Use `--output-dir .tmp_tests/generated_help` to inspect separate `cli/` and `webui/` bundles without changing tracked assets. Do not edit generated HTML or CSS by hand. The generator supports headings, paragraphs, one-line list items, tables, fenced code, inline code, bold and links. Required operator pages are bundled; links to other repository documents are optional online references. Runtime JavaScript and CSS are local; preserve CSP and theme preference. The Desktop shell only opens the four same-origin bundled Help pages in the system default browser, passing the current theme. External repository references are optional online links in that browser.

## Verification

Run `python -m pytest tests/webui/test_help.py` and the affected CLI and Desktop tests from the root. Verify both language variants and Supported Models in the installed distribution. See [Testing Guidelines](../testing-guidelines.md).
