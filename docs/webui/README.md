# Wavegen Tool WebUI / Desktop

## Documentation Set

- [Project README](../../README.md) — installation, build and project overview.
- [Core README](../core/README.md) — Core ownership and public surface.
- [Supported Models](../core/supported-models.md) — exact model and backend scope.
- [WebUI / Desktop User Guide](USER_GUIDE.md) — operation and safety.

## Install And Start

The WebUI requires Python 3.10 or later, with Tk available for the Launcher.
From a checkout:

```sh
uv sync --locked --extra webui
uv run --locked --extra webui wavegen-tool-webui-launcher
```

For a pip installation, run `python -m pip install ".[webui]"` and use
`wavegen-tool-webui-launcher`. For direct server use without Tk, run
`wavegen-tool-webui --port 8030` (or `python -m wavegen_tool_webui.server`).
The direct server binds only to loopback (`127.0.0.1`) and is not managed by
the Launcher.

## Windows Desktop

Extract the whole Windows x64 ZIP to one folder and open **Wavegen Tool.exe**.
Windows needs neither Python nor Node.js to run the extracted application.
See the [project README](../../README.md#build) for build and acceptance.

### Included Applications

| Executable | Purpose |
| --- | --- |
| `Wavegen Tool.exe` | Desktop application |
| `wavegen-tool.exe` | Direct CLI |
| `wavegen-tool-webui-launcher.exe` | Launcher for opening the WebUI in your browser |
| `wavegen-tool-webui-host.exe` | Local WebUI Host |

Keep `wavegen-tool-webui-host.exe` and the shared `_internal` folder next to
the other executables. Each desktop or launcher session owns its local WebUI Host.

### Port Configuration

The desktop tries port 8030 first and may use an available port through 8129.
To select a fixed port, run the desktop from PowerShell with
`& './Wavegen Tool.exe' --port 8031`. The browser launcher also offers port
selection in its window.

### Session And Shutdown

- The Wavegen Tool menu lets you reopen the window, return to controls after an interrupted quit, or retry shutdown.
- If the display process closes unexpectedly on Windows, those actions are available from the Wavegen tray icon.
- Review any output warning before leaving an instrument unattended.
- If startup identity verification fails, retry safe shutdown and restart; returning to controls is not permitted for an unverified Host.

### Live Instrument Access And Help

Dry-run and Sim work without an instrument. For live work, explicitly select
the hardware resource and follow the [WebUI user guide](USER_GUIDE.md).

System VISA requires a separately installed vendor runtime when that backend
is used. The bundled `@py` backend supports admitted TCPIP/LAN connections.
Product Live USB requires system VISA.

Help is available offline in English and Traditional Chinese.

## Private Desktop Host and Lifecycle

- The Launcher starts its own loopback Host on port 8030 by default, opens the default browser after verifying that Host, and retains a small control window.
- Auto port tries at most 100 consecutive ports, never above 65535.
- An occupied fixed port is not reused.
- Exhausting the automatic candidates shows the attempted range and enables manual Port entry before Start is retried.
- Select the URL to reopen the same owned Host.
- Closing the browser does not close the Launcher.
- Quit waits for admitted work and cleanup, warns about unconfirmed outputs, and never forces a hardware call or automatically replays an action.
- A timeout or cleanup failure keeps the control window available; use Retry or the context menu (right-click or F10) to return to controls after work drains.
- Temporary-file cleanup can be retried.
- A known output-only cleanup failure retains the failed job and output warnings; it does not establish a session closure failure.
- An unconfirmed earlier Core session cleanup blocks normal closure because the completed session cannot safely be retried.
- A later successful job does not clear it.

## API and Maintenance

- The public HTTP/SSE surface is defined by the [WebUI API contract](../contracts/wavegen-webui-api-contract.md); the UI must not infer Host identity or private lifecycle state.
- Frontend assets live in `src/wavegen_tool_webui/static/`; the Electron shell lives in `desktop/`. See [Help maintenance](../help/README.md).

Offline Help is generated from the bilingual CLI and WebUI User Guides and Supported Models. After
editing a guide or the Help template/assets, regenerate the checked-in bundle
from the repository root:

```sh
python scripts/generate_help.py --write
```

The distribution includes the generated assets; generation uses
Python-Markdown from the locked development environment, and the shipped
product reads the generated Help without it. Help uses the current WebUI
language and theme.

## Adapter Integration and State Boundaries

For operating steps, workspaces and feature recipes, use the [User Guide](USER_GUIDE.md). Maintainers must follow the [WebUI Change Rules](web-ui-change-rules.md) and [WebUI HTTP contract](../contracts/wavegen-webui-api-contract.md).

- WebUI depends on Core, not CLI; do not duplicate SCPI, VISA, model or safety validation.
- State and readback:
  - Initial Live has no resource. Until model selection or identification, two disabled unknown channel placeholders are shown; confirmed models show applicable channels only.
  - Live Data is explicitly refreshed, not background monitoring; dual-channel topology is observed only in Simulate.
  - Settings are retained per context, channel, command and carrier.
  - Read settings copies only fresh compatible values; declining overwrite, failure or cancellation preserves drafts.
  - Latest Successful Result distinguishes observed readback and job results by source, time and validity.
  - Live results belong to current successful identification; older results remain only in bounded session history.
- Output setup and preview:
  - Output Setup uses five write-selection checkboxes; unchecked fields remain disabled.
  - Bounds are paired, enabling requires both, and changing load with bounds requires explicit limit state.
  - Waveform Setup sets load with voltage; Output Setup can change load alone.
  - Preview, zoom, pan, range and auto-fit are local theoretical display, never instrument commands; unknown readback is not replaced by draft values.
  - Fixed field units and engineering-unit result formatting follow existing conventions.
- Trigger and diagnostics:
  - Bus Trigger is explicit and instrument-wide, does not wait for playback, and edited trigger source is not confirmed state.
  - Its result is distinct from channel settings.
  - Diagnostics explicitly drains bounded error codes, not arbitrary raw instrument text.
- Dual-channel and Arbitrary:
  - Dual-channel and Arbitrary follow Core admission.
  - A confirmed Arbitrary channel shortcut opens playback.
  - Group ON requires confirmation and is not simultaneous switching; Group OFF needs no confirmation.
  - Phase Sync preserves programmed phases, not measured alignment.
  - The catalog reports names and free points, not total memory usage or downloaded samples.
- Workflows:
  - Workflow Review is an offline Core plan; Run holds one foreground job slot.
  - No automatic restore or topology release.
  - JSON loading never runs or authorizes a job, and CSV paths grant no filesystem access.
  - Progress is the latest Core checkpoint, not elapsed-time estimation; terminal results distinguish completion, cancellation, failure and per-channel attempted/confirmed OFF.
- Live writes retain identity, authorization, busy and Core safeguards; OFF retains safety checks. Unknown, stale or unconfirmed OFF is not safe-off.

## HTTP and SSE

The browser observes jobs through
[Server-Sent Events](../contracts/wavegen-webui-api-contract.md#server-sent-events).
A notification that a job finished and its detailed result come from the
same job record. Disconnecting from the stream leaves the operation running.

## Test

Use the `dev` and `webui` extras together for focused tests from the
repository root:

```sh
uv run --locked --extra dev --extra webui pytest tests/webui tests/architecture
```
