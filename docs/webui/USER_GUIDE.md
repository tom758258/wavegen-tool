# Wavegen Tool WebUI / Desktop User Guide


[繁體中文](USER_GUIDE.zh-TW.md) · [Supported Models](../core/supported-models.md)

## Choose Your Interface

- Desktop: extract the entire Windows ZIP and open Wavegen Tool.exe.
- Browser WebUI: open wavegen-tool-webui-launcher.exe or the installed `wavegen-tool-webui-launcher`.
- CLI: run `wavegen-tool user-guide --lang en` for the command-line guide.

## What you can do

Use Wavegen Tool WebUI to configure a supported waveform generator, read channel settings and run timed operations. Start with Simulate to try the same controls without connecting an instrument. Use Dry-run to inspect a command plan and Live when you are ready to control an identified device.

## Quick start in Simulate

- Open the Launcher and select Start. The default browser opens when the WebUI is ready. Select the URL in the Launcher to reopen the same WebUI if you close its browser tab.
- Open Device / Resource and select the gear for Device options. Set Execution mode to Simulate and choose a Planning model, such as Keysight 33512B.
- Under Basic Controls, choose Waveform Setup for CH1. In the workspace, select Continuous and Sine.
- Enter 1000 Hz, 0.1 Vpp and 0 V offset. Select High Z for load. Apply saves these settings in the simulator with the output OFF.
- Select Read Settings to load back compatible values, or Read Live Data to refresh the channel cards. Compare the observed settings with your draft in Latest Successful Result.
- To see the simulated output state change, choose Turn on and confirm. Refresh the readback, then explicitly choose Turn off and verify the state.

## Find your way around

- Device / Resource shows the execution mode and the selected or identified device. Use its gear to change mode, model and connection settings.
- Live Data shows the latest observed waveform, operating mode, trigger source, output state and channel relationships when available. Refresh it explicitly with Read Live Data.
- Basic Controls provides Waveform Setup, Output Setup and output controls for each applicable channel. Before a device is selected, the display-only channel cards show unknown information.
- Show more commands opens the Command Workbench. Select a category, search the current category with Filter commands, then open a command. The search stays in effect when you change categories. Hide more commands preserves drafts and running jobs.
- The workspace header holds the actions for the selected command. Latest Successful Result displays results and current readback with separate labels. Job History and Result Detail let you inspect earlier jobs.
- The indicators track WebUI availability, command progress and device data. Read the label alongside the color. Green signals ready or available, amber signals activity or attention, red signals an error, and gray signals idle or unread.

## Connect a device and select a mode

- Dry-run uses a selected planning model and generates command plans without device or simulator I/O.
- Simulate uses a selected planning model and an in-memory device. Its readings describe the simulator.
- Live requires an exact VISA resource, successful identification, and support for the detected model and requested operation. Configuration, Output ON and Bus Trigger require write authorization for the current selection.

The WebUI starts in Live with no selected resource. Use Supported Devices to check model and connection support.

- Keysight 33510B: two channels, up to 20 MHz; Simulate and Dry-run only. No Arbitrary support.
- Keysight 33512B: two channels, up to 20 MHz; supported Live operations, Simulate and Dry-run. Arbitrary in Simulate and Dry-run, up to 160 MSa/s.
- Keysight 33521B: one channel, up to 30 MHz; supported Live operations, Simulate and Dry-run. Arbitrary in Simulate and Dry-run, up to 250 MSa/s.

Applicable frequencies and other limits depend on waveform and settings.

For Live, select System VISA for USB or LAN, or PyVISA-py for LAN. Scan Device lists resources for explicit selection. You can also enter the exact address and press Enter to identify it. An unsubmitted edit locks operations for that resource until you confirm the edit or restore the previous selection. Clear Resource in Device options clears the selection.

- Selecting a nonempty Live resource enables write authorization by default. Changing the backend requires reauthorization; use Authorize Live writes in Device options to check or change authorization.

## Set a waveform or change output

- In Waveform Setup, choose the channel, operating mode and waveform. Enter frequency, amplitude, offset and load where applicable. Use the units and limits beside each field.
- Read Settings reads the applicable settings without writing to the instrument. Simulate supports full waveform, output and Sync settings readback; Live uses admitted Basic and Advanced readback.
- Only fresh, compatible values from the read are filled in, including partial results. Confirm before replacing unapplied edits. Declining the confirmation, a failed read or a cancelled read leaves the settings unchanged.
- Apply sends the draft settings and leaves the affected outputs OFF. Output Setup changes selected groups independently, including load, polarity, voltage bounds and autorange. Check each group you intend to change. Enabling voltage limits requires both bounds. When changing load and bounds together, set the limit state explicitly.
- Output ON is a separate action and requires confirmation. Check the channel, load, levels and physical connections before enabling real output. For OFF, use the available channel or group control and check the result. Independent Output OFF does not require write authorization, but still requires identification and obeys the busy and Core safety checks. A busy job still holds the instrument. Use the instrument's physical safety controls if immediate action is required.

