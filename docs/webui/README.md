# Wavegen Tool WebUI / Desktop

For the Windows desktop app and portable ZIP, see the [Windows desktop and packaging guide](../../README.md#windows-desktop).

[繁體中文](README.zh-TW.md)

## Documentation Set

See the [User Guide](USER_GUIDE.md) for operation and safety.

## Install and start

The WebUI requires Python 3.10 or later, with Tk available for the Launcher.
From a checkout:

```sh
uv sync --locked --extra webui
uv run --locked --extra webui wavegen-tool-webui-launcher
```

## Windows Desktop

Extract the Windows x64 ZIP and run `Wavegen Tool.exe`; the Browser Launcher is `wavegen-tool-webui-launcher.exe`. Keep the shared `_internal` and Host executable. See the [project README](../../README.md#build) for build and acceptance.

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

For a pip installation, run `python -m pip install ".[webui]"` and use
`wavegen-tool-webui-launcher`. For direct server use without Tk, run
`wavegen-tool-webui --port 8030` (or `python -m wavegen_tool_webui.server`).
The direct server is not managed by the Launcher.

## API and Maintenance

Offline Help is generated from the bilingual CLI and WebUI User Guides and Supported Models. After
editing a guide or the Help template/assets, regenerate the checked-in bundle
from the repository root:

```sh
python scripts/generate_help.py --write
```

The distribution includes the generated assets; generation needs no extra
dependency. Help uses the current WebUI language and theme.

## Use the workbench

- The page starts in Live mode with no resource selected.
- For hardware-free operation, choose Dry-run or Simulate in Device Options and select a planning model.
- Live Data shows applicable channels, programmed waveform, operating mode, available trigger sources and readback validity.
- Without a selected or identified model, two display-only channel placeholders show unknown values and disabled controls; confirmed models show only applicable channels.
- Basic Controls provides Waveform Setup, Output Setup and explicit output actions.
- Read Live Data is an explicit refresh; there is no background instrument monitor.
- Dual-channel topology is observed in Simulate, not Product Live.

- Expand Command Workbench to browse commands by category, filter the current category, and open a workspace.
- Available operations include system information and capabilities, selected-channel Basic and Advanced readback, basic waveform configuration (Sine, Square, Ramp, Triangle, Pulse, DC, Noise and PRBS), modulation, counted/gated burst, frequency/list sweep, selected-channel Output Setup and Output ON/OFF, instrument-wide Sync, Bus Trigger, bounded Diagnostics, and dual-channel status in supported modes.
- Entries without an executable editor display an unavailable reason.
- Dry-run displays supported command plans; it does not change simulator or physical state.
- Live requires an explicitly selected resource, exact identification, and Core Product Live admission.

Waveform and output configuration leave the affected outputs OFF. Output ON is explicit and
requires Live write authorization in Live mode, as does Bus Trigger. Output
OFF still requires the existing identity, safety and busy guards. An unknown
or stale readback is not confirmed OFF. Bus Trigger does not wait for playback
completion. Diagnostics drains error entries only on request and retains
bounded error codes, not arbitrary raw instrument text.

- The workspace separates editable settings from the bottom Latest Successful Result area, which presents current readback and successful job results with separate source, timestamp and validity labels.
- Channel selections belong to the command fields.
- System Information has an explicit read-only snapshot in Simulate and after Live identification; Dry-run displays planning information only.
- Waveform Setup unifies Continuous, Modulation, Burst and Sweep using the existing model-dependent editors and trigger parameters.
- A confirmed Arbitrary waveform opens its playback editor from the channel shortcut.
- Bus Trigger is shown beside an applicable BUS source in Waveform Setup, Tracking and Native Arbitrary Sequence, not as a separate command.
- It sends an instrument-wide trigger only on explicit action, independent of the selected channel; the edited source is not confirmation of the instrument state.
- Its latest result is identified separately from channel settings.
- Software Sequence retains its Trigger step.
- Sync retains Sync Output and Phase Sync.
- Inspect original job results through Job History or select a retained current-context readback source in Result Detail.
- Settings are retained per context, channel, command and carrier.
- Read Settings explicitly refreshes applicable sources, copies fresh compatible values without writing to the instrument, and requires confirmation before replacing unapplied edits.
- Failed or cancelled reads and rejected overwrite confirmation preserve the settings.
- Full waveform, output and Sync settings readback are available in Simulate; Live uses admitted Basic and Advanced readback.
- Output Setup independently changes load, output polarity, voltage limits and autorange.
- Five checkboxes select writes; all fields remain visible and unchecked fields are disabled.
- Voltage bounds are selected as a pair; enabling limits requires both bounds, and changing load with bounds requires explicit limit state.
- Waveform Setup sets load together with voltage parameters; Output Setup can set load alone, including custom resistance.
- Numeric input uses fixed units as labelled (Hz, Vpp, V, s, ns for edge times, bps, Sa/s, Ω); field guidance uses the displayed unit and existing model constraints.
- Results retain engineering-unit formatting.
- Sync configuration and Sync ON are available in Simulate, with Dry-run planning for configuration; explicit Sync OFF remains available in admitted Live contexts.
- Configuration does not implicitly enable main outputs or Sync.

- The canvas preview is a local theoretical or schematic representation of draft or current readback settings, not an acquisition or measurement.
- Unknown or incomplete readback is not replaced with draft values.
- No preview interaction issues instrument commands.
- Zoom, pan, range and auto-fit are local display controls.
- Read-only results are readback, not applied settings.
- Live latest results are scoped to the current successful identification; re-identifying or leaving that connection keeps old results only in history.
- History and selected detail are session-local and bounded; choosing an old result does not change the current instrument state or draft.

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

## Dual-channel and Arbitrary


Dual-channel models support frequency/voltage coupling, tracking (including
joint waveform configuration), combine, and explicit group output in
Simulate and Dry-run. Phase Sync preserves programmed phase values; it
does not measure physical alignment. Group ON requires a separate confirmation
before submission in both modes; Group OFF needs no confirmation. Group ON
does not guarantee simultaneous switching. Conflicting relationships must be
released explicitly. No joint operation is admitted in Product Live.

- Arbitrary-capable models provide CSV, built-in and volatile-memory sources in Simulate and Dry-run.
- Select and inspect a CSV before uploading it; upload does not select or play the segment.
- Apply playback separately, then explicitly enable output if appropriate.
- The selected channel's catalog reports names and free points, not total memory usage or downloaded samples.
- Clear All requires confirmation.
- Native Arbitrary Sequence uses version-one JSON, ordered step cards and Bus or External trigger.
- Loading JSON does not execute the sequence.
- Dry-run does not establish memory availability or verify references.
- Preview data is bounded and theoretical; built-in shapes are schematic, and missing samples and unknown trigger waits are not inferred.

## Workflows

- Quick Output Preset applies a fixed Sine, Square or Triangle configuration and leaves output OFF.
- Timed Output configures one waveform, enables output, waits and disables output.
- Output Cycle uses the existing waveform and includes the final OFF wait.
- Amplitude Ramp changes amplitude while output is ON and is available only in Simulate and Dry-run.
- Frequency Step uses one native list execution, including its final dwell.
- Waveform Sequence configures and runs up to 62 ordered waveform-duration entries.

- The Timed Output, Waveform Sequence and Software Sequence choosers present actions by category.
- Software Sequence uses ordered step cards.
- Its loop count stays visible and is editable when Enable loop is selected.
- With looping disabled, the saved and reviewed sequence runs once.
- It supports up to 250 steps, 10,000 loops and 1,000,000 total step executions.
- Creation of Arbitrary segments or native sequences requires one loop.
- JSON load/save uses the Core document formats; loading does not run or authorize a job.
- For CSV upload steps, explicitly select each CSV again; portable JSON paths never grant host filesystem access.

- Review a workflow before Run.
- The offline Core plan reports affected channels, execution units, scheduled waits and output/trigger intent.
- Scheduled timing excludes communication and unknown trigger waits.
- The previews show the ON/OFF cycle, amplitude or frequency steps, timed waveform changes, or the software sequence's planned channel states and waits.
- Quick Output Preset and Timed Output display their plans in the review result.
- Offline Review does not verify Arbitrary waveform references or available memory, including within Software Sequence.
- Live requires an admitted model and operation, exact identification and explicit authorization for writes, including OFF-only software sequences.
- A workflow containing Output ON requires explicit Run confirmation.
- Controlled outputs must already be OFF.
- There is no automatic restore or implicit release of topology.

- Run occupies the same foreground slot for the entire workflow.
- Stop requests cooperative cancellation; wait for the terminal result and cleanup evidence.
- It is not an emergency stop.
- Quick Output Preset cannot be stopped once running.
- Progress is the latest Core checkpoint, not elapsed-time estimation.
- Completion, cancellation and failure are distinct.
- Per-channel cleanup reports attempted and confirmed OFF channels separately.
- Failure to confirm OFF must not be treated as safe-off.
- Dry-run only plans and changes no instrument or simulator state.
