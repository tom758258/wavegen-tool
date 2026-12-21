# Wavegen Tool CLI User Guide

This guide is for operators who receive the built CLI executable or an already-installed `wavegen-tool` command to configure a supported waveform generator. It focuses on normal command-line operation, execution modes and output safety. Check [Supported Models](../core/supported-models.md) for the exact supported model, backend and operation scope.

## Choose Your Interface

The Windows release offers three operator-facing executables. All share the same waveform-generator Core; Browser WebUI and Desktop present the same graphical workflow.

| Executable | Interface | Best for |
| --- | --- | --- |
| `wavegen-tool.exe` | CLI commands | Terminal use, scripts, and automation |
| `wavegen-tool-webui-launcher.exe` | Browser WebUI | Graphical operation in a local browser |
| `Wavegen Tool.exe` | Desktop | Graphical operation in an application window |

This guide covers the CLI. For graphical operation, use Browser WebUI or Desktop and its bundled offline Help. The private `wavegen-tool-webui-host.exe` is managed by Desktop and the Launcher, not a fourth operator entry point. Do not control the same physical instrument from separate processes at once.

## Start The CLI

Extract the entire Windows ZIP to one folder and keep all files with the shared `_internal` folder. Open PowerShell in the extracted folder and check the CLI:

```powershell
.\wavegen-tool.exe --help
```

Examples in this guide use the Windows executable form. An installed Python distribution provides the same commands as `wavegen-tool`; replace `.\wavegen-tool.exe` with `wavegen-tool` in each example.

## Open The User Guide

The guide opens offline in the default browser without starting WebUI or connecting to an instrument. English is the default language:

```powershell
.\wavegen-tool.exe user-guide
.\wavegen-tool.exe user-guide --lang zh-TW
.\wavegen-tool.exe configure-sine --help
```

Use `<command> --help` for the exact options of each command.

## Choose An Execution Mode

| Mode | Option | Behavior |
| --- | --- | --- |
| Simulate | `--simulate` | In-memory simulator without connection |
| Dry-run | `--dry-run` | Inspect SCPI plans without connection |
| Live | `--resource <exact resource>` | Explicit resource, subject to model and operation admission |

