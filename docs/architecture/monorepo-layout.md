# Monorepo Layout

## Repository layout

```text
wavegen-tool/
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
  uv.lock                  Locked dependencies
```

## Distribution and ownership

| Item | Name / responsibility |
| --- | --- |
| Distribution | `wavegen-tool` |
| Core | `wavegen_tool_core` |
| CLI and Worker | `wavegen_tool_cli`, `wavegen-tool` |
| WebUI | `wavegen_tool_webui`, `wavegen-tool-webui` |
| Launcher | `wavegen-tool-webui-launcher` |
| Desktop | Electron owns a private loopback Host; Core owns instrument operations |

Core never imports CLI or WebUI. The adapters depend on Core, not each other. One root `pyproject.toml` owns the distribution; optional contributor scripts are not product dependencies.

## Documentation ownership

Root README covers install, build, testing and licensing. Component READMEs describe development; USER_GUIDE files describe normal operation. Contracts define integration interfaces; common contracts are shared verbatim with companion repositories. Help is generated from the canonical bilingual guides and supported-models documents. Keep private validation evidence and local planning outside tracked documentation.

See [AGENTS](../../AGENTS.md), [Testing Guidelines](../testing-guidelines.md) and [Help maintenance](../help/README.md).
