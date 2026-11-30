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
in Device Options, select a planning model, and submit a Sine configuration.
Dry-run displays the planned commands. Simulate applies the settings to the
Core simulator and reads back the resulting status. Live identification and
configuration require an explicitly selected resource and the existing Core
Product Live policy. Sine configuration leaves the selected output off.

The browser observes jobs through
[Server-Sent Events](http-contract.md#server-sent-events).
A notification that a job finished and its detailed result come from the
same job record. Disconnecting from the stream leaves the operation running.

Use the `dev` and `webui` extras together for focused tests from the
repository root:

```sh
uv run --locked --extra dev --extra webui pytest tests/webui tests/architecture
```
