# Wavegen Tool WebUI / Desktop User Guide

This guide is for operators who use either `Wavegen Tool.exe` or `wavegen-tool-webui-launcher.exe` to configure a supported waveform generator. Both provide the same local graphical interface and normal control workflow. Check [Supported Models](../core/supported-models.md) for the exact supported model, backend and operation scope.

## Choose Your Interface

The Windows release offers three operator-facing executables. All share the same waveform-generator Core; Browser WebUI and Desktop present the same graphical workflow.

| Executable | Interface | Best for |
| --- | --- | --- |
| `wavegen-tool.exe` | CLI commands | Terminal use, scripts, and automation |
| `wavegen-tool-webui-launcher.exe` | Browser WebUI | Graphical operation in a local browser |
| `Wavegen Tool.exe` | Desktop | Graphical operation in an application window |

This guide covers Browser WebUI and Desktop. For CLI instructions, open PowerShell in the extracted release folder and run `.\wavegen-tool.exe user-guide --lang en` to open the bundled offline CLI guide; an installed Python distribution provides `wavegen-tool user-guide --lang en` and the installed `wavegen-tool-webui-launcher`. The private `wavegen-tool-webui-host.exe` is managed by Desktop and the Launcher, not a fourth operator entry point; keep it and the shared `_internal` folder next to the other executables.

## What the WebUI / Desktop Interface Does

Use Wavegen Tool WebUI to configure a supported waveform generator, read channel settings and run timed operations. Start with Simulate to try the same controls without connecting an instrument. Use Dry-run to inspect a command plan and Live when you are ready to control an identified device.

## Start Desktop Or Browser WebUI

Extract the entire Windows ZIP to one folder first. Then:

- Desktop: open `Wavegen Tool.exe`. It starts and verifies its own local Host, then displays the controls directly; no separate Launcher Start is needed.
- Browser: open the Launcher and select Start. The default browser opens when WebUI is ready. If its tab closes, select the Launcher URL to reopen the same WebUI.
- The default port is 8030; automatic selection tries at most 100 consecutive ports. An occupied fixed port is not reused. Desktop accepts `& './Wavegen Tool.exe' --port 8031`; Browser Launcher provides port selection in its control window.

## Screen Overview

- Device / Resource shows the execution mode and the selected or identified device. Use its gear to change mode, model and connection settings.
- Live Data shows the latest observed waveform, operating mode, trigger source, output state and channel relationships when available. Refresh it explicitly with Read live data.
- Basic Controls provides Waveform Setup, Output Setup and output controls for each applicable channel. Before a device is selected, the display-only channel cards show unknown information.
- Show more commands opens the Command Workbench. Select a category, search the current category with Filter commands, then open a command. The search stays in effect when you change categories. Hide more commands preserves drafts and running jobs.
- The workspace header holds the actions for the selected command. Latest Successful Result displays results and current readback with separate labels. Job History and Result Detail let you inspect earlier jobs.
- The WebUI State, Command State and Device State indicators track WebUI availability, command progress and device data. Read the label alongside the color. Green signals ready or available, amber signals activity or attention, red signals an error, and gray signals idle or unread.

## Interface and Help

Appearance cycles through System, Light and Dark. Language switches between English and Traditional Chinese. Help opens the bundled guide with the current preferences. The Launcher has its own appearance and language controls.

- Help bundles the guide and Supported Models for offline reading. The contents links navigate sections; the model link opens a local page, and local navigation retains the theme.
- To read Help in another language, change the UI language and open Help again.
- Desktop opens the bundled Help in the system default browser with the current theme; keep Desktop running while reading its local pages.
- Optional online references need an internet connection.

## Connect a Device and Select a Mode

- Dry-run uses a selected planning model and generates command plans without device or simulator I/O.
- Simulate uses a selected planning model and an in-memory device. Its readings describe the simulator.
- Live requires an exact VISA resource, successful identification, and support for the detected model and requested operation. Configuration, Output ON and Bus Trigger require write authorization for the current selection.

The WebUI starts in Live with no selected resource. Use Supported Devices to check model and connection support.

- For Live, select System VISA for USB or LAN, or PyVISA-py for LAN.
- Scan device lists resources for explicit selection. A listed ASRL resource cannot be used for Live control; discovery does not grant identify or control support for it.
- You can also enter the exact address and press Enter to identify it.
- An unsubmitted edit locks operations for that resource until you confirm the edit or restore the previous selection.
- Clear resource in Device options clears the selection.

- Selecting a nonempty Live resource enables write authorization by default. Changing the backend requires reauthorization; use Authorize Live writes in Device options to check or change authorization.

