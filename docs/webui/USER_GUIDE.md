# Wavegen Tool WebUI

Use the local browser interface to plan, simulate, or operate an admitted waveform generator. This guide is available without internet access.

## Start and close

Start the Launcher. The default port is 8030. Auto Port tries up to 100 consecutive ports, without exceeding 65535. If all candidate ports fail, the Launcher shows the attempted range in an error dialog and enables manual Port entry. A fixed occupied or unavailable port is rejected; change the port and select Start. After the owned Host is ready, the default browser opens. Select the URL in the small Launcher window to reopen it. Closing a browser tab does not stop the Host. Use Quit to close it.

Quit stops new work and requests cooperative cancellation where available. Wait for existing work and cleanup. If output is ON or cannot be confirmed OFF, including earlier Live contexts, the Launcher warns you. Verify the physical instrument before acknowledging. Quit does not send an extra OFF command, and is not an emergency stop. On a drain timeout or temporary-file cleanup failure, keep the Launcher open; retry or use the context menu (right-click or F10) to return to controls after work drains. A known output-only cleanup failure retains the failed job and any output warning. Return to controls to check the output if needed. If earlier Core session cleanup cannot be confirmed, the Host cannot retry that completed session. Normal closure remains blocked, even after a later successful operation. Check the instrument, retain the Host, and use Return to controls if needed; retry only checks the status. A client request timeout does not prove an operation was rejected. Wait for reconciliation and check the current result before explicitly trying again.

## Device and operating modes

- Dry-run: choose a registered planning model; inspect a command plan without changing instrument or simulator state.
- Simulate: choose a planning model and operate a virtual instrument.
- Live: explicitly select the resource and backend, identify the device, and check admitted operations. Only registered, exactly identified Product Live devices and operations can execute. A planning-only model is not a Live device.

Use the gear at the upper right of Device / Resource to select the mode, expected or planning model, backend and Live write authorization. Supported Devices shows registered models and connection types; its backend buttons are informational only. Scan Device lists resources with manufacturer and model when available. Select a resource explicitly, or type its VISA address and press Enter to identify it. Scan does not automatically select a resource. If you edit the resource without confirming it, commands for that resource remain locked; the summary and detected model refer explicitly to the previous confirmed selection until you confirm the edit or restore the confirmed resource. Clear Resource in Device Options clears the selection without identifying or scanning. The page initially starts in Live with no selected resource. Write authorization is context-specific. Changing backend requires reauthorization. Do not infer physical state from a simulator or plan.

System Information shows the selected instrument or planning model. Select Read system information in Simulate or after identifying the Live resource to read the model, channel count and available connection information. The last-read time is the successful system information read, not another channel query. Dry-run shows planning information without a read. Instrument serial numbers, firmware and raw identity are not exposed by this WebUI. See Supported Devices for the connection scope.

- Keysight 33510B: two channels, up to 20 MHz for applicable waveforms; Simulate and Dry-run only. No Arbitrary support.
- Keysight 33512B: two channels, up to 20 MHz for applicable waveforms; admitted Live operations, Simulate and Dry-run. Arbitrary in Simulate and Dry-run, up to 160 MSa/s.
- Keysight 33521B: one channel, up to 30 MHz for applicable waveforms; admitted Live operations, Simulate and Dry-run. Arbitrary in Simulate and Dry-run, up to 250 MSa/s.

Live admission uses System VISA for USB or LAN, or PyVISA-py for LAN. Actual waveform, modulation, burst, sweep, voltage and other limits depend on the selected settings and instrument. Review field guidance and unavailable reasons. Joint dual-channel operations, other-channel modulation, Arbitrary, Amplitude Ramp, nonzero Burst start phase, explicit Trigger Delay, non-sine modulation shapes for AM/FM/PM/PWM/Sum, and external triggering for ordinary sweeps are not admitted in Live.

## Live Data and Basic Controls

Read Live Data refreshes the selected model's applicable channels. Readback is not a continuous monitor. The three indicators distinguish WebUI availability, command progress and device data. Green means ready or available, amber means checking, busy or attention needed, red means error, and gray means idle or not read. Simulate and Dry-run do not confirm physical instrument state. Unknown, stale and failed readings do not establish OFF. Live Data displays observed waveform, operating mode, trigger source when available, output state and channel relationships. Basic Controls provides separate CH cards with Waveform, Operating Mode, Output Setup and explicit Output ON/OFF actions. A shared Bus Trigger sends a software trigger to all channels waiting for BUS; it does not confirm playback completion. Waveform and output configuration leave affected outputs OFF.

Output ON requires an explicit action and confirmation, plus write authorization in Live. Output OFF still obeys the foreground reservation, identity and Core safety checks. A busy operation cannot be bypassed with another OFF command. Use physical safety controls if immediate action is required.

## Command Workbench

