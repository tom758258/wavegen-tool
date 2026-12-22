# Wavegen Tool WebUI / Desktop

The WebUI is the local browser interface for Wavegen Tool; the Desktop
application presents the same interface in an Electron window with its own
private Host. This document describes WebUI and Desktop behavior, boundaries,
and maintenance. For operating steps, use the
[WebUI / Desktop User Guide](USER_GUIDE.md). Maintainers must also follow the
[WebUI Change Rules](web-ui-change-rules.md).

## Quick Navigation

- [Start the WebUI and Desktop](#start-the-webui-and-desktop)
- [Windows Desktop](#windows-desktop)
- [Execution Modes](#execution-modes)
- [Device and Resource](#device-and-resource)
- [Waveform and Output Control](#waveform-and-output-control)
- [Dual Channel and Arbitrary Waveforms](#dual-channel-and-arbitrary-waveforms)
- [Command Workbench and Workflow](#command-workbench-and-workflow)
- [Live Data and Diagnostics](#live-data-and-diagnostics)
- [Jobs, Results, Stop and Cleanup](#jobs-results-stop-and-cleanup)
- [HTTP API and SSE](#http-api-and-sse)
- [Safety and Limitations](#safety-and-limitations)
- [Troubleshooting](#troubleshooting)

## Purpose and Scope

The CLI, WebUI, and Desktop are separate adapters over the same Core. Core
owns instrument identity, capabilities, parameter validation, SCPI, VISA
access, and safety rules. The WebUI owns presentation, drafts, and operation
submission; the Desktop owns its window and private Host. The WebUI depends
on Core, not on the CLI, and must not duplicate SCPI, VISA, model, or safety
validation. Direct API requests that bypass the interface are still subject
to the same Core admission and safety checks.

The interface covers device selection and identification, channel waveform
and output setup, dual-channel operations, arbitrary waveforms, a command
workbench, finite workflows, live readback, diagnostics, and session-local
job history and results.

## Package and Entry Points

Wavegen Tool is a single Python distribution. The WebUI is part of that
distribution and is enabled through the optional `webui` extra; there is no
separate WebUI package or frontend build step.

| Item | Name or entry point |
| --- | --- |
| Python distribution | `wavegen-tool` |
| Core package | `wavegen_tool_core` |
| CLI package | `wavegen_tool_cli` |
| WebUI package | `wavegen_tool_webui` |
| WebUI extra | `webui` |
| Direct CLI | `wavegen-tool` |
| WebUI Launcher | `wavegen-tool-webui-launcher` |
| WebUI Server | `wavegen-tool-webui` |
| Desktop development | `npm start` in `desktop/` |
| Windows Desktop | `Wavegen Tool.exe` |

The private Host has no console script. The Launcher and Desktop start it
themselves; it is not a general-purpose entry point.

## Environment and Installation

The WebUI requires Python 3.10 or later. Tk must be available in the Python
build for the Launcher; the direct Server and the Desktop do not use the Tk
Launcher. Desktop development additionally requires Node.js and npm, using
the project's Node.js 22.x, at least 22.12, environment baseline. The static
frontend is served as checked in; only the Electron shell has npm
dependencies.

The main installation flow is in the [project README](../../README.md#install).
For the WebUI environment alone, from a checkout:

```powershell
uv sync --locked --extra webui
```

For a pip installation:

```powershell
python -m pip install ".[webui]"
```

Live use additionally needs an admitted VISA backend. System VISA requires a
separately installed vendor runtime; the bundled `@py` backend supports
TCPIP/LAN except for the 33512B, which requires System VISA. Product Live USB
requires System VISA. See [Supported Models](../core/supported-models.md) for
the exact model, transport, and backend scope. The Windows Desktop release
needs neither Python nor Node.js installed separately.

## Start the WebUI and Desktop

Each command below starts from the repository root.

**WebUI Launcher**

```powershell
uv run --locked --extra webui wavegen-tool-webui-launcher
```

The Launcher opens a small Tk control window and starts automatically. It
manages its own loopback Host, searching from port 8030 by default, verifies
the Host identity, and then opens the default browser. Closing the browser
does not close the Launcher; select the URL in the control window to reopen
the same Host.

**WebUI Server**

```powershell
uv run --locked --extra webui wavegen-tool-webui --port 8030
```

The direct server binds only to `127.0.0.1` and needs no Tk. It uses the
selected port as given: an occupied port fails startup instead of searching
for another one. The operator manages the server process; the Launcher does
not adopt a directly started server. `python -m wavegen_tool_webui.server`
is an equivalent entry point.

**Desktop**

```powershell
Set-Location .\desktop
npm ci
npm start
```

`npm ci` installs the Desktop dependencies from the lockfile and `npm start`
starts Electron. Desktop uses the project `.venv` Python by default, or set
`WAVEGEN_DESKTOP_PYTHON` to another interpreter with this checkout and the
`webui` extra installed. Append `-- --port 8031` to `npm start` for a fixed
port.

| Item | Launcher | Server | Desktop |
| --- | --- | --- | --- |
| Display | System browser | System browser | Electron window |
| Tk | Required | Not required | Not used for normal startup |
| Node.js | Not required | Not required | Required from source |
| Host management | Launcher | Operator | Desktop |
| Typical use | General browser operation | Manual startup and development | Standalone desktop operation |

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
the other executables. Each desktop or launcher session owns its local WebUI
Host.

### Port Configuration

The desktop tries port 8030 first and may use an available port through 8129.
To select a fixed port, run the desktop from PowerShell with
`& './Wavegen Tool.exe' --port 8031`. The browser launcher also offers port
selection in its window. An occupied fixed port is not reused; startup
reports the failure instead of adopting the service already on that port.

### Session and Shutdown

- The Wavegen Tool menu lets you reopen the window, return to controls after an interrupted quit, or retry shutdown.
- If the display process closes unexpectedly on Windows, those actions are available from the Wavegen tray icon, which is created when needed rather than kept resident.
- Review any output warning before leaving an instrument unattended; quitting does not turn an unconfirmed output off.
- If startup identity verification fails, retry safe shutdown and restart; returning to controls is not permitted for an unverified Host.

### Live Instrument Access and Help

Dry-run and Simulate work without an instrument. For live work, explicitly
select the hardware resource and follow the [User Guide](USER_GUIDE.md).
Help is available offline in English and Traditional Chinese.

## Private Desktop Host and Lifecycle

- The Launcher starts its own loopback Host on port 8030 by default, opens the default browser after verifying that Host, and retains a small control window. Without `--port`, it tries at most 100 consecutive ports from 8030; `--port N` alone is a fixed port, and `--port N --auto-port` searches upward from `N`, never above 65535.
- Exhausting the automatic candidates shows the attempted range and enables manual Port entry before Start is retried.
- Select the URL to reopen the same owned Host; identity is verified again before reopening.
- Closing the browser does not close the Launcher.
- Quit waits for admitted work and cleanup, warns about unconfirmed outputs, and never forces a hardware call or automatically replays an action.
- A timeout or cleanup failure keeps the control window available; use Retry or the context menu (right-click or F10) to return to controls after work drains. Retry only checks the original shutdown request; it does not send it again.
- Temporary-file cleanup can be retried.
- A known output-only cleanup failure retains the failed job and output warnings; it does not establish a session closure failure.
- An unconfirmed earlier Core session cleanup blocks normal closure because the completed session cannot safely be retried.
- A later successful job does not clear it.

The Desktop follows the same ownership model: it starts and verifies its own
Host, intercepts window close and quit, warns about unconfirmed outputs, and
keeps the application available when shutdown times out or cleanup fails.
Help links open the local Help page in the system browser, so the Desktop
must keep running while that page is in use.

## Interface and Basic Workflow

The screen has five areas: Device / Resource, Live Data, Basic Controls,
Command Workbench (expanded with Show more commands), and Result History with
Result Detail. The title bar provides Appearance, Language, and Help.

A hardware-free first run:

1. Start the WebUI or Desktop.
2. Select Simulate.
3. Select a supported model as the planning model.
4. Select a channel and waveform in Basic Controls.
5. Set the parameters.
6. Check the local theoretical Preview.
7. Apply the simulated configuration.
8. Read the result and simulated readback in Live Data and Result Detail.

Preview is a local display of the draft or readback; it sends no instrument
command. Review belongs to workflows and checks an offline Core plan before
Run. Detailed operating steps are in the [User Guide](USER_GUIDE.md).

## Execution Modes

The interface starts in Live mode with no resource selected. Until a model is
selected or identified, two disabled unknown channel placeholders are shown;
a confirmed model shows only its applicable channels.

| Item | Dry-run | Simulate | Live |
| --- | --- | --- | --- |
| Produces a command plan | Yes | Per operation | Per operation |
| Operates a simulated device | No | Yes | No |
| Accesses a physical instrument | No | No | Yes |
| Model source | Selected planning model | Selected planning model | Detected identity |
| Readback source | None | Simulator state | Physical instrument |
| Write authorization | Not applicable | Not applicable | Required for writes |

- Dry-run plans waveform, sweep, output setup, and sync settings, dual-channel operations (including Group ON/OFF and Phase Sync as plans), Arbitrary, dual-channel status, and workflows. Scan, Identify, reads, Diagnostics, Trigger, and single-channel Output or Sync ON/OFF are not available in Dry-run.
- Simulate keeps one in-memory state per model inside the Host. Scan and Identify are not available; System Information and simulated readback are. Simulated results are not real-instrument validation.
- Live requires an explicitly selected resource and successful identification. The detected `*IDN?` identity decides the model; an expected-model selection is only a mismatch guard and cannot override the detected model.
- Preview never executes a live operation by itself.

## Device and Resource

- Backend choices are `system` (System VISA) and `@py` (PyVISA-py). The backend is never switched automatically, and a failed backend load does not fall back to the other backend.
- Scan Device is Live-only. It opens eligible resources and queries `*IDN?` to list candidates; it does not select a resource or grant write authorization. A scan may list resources, such as ASRL, that cannot be identified or controlled.
- Selecting a scan result identifies it. A manually entered resource is identified when Enter is pressed; moving focus does not submit it, and an unconfirmed edit locks operations. Clear resource removes the selection.
- The Supported Devices panel shows connection support per model for System VISA and PyVISA-py. It is display only: it selects no backend and grants no authorization.
- Selecting a non-empty Live resource authorizes Live writes by default. Switching the backend requires explicit re-authorization. Any selection change resets the detected model and readback, and losing the identified identity invalidates authorization and readback.
- Waveform, output setup, and sync settings, Output ON, Sync ON, Bus Trigger, dual-channel and Arbitrary writes, and workflows containing writes require authorization. A standalone Output OFF or Group OFF does not require authorization, but still requires identification, an available job slot, and Core safety checks. Reads and error-queue draining do not require authorization.
- One foreground job slot is shared across tabs. While a job is active or stopping, new jobs and context changes are rejected as busy; the slot is held until cleanup and readback finish.

| Model | Channels | System USB | System LAN | `@py` LAN | Arbitrary |
| --- | ---: | --- | --- | --- | --- |
| 33510B | 2 | Supported | Supported | Supported | Not supported |
| 33512B | 2 | Supported | Supported | Not supported | Supported |
| 33521B | 1 | Supported | Supported | Supported | Supported |

This table lists only the main Product Live differences. Complete conditions
and parameter limits are in [Supported Models](../core/supported-models.md).

## Waveform and Output Control

Each applicable channel has Waveform Setup, Output Setup, and Turn on / Turn
off in Basic Controls. The available output action follows confirmed
readback; when the state is unknown, choose the explicit action. If the
current waveform is Arbitrary and readback is fresh, Waveform Setup opens
the Arbitrary workspace instead.

The operating-mode families are Continuous, Modulation, Burst, and Sweep.
The basic waveforms are Sine, Square, Ramp, Triangle, Pulse, DC, Noise, and
PRBS. Settings are retained per context, channel, command, and carrier.

| Setting | Notes |
| --- | --- |
| Frequency | Not for DC; Noise uses bandwidth and PRBS uses bit rate, pattern, and edge time |
| Amplitude and Offset | Or High and Low levels; DC uses a DC voltage |
| Phase | Sine, Square, Ramp, Triangle, and Pulse outside Burst |
| Duty Cycle | Square |
| Symmetry | Ramp |
| Pulse width and edges | Shared or independent leading and trailing edges |
| Load | Waveform setup uses 50 ohm or High Z with the voltage settings |

Parameter limits follow the model metadata, and Core admission is the final
decision. Read settings copies only fresh compatible values into a draft;
declining an overwrite, a failure, or cancellation preserves the draft.

**Modulation** covers AM (including AM-DSSC), FM, PM, FSK, BPSK, PWM, and
Sum, within carrier limits: Sine, Square, Ramp, and Triangle accept AM, FM,
PM, FSK, BPSK, and Sum; Pulse accepts AM, PWM, and Sum; DC, Noise, and PRBS
have no modulation. AM, FM, PM, PWM, and Sum can use an internal source or,
on dual-channel models, the other channel; FSK and BPSK are internal only.

**Burst** is Counted or Gated on Sine, Square, Ramp, Triangle, Pulse, and
PRBS carriers. Counted Burst sets the count (bits for PRBS), trigger source
(immediate, bus, timer, or external), start phase, and an optional explicit
trigger delay. The conditional fields follow the trigger source: immediate
adds the burst period, timer adds the trigger timer, and external adds the
trigger slope (positive or negative). Gated Burst sets polarity and start
phase and has no trigger source field.

**Sweep** uses Sine, Square, Ramp, and Triangle carriers. Linear and
logarithmic sweeps set start and stop frequency, sweep time, hold, return,
trigger source (immediate, bus, timer, or external), and an optional trigger
delay; timer adds the trigger timer and external adds the trigger slope
(positive or negative). List Sweep sets a frequency list and an immediate
or bus trigger, and immediate adds the dwell time.

**Trigger and Sync.** Bus Trigger has no separate category: it appears in
Waveform Setup when the trigger source is bus (Counted Burst, Sweep, and
List Sweep), and in Tracking Counted Burst and bus-triggered Native
Sequence. It is an explicit instrument-wide operation and does not wait for
playback to finish; editing a trigger field is not confirmed instrument
state, and its result is distinct from channel settings. Sync Output is
configured in the Sync category (source channel, normal or carrier mode,
polarity); Sync ON requires authorization and confirmation, Sync OFF is an
explicit operation. In Dry-run, Sync ON/OFF are not available; the Sync
settings and Phase Sync are planned instead.

**Output Setup** uses five write-selection checkboxes for load, polarity,
voltage limits, limits enabled, and autorange. Unchecked fields stay
disabled. Voltage-limit bounds are paired: enabling limits requires both
bounds, and changing load together with bounds requires an explicit limit
state. Output Setup can change load alone, from 1 to 10000 ohm or High Z.

Applying waveform, Output Setup, dual-channel, or Arbitrary playback
settings leaves the affected output off or confirms it off; configuration
never enables output implicitly. Output ON is a separate explicit operation
that requires confirmation. Drafts and readback are labeled separately, and
unknown or stale state is never shown as OFF. Preview, zoom, pan, range, and
auto-fit are local theoretical display only and never replace unknown
readback with draft values.

## Dual Channel and Arbitrary Waveforms

The Dual Channel category provides Group Output, Dual Channel Status,
Frequency Coupling, Voltage Coupling, Tracking, and Combine. On a
single-channel model the whole category is unavailable with the reason
shown. Phase Sync is in the Sync category and is also available on the
single-channel 33521B, synchronizing the main waveform with the internal Sum
source. Phase Sync establishes a common phase reference and preserves the
programmed phases; it does not measure physical alignment, and output is
still enabled separately.

Group ON requires confirmation, both main outputs must be OFF first, and the
two channels are not guaranteed to switch simultaneously. Group OFF needs no
confirmation and attempts both channels with confirmation of the result.
Coupling, Tracking, and Combine have their own preconditions; the interface
does not automatically release a topology. Dual-channel status in Dry-run is
a plan, not an observation.

**Arbitrary** is supported on the 33512B (both channels) and the 33521B;
the 33510B category shows as unavailable. Arbitrary Waveform playback has
three sources:

- **CSV**: choose a file, let the Host inspect sample count, range, and allocation, name the segment, upload the CSV, then apply playback. Inspection, upload, and apply are separate steps, and a valid inspection does not guarantee enough instrument memory. In Dry-run the upload and playback are only planned; nothing is uploaded to an instrument.
- **Built-in**: CARDIAC, EXP_RISE, EXP_FALL, GAUSSIAN, HAVERSINE, LORENTZ, D_LORENTZ, NEG_RAMP, and SINC.
- **Memory**: an existing segment name from the channel catalog. In Dry-run there is no catalog to choose from: enter a planned segment name manually, and the name is not verified against any instrument memory.

Playback sets sample rate, amplitude, offset, and load, and leaves the output
off after applying. Segment names start with a letter, use letters, digits,
and underscores, and are at most 12 characters. A confirmed Arbitrary channel
shortcut opens playback.

In Simulate and Live, Arbitrary Memory reads the catalog, which reports
segment names, free points, and a truncation flag; it is not total memory usage and does not
download samples. Clear memory requires an explicit confirmation and clears
all volatile segments and sequences on that channel, restoring defaults with
the output kept off.

A Native Arbitrary Sequence sets name, sample rate, amplitude, offset, load,
and a bus or external trigger, with steps that name a segment and a play
control (once, repeat with count, onceWaitTrig, or repeatTilTrig). Steps can
be added, removed, moved, and copied, and the sequence can be loaded and
saved as version 1 JSON without executing it. Applying creates and selects
the sequence with the output off. Preview duration follows the sample rate
and known sample counts and is shown as unknown when they are not known;
Dry-run does not verify memory capacity or referenced names.

## Command Workbench and Workflow

The Command Workbench has eight categories in order: Output, Waveform Setup,
Channel Status, Sync, Dual Channel, Arbitrary, System, and Workflows.
Filter commands filters only the current category and is kept when switching
categories. Channel Status contains the channel status read; System contains
System Information and Diagnostics. Ordinary commands use Apply, Read, or
Turn on / Turn off; they have no Review step, and Preview is the waveform
preview panel. Items that cannot run show the reason, such as mode, model,
authorization, or busy state. The Latest Successful Result is labeled
separately from current readback by source, time, and validity.

**Workflows** are Quick Output Preset, Timed Output, Output Cycle, Amplitude
Ramp, Frequency Step, Waveform Sequence, and Software Sequence. Every
workflow is checked with Review first: an offline Core plan that touches no
instrument and grants no authorization. Editing the draft invalidates the
Review. Review reports steps and loops, affected channels, scheduled waits,
writes, whether output is enabled, and whether a trigger is included. Run
then holds the single foreground job slot; Quick Output Preset applies the
preset under the same Review gate and leaves the output off. A workflow that
turns output on requires confirmation, controlled outputs must be confirmed
OFF first, and a Live workflow containing writes, including OFF-only writes,
requires authorization. Workflows do not automatically restore settings or
release a topology, and progress follows the latest Core checkpoint rather
than elapsed-time estimation.

Timed Output, Waveform Sequence, and Software Sequence can load and save
JSON. Loading requires confirmation to replace the draft and never runs or
authorizes a job; a path in the document is not opened. Software Sequence
step CSV files must be re-selected and inspected individually, and a CSV
path grants no filesystem access.

## Live Data and Diagnostics

Read live data explicitly refreshes the aggregate channel, advanced-mode,
and topology state; there is no background monitoring. Identification,
configuration, and output jobs refresh the affected sources as part of the
job, and entering Simulate or changing the planning model reads simulated
status. Live Data shows WebUI State, Command State, Device State, Last Read,
per-channel cards, and the Channel Relationship. Each source is labeled
available, partial, stale, unknown, or failed; a failed refresh keeps the
previous data marked stale instead of presenting it as current. Simulated
readback, physical readback, and local drafts are always distinguished.

Diagnostics explicitly drains a bounded number of error-queue entries
(`max_reads` from 1 to 100, default 20) and reports error codes with
`has_errors`, `read_count`, `empty_confirmed`, and `limit_reached`. Draining
consumes the entries, is not part of automatic refresh, and does not return
arbitrary raw instrument text.

## Jobs, Results, Stop and Cleanup

Job status values are `queued`, `running`, `cancel_requested`, `finished`,
`failed`, and `cancelled`. Result History keeps the most recent 32 jobs in
Host memory with command, status, mode, model, channel, time, and a result
summary. Result Detail shows the job record or the current readback source
as JSON and can copy it; viewing a result performs no I/O and changes no
draft.

Only some jobs can be cancelled: queued jobs, running read-status and
read-settings jobs, and running workflows other than Quick Output Preset.
The button is labeled Stop for workflows and Cancel otherwise. Stop is a
cooperative checkpoint request, including interruptible waits; an instrument
call already in progress is not forced to abort, and the job slot is held
until cleanup and readback finish. A cleanup failure is not a successful
cancellation. Closing the browser or disconnecting the event stream does not
stop a job.

Workflow cleanup results report `attempted_channels`,
`confirmed_off_channels`, and `errors`; this cleanup structure appears only
in workflow results, not in ordinary job terminal results. An attempted OFF
is not a confirmed OFF, and an unconfirmed OFF is not safe-off. Workflow
terminal results distinguish completion, cancellation, and failure together
with the per-channel attempted and confirmed OFF outcome.

## Language, Appearance and Help

The interface switches between English and Traditional Chinese and cycles
the appearance through System, Light, and Dark. The defaults are English and
System. A browser stores the preferences locally; the Desktop persists them
across ports. The Launcher keeps separate language and theme preferences in
its context menu.

Help opens the offline WebUI guide in the current language and theme; the
Desktop opens it in the system browser. The Supported Devices panel is part
of the page and is separate from Help. The bundled Help is generated from
the bilingual User Guides and Supported Models; see
[Help Maintenance](../help/README.md) before editing Help sources, and do
not hand-edit the generated HTML.

## HTTP API and SSE

The public HTTP and SSE surface is defined by the
[WebUI API Contract](../contracts/wavegen-webui-api-contract.md). Most
operations, including waveform, output, sync, reads, trigger, diagnostics,
dual-channel, Arbitrary, and workflow execution, are submitted as an action
to `POST /api/jobs`; there are no separate execution endpoints per feature.

| Method and path | Purpose |
| --- | --- |
| `GET /api/health` | Application, Host identity, version, and availability |
| `GET /api/models` | Models, capabilities, and Product Live connection scope |
| `GET /api/context` | Current selection |
| `POST /api/context` | Change mode, resource, backend, or model selection |
| `POST /api/authorization` | Set Live write authorization |
| `POST /api/reconcile` | Fence the mutation epoch without cancelling admitted jobs |
| `GET /api/observation` | Consistent context and recent-job snapshot |
| `GET /api/jobs` | Recent job snapshots |
| `POST /api/jobs` | Submit a foreground action |
| `GET /api/jobs/{job_id}` | Job snapshot with result or error |
| `POST /api/jobs/{job_id}/cancel` | Request cancellation of a cancellable job |
| `POST /api/arbitrary/files/{kind}/{channel}` | Inspect an uploaded CSV, sequence, or workflow CSV |
| `POST /api/arbitrary/discard` | Discard a staged upload |
| `POST /api/workflows/import` | Parse workflow JSON without executing it |
| `POST /api/workflows/review` | Offline workflow Review plan |
| `GET /api/events` | Server-Sent Events for one job |

Requests are loopback-only and carry the session and Host checks defined in
the contract; there is no HTTP shutdown endpoint. Complete payload fields,
schemas, and error codes are in the contract, not repeated here.

The browser observes jobs through
[Server-Sent Events](../contracts/wavegen-webui-api-contract.md#server-sent-events)
with `accepted`, `started`, `cancel_requested`, `finished`, `failed`, and
`cancelled` events. A completion notification and its detailed result come
from the same job record. Disconnecting from the stream leaves the operation
running, and the stream can be re-subscribed.

## Frontend and Adapter Boundaries

Frontend assets live in `src/wavegen_tool_webui/static/` as ES modules served
without a build step; the Electron shell lives in `desktop/`.

| Module | Responsibility |
| --- | --- |
| `index.html`, `styles.css` | Page structure, styling, and themes |
| `app.js` | Assembly and state: Device, Basic Controls, Workbench, dual-channel and Arbitrary workspaces, Live Data, job observation, history, language, theme, and Help |
| `editor.js` | Waveform, advanced-mode, and Output Setup form definitions and payload assembly |
| `preview.js` | Local theoretical preview calculation and drawing, with no device access |
| `workflows.js` | Workflow draft editing, JSON and CSV binding, and Review presentation |
| `i18n.js` | English and Traditional Chinese strings and labels |
| `presentation.js` | Result classification, engineering units, and field labels |
| `help/` | Generated offline Help bundle |

The Python adapter is split by responsibility: `server.py` for HTTP, SSE, and
request validation; `device.py` for context, authorization, and forwarding
foreground requests to Core; `jobs.py` for the single foreground slot,
history, and unconfirmed-output accounting; `settings.py` for structured
setting actions; `workflows.py` for workflow import, Review, and parameter
preparation; `arbitrary_files.py` for staged uploads; `host.py` for the
private Host lifecycle; `launcher.py` for the Tk Launcher; and `icons.py`
for icon lookup. Core owns capability, safety, and SCPI behavior; the WebUI
owns presentation and operation adaptation; the Desktop owns the window and
its private Host. The CLI and WebUI keep their existing independent
boundaries.

## Safety and Limitations

- Live work requires an explicitly selected resource and successful identification; scanning never selects a resource or grants control, and a listed resource may still be uncontrollable.
- The detected identity decides the model. The backend is never switched automatically.
- Configuration does not enable output implicitly. Output ON, Sync ON, Group ON, and workflows that enable output require explicit confirmation.
- Live writes require authorization, identification, an available job slot, and Core safeguards. OFF keeps its safety checks.
- Stop is a cooperative request, not an emergency stop. An attempted OFF is not a confirmed OFF, and unknown, stale, or unconfirmed OFF is not safe-off.
- Single-channel models have no dual-channel operations; Arbitrary follows model support. Group switching is not guaranteed simultaneous, and Phase Sync does not measure physical alignment.
- The theoretical Preview is not the instrument output, and simulated results are not real-instrument validation.
- Loading workflow JSON or referencing a CSV path grants neither execution nor filesystem access. Workflows do not automatically restore settings or release a topology.

## Troubleshooting

| Problem | Check |
| --- | --- |
| WebUI command not found | The Python environment and the `webui` extra are installed |
| Launcher does not start | Tk is available in the Python build |
| `npm` not found | Node.js and npm are installed |
| `npm start` fails | The working directory is `desktop/` and `npm ci` has run |
| Desktop cannot find Python | The project `.venv`, or `WAVEGEN_DESKTOP_PYTHON` for source mode |
| Port already in use | Automatic port search, or choose a different fixed port |
| Host identity verification fails | Retry safe shutdown and restart; do not return to controls |
| Instrument not found | VISA backend, connection type, and the explicit resource |
| 33512B cannot use `@py` | This model requires System VISA for Product Live |
| Channel 2 cannot be selected | The confirmed model is single-channel |
| Arbitrary is unavailable | The confirmed model has no Arbitrary support |
| A write is blocked | Identification, Live write authorization, and busy state |
| A job does not stop immediately | Cooperative Stop and cleanup must finish first |
| OFF cannot be confirmed | Treat the output as not safe-off and verify the instrument state |

## Tests

Use the `dev` and `webui` extras together for focused tests from the
repository root:

```powershell
uv run --locked --extra dev --extra webui pytest tests/webui tests/architecture
```

Choose the focused checks for a change from the
[Testing Guidelines](../testing-guidelines.md). The test entry points named
here do not require running the full suite for a documentation change.

## Documentation Map

- [Project README](../../README.md) — installation, build, and project overview.
- [WebUI / Desktop User Guide](USER_GUIDE.md) — operation and safety.
- [Core README](../core/README.md) — Core ownership and public surface.
- [Supported Models](../core/supported-models.md) — exact model and backend scope.
- [CLI README](../cli/README.md) — Direct CLI and Worker usage.
- [WebUI API Contract](../contracts/wavegen-webui-api-contract.md) — HTTP, SSE, job, and workflow contract.
- [WebUI Change Rules](web-ui-change-rules.md) — rules for changing WebUI behavior.
- [Help Maintenance](../help/README.md) — offline Help generation.
- [Testing Guidelines](../testing-guidelines.md) — focused checks and release acceptance.
- [Contributing Guide](../CONTRIBUTING.md) — contributor workflow.
