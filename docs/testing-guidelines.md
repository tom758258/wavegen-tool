# Testing Guidelines

Wavegen Tool tests protect public APIs, instrument-safety boundaries, support
policy, CLI behavior, validation artifacts, and documented integration
contracts. Default tests and validation paths are hardware-free.

## What To Test

Test stable behavior and boundaries, including:

- public Core imports, request validation, identity resolution, capability
  lookup, selected-channel behavior, and fail-closed support decisions;
- CLI parsing, exit behavior, human output where contract-relevant, and
  machine-readable JSON or JSONL output;
- dry-run planning, including the selected model/channel, ordered commands,
  output state, invalid option groups, and safety decisions;
- deterministic simulator workflows and independent channel state;
- transport/backend admission and the absence of fallback;
- fake-VISA live paths for identity, writes, queries, verification, cleanup,
  and error handling;
- validation runner admission, planned/exercised case status, confirmation,
  artifacts, sanitization, and redaction;
- output-off defaults, explicit output-on, coupling/tracking guards, and the
  absence of implicit reset, preset, or recall;
- documentation structure that affects users, such as required files, links,
  support status, command names, and privacy boundaries.

Real hardware is appropriate only for explicitly approved validation of live
behavior. Documentation-only and hardware-independent changes normally require
only focused hardware-free checks.

## What Not To Freeze

Do not write tests that depend on:

- exact README prose, sentence wording, paragraph order, or Markdown layout;
- complete documentation snapshots, line counts, or incidental example order;
- internal helper or local-variable names that are not a public boundary;
- decorative terminal spacing or wording that is not an operator contract;
- incidental dictionary ordering outside a documented schema;
- simulator output as proof of physical-instrument behavior;
- model, connection, backend, channel, or feature scope that Core does not
  explicitly register and admit.

Prefer structural assertions: a link target exists, a public export remains
available, a schema field has the documented meaning, a command plan is
correct, a safety invariant holds, or an unsupported combination fails closed.

## Documentation Tests

Documentation checks should verify stable, user-relevant facts:

- required documentation files exist and important relative links resolve;
- the root README points to Core, CLI, supported-model, contributor, and
  testing entry points;
- model, feature, Worker, connection, and backend claims match current Core,
  CLI, contracts, and validation scripts;
- warnings distinguish dry-run, simulator, PlanOnly, and real hardware;
- live examples use an operator-selected explicit resource or, for Direct CLI,
  the operator-set `WAVEGEN_TOOL_RESOURCE`; none imply scanning or auto-selection;
- tracked text contains no real resource, serial, raw IDN, private address,
  private hostname, or personal filesystem path;
- evidence wording distinguishes planned cases from cases actually exercised.

Do not require exact natural-language paragraphs unless the exact text is
itself a legal, safety, privacy, or public contract requirement.

## Instrument Safety Tests

Tests that cover instrument-facing behavior should confirm that:

- identification and read-only diagnostics do not change waveform state or
  enable output;
- waveform and output configuration turn the selected output off and leave it
  off;
- output-on occurs only through an explicit operation;
- Channel 2 is rejected for one-channel profiles;
- two-channel state-changing operations fail closed when coupling or tracking
  is enabled, indeterminate, or cannot be queried;
- unsupported identity, transport, backend, parameter, and expected-model
  combinations fail before unsafe execution;
- normal instrument control and hardware-free validation do not use `*RST`,
  preset, or setup recall; Real Live Full alone resets before each independent
  case with output-off checks and bounded completion confirmation;
- cleanup and error-queue failures remain visible rather than being converted
  into passing results.

Use fake resources to verify exact write/query ordering and failure paths.
Do not use private lab equipment for default test execution.

## Hardware-Free and Live Boundaries

Dry-run validates a registered planning model and produces a command plan
without creating a VISA resource manager, opening a resource, sending SCPI, or
performing hardware I/O.

The simulator provides deterministic in-memory behavior. It does not prove
physical timing, analog performance, firmware behavior, transport behavior, or
real-instrument support.

PlanOnly is also hardware-free. It requires an explicit resource to describe
the intended operator scope, but it must not open VISA, perform hardware I/O,
or send live SCPI.

Real validation must be explicit, opt-in, bounded, interactive where the runner
requires confirmation, and use an operator-supplied resource. Direct CLI Live
may use an operator-set `WAVEGEN_TOOL_RESOURCE` when `--resource` is absent;
Worker Live and validation scripts retain explicit resource arguments. Normal
control and validation must never infer, guess, scan, or auto-select a resource.
Resource enumeration is allowed only when a user explicitly invokes the
dedicated discovery diagnostic; it is not unattended live admission.