Dry-run and Simulate use a registered `--model` (default `keysight-33521b` when `--model` is omitted). Live uses detected IDN, not a model override; omit `--model` for live commands. For compatibility, waveform, Arbitrary, `configure-output` and `configure-sync` commands also accept the explicit former default `keysight-33521b` in Live; direct, dual-channel, workflow and software-sequence live commands reject an explicit `--model` before VISA access. See [Common Direct CLI Options](README.md#common-direct-cli-options) for the complete boundary. Offline results are not physical validation.

## First Simulated Run

Configure a 1 kHz, 0.1 Vpp sine; output remains OFF. One-shot simulated CLI invocations do not persist state across processes; use Worker for persistent simulation.

```powershell
.\wavegen-tool.exe configure-sine --simulate --model keysight-33521b --frequency-hz 1000 --amplitude-vpp 0.1
.\wavegen-tool.exe configure-sine --dry-run --model keysight-33521b --frequency-hz 1000 --amplitude-vpp 0.1
```

## Connect To An Instrument

| Backend | USB | TCPIP / LAN |
| --- | --- | --- |
| `system` | Yes | Yes |
| `@py` | No | Yes |
| `@bt` | No | No |

- Explicitly list resources, then set `WAVEGEN_TOOL_RESOURCE` to the exact selected instrument resource.
- Choose the corresponding backend: `system` selects IVI (`@ivi`), and `@py` selects PyVISA-py. There is no automatic backend fallback.
- `--live-only` opens resources and queries IDN; normal listing does not open instruments.
- All three models support Product Live within their capabilities. The 33512B requires the `system` backend; `@py` is not supported for that model.

```powershell
.\wavegen-tool.exe list-resources --backend system
.\wavegen-tool.exe list-resources --backend '@py'
.\wavegen-tool.exe identify --resource "$env:WAVEGEN_TOOL_RESOURCE" --backend system --json
.\wavegen-tool.exe identify --resource "$env:WAVEGEN_TOOL_RESOURCE" --backend '@py' --json
```

Choose one of the two identify examples; `@py` is TCPIP only.

## Output And Safety

- Check load, amplitude, offset, grounding and channel first.
- Ordinary configuration leaves affected outputs OFF. Main output can be enabled only through explicit `output --state on` or explicit execution of a workflow or Software Sequence that enables output.
- Explicitly turn off and read status when finished; unknown is not confirmed OFF.
- Ctrl+C or Worker Stop is not an emergency output-off action.

### Explicitly Authorized Live Sine Example

Run this example one stage at a time only after verifying safe wiring, grounding, termination and channel. It is not a default test.

Select the exact resource; confirm a supported Live model (33510B, 33512B or 33521B) and admitted CH1 operation. The example assumes an actual 50-ohm termination; select safe values for the real load.

```powershell
$env:WAVEGEN_TOOL_RESOURCE = "<your exact VISA resource>"
$backend = "system" # USB or TCPIP; use "@py" only for TCPIP
.\wavegen-tool.exe identify --resource "$env:WAVEGEN_TOOL_RESOURCE" --backend $backend --json
.\wavegen-tool.exe status --resource "$env:WAVEGEN_TOOL_RESOURCE" --backend $backend --channel 1 --json
```

Confirm identification, channel and current output state. Establish safe OFF before configuring the waveform and reading back status.

```powershell
.\wavegen-tool.exe configure-sine --resource "$env:WAVEGEN_TOOL_RESOURCE" --backend $backend --channel 1 --frequency-hz 1000 --amplitude-vpp 0.1 --offset-v 0 --load 50 --json
.\wavegen-tool.exe status --resource "$env:WAVEGEN_TOOL_RESOURCE" --backend $backend --channel 1 --json
```

Confirm successful configuration, output OFF and applicable readback such as frequency and amplitude. Only if the physical load and signal are safe and output is required, deliberately execute:

```powershell
.\wavegen-tool.exe output --resource "$env:WAVEGEN_TOOL_RESOURCE" --backend $backend --channel 1 --state on --json
.\wavegen-tool.exe status --resource "$env:WAVEGEN_TOOL_RESOURCE" --backend $backend --channel 1 --json
```

When finished or after a controllable failure, explicitly turn output OFF and verify:

```powershell
.\wavegen-tool.exe output --resource "$env:WAVEGEN_TOOL_RESOURCE" --backend $backend --channel 1 --state off --json
.\wavegen-tool.exe status --resource "$env:WAVEGEN_TOOL_RESOURCE" --backend $backend --channel 1 --json
```

Do not continue to Output ON after a failed step. If communication fails or OFF cannot be confirmed, use the instrument's physical safety controls and verify directly. An interrupted process does not guarantee OFF.

## System Information And Readback

`capabilities` describes planning capabilities; `status` and `readback-advanced` read current state. Independent waveform, output and sync readbacks (`readback-waveform`, `readback-output`, `readback-sync`) are available in Live within the model and connection scope, as well as in simulation; readbacks never change settings or output. `read-errors` consumes error-queue entries.

```powershell
.\wavegen-tool.exe capabilities --model keysight-33512b --json
.\wavegen-tool.exe status --simulate --model keysight-33512b --channel 2 --json
.\wavegen-tool.exe readback-waveform --simulate --model keysight-33512b --channel 2 --json
.\wavegen-tool.exe readback-output --simulate --model keysight-33521b --channel 1 --json
.\wavegen-tool.exe readback-sync --simulate --model keysight-33512b --json
```

## Basic Waveform Configuration

Sine, square, ramp, triangle, pulse, DC, noise and PRBS are supported in Live within the model and connection scope, as well as in Dry-run and Simulate. Use each `configure-* --help` for options. Channel defaults to 1, amplitude uses Vpp; match the load setting to the actual termination.

```powershell
.\wavegen-tool.exe configure-square --dry-run --model keysight-33521b --frequency-hz 1000 --amplitude-vpp 0.1 --duty-cycle-percent 50
.\wavegen-tool.exe configure-pulse --dry-run --model keysight-33521b --frequency-hz 1000 --pulse-width-s 0.0001 --amplitude-vpp 0.1 --edge-time-s 0.00000001 --load 50
```

## Modulation, Sum And Burst

AM, FM, PM, FSK, BPSK, PWM, Sum and counted/gated Burst depend on carrier and model and are supported in Live within that scope, including non-sine modulation shapes, other-channel modulation on dual-channel models, nonzero Burst start phase and explicit Trigger Delay. Supply complete option groups; consult Supported Models for model capabilities.

```powershell
.\wavegen-tool.exe configure-sine --dry-run --model keysight-33521b --frequency-hz 1000 --amplitude-vpp 0.1 --fm-frequency 5 --fm-deviation 100
.\wavegen-tool.exe configure-sine --dry-run --model keysight-33521b --frequency-hz 1000 --amplitude-vpp 0.1 --burst-count 3 --burst-period-s 0.1
```

## Frequency Sweep And List Sweep

Linear/logarithmic sweep uses start/stop frequencies and time and is supported in Live within the model and connection scope, including External triggering and explicit Trigger Delay. List Sweep accepts up to 128 frequencies; Immediate uses a shared dwell, Bus omits dwell and advances with a separate trigger.

```powershell
.\wavegen-tool.exe configure-sine-sweep --dry-run --model keysight-33521b --start-frequency-hz 1000 --stop-frequency-hz 10000 --spacing logarithmic --sweep-time-s 2 --amplitude-vpp 0.1
.\wavegen-tool.exe configure-sine-list-sweep --dry-run --model keysight-33521b --frequencies-hz '1000,3000,7000' --dwell-s 0.005 --trigger-source immediate --amplitude-vpp 0.1
```

## Output, Trigger And Sync

`configure-output` sets load, polarity, limits and autorange; `trigger` is instrument-wide Bus Trigger. Sync configuration and Sync ON/OFF are supported in Live within the model and connection scope.

```powershell
.\wavegen-tool.exe configure-output --dry-run --model keysight-33512b --channel 2 --load 1000 --polarity inverted
.\wavegen-tool.exe configure-sync --dry-run --model keysight-33512b --source-channel 2 --mode carrier --polarity inverted
.\wavegen-tool.exe output --resource "$env:WAVEGEN_TOOL_RESOURCE" --backend system --channel 1 --state off
```

## Dual-Channel Operations

Dual-channel models (33510B and 33512B) support applicable coupling, tracking, combine, group output, phase sync, dual-channel status and other-channel modulation in Live within the connection scope, as well as offline. Single-channel 33521B has no second channel. Confirm affected outputs OFF before configuring shared topology.

```powershell
.\wavegen-tool.exe configure-frequency-coupling --model keysight-33512b --dry-run --state on --mode ratio --ratio 2 --json
.\wavegen-tool.exe output --model keysight-33512b --simulate --channel all --state off --json
```

## Arbitrary And Sequences

33512B and 33521B support applicable Arbitrary operations in Live within the connection scope (33512B requires the `system` backend), as well as offline; the 33510B does not support Arbitrary. CSV upload is not playback; configuration and output enabling are separate, and playback configuration leaves output OFF.

Native Sequence differs from Software Sequence, which executes host-side JSON steps; both are supported in Live within the model and connection scope (native Sequence only on Arbitrary models).

```powershell
.\wavegen-tool.exe configure-arbitrary --name SINC --load-builtin --sample-rate-hz 1000000 --amplitude-vpp 1 --simulate
.\wavegen-tool.exe run-software-sequence --file sequence.json --dry-run --model keysight-33512b --json
```

Save the following UTF-8 document as `sequence.json`, then run the Dry-run command above. The plan should show configuration, ON, a one-second wait and OFF in order. Replace `--dry-run` with `--simulate` to execute in one simulator process; inspect cleanup at completion.

```json
{
  "version": 1,
  "loop_count": 1,
  "steps": [
    {
      "action": "configure-sine",
      "arguments": {
        "channel": 1,
        "frequency_hz": 1000,
        "amplitude_vpp": 0.1
      }
    },
    {
      "action": "output",
      "arguments": {
        "channel": 1,
        "enabled": true
      }
    },
    {
      "action": "wait",
      "arguments": {
        "seconds": 1
      }
    },
    {
      "action": "output",
      "arguments": {
        "channel": 1,
        "enabled": false
      }
    }
  ]
}
```

## Basic Workflows

Inspect the plan with Dry-run; use `--simulate` for offline execution, or an explicit resource for Live execution within the model and connection scope, including Amplitude Ramp. Affected outputs must start OFF; inspect cleanup at completion.

| Command | Example arguments |
| --- | --- |
| `run-timed-output` | `--file waveform.json --duration-s 2 --dry-run` |
| `run-waveform-sequence` | `--file waveforms.json --dry-run` |
| `run-output-cycle` | `--on-s 1 --off-s 1 --cycles 2 --dry-run` |
| `run-amplitude-ramp` | `--start-vpp 0.1 --stop-vpp 0.25 --step-vpp 0.1 --dwell-s 1 --dry-run` |
| `run-frequency-step` | `--start-frequency-hz 1000 --stop-frequency-hz 3000 --frequency-step-hz 1000 --dwell-s 1 --dry-run` |
| `apply-quick-output-preset` | `--preset square --dry-run` |

Save the following Timed Output JSON as `waveform.json`.

- Waveform Sequence uses up to 62 entries containing `waveform` and positive `duration_s`.
- Amplitude Ramp allows up to 124 points and 600 seconds scheduled dwell.
- Frequency Step allows up to 128 points.
- Presets do not enable output.

```json
{"action":"configure-sine","arguments":{"frequency_hz":1000,"amplitude_vpp":0.1}}
```

Save the following JSON as `waveforms.json` to plan two timed waveforms. The expected scheduled dwell is three seconds, excluding communication; execution must confirm OFF at completion.

```json
[
  {
    "waveform": {
      "action": "configure-sine",
      "arguments": {
        "frequency_hz": 1000,
        "amplitude_vpp": 0.1
      }
    },
    "duration_s": 1
  },
  {
    "waveform": {
      "action": "configure-square",
      "arguments": {
        "frequency_hz": 1000,
        "amplitude_vpp": 0.1
      }
    },
    "duration_s": 2
  }
]
```

```powershell
.\wavegen-tool.exe run-timed-output --file waveform.json --duration-s 2 --dry-run --json
.\wavegen-tool.exe run-waveform-sequence --file waveforms.json --dry-run --json
```

## Worker Automation

Worker command exposure differs from Direct CLI. The Worker also supports Live operation with an explicit resource and write authorization; check job results and output safety before shutdown.

Terminal 1: start the simulated Worker and leave it running.

```powershell
.\wavegen-tool.exe worker --mode simulate --control-port 8765
```

Terminal 2: wait for readiness, submit a command, check status, then stop the Worker.

```powershell
.\wavegen-tool.exe wait-ready --port 8765 --json
.\wavegen-tool.exe send-command --port 8765 --command status --context-json '{"mode":"simulate","planning_model_id":"keysight-33521b"}' --json
.\wavegen-tool.exe worker-status --port 8765 --json
.\wavegen-tool.exe worker-stop --port 8765 --json
```

## Common Problems And Stopping

| Problem | Action |
| --- | --- |
| Missing VISA runtime | Use offline mode or install the appropriate system VISA |
| Resource mismatch | Check the explicit resource, backend and model |
| Command rejected | Check `--help` and Supported Models |
| Uncertain output | Explicitly turn OFF and read back or verify manually under safe conditions |
| Help cannot open | Check complete extraction or reinstall the tool |

See the [CLI README](README.md) for detailed command arguments. For graphical operation, open the bundled WebUI / Desktop Help from Browser WebUI or Desktop.
