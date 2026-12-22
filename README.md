[繁體中文](README.zh-TW.md)

# Wavegen Tool

Wavegen Tool is a safety-focused Python toolkit for identifying and controlling
explicitly selected waveform generators through VISA. One distribution provides
a reusable Core package, a Direct CLI, and a local Worker control plane. The
[local WebUI](docs/webui/README.md) is available through the optional
`webui` extra.

**Live safety:** Core checks the detected instrument identity, selected resource,
backend, model support, channel, and requested operation. Live use is fail-closed.

- Configuration leaves the selected output off; enabling output always requires an explicit command.
- Normal instrument control does not reset the instrument or automatically select a VISA resource.
- The explicitly initiated Real Live Full validation suite is a separate, bounded reset exception described below.

## Features

- Exact Keysight/Agilent model identification and registered capabilities
- Hardware-free dry-run SCPI planning and a stateful in-memory simulator
- Static sine, square, ramp, triangle, pulse, DC, noise, and PRBS waveforms
- Supported AM, FM, PM, FSK, BPSK, PWM, and Sum configurations
- Counted Burst, Gated Burst, linear/logarithmic frequency sweeps, and List Sweep
- [Basic Workflows](docs/cli/README.md#basic-workflows) for timed output,
  amplitude ramps, output cycles, waveform sequences, frequency steps, and presets
- Named arbitrary-waveform CSV upload, playback, native sequences, and
  selected-channel volatile memory management
- Selected-channel status, output configuration, output control, and bounded
  error-queue reads
- Explicit USB or TCPIP/LAN Product Live access through admitted VISA backends
- Human-readable and JSON Direct CLI output; loopback-only Worker lifecycle
  and instrument commands
- Local browser channel controls, command workbench, status, explicit output and
  trigger controls, finite workflows and software sequences, and session-local results through the optional WebUI

See the [CLI guide](docs/cli/README.md) for exact commands, parameters, safety
rules, and practical examples.

### Supported Models

| Model | Channels | Dry-run | Simulator | Product Live |
| --- | ---: | ---: | ---: | ---: |
| Keysight/Agilent 33510B | 2 | Yes | Yes | Yes |
| Keysight/Agilent 33512B | 2 | Yes | Yes | Yes |
| Keysight/Agilent 33521B | 1 | Yes | Yes | Yes |

All three models support Product Live within their instrument capabilities:
the 33510B has no Arbitrary support, and the single-channel 33521B has no
dual-channel operations. The 33512B supports Product Live through the
`system` backend only; `@py` is not supported for that model. See the
[supported-models matrix](docs/core/supported-models.md) for the authoritative
model, transport, backend, and feature boundaries.

## Project Structure

```text
desktop/               Electron shell and owned Host integration
src/
  wavegen_tool_core/   Identity, capabilities, validation, SCPI, VISA, safety
  wavegen_tool_cli/    Direct CLI and local Worker
  wavegen_tool_webui/  Local WebUI adapter and static assets
docs/
  core/                Core and model support documentation
  cli/                 CLI and Worker usage
  contracts/           CLI JSON/JSONL and Worker/orchestrator contracts
  architecture/        Monorepo layout
  webui/               WebUI and Desktop guides
  help/                Offline Help sources
scripts/               Optional validation, Help and packaging tools
tests/                 Hardware-free Core, CLI, Worker, and script tests
```

Core does not import CLI or WebUI. Adapters use Core for instrument commands,
model-specific decisions, capabilities, and safety checks. The installed
product works independently of the optional validation tools in `scripts/`
and external measurement equipment.

## Key Dependencies

| Component | Purpose |
| --- | --- |
| Python 3.10+ | Runs the application and contributor commands |
| PyVISA (`pyvisa`) | Required Python dependency for VISA communication |
| System VISA runtime (e.g., Keysight IO Libraries Suite) | Required for the documented default live path (`--backend system`); not bundled |
| PyVISA-py (`pyvisa-py`), `psutil`, and `zeroconf` | Required Python dependencies. PyVISA-py serves `--backend @py` over TCPIP/LAN; `psutil` and `zeroconf` support network discovery |
| `uv` | Manages the locked environment in the documented contributor workflow |
| pytest, Ruff, and build | Available through the project's development dependencies |
| FastAPI, Pydantic, and Uvicorn | Included in the optional `webui` extra |

The root [pyproject.toml](pyproject.toml) is the sole distribution and console
entry-point definition.

## Install

From the repository root, install the locked contributor environment:

```powershell
uv sync --all-extras --locked --link-mode=copy
uv run wavegen-tool --help
```

The locked environment includes `pyvisa-py`, `psutil`, and `zeroconf`, the
required dependencies for the `@py` backend and network discovery; no
separate installation is required.

### VISA backends

| Backend | USB Product Live | TCPIP/LAN Product Live |
| --- | --- | --- |
| `system` (default) | Yes | Yes |
| `@py` | No | Yes, except 33512B |
| `@bt` | No | No |

The default `--backend system` explicitly selects IVI (`@ivi`); `--backend @py`
explicitly selects PyVISA-py. A failed backend load does not trigger a fallback.
`PYVISA_LIBRARY` cannot override Wavegen's selected wrapper or library path.
Installing a backend does not expand Product Live scope.

See [CLI installation and safety](docs/cli/README.md#installation-and-invocation).

## Quick Start

Open the offline User Guide:

```powershell
uv run wavegen-tool user-guide --lang en
uv run wavegen-tool user-guide --lang zh-TW
```

For an installed Python CLI, use `wavegen-tool user-guide --lang en`.
In the extracted Windows bundle, use `.\wavegen-tool.exe user-guide --lang en`.

Inspect a registered profile without touching hardware:

```powershell
uv run wavegen-tool capabilities --model keysight-33521b --json
```

Preview a sine configuration without any VISA I/O:

```powershell
uv run wavegen-tool configure-sine `
  --dry-run `
  --model keysight-33521b `
  --frequency-hz 1000 `
  --amplitude-vpp 0.1
```

Run the same configuration in the in-memory simulator:

```powershell
uv run wavegen-tool configure-sine `
  --simulate `
  --model keysight-33521b `
  --frequency-hz 1000 `
  --amplitude-vpp 0.1
```

With a VISA runtime installed, explicitly list backend-reported resources
without opening instrument sessions:

```powershell
uv run wavegen-tool list-resources --backend system
```

The optional `--live-only` discovery mode **does** open eligible resources and
query `*IDN?`. Neither listing nor a responding IDN automatically grants
Product Live control. See [resource listing](docs/cli/README.md#visa-resource-listing).

**Live operation and safety**

- Dry-run and simulation are hardware-free, not real-instrument validation.
- Direct CLI Live needs an operator-supplied `--resource` or the operator-set `WAVEGEN_TOOL_RESOURCE`.
- Worker Live and live validation scripts require explicit resource arguments.
- Signal configuration stays OFF until a separate `output --state on` command.

### WebUI Launcher

Start the local WebUI in your default browser from the repository root:

```powershell
uv run --locked --extra webui wavegen-tool-webui-launcher
```

The Launcher needs Tk, manages its own loopback Host (searching from port
8030 by default), verifies that Host before opening the browser, and keeps a
small control window. Closing the browser does not close the Launcher. See
the [WebUI / Desktop README](docs/webui/README.md) for lifecycle details.

### WebUI Server

Run the server directly, without Tk:

```powershell
uv run --locked --extra webui wavegen-tool-webui --port 8030
```

The direct server binds only to `127.0.0.1`, does not search for another port
when the selected port is occupied, and is managed by the operator; the
Launcher does not adopt it.

### Desktop Development

After installing the Python environment, start the Electron Desktop from the
repository root:

```powershell
Set-Location .\desktop
npm ci
npm start
```

`npm ci` installs the Desktop dependencies from the lockfile and `npm start`
starts Electron, which uses the existing WebUI with its own private Host; the
WebUI itself needs no separate npm frontend build. Desktop uses the project
`.venv` Python by default, or set `WAVEGEN_DESKTOP_PYTHON` to another
interpreter with this checkout and the `webui` extra installed. Append
`-- --port 8031` to `npm start` for a fixed port. Return to the repository
root before running later root-level commands. Desktop development uses the
project's Node.js 22.x, at least 22.12, environment baseline.

| Interface | Python | Node.js / npm | Other requirements |
| --- | --- | --- | --- |
| CLI from source | Required | Not required | CLI dependencies |
| WebUI Server | Required | Not required | `webui` extra |
| WebUI Launcher | Required | Not required | `webui` extra, Tk |
| Desktop from source | Required | Required | WebUI environment and Electron |
| Windows Desktop release | Not installed separately | Not installed separately | Fully extracted ZIP |

Python 3.10 or later runs the project; the 64-bit Python 3.13 with Tcl/Tk
requirement below applies to Windows release builds, not to general use.
Live VISA backends follow the backend table above.

### Windows Desktop

On [GitHub Releases](https://github.com/tom758258/wavegen-tool/releases),
choose a release and download `wavegen-tool-<version>-windows-x64.zip` from
**Assets**. Use `checksums.txt` from the same release to verify the ZIP's SHA-256.

Extract the whole Windows x64 ZIP to one folder and open **Wavegen Tool.exe**.
Windows needs neither Python nor Node.js to run the extracted application.
See the [WebUI / Desktop README](docs/webui/README.md#windows-desktop) for the
included applications, port configuration, and session behavior, and the
[WebUI / Desktop User Guide](docs/webui/USER_GUIDE.md) for operation.

## Build

Build the existing Python wheel and source distribution (not a standalone
Windows executable or Desktop application):

```powershell
uv run python -m build
```

Artifacts are written to `dist/`. This uses the root `pyproject.toml` and its
`setuptools` build backend; no separate component packages are defined.

### Versioned Windows release

On Windows x64, install 64-bit Python 3.13 with Tcl/Tk, Node.js 22.12 or later
in the 22 series, and uv. From the repository root,
`uv sync --python 3.13 --all-extras --locked --link-mode=copy` and
`npm --prefix desktop ci` prepare the release environment. Starting the
Desktop from source for development is covered in
[Desktop Development](#desktop-development) above.

| Command from the repository root | Output |
| --- | --- |
| `./scripts/build_windows_bundle.ps1` | `dist/wavegen-tool/` with the three Python executables and one shared `_internal` |
| `./scripts/build_desktop.ps1` | `dist/desktop/win-unpacked/` with Electron and the shared Windows bundle |
| `./scripts/build_release.ps1` | `release/<version>/` with the Windows x64 ZIP, wheel, source distribution, and `checksums.txt` |
| `./scripts/release-acceptance.ps1` | `.tmp_tests/release_acceptance/run-*/` with `release/<version>/`, `report.json` and `summary.md` |

Use a fresh `release/<version>/` for each release build. The release ZIP extracts to
`wavegen-tool-<version>/`. Formal acceptance always runs the complete
hardware-free test suite in that run and builds once from a source snapshot
bound to the checked clean HEAD; prerequisites, the acceptance process,
reports, the on-demand Build Windows workflow, and Draft conditions are in
[Testing Guidelines](docs/testing-guidelines.md#release-acceptance).

## Test

Run the hardware-free repository tests and source lint checks:

```powershell
uv run python -m pytest -q -rs -p no:cacheprovider --basetemp .tmp_tests/readme-pytest
uv run python -m ruff check src tests
```

The `frontend_node` tests require Node.js and are skipped when Node.js is
unavailable, so a run without Node.js does not exercise them. The focused
checks to choose for a change are described in the
[testing guidelines](docs/testing-guidelines.md). Windows contributors can
also perform a hardware-free CLI preflight:

```powershell
.\scripts\preflight-cli.ps1 -Target all
```

The separately initiated Real Live Full suite is **not** a default test; real
hardware validation requires an explicit operator resource and the procedures
in [Contributing Guide](docs/CONTRIBUTING.md#real-instrument-validation-workflow).
Before publishing a release, complete the native Windows review and the formal
release acceptance described in
[Testing Guidelines](docs/testing-guidelines.md#release-acceptance); the
**Build Windows** GitHub Actions workflow runs on demand.

## Documentation

- [Changelog](CHANGELOG.md)
- [Core README](docs/core/README.md)
- [Core Integration](docs/core/integration.md)
- [Supported Models](docs/core/supported-models.md)
- [CLI User Guide](docs/cli/USER_GUIDE.md)
- [CLI README](docs/cli/README.md)
- [WebUI / Desktop README](docs/webui/README.md)
- [WebUI / Desktop User Guide](docs/webui/USER_GUIDE.md)
- [WebUI Change Rules](docs/webui/web-ui-change-rules.md)
- [Monorepo Layout](docs/architecture/monorepo-layout.md)
- [Public Contracts](docs/contracts/)
- [Wavegen CLI JSON / JSONL Contract](docs/contracts/wavegen-cli-jsonl-contract.md)
- [Wavegen Worker Contract](docs/contracts/wavegen-worker-contract.md)
- [Wavegen Orchestrator Workflows](docs/contracts/wavegen-orchestrator-workflows.md)
- [Wavegen WebUI API Contract](docs/contracts/wavegen-webui-api-contract.md)
- [Common CLI JSON / JSONL Contract](docs/contracts/common-cli-jsonl-contract.md)
- [Common Worker Protocol](docs/contracts/common-worker-protocol.md)
- [Common Orchestrator Workflows](docs/contracts/common-orchestrator-workflows.md)
- [Common Streaming Extension](docs/contracts/common-streaming-extension.md)
- [Help Maintenance](docs/help/README.md)
- [Testing Guidelines](docs/testing-guidelines.md)
- [Contributing Guide](docs/CONTRIBUTING.md)
- [Agent Instructions](AGENTS.md)

## Contributing

Start with the [Contributing Guide](docs/CONTRIBUTING.md). Ordinary changes use
focused, hardware-free checks. Changes involving real instruments require
separate opt-in validation and private evidence handling.

## License and Disclaimer

This project is licensed under the MIT License. See [LICENSE](LICENSE).
Third-party notices for bundled distributions are in
[THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt).

Application icon: The Wavegen Tool application icon was generated with OpenAI image generation in ChatGPT, then reviewed and selected by the project maintainer.

This project is independent and unofficial. It is not affiliated with,
endorsed by, or sponsored by supported instrument manufacturers or vendors.

All manufacturer names, product names, model names, and trademarks referenced
by Wavegen Tool remain the property of their respective owners.

Users are responsible for complying with applicable software, driver,
instrument, and documentation license terms from those vendors.

Hardware operation requires appropriate instrument and connected loads/DUT safety precautions and explicit authorization. Offline results do not prove physical hardware support.
