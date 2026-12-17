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
  selected-channel volatile memory management in dry-run and simulation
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
| Keysight/Agilent 33510B | 2 | Yes | Yes | No |
| Keysight/Agilent 33512B | 2 | Yes | Yes | Yes |
| Keysight/Agilent 33521B | 1 | Yes | Yes | Yes |

The 33510B is a registered hardware-free profile with a separate contributor
validation route; it is not Product Live.

Product Live admission does not mean
that every command, backend, or transport combination has been independently
verified on hardware. The [supported-models matrix](docs/core/supported-models.md)
is authoritative for model, transport, backend, and feature boundaries.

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

- **Python 3.10+** for the application and contributor commands
- **PyVISA** (`pyvisa`), installed as a required Python dependency
- **System VISA runtime** (for example, Keysight IO Libraries Suite) for the
  documented default `--backend system` live path; it is not bundled
- **PyVISA-py** (`pyvisa-py`), **psutil**, and **zeroconf** are all required
  Python dependencies; `pyvisa-py` serves `--backend @py` TCPIP/LAN use, and
  `psutil` and `zeroconf` support network discovery
- **uv**, used by the documented contributor workflow; **pytest**, **Ruff**,
  and **build** are available through the project's development dependencies
- **FastAPI**, **Pydantic**, and **Uvicorn** are included in the `webui` extra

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
| `@py` | No | Yes |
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

### Windows Desktop

Extract the whole Windows x64 ZIP to one folder and open **Wavegen Tool.exe**.
Windows needs neither Python nor Node.js to run the extracted application.

#### Included applications

| Executable | Purpose |
| --- | --- |
| `Wavegen Tool.exe` | Desktop application |
| `wavegen-tool.exe` | Direct CLI |
| `wavegen-tool-webui-launcher.exe` | Launcher for opening the WebUI in your browser |
| `wavegen-tool-webui-host.exe` | Local WebUI Host |

Keep `wavegen-tool-webui-host.exe` and the shared `_internal` folder next to
the other executables. Each desktop or launcher session owns its local WebUI Host.

#### Port configuration

The desktop tries port 8030 first and may use an available port through 8129.
To select a fixed port, run the desktop from PowerShell with
`& './Wavegen Tool.exe' --port 8031`. The browser launcher also offers port
selection in its window.

#### Session and shutdown

- The Wavegen Tool menu lets you reopen the window, return to controls after an interrupted quit, or retry shutdown.
- If the display process closes unexpectedly on Windows, those actions are available from the Wavegen tray icon.
- Review any output warning before leaving an instrument unattended.
- If startup identity verification fails, retry safe shutdown and restart; returning to controls is not permitted for an unverified Host.

#### Live instrument access and Help

Dry-run and Sim work without an instrument. For live work, explicitly select
the hardware resource and follow the [WebUI user guide](docs/webui/USER_GUIDE.md).

System VISA requires a separately installed vendor runtime when that backend
is used. The bundled `@py` backend supports admitted TCPIP/LAN connections.
Product Live USB requires system VISA.

Help is available offline in English and Traditional Chinese.

## Build

Build the existing Python wheel and source distribution (not a standalone
Windows executable or Desktop application):

```powershell
uv run python -m build
```

Artifacts are written to `dist/`. This uses the root `pyproject.toml` and its
`setuptools` build backend; no separate component packages are defined.

### Versioned Windows release

#### Build prerequisites and source desktop

On Windows x64, install 64-bit Python 3.13 with Tcl/Tk, Node.js 22.12 or later
in the 22 series, and uv. From the repository root:

```powershell
uv sync --python 3.13 --all-extras --locked --link-mode=copy
npm --prefix desktop ci
npm --prefix desktop start
```

Source desktop resolves Python from `.venv`. Set `WAVEGEN_DESKTOP_PYTHON`
to the full path of another interpreter that has this checkout and the
`webui` extra installed. For a specific source port, use
`npm --prefix desktop start -- --port 8031`.