## Supported Devices

- Keysight 33510B: two channels, up to 20 MHz; Simulate and Dry-run only. No Arbitrary support.
- Keysight 33512B: two channels, up to 20 MHz; supported Live operations, Simulate and Dry-run. Arbitrary in Simulate and Dry-run, up to 160 MSa/s.
- Keysight 33521B: one channel, up to 30 MHz; supported Live operations, Simulate and Dry-run. Arbitrary in Simulate and Dry-run, up to 250 MSa/s.

Applicable frequencies and other limits depend on waveform and settings.

See [Supported Models](../core/supported-models.md) for the complete model, backend and operation boundaries.

## Quick Start in Simulate

- Open Device / Resource and select the gear for Device options. Set Execution mode to Simulate and choose a Planning model, such as Keysight 33512B.
- Under Basic Controls, choose Waveform Setup for CH1. In the workspace, select Continuous and Sine.
- Enter 1000 Hz, 0.1 Vpp and 0 V offset. Select High Z for load. Apply saves these settings in the simulator with the output OFF.
- Select Read settings to load back compatible values, or Read live data to refresh the channel cards. Compare the observed settings with your draft in Latest Successful Result.
- To see the simulated output state change, choose Turn on and confirm. Refresh the readback, then explicitly choose Turn off and verify the state.

## Live Data

- Select Read live data to refresh explicitly; there is no background monitoring. Until a model is selected or identified, two channel placeholders show unknown state and disabled controls; confirmed models show applicable channels only.
- Check source, time and validity. Unknown, stale or failed reads are not safe-off; never substitute draft settings for readback. Dual-channel topology is observed only in Simulate.
- After changing or re-identifying a device, old results remain in Job History only; viewing them does not change the draft or device.

## Set a Waveform or Change Output

- In Waveform Setup, choose the channel, operating mode and waveform. Enter frequency, amplitude, offset and load where applicable. Use the units and limits beside each field.
- Read settings reads the applicable settings without writing to the instrument. Simulate supports full waveform, output and Sync settings readback; Live uses admitted Basic and Advanced readback.
- Only fresh, compatible values from the read are filled in, including partial results. Confirm before replacing unapplied edits. Declining the confirmation, a failed read or a cancelled read leaves the settings unchanged.
- Apply sends the draft settings and leaves the affected outputs OFF. Output Setup changes selected groups independently, including load, polarity, voltage bounds and autorange. Check each group you intend to change. Enabling voltage limits requires both bounds. When changing load and bounds together, set the limit state explicitly.
- Output ON is a separate action and requires confirmation. Check the channel, load, levels and physical connections before enabling real output.
- For OFF, use the available channel or group control and check the result.
- Independent Output OFF does not require write authorization, but still requires identification and obeys the busy and Core safety checks.
- A busy job still holds the instrument. Use the instrument's physical safety controls if immediate action is required.

State controls show the available action based on confirmed readings. When state is unknown, choose an explicit allowed action. With mixed group output in Simulate or Dry-run, use Turn All OFF.

## Command Workbench

Open operations by category; entries without an executable editor show the reason. The categories are Output, Waveform Setup, Channel Status, Sync, Dual Channel, Arbitrary, System and Workflows. Output contains Output Control and Output Setup; the following sections describe the main operating recipes.

### Modulation, Burst, Sweep, Sync and System Information

- Modulation in Waveform Setup offers AM, AM-DSSC, FM, PM, FSK, BPSK, PWM and Sum where supported. Choose a carrier, source and modulation parameters such as depth or deviation.
- In Operating Mode, choose Burst, then select Counted or Gated from Type. For Counted, set the count and timing, then choose the trigger source. For Gated, configure the supported gate parameters.
- Sweep offers Linear, Logarithmic and List. Use start, stop and sweep time for a range, or enter the frequencies and dwell (Immediate trigger only) for a list.
- Sync contains Sync Output and Phase Sync. Sync configuration and Sync ON are available in Simulate, with configuration planning in Dry-run. Supported Live contexts allow explicit Sync OFF.
- Bus Trigger is an action inside Waveform Setup. For example, choose Burst, Counted, then Bus as the trigger source. In supported modes, the same button appears beside a BUS trigger source in Tracking Counted Burst and Native Arbitrary Sequence. Bus Trigger sends a trigger to all channels waiting for BUS and does not wait for playback to finish. Editing a trigger field does not confirm the instrument's active source.
- System Information shows the selected model and available device information. Diagnostics explicitly drains a bounded number of error entries. Channel Status shows available channel observations. To read advanced-mode settings in Simulate or Live, use Read settings in Waveform Setup and inspect the available readback in Latest Successful Result or Result Detail. Advanced Mode Readback is not a separate workspace.

