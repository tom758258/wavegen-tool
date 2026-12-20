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

## Frontend Node Tests

The `frontend_node` tests exercise the WebUI frontend with Node.js and are
skipped when Node.js is unavailable, so a run without Node.js does not
exercise them. Run them from the repository root:

```powershell
uv run python -m pytest tests/webui -q -p no:cacheprovider -m frontend_node --basetemp .tmp_tests/frontend-node
```

Separate static WebUI checks, which the `frontend_node` command above
does not select, protect stable element identifiers, HTTP endpoint and
payload field names, and the offline Help bundle. Exercise changed WebUI
behavior with fake VISA or the Core simulator; see
[WebUI Change Rules](webui/web-ui-change-rules.md).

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

### Release Acceptance Prerequisites

- Use a complete, clean committed checkout, without sparse checkout, skip-worktree or assume-unchanged index flags.
- Run from the project `.venv` with 64-bit Python 3.13 including Tcl/Tk on Windows x64. The actual environment must match `uv.lock` (`uv sync --check --locked --all-extras`), and the versions in `pyproject.toml`, the installed distribution, the Desktop manifests and `uv.lock` must agree.
- Git, uv, npm, Windows PowerShell and PowerShell 7 are required. Node.js
  22.12 or later in the 22 series is the documented operating requirement.
  Python optimization must be disabled and `PYTHONPATH` unset or empty.
  External import paths are not allowed.

### Formal Acceptance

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

### Acceptance Process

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

### Reports And Release Artifacts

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

### Native Windows Review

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
synchronize their phases with output OFF, and verify the resulting settings
and output states. The dual-channel recipes share the software sequence path
so simulation retains dependent channel state. Validate intermediate joint
readbacks, explicit ON/OFF transitions, and confirmed group cleanup.
Independent write guards and group OFF failure paths are covered with
hardware-free tests.

`basic-workflows` checks expanded sequence order, scheduled waits, output
continuity during amplitude updates, List Sweep settings, presets, and
confirmed cleanup. Sine, Square, and Triangle configuration is checked by
readback at the step that applies it, including Square duty cycle. Preflight
also exercises CANCEL and graceful STOP on a local simulated Worker.
For Frequency Step, verify the frequency list
and dwell settings, configured start frequency, execution completion, trigger
restoration, and final OFF. Verify that Output ON precedes List initiation in
the instrument command tests. Physical playback order and dwell timing are
outside routine Full acceptance.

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
a PlanOnly inventory, and automatic Real Full verification of the applicable
settings, output states, and cleanup. Product Live and Contributor Validation
use the same required configuration readback for equivalent steps. Arbitrary
cases apply only to models that support Arbitrary and use the contributor live
route. The existing `sequence` mode covers native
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
Main output requires explicit case authorization and initial operator
approval. Real Live Full resets before each independent case. Reset or safe-off
failure fails the case and blocks subsequent cases. Verify best-effort OFF
after a failure after ON. Require preparation and affirmative observation for
External Trigger and External Gate cases. Keep the List-to-List-to-CW
transition intact. Native Sequence acceptance includes independent catalog,
selection, trigger, and playback-setting checks. Verify the descriptor in
hardware-free tests and fail Live cases when applicable readback is missing
or incorrect.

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
[Contributing](CONTRIBUTING.md). Raw private evidence remains local.

## Review Standard

Start with the narrowest relevant checks, then run broader hardware-free tests
when the risk and change justify them. Documentation-only work does not require
a full suite without a specific reason.

Report every failed, skipped, blocked, and unexecuted check. Describe
unsupported or untested scope honestly. A failed hardware run remains useful
diagnostic evidence, but it is not passing Product Live evidence. A simulator,
dry-run, PlanOnly run, or successful representative live case must not be used
to claim validation of feature families that were not exercised.