#### Build commands

| Command from the repository root | Output |
| --- | --- |
| `./scripts/build_windows_bundle.ps1` | `dist/wavegen-tool/` with the three Python executables and one shared `_internal` |
| `./scripts/build_desktop.ps1` | `dist/desktop/win-unpacked/` with Electron and the shared Windows bundle |
| `./scripts/build_release.ps1` | `release/<version>/` with the Windows x64 ZIP, wheel, source distribution, and `checksums.txt` |
| `./scripts/release-acceptance.ps1` | `.tmp_tests/release_acceptance/run-*/` with `release/<version>/`, `report.json` and `summary.md` |

Use a fresh `release/<version>/` for each release build. The release ZIP extracts to
`wavegen-tool-<version>/`.

#### Release acceptance prerequisites

- Use a complete, clean committed checkout, without sparse checkout, skip-worktree or assume-unchanged index flags.
- Run from the project `.venv` with 64-bit Python 3.13 including Tcl/Tk on Windows x64. The actual environment must match `uv.lock` (`uv sync --check --locked --all-extras`), and the versions in `pyproject.toml`, the installed distribution, the Desktop manifests and `uv.lock` must agree.
- Git, uv, npm, Windows PowerShell and PowerShell 7 are required. Node.js
  22.12 or later in the 22 series is the documented operating requirement.
  Python optimization must be disabled and `PYTHONPATH` unset or empty.
  External import paths are not allowed.

#### Formal acceptance

Every formal acceptance run executes the complete hardware-free test suite in
that run; results from earlier runs, caches or CI are never reused. There is
no test-mode selection. The fixed pytest command is:

```powershell
.\.venv\Scripts\python.exe -E -s -m pytest tests -q -rs -m "not hardware" `
  --strict-markers -p no:cacheprovider -p scripts._required_pytest `
  --basetemp <run>\pytest-no-hardware --junitxml <run>\release-pytest.xml
```

Only cases explicitly marked `hardware` may be deselected. Unexpected
deselection, skips, missing or zero cases, and failures block acceptance.
Desktop Node tests run after pytest. Optional `-OutputRoot` selects the
acceptance output directory below `.tmp_tests/`.

#### Acceptance process

1. Verify the clean committed HEAD, Windows x64 tools, the actual locked
   Python 3.13 environment and version agreement.
2. Run the fixed full no-hardware pytest once, then the Desktop Node tests.
3. Build once from a source snapshot bound to the checked HEAD, using the
   shared builders, `uv build` constraints and locked npm installation.
4. Verify the ZIP layout, runtime, licenses, wheel/sdist names, versions,
   distribution metadata and wheel entry points.
5. Install the wheel and source distribution in two separate clean
   environments and run the packaged runtime smoke, including
   `manifest --json`.
6. Test the extracted Windows executables from a path with spaces and
   non-ASCII characters.
7. Run the existing `-PlanOnly` validation with its built-in Preflight using
   the synthetic test resource, verifying `hardware_touched=false` and
   `visa_io_performed=false`. No instrument is connected.
8. Re-verify HEAD, the clean working tree, whitespace and the four original
   artifacts.

Any required stage failure returns a non-zero exit, marks later stages
`not_run`, and stops formal handover. Ordinary `bundle`, `desktop` and
`release` builds do not run the full tests and do not claim acceptance.

#### Reports and release artifacts

- `report.json` and `summary.md` record the commit, version, test results,
  each stage's status and duration, and the SHA-256 of the four original
  artifacts (Windows ZIP, wheel, source distribution and `checksums.txt`).
- Only artifacts from the same passed acceptance run are staged for upload.
  Staging copies are re-verified against the report hashes before upload,
  and the optional Draft path re-verifies the downloaded artifacts and
  report for the same commit. Wrong-commit, failed, missing or
  hash-mismatched artifacts are refused.
- Node TAP and stderr are retained locally in `release-node.txt` and
  `release-node.stderr.txt` even on test failure; raw test logs are not
  uploaded.