The separately initiated Real Live Full suite is not a default test.
Normal CLI, Worker, dry-run, simulator, and preflight paths do not perform
its reset. Keep output off unless a separately approved test explicitly requires it. Do
not use `*RST` in hardware-free tests or normal operation. Real Live Full
resets before each independent case after checking all outputs are off and
verifies `*OPC?` and safe-off state before proceeding. Do not make tests depend
on a private lab resource, and never
commit the real resource, serial, raw IDN, private address, hostname, or local
path.

## Product Independence

For changes to the product and validation boundary, build a distribution
and install its wheel in a clean environment outside the source tree. Exercise
Core imports, the installed CLI in dry-run and simulation, a simulated Worker
job, and the WebUI with its published extra. Use fake VISA for instrument
control checks. This environment needs only the product's published dependencies.

## Release Acceptance

Formal release acceptance always runs the complete hardware-free suite in the
current run: the fixed `pytest tests -m "not hardware"` command (only
explicitly `hardware`-marked cases may be deselected; unexpected deselection,
skips, missing or zero cases block acceptance), then the Desktop Node tests.
Results from earlier runs, caches or CI are never reused, and there is no
test-mode selection. After the tests pass, acceptance builds once from a
source snapshot bound to the checked clean HEAD, verifies distribution
metadata and entry points, installs the wheel and sdist in separate clean
environments with the packaged runtime and `manifest --json` smoke, runs the
extracted Windows smoke and the hardware-free `-PlanOnly` check with its
built-in Preflight, and finally re-verifies HEAD, the working tree, whitespace
and the four original artifact hashes. A failed required stage returns
non-zero, marks later stages `not_run`, and stops handover; only artifacts
from the same passed run are staged, with hashes re-verified after copying
and again after Draft download.

Daily CI remains focused, with no full-suite step: on pull requests and
`main` pushes, the quality job (Ruff lint, WebUI JavaScript check and the
`frontend_node` Node tests) always runs, while the remaining jobs
(pytest-linux, pytest-windows, windows-validation and windows-desktop) are
triggered by path filters for the directly affected areas. The Windows
desktop job keeps the real build, artifact structure, CLI/help and basic native
Launcher/Desktop start/stop checks; complete isolated installation and deep
Worker/Host verification belong to formal acceptance. Path filters cover only
directly affected files by job responsibility, so a change triggers the jobs
that actually test it without expanding into unrelated jobs or omitting a
direct dependency's tests. The release-acceptance entry boundaries (unknown
parameters, output-root limits) and the link-deletion boundaries (symbolic
links and Windows junctions are never descended into) are covered by the
existing Linux packaging area in daily CI and, on Windows, by formal
acceptance's complete hardware-free suite; daily CI adds no step for them.

### Release acceptance prerequisites

- Use a complete, clean committed checkout, without sparse checkout, skip-worktree or assume-unchanged index flags.
- Run from the project `.venv` with 64-bit Python 3.13 including Tcl/Tk on Windows x64. The actual environment must match `uv.lock` (`uv sync --check --locked --all-extras`), and the versions in `pyproject.toml`, the installed distribution, the Desktop manifests and `uv.lock` must agree.
- Git, uv, npm, Windows PowerShell and PowerShell 7 are required. Node.js
  22.12 or later in the 22 series is the documented operating requirement.
  Python optimization must be disabled and `PYTHONPATH` unset or empty.
  External import paths are not allowed.

### Formal acceptance

Every formal acceptance run executes the complete hardware-free test suite in
that run; results from earlier runs, caches or CI are never reused. There is
no test-mode selection. The fixed pytest command is:

```powershell
.\.venv\Scripts\python.exe -E -s -m pytest tests -q -rs -m "not hardware" `
  --strict-markers -p no:cacheprovider -p scripts._required_pytest `
  --basetemp <run>\pytest-no-hardware --junitxml <run>\release-pytest.xml
```

Only cases explicitly marked `hardware` may be deselected. Unexpected
deselection, skips, missing or zero cases, and failures block acceptance.
Desktop Node tests run after pytest. Optional `-OutputRoot` selects the
acceptance output directory below `.tmp_tests/`.

### Acceptance process

1. Verify the clean committed HEAD, Windows x64 tools, the actual locked
   Python 3.13 environment and version agreement.
2. Run the fixed full no-hardware pytest once, then the Desktop Node tests.
3. Build once from a source snapshot bound to the checked HEAD, using the
   shared builders, `uv build` constraints and locked npm installation.