Use Show more commands in Basic Controls to open the workbench, and Hide more commands to close it without discarding settings or stopping jobs. The filter above the command browser searches the current category and remains when switching categories. The workspace follows the matching selection; no matches leaves no command selected. Open an available workspace; unavailable entries explain their restrictions. The main Read, Apply, Run and Stop controls are in the workspace header; desktop workspaces scroll independently, while narrow layouts use page scrolling. Select the applicable channel, carrier and other parameters inside the workspace. Operating Mode offers Continuous (waveform), Modulation (AM, AM-DSSC, FM, PM, FSK, BPSK, PWM, Sum), Burst (Counted, Gated) and Sweep (Linear, Logarithmic, List), subject to model and mode support. Trigger source and related parameters appear only where applicable. At the bottom of the workspace, Latest Successful Result displays successful job results and current-context readback in one area with separate source, time and validity labels. Read Settings explicitly reads admitted sources and fills only fresh compatible settings. If unapplied edits exist, confirm before replacing compatible values; declining, failed reads and cancelled reads preserve the settings. Partial readback may fill only the compatible values actually obtained. Simulate supports full waveform, output and Sync settings readback; Live uses admitted Basic and Advanced readback. Read Settings does not write to the instrument. Apply explicitly submits the current settings. Output Setup writes only checked fields. Preview is theoretical, not an acquisition or measurement.

Waveform, modulation, burst, sweep, output and Sync editors depend on the selected model and mode. Sync configuration and Sync ON are simulated, with Dry-run configuration planning; admitted Live allows explicit Sync OFF. Bus Trigger does not wait for playback completion. Diagnostics explicitly drains a bounded number of error entries.

## Dual-channel and Arbitrary

Joint coupling, tracking, combine and group output are available only in applicable Simulate and Dry-run contexts. Release conflicting relationships explicitly. Group ON requires confirmation and does not guarantee simultaneous switching. Phase Sync preserves programmed phases; it does not measure alignment.

For supported Arbitrary models in Simulate and Dry-run, inspect a selected CSV before uploading it. Upload does not select or play the segment. Apply playback separately, then enable output explicitly if needed. Clear All requires confirmation. The memory catalog gives names and free points. Native Arbitrary Sequence uses ordered step cards, version-one JSON and Bus or External trigger. Loading does not execute; Dry-run does not verify memory references. Preview is bounded and schematic when samples are unavailable.

## Workflows and Software Sequence

- Quick Output Preset configures a fixed waveform and leaves output OFF.
- Timed Output configures, enables, waits and disables output.
- Output Cycle uses the existing waveform and includes the final OFF wait.
- Amplitude Ramp changes amplitude while ON; only Simulate and Dry-run.
- Frequency Step executes one native list, including final dwell.
- Waveform Sequence runs up to 62 waveform-duration entries.
- Software Sequence supports up to 250 steps, 10,000 loops and 1,000,000 total step executions. Arbitrary creation steps require one loop.

Load or save portable JSON without executing a job. Reselect each upload CSV; paths in JSON do not grant file access. Review before Run. The offline plan describes affected channels, execution units, scheduled waits, and output/trigger intent, not measured timing or verified memory. Live requires admitted operations and explicit write authorization even for an OFF-only Software Sequence. Confirm workflows containing Output ON. Controlled outputs must already be OFF. Settings are not automatically restored.

## Jobs, results and Stop

The Host admits one foreground job at a time across tabs. Stop requests cooperative cancellation; Quick Output Preset cannot be stopped after execution starts. Wait for the terminal result and per-channel cleanup evidence. Disconnecting from the browser stream does not stop execution. Progress comes from Core checkpoints; a determinate bar counts completed execution units, not elapsed time. When no checkpoint is available, the bar is indeterminate. Failed, cancelled and completed results are distinct; attempted OFF is not confirmed OFF.

Job History and results are bounded and session-local. Select a command in the table to open Result Detail and copy the original JSON. Result Detail starts collapsed and command completion does not open it. Open it explicitly from Job History or expand Result Detail and select a current-context readback source. Viewing these records does not issue instrument commands. Normal results and readback show relevant settings, readable units and local times; original values and engineering data remain in Result Detail. A planned output state is not a verified physical output state. Repeated data from the same confirmed observation may be shown once; separate observations are not merged merely because their values match. Long displayed lists preview up to 100 entries, with the complete retained result available in Result Detail. Selecting an older result does not change the active instrument or settings. After Host replacement, reload the page; previous authorization and results do not carry over.

## Preferences and Help

The Appearance button cycles through System, Light and Dark themes. The Language button switches between English and Traditional Chinese. Help opens the local guide using the selected preferences. The Launcher provides its own language and appearance menu. Preferences do not modify the instrument. Use supported-model information and unavailable reasons to check which operations are admitted.
