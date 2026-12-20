# Contributing to Wavegen Tool

Contributions are welcome, including focused bug fixes, documentation,
hardware-free tests, CLI/Core improvements, and carefully reviewed instrument
support work. Keep each change narrow and read the documentation for the
component and contracts it affects.

## Development Setup

Work from the repository root with Python 3.10 or newer. The documented
environment uses `uv`:

```powershell
uv sync --all-extras --locked --link-mode=copy
```

Run the narrowest relevant hardware-free checks first. Follow the
[Testing Guidelines](testing-guidelines.md#what-to-test), report every check that was not
run, and do not substitute a simulator or dry-run result for hardware evidence.

The canonical broader development checks are:

```powershell
uv run python -m ruff check src tests
uv run python -m pytest tests -q -p no:cacheprovider --basetemp .tmp_tests/pytest
uv run python -m build
```

Run only the checks relevant to a focused change before expanding to these
broader commands. A small documentation or isolated regression change does not
automatically require the full suite and build.

## Architecture and Ownership

Wavegen Tool is one distribution with three import packages:

- `wavegen_tool_core` owns identity, model capabilities, support policy,
  request validation, SCPI/VISA behavior, simulation, and instrument safety.
- `wavegen_tool_cli` owns argument parsing, CLI rendering, exit behavior, and
  the Direct CLI and Worker adapters.
- `wavegen_tool_webui` owns the optional local web interface and its adapter.

Core must not import CLI or WebUI. Adapters must use Core rather than copying a
model registry, capability decision, SCPI path, VISA session, or safety rule.
Read the relevant files in [`docs/contracts/`](contracts/) before changing
Worker, subprocess orchestration, JSON/JSONL, or HTTP control/status behavior.

Validation runners and their Python helpers live in `scripts/`. They own
case selection, fixtures, observations, acceptance checks, and evidence. The
confirmed Real Live Full runner coordinates the bounded reset and records the
outcomes. Core owns the VISA session, instrument identity, SCPI primitives, and
output readback and safety checks. Product Live and Contributor Validation use
the same Core implementation for equivalent operations under their admitted
support scope. Use representative case parameters within the product's
supported capabilities.

The product works independently of these runners and external instrument
tools. Use an oscilloscope or another appropriate measurement setup when a
validation case requires physical evidence. Each case must still meet its
documented acceptance criteria.

## Testing Expectations

Every pull request needs relevant hardware-free validation. Documentation-only
changes and hardware-independent refactors normally need targeted static or
unit checks, not a physical instrument.

Real-instrument evidence is normally required when a change affects live model
support, instrument commands, waveform behavior, backend or transport scope,
identity checks, selected-channel behavior, output safety, VISA session or
cleanup behavior, or the live validation workflow. Discuss unusually broad or
risky validation scope with a maintainer before using hardware.

## General Contribution Workflow

For changes that can be fully verified without hardware:

1. Make the focused change.
2. Run the relevant targeted hardware-free tests or static checks.
3. Check formatting with `git diff --check`.
4. Check affected documentation links and public examples.
5. Open a focused pull request that states exactly what ran and what did not.

## Real-Instrument Validation Workflow

When hardware evidence is required, use this workflow:

```text
development
-> normal hardware-free tests
-> preflight-cli.ps1
-> live-cli-check.ps1 -PlanOnly
-> operator reviews the exact scope and resource
-> real live-cli-check.ps1
-> private/shareable artifacts
-> pull-request evidence
-> maintainer review
-> separate Product Live decision, when applicable
```

### Preflight

Run the hardware-free readiness check:

```powershell
.\scripts\preflight-cli.ps1
```

The existing parameters are:

| Parameter | Behavior |
| --- | --- |
| `-Suite` | `smoke` (default) or `full` |
| `-Modes` | Full only; selects a subset of the feature modes (see Real Live below). Combining it with Smoke fails |
| `-Target` | `all` by default, or one of `keysight-33510b`, `keysight-33512b`, `keysight-33521b` |
| `-Python` | Python executable; defaults to `.\.venv\Scripts\python.exe` |
| `-DebugArtifacts` | Also retain detailed raw artifacts in `private/` and sanitized command artifacts in `shareable/` (see Artifact Privacy) |
| `-OutputRoot` | Artifact root; defaults to `.tmp_tests\cli_preflight` |
| `-RunSuffix` | Run-directory suffix; the live runner passes a unique value to attribute its embedded Preflight report within `_preflight/run_*/` |
| `-RunPointerPath` | Pointer file in the live runner's private directory; Preflight writes its run directory name there so the runner locates the report by exact path without enumerating `_preflight` |

Preflight performs offline capability checks and per-channel dry-run and
simulator cases. It does not need a VISA resource and does not open hardware.

Running preflight manually is the recommended readiness step. The live runner
also invokes the target's preflight automatically before it proceeds, so a
contributor may see those cases run again.

### PlanOnly

Create the exact intended live plan before touching hardware. Set a
PowerShell session variable to the operator-selected VISA resource and pass
it explicitly to the validation script:

```powershell
$env:WAVEGEN_TOOL_RESOURCE = "USB0::...::INSTR"
```

```powershell
.\scripts\live-cli-check.ps1 `
  -Target keysight-33512b `
  -Connection usb `
  -Resource "$env:WAVEGEN_TOOL_RESOURCE" `
  -Backend system `
  -PlanOnly
```

`-Target`, `-Connection`, and `-Resource` are required. The target must be one
exact model ID; `all` is not accepted. For LAN PlanOnly and Real Live, use
`-Connection tcpip` and pass the selected `TCPIP...` resource. For USB, use
`-Connection usb` and pass the selected `USB...` resource. `-Backend` defaults
to `system`; for LAN, `-Backend '@py'` is also accepted by Full. Use the
same explicit resource and backend for PlanOnly and Real Full. The runner
also accepts `-Suite`, `-Modes` (Full only), `-Python`, `-DebugArtifacts`
and `-OutputRoot`. The live output root defaults to `.tmp_tests\cli_live`.

PlanOnly does not create a VISA resource manager, open VISA, perform hardware
I/O, or send live SCPI. The resource remains required so that the plan
represents the exact intended connection. PlanOnly console output and
shareable evidence redact it under the existing privacy policy. Debug
artifacts retain the exact value locally.

Review the target, connection, backend, channels, representative waveform,
planned cases, and safety statements before continuing.

### Real Live

Run the same command without `-PlanOnly` only after the operator is ready:

```powershell
.\scripts\live-cli-check.ps1 `
  -Target keysight-33512b `
  -Connection usb `
  -Resource "$env:WAVEGEN_TOOL_RESOURCE" `
  -Backend system
```

Before any hardware I/O, the runner displays the exact target, connection,
backend, resource, channels, cases, and safety plan. The operator can inspect
the exact resource before confirmation. Redirected standard input is rejected.
Press Enter to start or Ctrl+C to cancel.

The runner never scans, guesses, infers, or auto-selects a resource. Resource
discovery is a separate user-invoked Direct CLI diagnostic and is not part of
contributor validation.

Both runners accept `-Suite smoke|full`, defaulting to `smoke`.
For Full only, `-Modes` selects any of `static`, `modulation`, `burst`,
`sweep`, `list-sweep`, `output`, `arbitrary`, `sequence`, `software-sequence`,
`basic-workflows`, or `dual-channel`.
Omitting it selects all applicable families; Smoke plus Modes fails closed.
A subset PASS is not complete admission evidence. The same filtered recipes
are used by Preflight, PlanOnly, Real Live and reporting. Core-admitted
Arbitrary/Sequence validation remains contributor-only and needs separate
physical authorization. Before an actual volatile Clear, the operator must
type `CLEAR` after a new destructive-action warning.

Select `-Suite full -Modes basic-workflows` to validate the six Basic
Workflows independently. Preflight exercises their dry-run and simulator
results, plus Worker CANCEL and STOP over loopback with a simulator.
PlanOnly reports workflow output intent and keeps VISA closed. The live
runner uses the Contributor route and checks workflow results, instrument
status, safe-off cleanup, and the error queue automatically. Amplitude Ramp
remains excluded from Product Live and Worker Live.

Smoke is a
representative CLI Live sanity check: exact identity, stale-error drain,
capability-driven per-channel Sine configuration/readback, output OFF before
and after each channel, and a clean final error queue. Smoke never uses Output
ON. **smoke PASS != all implemented features validated**.

Full requires a readable Git HEAD and a clean working tree before creating
artifacts. Reports record that checked `git_head` and `git_clean=true`; a
changed HEAD or dirty tree before publishing PASS evidence fails the gate.
Scripts never stash, reset, or clean the working tree. Smoke has no clean-tree
requirement. Standalone Full preflight also requires Windows PowerShell Desktop
on Windows and project Python; it has no connection/backend parameters.

Full admission is limited to Windows PowerShell, the project's
`.venv/Scripts/python.exe`, an explicit operator-supplied USB or TCPIP (LAN)
resource with a matching `-Connection`, and an admitted backend: `system`
for USB or TCPIP, or `@py` for TCPIP only. Full rejects `@py` for USB,
`@bt`, and unknown backends before opening VISA or creating artifacts.
Product Live, Smoke and Real Full explicitly select `@ivi` for `system` and
`@py` for PyVISA-py through Core. Real Full also pins the selected wrapper in
each live child process, including identity, reset, commands and cleanup,
without changing the parent environment. `PYVISA_LIBRARY` cannot override the
selected wrapper or provide a custom IVI library path for Wavegen. A backend
load failure does not trigger fallback. PlanOnly describes the required wrapper
without loading it.
Detected `*IDN?` must exactly match `-Target`.
Neither suite scans, guesses, or recalls a setup. Smoke, Full Preflight, and
Full PlanOnly never reset the instrument. Real Live Full reconfigures the
instrument and does not restore the settings it had before validation: it
alone performs a bounded `*RST` before every independent case, after
safe-off checks, which also clears residual Tracking, Coupling, or Combine
state left by earlier operation, so no manual topology release is needed
before a run. It never resets between steps of the same case, and a failed
case is not reset again to mask the failure; cleanup success does not turn
a FAIL into a PASS. On dual-channel instruments every safe-off stage
(initial, before each case reset, case cleanup, and final) uses Group OFF
and confirms both outputs OFF before validation continues; single-channel
instruments keep per-channel OFF.

Before confirming Real Full, check the front-panel Sync BNC wiring and
disconnect sensitive equipment. A reset may briefly enable Sync. The runner
verifies Sync OFF before each reset and forces it OFF again after `*OPC?`.
Case cleanup and final cleanup require confirmed Sync OFF as well as the
existing main-output checks. A failed Sync OFF check fails the run. The
shareable report records the wiring confirmation and per-case Sync OFF
readback outcomes before reset, after reset, and during cleanup.

Full uses the same selected cases for Preflight, PlanOnly, and Real Live. CH1 covers
all eight static waveforms, internal AM (normal and DSSC), FM, PM, FSK, BPSK,
PWM, and Sum. It also covers Counted and Gated Burst, Linear and Logarithmic
Sweeps, List Sweeps, output settings, and explicit output ON/OFF.
The `output` family also includes Sync configuration and a dedicated Sync
ON/OFF readback case on CH1. Dual-channel targets add a CH2 Sync source case.
These cases check connector state and configuration by readback.
The static cases include representative duty cycle, symmetry, phase, high/low
levels, independent Pulse edges, and PRBS pattern. PWM uses a shared Pulse
edge. The List transition checks Sine, Square, Ramp, Triangle, and CW recovery.
Output configuration exercises High-Z and inverted polarity with limits and
autorange off, then sets 50 ohms and normal polarity with both enabled.

Core capabilities determine the channel count. Dual-channel models also
exercise CH2 status, Sine, AM, Immediate Counted Burst, Linear Sweep, List
transition, and output configuration and control. The runner checks that the
other output stays off. Cases sample representative combinations for each model.

For Real Full, verify the main output loads and Sync wiring before authorizing
the run. For the external Trigger/Gate cases listed by PlanOnly, prepare a scope
with a 50-ohm termination for the CH1 Output BNC and a separate source for
the rear-panel Ext Trig BNC. The Ext Trig
connector is chassis-referenced. Follow the target model's input and grounding
instructions and verify Trigger Out is disabled before connecting the source.
See the [Keysight Trueform operating and service guide](https://www.keysight.com/us/en/assets/9018-03714/service-manuals/9018-03714.pdf).

The runner prompts for equipment readiness while the output is off. Press
Enter to continue the case, or type `Skip` if you cannot perform the
observation. For External Counted Burst, send one requested edge and look
for three pulses followed by idle. For each Gate polarity, observe pulses
while the gate is active and their cessation when it becomes inactive.
The two External Sweep cases check for a steady start frequency, one sweep
with hold and return after the selected edge, and no sweep on the opposite
edge. On supported models, the two External Native Sequence cases check the
response to each trigger edge. Each observation has a fixed
window. The runner turns the output off and checks cleanup before asking for
`Yes` or `No`. Disable and disconnect the external source when prompted.
Only cases with explicit output authorization may enable the main output.
Arbitrary Clear requires separate typed `CLEAR` authorization.

The report identifies the case, channel, requested settings, status checks,
verification method, operator response, and cleanup result. A passed
`live-config` case establishes command and configuration acceptance.
`live-functional` records a confirmed behavior, such as output ON/OFF or
the operator-observed response. Related Advanced Mode configure steps use
`--verify-readback` to compare instrument settings. Software Sequence and
Basic Workflows check step order, output states, scheduled waits, and cleanup.
Dual Channel checks both channels' states and applicable settings.
Native Sequence checks the volatile catalog, selected name, trigger source
and applicable slope, and playback settings available through instrument
status. Dry-run and simulator checks cover the sequence descriptor, including
repeat and play-control settings. Routine output and trigger tests verify
command acceptance, instrument readback, and error-free execution. They do
not measure physical waveform frequency, amplitude, phase, distortion, or
segment timing.

Required failures, skipped or missing observations, unsuccessful cleanup,
unconfirmed OFF, a dirty or unbounded final error queue, or failed shareable
publication cause Full to fail. Failures attempt best-effort OFF.

Use `-Suite full` consistently for the admission sequence:

```text
preflight full PASS
+ PlanOnly full PASS
+ Real Live full PASS
+ all required cases PASS
+ cleanup PASS
+ outputs safe OFF
+ final error queue clean
+ shareable evidence PASS
```

Together these constitute formal admission evidence for the exact model at
that revision, covering the exercised Direct CLI scenarios in the reference
environment. Direct CLI Live evidence also covers the Core control paths
shared by Worker. Worker HTTP and lifecycle checks and the offline manifest
use their own automated tests.

Preflight uses hardware-free dry-run and simulator recipes. PlanOnly lists
the same intended inventory and explicitly reports `hardware_touched=false`
and `visa_io_performed=false` without constructing VISA or issuing live SCPI.

Scripts never change Product Live policy. Promotion still requires a separate,
explicit Core policy change; 33510B remains validation-pending. Evidence stays
in the sanitized `shareable/` artifacts.

## Artifact Privacy

Both runners default to a sanitized `shareable/report.json` and
`shareable/summary.md`. Add `-DebugArtifacts` to retain detailed raw command
artifacts in `private/` and sanitized command artifacts in `shareable/`.
The Live runner passes this option to its Preflight run.

Keep `private/` local. It can contain raw resources, identity data, logs, and
paths. Attach the complete generated `shareable/` directory, normally as a ZIP,
and preserve its metadata. If publication fails, the run fails and the runner
attempts to retain only the safe `private/error-summary.md`.

Never commit or publish a real VISA resource, serial number, raw IDN response,
private or link-local address, private hostname, personal filesystem path, or
unredacted lab diagnostic.

## Hardware Evidence in Pull Requests

Keep the pull-request body short and attach the complete generated
`shareable/` directory. A suitable summary is:

```text
Hardware validation

Target:
Connection:
Backend:
Validation revision:

Preflight: PASS / FAIL
PlanOnly: PASS / FAIL
Real Live: PASS / FAIL

Attached evidence:
shareable/
```

A failed run still has diagnostic value. Attach its generated shareable
evidence when available, and distinguish `PASS`, `FAIL`, `N/A`, skipped, and
planned-only cases. Do not describe an unexercised case as passing.

## Maintainer Evidence Review

Maintainers should confirm that:

- evidence corresponds to the exact model, connection, backend, and revision;
- detected identity and the expected-model guard match;
- planned and exercised cases are distinguishable and complete for the runner;
- all required cases have recorded outcomes, with no required passing case
  reported as `FAIL` or `N/A`;
- shareable evidence was generated successfully;
- no resource, serial, IDN, address, hostname, or local-path leak is present;
- selected-channel and safe output handling match the current runner contract;
- required cleanup and safe-OFF outcomes are recorded;
- the final required error queue is clean and did not reach its read limit.

Cleanup failure, inability to confirm a required safe-OFF result, or a dirty
final required error queue must not be accepted as passing Product Live
evidence. Preserve the shareable output from such a run for diagnosis.

## Product Live Decisions

Passing Full admission validation provides evidence eligible for a subsequent
Product Live decision for the exact model and revision:

```text
passing validation != automatic Product Live promotion
```

Product Live support requires an explicit, independent maintainer decision and
corresponding runtime metadata and public documentation changes. A passing
33510B validation run does not make that model Product Live. Do not introduce
automatic promotion, an evidence registry, a contributor database, a lifecycle
state machine, a bot, or a promotion workflow.

## Pull Request Checklist

- [ ] The change is focused and excludes unrelated cleanup.
- [ ] Relevant hardware-free checks were run and reported accurately.
- [ ] Documentation links and privacy-sensitive examples were checked.
- [ ] Public behavior and contracts changed only where explicitly in scope.
- [ ] Hardware evidence is included only when the change requires it.
- [ ] The complete generated `shareable/` directory is attached when needed.
- [ ] `private/` remains local and uncommitted.
- [ ] Evidence claims only the exact cases actually exercised.
- [ ] Failed, skipped, `N/A`, cleanup, and error-queue outcomes are not
      misrepresented as passing.
- [ ] Passing validation is not described as automatic Product Live support.
