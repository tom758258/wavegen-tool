# Wavegen WebUI

Run the local browser interface from a repository checkout using Python 3.10
or later. Install the project and the WebUI runtime into your development
environment:

```sh
python -m pip install -e .
python -m pip install fastapi uvicorn
python -m wavegen_tool_webui.server
```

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

For WebUI development, install HTTPX in the same development environment
and run the focused tests from the repository root:

```sh
python -m pip install httpx
python -m pytest tests/webui tests/architecture
```