Live restricts other-channel modulation, non-sine modulation shapes for AM, FM, PM, PWM and Sum, nonzero Burst start phase, explicit Trigger Delay, and external triggering for ordinary sweeps. The workspace explains unavailable actions.

### Dual-Channel Operations and Phase Sync

- Frequency Coupling and Voltage Coupling link settings across CH1 and CH2. Read Dual Channel Status before changing a coupled value if the relationship is unknown or stale.
- Enabling Voltage Coupling alone does not specify the resulting voltage. Read settings to confirm it. The coupled voltage update preview requires confirmed enabled coupling and compatible current settings for both channels.
- Tracking copies the reference channel's configuration and can invert it. Combine adds a selected source to the receiving channel. Release conflicting relationships explicitly before applying an independent change.
- Group Output controls both channels. Confirm Group ON explicitly. Switching may occur at different times on each channel.
- Phase Sync establishes a common phase reference. With the main outputs OFF, set the desired phases, synchronize, and enable output separately if needed. On a single-channel model, Phase Sync can synchronize the main waveform with an internal Sum signal. Read settings to check programmed phases.

Joint coupling, tracking, combine, group output, Phase Sync and Dual Channel Status are available in supported Simulate and Dry-run contexts. Dual-channel topology is observed only in Simulate; in Dry-run, Dual Channel Status is a plan, not an observed state.

### Arbitrary Waveforms and Native Sequences

- In Arbitrary Waveform, select a CSV and inspect it before choosing Upload. Upload places the named segment in memory. To select it for playback, choose the source and name, set sample rate and output parameters, and Apply. Use Output ON only when you are ready.
- Use Arbitrary Memory to read the selected channel's catalog, including names and free points. For Clear All, expand Clear memory and confirm the destructive action.
- In Native Arbitrary Sequence, choose a name, Bus or External trigger, and add segments in playback order. Choose the playback control for each step, such as Once or Repeat. Use the step actions to move, duplicate or remove an entry. You can load or save version-one JSON without running it.
- Preview durations use the selected sample rate and known sample counts and repeats. A missing sample count or a trigger wait can leave the total unknown. Built-in waveforms may have a schematic preview. Dry-run does not verify memory capacity or referenced names.

### Workflows

Open the Workflows category in the Command Workbench and select the operation you need.

- Quick Output Preset applies fixed Sine, Square or Triangle settings and leaves output OFF.
- Timed Output configures one waveform, enables it for the chosen duration, then turns it OFF. Use Category and a waveform button to replace the current choice.
- Output Cycle repeats ON and OFF on the existing waveform. Enter both durations and the cycle count. The last OFF duration is included.
- Amplitude Ramp steps the amplitude of a sine while output stays ON. Set start, stop, step, carrier frequency and dwell. Available in Simulate and Dry-run.
- Frequency Step runs a single native sine frequency list from start to stop, with the chosen step and dwell, including a dwell at the last point. It turns output OFF and returns to continuous frequency.
- Waveform Sequence runs up to 62 timed waveform entries in order. For example, add Sine for 1 s, Square for 2 s and Triangle for 1 s. Expand a card to change its duration or waveform parameters.
- Software Sequence combines up to 250 ordered operations and waits. Use Category to choose an operation, then configure its channel and parameters on the card.
- Enable loop to edit Loop count. Turning it off keeps the entered value for later use and runs the sequence once. The limits are 10,000 loops and 1,000,000 total step executions. Creating Arbitrary segments or native sequences requires one loop.

Timed Output, Waveform Sequence and Software Sequence support portable JSON. Load JSON replaces the draft after confirmation; Save JSON stores the current settings. For Software Sequence, a file with a loop count greater than one enables looping. Select each required upload CSV again before Review. Paths inside JSON do not grant file access.

### Operating Example: Simulated Timed Output

- Confirm Simulate and a planning model, with CH1 confirmed OFF.
- Open Timed Output in Workflows. Choose Sine, 1000 Hz, 0.1 Vpp, 0 V offset, High Z, and two seconds.
- Review first; confirm the plan configures the waveform, enables output, waits and turns OFF. Then Run and confirm output enabling.
- Check Job History and cleanup at completion, confirm CH1 OFF, and refresh Live Data if needed. Simulation is not evidence of physical timing or measurement.

## Preview, Review and Run

