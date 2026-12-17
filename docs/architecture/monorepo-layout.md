# Monorepo Layout

## Repository layout

```text
wavegen-tool/
  .github/workflows/       Daily CI and Windows build workflows
  desktop/                 Electron shell and owned Host integration
  docs/                    Public documentation and contracts
  scripts/                 Optional validation, Help and packaging tools
  src/wavegen_tool_core/    Identity, capabilities, VISA, SCPI and safety
  src/wavegen_tool_cli/     Direct CLI, local Worker and lifecycle clients
  src/wavegen_tool_webui/   Loopback HTTP adapter, Launcher and static assets
  tests/architecture/      Import boundary checks
  tests/core/              Core and simulator tests
  tests/cli/               CLI, Worker and validation tests
  tests/webui/             HTTP, frontend and Launcher tests
  tests/packaging/         Packaging acceptance tests
  pyproject.toml           Single distribution and entry points
  setup.py                 Copies desktop icons into Python builds
  MANIFEST.in              Includes desktop icons in the source distribution
  uv.lock                  Locked dependencies
```

## Distribution and ownership

The single distribution is `wavegen-tool`.

| Item | Package | Entry point |
| --- | --- | --- |
| Core | `wavegen_tool_core` | — |
| CLI and Worker | `wavegen_tool_cli` | `wavegen-tool` console script |
| WebUI | `wavegen_tool_webui` | `wavegen-tool-webui` console script |
| Launcher | `wavegen_tool_webui` | `wavegen-tool-webui-launcher` console script |
| WebUI Host | `wavegen_tool_webui` | `wavegen-tool-webui-host.exe` packaged executable, not a console script |
| Desktop | `desktop/` (Electron) | `Wavegen Tool.exe`; Electron owns a private loopback Host |

- Core never imports CLI or WebUI.
- The adapters depend on Core, not each other.
- Core owns instrument operations.
- One root `pyproject.toml` owns the distribution.
- Optional contributor scripts are not product dependencies.

## Documentation ownership

- Root README covers install, build, testing and licensing.
- Component READMEs describe development; USER_GUIDE files describe normal
  operation.
- Contracts define integration interfaces; common contracts are shared
  verbatim with companion repositories.
- Help is generated from the canonical bilingual guides and supported-models
  documents.
- Keep private validation evidence and local planning outside tracked
  documentation.

See [AGENTS](../../AGENTS.md), [Testing Guidelines](../testing-guidelines.md)
and [Help maintenance](../help/README.md).
