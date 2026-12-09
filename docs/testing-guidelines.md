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

Keep output off unless a separately approved test explicitly requires it. Do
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

## Validation Suite Contracts

Both CLI runners default to `-Suite smoke`; the only other suite is `full`.
`-Modes` applies only to `-Suite full`; explicitly combining it with Smoke fails
before artifacts or any VISA I/O. Full defaults to every applicable feature mode.
Available families include `static`, `modulation`, `burst`, `sweep`, `list-sweep`,
`output`, `arbitrary`, `sequence`, `software-sequence`, `basic-workflows`, and `dual-channel`. Selecting a subset
runs only those recipes and the shared identity, safe-off, error-queue and
cleanup checks. An explicitly requested unsupported Arbitrary/Sequence mode
for one model fails closed;
all-target preflight skips those recipes for models lacking the Core capability.
A subset PASS is not full-scope Product Live admission evidence.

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

Full preflight and PlanOnly share the Real Full canonical inventory, but remain
hardware-free (`hardware_touched=false`, `visa_io_performed=false`). Check
required CH1 observations, the representative CH2 set, capability-driven
channels, reference-environment and dirty-Git rejection, artifact privacy,
and representative failure paths. Static Pulse covers independent edges while
PWM covers shared edges. Full reports bind to a checked clean Git HEAD. Smoke
remains usable with a dirty working tree.
Do not duplicate waveform parameter boundary permutations in runner tests.

Admission evidence requires preflight Full PASS + PlanOnly Full PASS + Real
Full PASS, all required cases PASS, cleanup PASS, outputs safe OFF, a clean
bounded final error queue, and shareable evidence PASS. This covers the exact
model and revision's exercised Direct CLI scope under Windows PowerShell,
project Python, and the selected backend with a matching explicit resource:
`system` (explicit IVI wrapper) for USB or TCPIP (LAN), or `@py` for TCPIP
only. Real Full pins the wrapper for every live child, without changing the
parent environment or ordinary Product Live/Smoke resolution. PlanOnly does
not load it. Evidence from one backend/transport combination does not
establish another.
Required FAIL/N/A, missing cases, cleanup errors, unconfirmed OFF, dirty or
unbounded final queue, and shareable generation failure must fail the gate.
Only output-control and operator-confirmed observation cases may enable output.
Real Live Full resets before each independent case (not between its steps);
reset or safe-off failure fails that case and blocks subsequent cases.
Verify best-effort OFF after a failure after ON, and require an affirmative
observation for a functional pass. Keep the List-to-List-to-CW transition intact.

Only a complete applicable Full run can be considered for a separate Product
Live policy decision; selected-mode subsets and contributor-only Arbitrary
cases never automatically qualify. Hardware-free testing is not real evidence.
Full PASS is eligible evidence for a separate Product Live policy decision,
never automatic promotion. 33510B stays validation-pending until an explicit
Core policy change. Use the existing private/shareable evidence boundary.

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