- Keep the notice and license files with the Windows program.
- Verify the SHA-256 hashes in `checksums.txt` against the delivered files.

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

### Real Live Full validation

The separately initiated Real Live Full suite is **not** a default test.

- As a specific validation exception, it performs a bounded `*RST` before each independent case, only after verifying all outputs OFF, then checks completion and the safe-off state.
- Normal CLI, Worker, dry-run, simulator, and preflight paths do not perform this reset.
- Real hardware validation requires an explicit operator resource and the procedures in [Contributing](docs/testing-guidelines.md#contributor-workflow).

### Native Windows review

Perform these checks on the same revision, with simulation or dry-run selected
and without a connected instrument.

**Visual checks**

1. Open the extracted Electron and browser launchers.
2. Check the window and taskbar icons at normal and higher display scaling.
3. Resize the window, switch themes and languages, and open both offline Help pages.

**Functional checks**

1. Run a Dry-run and a Sim operation.
2. Toggle simulated output on to exercise the quit warning, return to controls, then turn simulated output off and quit.
3. Confirm the owned Host port closes.
4. Try an occupied fixed port and verify that the app reports the startup failure.

### GitHub Actions: Build Windows

The **Build Windows** GitHub Actions workflow runs on demand.

| `build_mode` | Download contents |
| --- | --- |
| `bundle`, `desktop` | Download ZIP containing a ZIP whose root is `wavegen-tool/` |
| `release` (default), `release-acceptance` | Windows ZIP, wheel, source archive and `checksums.txt` directly, without a version directory |

Downloads are named `wavegen-tool-windows-<build_mode>-<short-sha>` and
retained for 30 days. Acceptance reports are uploaded separately with an
`-report` suffix.

**Draft release and publication**

The `create_draft` option defaults to off. Creating a draft requires:

- An explicit request on `main`.
- `release-acceptance` mode.
- A passing acceptance report for the same commit and artifact hashes.
- Remote `main` still at the accepted commit; if `main` has advanced, the
  draft is refused.
- No existing release or tag for the version; the draft tag is named
  `v<version>`, and an existing `v<version>` release or tag is refused
  rather than overwritten.

Complete the native Windows review before publishing, which remains a separate action.

## Documentation

Core:

- [Core overview](docs/core/README.md)
- [Supported models](docs/core/supported-models.md)

CLI:

- [CLI guide and examples](docs/cli/README.md)
- [CLI User Guide](docs/cli/USER_GUIDE.md)

WebUI / Desktop:

- [WebUI / Desktop README](docs/webui/README.md)
- [WebUI / Desktop User Guide](docs/webui/USER_GUIDE.md)
- [Web UI change rules](docs/webui/web-ui-change-rules.md)

Contracts:

- [Wavegen CLI JSON / JSONL contract](docs/contracts/wavegen-cli-jsonl-contract.md)
- [Wavegen Worker contract](docs/contracts/wavegen-worker-contract.md)
- [Wavegen orchestrator workflows](docs/contracts/wavegen-orchestrator-workflows.md)
- [Wavegen WebUI API contract](docs/contracts/wavegen-webui-api-contract.md)
- [Common CLI JSONL contract](docs/contracts/common-cli-jsonl-contract.md)
- [Common Worker protocol](docs/contracts/common-worker-protocol.md)
- [Common orchestrator workflows](docs/contracts/common-orchestrator-workflows.md)
- [Common streaming extension](docs/contracts/common-streaming-extension.md)

Other:

- [Monorepo layout](docs/architecture/monorepo-layout.md)
- [Testing guidelines](docs/testing-guidelines.md)
- [Help maintenance](docs/help/README.md)
- [Agent instructions](AGENTS.md)
- [Changelog](CHANGELOG.md)

## Contributing

Start with [Testing Guidelines](docs/testing-guidelines.md#contributor-workflow). Ordinary changes use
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
