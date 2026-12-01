# Wavegen WebUI

The WebUI requires Python 3.10 or later. From a repository checkout, sync
the locked WebUI dependencies and start the server:

```sh
uv sync --locked --extra webui
uv run --locked --extra webui python -m wavegen_tool_webui.server
```

For a pip installation from the checkout, run `python -m pip install ".[webui]"`
and start it with `python -m wavegen_tool_webui.server`. The Python distribution
includes the browser assets.

Open the loopback URL printed by Uvicorn. The default port is 8030 and
`--port` can select another local port. The page starts in Live mode with no
resource selected. For hardware-free operation, choose Dry-run or Simulate
in Device Options and select a planning model. Channel Controls shows the
applicable channels, programmed waveform and active mode, readback validity,
and selected-channel output controls. Read Status is an explicit refresh;
there is no background instrument monitor. Dual-channel topology is observed
in Simulate, not Product Live.

Expand Command Workbench to browse commands by category, filter the current
category, and open a workspace. Available operations include system
information and capabilities, selected-channel Basic and Advanced readback,
Sine configuration, Output ON/OFF, Bus Trigger, bounded Diagnostics, and
dual-channel status in supported modes. Entries without an executable editor
display an unavailable reason. Dry-run displays supported command plans;
it does not change simulator or physical state. Live requires an explicitly
selected resource, exact identification, and Core Product Live admission.

Sine configuration leaves the selected output OFF. Output ON is explicit and
requires Live write authorization in Live mode, as does Bus Trigger. Output
OFF still requires the existing identity, safety and busy guards. An unknown
or stale readback is not confirmed OFF. Bus Trigger does not wait for playback
completion. Diagnostics drains error entries only on request and retains
bounded error codes, not arbitrary raw instrument text.

The workspace separates editable drafts, readback, and latest successful
results. Read-only results are readback, not applied settings. Live latest
results are scoped to the current successful identification; re-identifying
or leaving that connection keeps old results only in history. History and
selected detail are session-local and bounded; choosing an old result does
not change the current instrument state or draft.

The browser observes jobs through
[Server-Sent Events](http-contract.md#server-sent-events).
A notification that a job finished and its detailed result come from the
same job record. Disconnecting from the stream leaves the operation running.

Use the `dev` and `webui` extras together for focused tests from the
repository root:

```sh
uv run --locked --extra dev --extra webui pytest tests/webui tests/architecture
```