State controls show the available action based on confirmed readings. When state is unknown, choose an explicit allowed action. With mixed group output, use Turn All OFF.

## Use the Command Workbench

- Modulation in Waveform Setup offers AM, AM-DSSC, FM, PM, FSK, BPSK, PWM and Sum where supported. Choose a carrier, source and modulation parameters such as depth or deviation.
- Burst offers Counted and Gated modes. For Counted, set the count and timing, then choose the trigger source. For Gated, configure the supported gate parameters.
- Sweep offers Linear, Logarithmic and List. Use start, stop and sweep time for a range, or enter the frequencies and dwell for a list.
- Sync contains Sync Output and Phase Sync. Sync configuration and Sync ON are available in Simulate, with configuration planning in Dry-run. Supported Live contexts allow explicit Sync OFF.
- Bus Trigger is an action inside Waveform Setup. For example, choose Burst, Counted, then Bus as the trigger source. In supported modes, the same button appears beside a BUS trigger source in Tracking Counted Burst and Native Arbitrary Sequence. Bus Trigger sends a trigger to all channels waiting for BUS and does not wait for playback to finish. Editing a trigger field does not confirm the instrument's active source.
- System Information shows the selected model and available device information. Diagnostics explicitly drains a bounded number of error entries. Channel Status and Advanced Mode Readback show observed values when available.

Live restricts other-channel modulation, non-sine modulation shapes for AM, FM, PM, PWM and Sum, nonzero Burst start phase, explicit Trigger Delay, and external triggering for ordinary sweeps. The workspace explains unavailable actions.

## Work with two channels and synchronize phase

- Frequency Coupling and Voltage Coupling link settings across CH1 and CH2. Read Dual Channel Status before changing a coupled value if the relationship is unknown or stale.
- Enabling Voltage Coupling alone does not specify the resulting voltage. Read settings to confirm it. The coupled voltage update preview requires confirmed enabled coupling and compatible current settings for both channels.
- Tracking copies the reference channel's configuration and can invert it. Combine adds a selected source to the receiving channel. Release conflicting relationships explicitly before applying an independent change.
- Group Output controls both channels. Confirm Group ON explicitly. Switching may occur at different times on each channel.
- Phase Sync establishes a common phase reference. With the main outputs OFF, set the desired phases, synchronize, and enable output separately if needed. On a single-channel model, Phase Sync can synchronize the main waveform with an internal Sum signal. Read settings to check programmed phases.

Joint coupling, tracking, combine and group output are available in supported Simulate and Dry-run contexts.

## Use Arbitrary waveforms and native sequences

- In Arbitrary Waveform, select a CSV and inspect it before choosing Upload. Upload places the named segment in memory. To select it for playback, choose the source and name, set sample rate and output parameters, and Apply. Use Output ON only when you are ready.
- Use Arbitrary Memory to read the selected channel's catalog, including names and free points. For Clear All, expand Clear memory and confirm the destructive action.
- In Native Arbitrary Sequence, choose a name, Bus or External trigger, and add segments in playback order. Choose the playback control for each step, such as Once or Repeat. Use the step actions to move, duplicate or remove an entry. You can load or save version-one JSON without running it.
- Preview durations use the selected sample rate and known sample counts and repeats. A missing sample count or a trigger wait can leave the total unknown. Built-in waveforms may have a schematic preview. Dry-run does not verify memory capacity or referenced names.

## Choose a workflow

Open the Workflows category in the Command Workbench and select the operation you need.

- Quick Output Preset applies fixed Sine, Square or Triangle settings and leaves output OFF.
- Timed Output configures one waveform, enables it for the chosen duration, then turns it OFF. Use Category and a waveform button to replace the current choice.
- Output Cycle repeats ON and OFF on the existing waveform. Enter both durations and the cycle count. The last OFF duration is included.
- Amplitude Ramp steps the amplitude of a sine while output stays ON. Set start, stop, step, carrier frequency and dwell. Available in Simulate and Dry-run.
- Frequency Step runs a single native sine frequency list from start to stop, with the chosen step and dwell, including a dwell at the last point. It turns output OFF and returns to continuous frequency.
- Waveform Sequence runs up to 62 timed waveform entries in order. For example, add Sine for 1 s, Square for 2 s and Triangle for 1 s. Expand a card to change its duration or waveform parameters.
- Software Sequence combines up to 250 ordered operations and waits. Use Category to choose an operation, then configure its channel and parameters on the card. Enable loop to edit Loop count. Turning it off keeps the entered value for later use and runs the sequence once. The limits are 10,000 loops and 1,000,000 total step executions. Creating Arbitrary segments or native sequences requires one loop.