4. Verify the ZIP layout, runtime, licenses, wheel/sdist names, versions,
   distribution metadata and wheel entry points.
5. Install the wheel and source distribution in two separate clean
   environments and run the packaged runtime smoke, including
   `manifest --json`.
6. Test the extracted Windows executables from a path with spaces and
   non-ASCII characters.
7. Run the existing `-PlanOnly` validation with its built-in Preflight using
   the synthetic test resource, verifying `hardware_touched=false` and
   `visa_io_performed=false`. No instrument is connected.
8. Re-verify HEAD, the clean working tree, whitespace and the four original
   artifacts.

Any required stage failure returns a non-zero exit, marks later stages
`not_run`, and stops formal handover. Ordinary `bundle`, `desktop` and
`release` builds do not run the full tests and do not claim acceptance.

### Reports and release artifacts

- `report.json` and `summary.md` record the commit, version, test results,
  each stage's status and duration, and the SHA-256 of the four original
  artifacts (Windows ZIP, wheel, source distribution and `checksums.txt`).
- Only artifacts from the same passed acceptance run are staged for upload.
  Staging copies are re-verified against the report hashes before upload,
  and the optional Draft path re-verifies the downloaded artifacts and
  report for the same commit. Wrong-commit, failed, missing or
  hash-mismatched artifacts are refused.
- Node TAP and stderr are retained locally in `release-node.txt` and
  `release-node.stderr.txt` even on test failure; raw test logs are not
  uploaded.
- Keep the notice and license files with the Windows program.
- Verify the SHA-256 hashes in `checksums.txt` against the delivered files.

### Native Windows review

Perform these checks on the same revision, with simulation or dry-run selected
and without a connected instrument.

**Visual checks**

1. Open the extracted Electron and browser launchers.
2. Check the window and taskbar icons at normal and higher display scaling.
3. Resize the window, switch themes and languages, and open both offline Help pages.

**Functional checks**

1. Run a Dry-run and a Sim operation.
2. Toggle simulated output on to exercise the quit warning, return to controls, then turn simulated output off and quit.
3. Confirm the owned Host port closes.
4. Try an occupied fixed port and verify that the app reports the startup failure.

### GitHub Actions: Build Windows

The **Build Windows** GitHub Actions workflow runs on demand.

| `build_mode` | Download contents |
| --- | --- |
| `bundle`, `desktop` | Download ZIP containing a ZIP whose root is `wavegen-tool/` |
| `release` (default), `release-acceptance` | Windows ZIP, wheel, source archive and `checksums.txt` directly, without a version directory |

Downloads are named `wavegen-tool-windows-<build_mode>-<short-sha>` and
retained for 30 days. Acceptance reports are uploaded separately with an
`-report` suffix.

**Draft release and publication**

The `create_draft` option defaults to off. Creating a draft requires:

- An explicit request on `main`.
- `release-acceptance` mode.
- A passing acceptance report for the same commit and artifact hashes.
- Remote `main` still at the accepted commit; if `main` has advanced, the
  draft is refused.
- No existing release or tag for the version; the draft tag is named
  `v<version>`, and an existing `v<version>` release or tag is refused
  rather than overwritten.

Complete the native Windows review before publishing, which remains a separate action.

## Validation Suite Contracts

### Modes

Both CLI runners default to `-Suite smoke`; the only other suite is `full`.
`-Modes` applies only to `-Suite full`; explicitly combining it with Smoke fails
before artifacts or any VISA I/O. Full defaults to every applicable feature
mode. Available families are:

- `static`
- `modulation`
- `burst`
- `sweep`
- `list-sweep`
- `output`
- `arbitrary`
- `sequence`
- `software-sequence`
- `basic-workflows`
- `dual-channel`

Selecting a subset runs only those recipes and the shared identity, safe-off,
error-queue and cleanup checks. An explicitly requested unsupported
Arbitrary/Sequence mode for one model fails closed; all-target preflight
skips those recipes for models lacking the Core capability. A subset PASS is
not full-scope Product Live admission evidence.

`dual-channel` is applicable only to two-channel models. An explicit selection
on a single target without two-channel capability fails closed; all-target
Preflight skips it for that model. Single-channel phase synchronization
belongs to `static`: configure a primary sine and an internal Sum sine,
synchronize their phases with output OFF, then observe the bounded summed
signal and confirm CH1 OFF. The simulator verifies configuration, sequence
ordering and readback, not physical phase alignment. Joint sequence cleanup
has a representative `software-sequence` case. The dual-channel recipes share the existing inventory
and software sequence path so simulation retains dependent channel state.
Real Live observations require both channel connections, interactive approval
and confirmed group OFF. They must not be executed without authorization.
Independent write guards and group OFF failure paths are covered with
hardware-free tests; no simulation result extends Product Live support.