- In a waveform editor, Preview is theoretical. Use Settings or Readback when both are offered. Changing the source, view or range is local.
- For workflows, select Review to check the current draft offline. In Latest Result, the review plan and the latest successful execution appear separately. Review again after changing a setting.
- For reviewed workflows with a Preview panel, expand it to inspect the schedule:
- Output Cycle shows ON and OFF, up to the first three cycles.
- Amplitude Ramp and Frequency Step show values over scheduled time.
- Waveform Sequence shows each waveform in order with its duration.
- Software Sequence shows one loop with per-channel planned output states, scheduled waits and operations with unknown duration.
- Quick Output Preset and Timed Output show their plan in the review result.
- Scheduled time covers known waits and dwell, not guaranteed playback duration. Waveform and Software Sequence previews label known operating modes and trigger conditions. A BUS trigger is required for BUS-triggered waveforms; even a planned trigger does not confirm playback start or completion. Communication, unknown trigger waits and physical output timing are outside this estimate. Offline Review also cannot verify arbitrary memory or waveform references.
- Select Run, or Apply preset for Quick Output Preset, once Review passes.
- Confirm any workflow that enables output.
- Controlled outputs must already be OFF. If a channel is confirmed ON, turn it OFF explicitly first.
- Live writes require authorization, including sequences that only write OFF.
- Workflow settings are not automatically restored.

## Job History, Result Detail and Stop

The host runs one foreground job across tabs. Stop requests cancellation at a supported checkpoint; it is not an emergency stop. Quick Output Preset cannot be stopped once it starts. Closing or disconnecting the browser alone does not stop a job.

- Check Job History for completion, cancellation or failure. Progress reflects completed execution units when available.
- Open a job or a readback source in Result Detail to inspect the original JSON. The summary shows the most relevant settings and errors. Long lists may be shortened in the summary.
- If a request times out, do not assume it was rejected. Wait for the current state to be reconciled and check the job result before explicitly retrying.
- After a stop or failure, wait for the final result. For workflows, check which channels were confirmed OFF in the cleanup result. If OFF could not be confirmed, verify the affected outputs directly before proceeding.

## Shutdown and Safety

Stop active work and confirm output state first. In Desktop use `Quit / Retry shutdown` from the Wavegen Tool menu; in Browser use the Launcher Quit. The following safety principles apply to both.

- Quit stops new work, requests cancellation where available, and waits for existing work and cleanup. It does not send an extra Output OFF command and is not an emergency stop.
- If output is ON or cannot be confirmed OFF, including output from earlier Live contexts, the application warns you. Verify the physical instrument before acknowledging the warning.
- If waiting for work to finish or temporary-file cleanup fails, keep the application open. When work has finished, use the interface-specific recovery steps below to retry or return to controls and check outputs. An output-only cleanup failure retains the failed job and any output warning.
- If cleanup of an earlier instrument session cannot be confirmed, normal closure remains blocked even after a later successful operation. Retrying cannot close that completed session. Keep the application open, check the instrument, and return to controls if needed.

### Desktop Recovery

- Use `Reopen Wavegen Tool` from the Wavegen Tool menu to reopen the same controls. If the Windows display process closes unexpectedly, the notification-area tray icon provides the same actions.
- After interrupted shutdown or pending cleanup, use `Return to controls` or `Quit / Retry shutdown` to resolve the original request; Reopen does not reconcile it.
- If Host startup identity is unverified, controls cannot be resumed. Retry safe shutdown, then restart Wavegen Tool.
- For unconfirmed output warnings, verify the physical instrument directly. A later successful job does not prove that an earlier unconfirmed session has closed safely.

### Browser Launcher Recovery

- Closing a browser tab does not close the Launcher or stop work. Select its URL to return to the same Host.
- If shutdown fails, keep the Launcher open and retry as instructed, or use its context menu (right-click / F10) to return to controls.

To begin a new session, reopen Desktop, or open the Browser Launcher and choose Start. After Host replacement, reload and reselect the device; authorization and results belong to the original session only.

## Common Questions

- Why is an action unavailable? Read the reason in the workspace header and check the selected mode, model, channel and confirmed relationships. Use a supported planning model in Simulate to explore capabilities safely.
- Why will Live commands not start? Submit the exact resource, confirm the detected model and backend, and use Authorize Live writes in Device options if the operation requires it. Check whether another tab has an active job.
- How do I know the output is OFF? Refresh Live Data for the intended device or check the instrument. An unknown, stale or failed reading, a planned state, and an attempted OFF do not establish confirmed OFF.