Timed Output, Waveform Sequence and Software Sequence support portable JSON. Loading replaces the draft after confirmation. For Software Sequence, a file with a loop count greater than one enables looping. Select each required upload CSV again before Review. Paths inside JSON do not grant file access.

## Preview, review and run

- In a waveform editor, Preview is theoretical. Use Settings or Readback when both are offered. Changing the source, view or range is local.
- For workflows, select Review to check the current draft offline. In Latest Result, the review plan and the latest successful execution appear separately. Review again after changing a setting.
- For reviewed workflows with a Preview panel, expand it to inspect the schedule. Output Cycle shows ON and OFF, up to the first three cycles. Amplitude Ramp and Frequency Step show values over scheduled time. Waveform Sequence shows each waveform in order with its duration. Software Sequence shows one loop with per-channel planned output states, scheduled waits and operations with unknown duration. Quick Output Preset and Timed Output show their plan in the review result.
- Scheduled time covers known waits and dwell, not guaranteed playback duration. Waveform and Software Sequence previews label known operating modes and trigger conditions. A BUS trigger is required for BUS-triggered waveforms; even a planned trigger does not confirm playback start or completion. Communication, unknown trigger waits and physical output timing are outside this estimate. Offline Review also cannot verify arbitrary memory or waveform references.
- Select Run, or Apply preset for Quick Output Preset, once Review passes. Confirm any workflow that enables output. Controlled outputs must already be OFF. If a channel is confirmed ON, turn it OFF explicitly first. Live writes require authorization, including sequences that only write OFF. Workflow settings are not automatically restored.

## Read results and stop a job

The host runs one foreground job across tabs. Stop requests cancellation at a supported checkpoint; it is not an emergency stop. Quick Output Preset cannot be stopped once it starts. Closing or disconnecting the browser alone does not stop a job.

- Check Job History for completion, cancellation or failure. Progress reflects completed execution units when available.
- Open a job or a readback source in Result Detail to inspect the original JSON. The summary shows the most relevant settings and errors. Long lists may be shortened in the summary.
- If a request times out, do not assume it was rejected. Wait for the current state to be reconciled and check the job result before explicitly retrying.
- After a stop or failure, wait for the final result. For workflows, check which channels were confirmed OFF in the cleanup result. If OFF could not be confirmed, verify the affected outputs directly before proceeding.

## Change preferences or close the WebUI

Appearance cycles through System, Light and Dark. Language switches between English and Traditional Chinese. Help opens the bundled guide with the current preferences. The Launcher has its own appearance and language controls.

If you opened the WebUI from the Launcher, stop any active work and check the outputs before choosing Quit.

- Quit stops new work, requests cancellation where available, and waits for existing work and cleanup. It does not send an extra Output OFF command and is not an emergency stop.
- If output is ON or cannot be confirmed OFF, including output from earlier Live contexts, the Launcher warns you. Verify the physical instrument before acknowledging the warning.
- If waiting for work to finish or temporary-file cleanup fails, keep the Launcher open. When work has finished, retry or use Return to controls from the context menu (right-click or F10) to check the outputs. An output-only cleanup failure retains the failed job and any output warning.
- If cleanup of an earlier instrument session cannot be confirmed, normal closure remains blocked even after a later successful operation. Retrying cannot close that completed session. Keep the Launcher open, check the instrument, and return to controls if needed.

To start a new session, open the Launcher and choose Start. If the host has been replaced, reload the page and reselect the device. Authorization and job results are local to the host session.

## Common questions

- Why is an action unavailable? Read the reason in the workspace header and check the selected mode, model, channel and confirmed relationships. Use a supported planning model in Simulate to explore capabilities safely.
- Why will Live commands not start? Submit the exact resource, confirm the detected model and backend, and use Authorize Live writes in Device options if the operation requires it. Check whether another tab has an active job.
- How do I know the output is OFF? Refresh Live Data for the intended device or check the instrument. An unknown, stale or failed reading, a planned state, and an attempted OFF do not establish confirmed OFF.