`basic-workflows` checks expanded sequence order, scheduled waits, output
continuity during amplitude updates, List Sweep settings, presets, and
confirmed cleanup. Its Preflight also exercises CANCEL and graceful STOP
on a local simulated Worker. Real Live observations apply to workflow output
and use the existing Contributor safeguards.
For Frequency Step, verify the configured start frequency while output is OFF
and confirm Output ON precedes LIST initiation. Use a scope in the authorized
Real Live case to check the frequency order, first and last dwell, absence of
a repeated pass, and final OFF.

Smoke remains a representative Sine sanity check and never enables output:
`smoke PASS != all implemented features validated`.

When adding or changing an instrument feature, explicitly review its directly
relevant Core/CLI/Worker checks and whether existing Preflight, PlanOnly and
Real Live recipes cover it. Update the affected validation recipes or document
why they remain deliberately deferred; lack of hardware does not prevent
preparing bounded recipes with fake VISA and hardware-free plans. Test the
changed boundary, shared integration and necessary safety gates rather than
adding unrelated permanent matrices. Contributor-only Arbitrary/Sequence
validation does not grant Product Live permission. A Clear recipe lists the
potentially destructive operation in PlanOnly and requires separate explicit
confirmation immediately before its Real Live command. No unattended Clear.

Full includes `software-sequence` by default. To check only its feature
cases, pass `-Suite full -Modes software-sequence`. The mode uses one CLI
invocation per sequence, with hardware-free dry-run and simulation checks,
a PlanOnly inventory, and operator-confirmed Real Full observation when an
output is enabled. Arbitrary cases apply only to models that support Arbitrary
and use the contributor live route. The existing `sequence` mode covers native
Arbitrary sequences. Software Sequence execution does not reset the instrument.
The bounded Real Live Full reset is performed by the runner before each
independent case, including cases selected through `-Modes software-sequence`.
A mode subset provides evidence for the selected feature only.

### Admission

Full preflight and PlanOnly share the Real Full canonical inventory, but remain
hardware-free (`hardware_touched=false`, `visa_io_performed=false`). Check
required CH1 observations, the representative CH2 set, capability-driven
channels, reference-environment and dirty-Git rejection, artifact privacy,
and representative failure paths. Static Pulse covers independent edges while
PWM covers shared edges. Full reports bind to a checked clean Git HEAD. Smoke
remains usable with a dirty working tree.
Do not duplicate waveform parameter boundary permutations in runner tests.

Admission evidence requires all of the following:

- preflight Full PASS + PlanOnly Full PASS + Real Full PASS;
- all required cases PASS;
- cleanup PASS;
- outputs safe OFF;
- a clean bounded final error queue;
- shareable evidence PASS.

This covers the exact model and revision's exercised Direct CLI scope under
Windows PowerShell, project Python, and the selected backend with a matching
explicit resource:
`system` (explicit IVI wrapper) for USB or TCPIP (LAN), or `@py` for TCPIP
only. Product Live, Smoke and Real Full use the same explicit Core wrapper
selection without fallback. Real Full also pins the wrapper in every live
child without changing the parent environment. PlanOnly does not load it.
Evidence from one backend/transport combination does not establish another.
Required FAIL/N/A, missing cases, cleanup errors, unconfirmed OFF, dirty or
unbounded final queue, and shareable generation failure must fail the gate.
Only output-control and operator-confirmed observation cases may enable output.
Real Live Full resets before each independent case (not between its steps);
reset or safe-off failure fails that case and blocks subsequent cases.
Verify best-effort OFF after a failure after ON, and require an affirmative
observation for a functional pass. Keep the List-to-List-to-CW transition intact.

### Evidence

Only a complete applicable Full run can be considered for a separate Product
Live policy decision; selected-mode subsets and contributor-only Arbitrary
cases never automatically qualify. Hardware-free testing is not real evidence.
Full PASS is eligible evidence for a separate Product Live policy decision,
never automatic promotion. 33510B stays validation-pending until an explicit
Core policy change. Use the existing private/shareable evidence boundary.

## Test Output Locations

Run pytest from the repository root. Put intentional test and validation
artifacts under `.tmp_tests/`. Do not write generated evidence into tracked
documentation or source directories.

Validation artifacts follow the existing `private/` and `shareable/` policy in
[Contributing](#contributor-workflow). Raw private evidence remains local.

## Review Standard

Start with the narrowest relevant checks, then run broader hardware-free tests
when the risk and change justify them. Documentation-only work does not require
a full suite without a specific reason.

Report every failed, skipped, blocked, and unexecuted check. Describe
unsupported or untested scope honestly. A failed hardware run remains useful
diagnostic evidence, but it is not passing Product Live evidence. A simulator,
dry-run, PlanOnly run, or successful representative live case must not be used
to claim validation of feature families that were not exercised.

## Contributor Workflow

Contributions are welcome, including focused bug fixes, documentation,
hardware-free tests, CLI/Core improvements, and carefully reviewed instrument
support work. Keep each change narrow and read the documentation for the
component and contracts it affects.

### Development Setup

Work from the repository root with Python 3.10 or newer. The documented
environment uses `uv`:

```powershell
uv sync --all-extras --locked --link-mode=copy
```

Run the narrowest relevant hardware-free checks first. Follow the
[Testing Guidelines](#what-to-test), report every check that was not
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

### Architecture and Ownership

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

### Testing Expectations

Every pull request needs relevant hardware-free validation. Documentation-only
changes and hardware-independent refactors normally need targeted static or
unit checks, not a physical instrument.

Real-instrument evidence is normally required when a change affects live model
support, instrument commands, waveform behavior, backend or transport scope,
identity checks, selected-channel behavior, output safety, VISA session or
cleanup behavior, or the live validation workflow. Discuss unusually broad or
risky validation scope with a maintainer before using hardware.

### General Contribution Workflow

For changes that can be fully verified without hardware:

1. Make the focused change.
2. Run the relevant targeted hardware-free tests or static checks.
3. Check formatting with `git diff --check`.
4. Check affected documentation links and public examples.
5. Open a focused pull request that states exactly what ran and what did not.

### Real-Instrument Validation Workflow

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

#### Preflight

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

Preflight performs offline capability checks and per-channel dry-run and
simulator cases. It does not need a VISA resource and does not open hardware.

Running preflight manually is the recommended readiness step. The live runner
also invokes the target's preflight automatically before it proceeds, so a
contributor may see those cases run again.

#### PlanOnly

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

#### Real Live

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
runner uses the Contributor route, with the existing preparation prompt,
required observations, safe-off checks, and error queue. Amplitude Ramp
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
Neither suite scans, guesses, recalls a setup, or changes coupling/tracking
automatically. Smoke, Full Preflight, and Full PlanOnly never reset the
instrument. Real Live Full alone performs a bounded `*RST`
before every independent case, after safe-off checks; it never resets between
steps of the same case.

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

For Real Full, prepare a scope with a 50-ohm termination for the CH1 Output
BNC and a separate source for the rear-panel Ext Trig BNC. The Ext Trig
connector is chassis-referenced. Follow the target model's input and grounding
instructions and verify Trigger Out is disabled before connecting the source.
See the [Keysight Trueform operating and service guide](https://www.keysight.com/us/en/assets/9018-03714/service-manuals/9018-03714.pdf).

The runner prompts for equipment readiness while the output is off. Press
Enter to continue the case, or type `Skip` if you cannot perform the
observation. For External Counted Burst, send one requested edge and look
for three pulses followed by idle. For each Gate polarity, observe pulses
while the gate is active and their cessation when it becomes inactive.
Bus and Timer Burst and Sweep, including Sweep Hold/Return, and Bus List
progression also require operator observation. The two External Sweep cases
check for a steady start frequency, one sweep with hold and return after the
selected edge, and no sweep on the opposite edge. Each observation has a fixed
window. The runner turns the output off and checks cleanup before asking for
`Yes` or `No`. Disable and disconnect the external source when prompted.
Only the dedicated output-control case and confirmed observation cases use
Output ON.

The report identifies the case, channel, requested settings, status checks,
verification method, operator response, and cleanup result. A passed
`live-config` case establishes command and configuration acceptance.
`live-functional` records a confirmed behavior, such as output ON/OFF or
the operator-observed response. Mode parameters returned by configuration commands describe normalized request
values. Related Full Suite configure steps opt into `--verify-readback` and
independently compare the applicable Advanced Mode settings. Instrument status
continues to provide independent readback only for its existing fields.
Dry-run cannot verify readbacks; simulator checks are not physical evidence.
Physical observations verify behavior without calibrating output frequency,
amplitude, or jitter.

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

### Artifact Privacy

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

### Hardware Evidence in Pull Requests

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

### Maintainer Evidence Review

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

### Product Live Decisions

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

### Pull Request Checklist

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
