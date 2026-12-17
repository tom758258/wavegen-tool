# Wavegen Tool Core

`wavegen_tool_core` is the instrument-facing authority for Wavegen Tool. It
owns model identity, capabilities, request admission, command planning,
VISA/backend behavior, simulation, and hardware safety. The CLI and
WebUI packages are adapters over Core; they must not create parallel identity,
capability, SCPI, VISA, or safety implementations.

## Purpose and Ownership

Core owns:

- exact live identity parsing and registered-model resolution;
- model capabilities, including channel count and frequency limits;
- request and configuration validation;
- static waveform, modulation, burst, sweep, List Sweep, output, status,
  trigger, and error-queue behavior;
- selected-channel, coupling, tracking, and output-safety rules;
- resource transport and backend normalization;
- live VISA session execution and cleanup;
- hardware-free dry-run plans and simulator behavior.

Core is the final authority for support, capabilities, live admission, and
instrument safety. Validation performed by an adapter does not authorize a
request that Core rejects.

## Package Contents

This table is not exhaustive; private modules are omitted.

| Module | Responsibility |
| --- | --- |
| `__init__.py` | Public package surface (`__all__`) |
| `identity.py`, `capabilities.py` | Exact identification, registered models and capabilities |
| `backends.py`, `transport.py`, `visa.py` | VISA, SCPI, admission and safety |
| `simulator.py` | Hardware-free simulation |
| `arbitrary.py`, `dual_channel.py` | Arbitrary and dual-channel operations |
| `software_sequence.py`, `basic_workflows.py` | Host sequences and workflows |
| `action_arguments.py`, `errors.py` | Shared arguments and structured errors |

## Adapter Boundary

The dependency direction is:

```text
CLI   -> Core
WebUI -> Core
```

Core must not import `wavegen_tool_cli` or `wavegen_tool_webui`. Adapters own
input parsing, presentation, serialization, and adapter-specific lifecycle
behavior. Core owns instrument-facing behavior and returns structured results
or structured errors.

`wavegen_tool_webui` is the implemented optional HTTP/WebUI adapter used by the browser and Desktop. Its HTTP behavior is defined by the [WebUI contract](../contracts/wavegen-webui-api-contract.md); Python integrations should use the public Core API rather than WebUI internals.

## Identity and Model Registry

Core's vendor registry defines stable vendor IDs, display names, canonical
manufacturer names, and manufacturer aliases. The registered vendor `keysight`
has the display name `Keysight`, the canonical manufacturer
`Keysight Technologies`, and the alias `Agilent Technologies`. Each model
entry connects a model ID, canonical model name, and display name to a
registered vendor. Keysight has three model entries.

- `keysight-33510b` (`33510B`)
- `keysight-33512b` (`33512B`)
- `keysight-33521b` (`33521B`)

- Live identification and discovery use the same Core lookup.
- Core resolves the manufacturer reported by `*IDN?` to a vendor, then matches the reported model within that vendor.
- Manufacturer matching is exact after case and whitespace normalization, including registered manufacturer aliases.
- Model matching is exact after ignoring case and surrounding whitespace.
- Core rejects duplicate or conflicting registry entries and fails closed on unknown, malformed, unsupported, or mismatched live identities.
- Discovery only reports the model's classification.
- Live control also requires admission under the applicable Core support policy.

A dry-run or simulator can use an explicitly selected registered planning
model. That selection does not establish the identity of a physical
instrument. Normal live operation uses the exact detected identity; an
expected model can only guard that result, never override it.

## Capabilities and Selected Channels

Capabilities are registry-owned Core data:

| Model | Channels | Shared sine/square/pulse/noise frequency limit |
| --- | ---: | ---: |
| 33510B | 2 | 20 MHz |
| 33512B | 2 | 20 MHz |
| 33521B | 1 | 30 MHz |

Every selected-channel request is checked against the resolved profile.
Channel 2 is rejected for the one-channel 33521B.

On a two-channel live instrument, independent state-changing operations fail
closed unless frequency coupling, voltage coupling, Channel 1 tracking, and
Channel 2 tracking are all reported off. Core never disables coupling or
tracking automatically. Read-only status does not require this independent
channel guard.

Waveform and output configuration turn off only the selected channel and leave
it off. Enabling output is a separate, explicit operation.

## Explicit Dual-Channel Operations

`run_dual_channel(action, arguments, model=...)` plans a command. To execute
in simulation, use `run_dual_channel(action, arguments, resource=...,
backend=..., resource_manager_factory=...)` with a simulator factory. For
contributor live validation, use `run_dual_channel(action, arguments,
resource=..., backend=..., support_policy_mode="validation",
expected_model_id=...)` against the exact contributor-validation model.
The [CLI guide](../cli/README.md#dual-channel-operations) documents the
commands and the [Worker contract](../contracts/wavegen-worker-contract.md#dual-channel-arguments)
defines structured arguments. The normal independent-channel guard is not
bypassed for independent writes. Coupled updates require both outputs OFF.
Group OFF confirms both outputs without changing topology. Software sequences
use the same operations and confirm affected outputs OFF on cleanup without
silently disabling coupling, tracking or Combine.

## Workflow Observation and CSV Inspection

- The public `run_software_sequence` and `run_basic_workflow` APIs accept an optional `progress_callback` receiving immutable `WorkflowProgress` snapshots at actual preflight, step and cleanup checkpoints.
- This is observation only; the existing result, exception and cancel event remain authoritative. `inspect_arbitrary_csv` returns immutable `ArbitraryCsvInspection` statistics and bounded indexed samples from the existing upload parser without VISA.
- See [Core integration](#core-integration) for the callback and preview contracts.

## Dry-run, Simulator, and Live Modes

Dry-run validates a registered planning model, selected channel, requested
configuration, and safety constraints, then returns the ordered SCPI plan. It
does not create a VISA resource manager, open a resource, query `*IDN?`, send
SCPI, or change hardware.

The simulator provides deterministic, process-local, hardware-free state. The
standalone CLI supports registered profiles and independent channel state for
two-channel models. A new standalone CLI process starts with fresh state;
direct callers can preserve state by reusing the simulator objects supplied by
the simulator module. Simulator behavior is not hardware validation.

Live operations validate the resource transport and backend before opening the
single explicit resource. Core resolves exact identity and applies the
applicable support and safety checks before operation-specific live I/O. There
is no model override or automatic backend fallback. `system` explicitly
selects IVI (`@ivi`); `@py` explicitly selects PyVISA-py. If the requested
backend cannot load, the operation fails.

## VISA and Backend Boundary

Direct identify and control operations admit only USB and TCPIP/LAN resources:

| Selector | Core backend identity | Live transport scope |
| --- | --- | --- |
| omitted, empty, or `system` (case-insensitive) | `system_visa` | USB and TCPIP/LAN |
| `@py` | `pyvisa_py` | TCPIP/LAN only |
| `@bt` | `pyvisa_bt` | No Product-open or validation-open scope |

An installed VISA runtime does not grant model or connection support. Resource
discovery is a separate, explicit diagnostic operation; it does not expand the
identify/control boundary. Live-only discovery checks USB, TCPIP and ASRL
candidates on the `system` backend and TCPIP candidates only on `@py`;
discovering an ASRL resource does not grant identify or control support for it.

## Output Safety and Fail-closed Behavior

Core rejects missing metadata, unsupported transports or backend combinations,
malformed or unsupported identities, expected-model mismatches, unavailable
channels, invalid parameter combinations, unsafe coupling/tracking state, and
verification failures. It does not use `*RST`, preset, or setup recall as part
of normal operation.

Identification and read-only diagnostics do not enable output. Configuration
does not enable output implicitly. The instrument-wide trigger operation sends
one `*TRG` and is not a selected-channel operation.

## Public Package Surface

The supported top-level import boundary is `wavegen_tool_core`. It exposes the
configuration and result types, structured errors, identity and backend
helpers, simulator primitives, and Core operations for identification,
resource listing, status, error-queue reads, waveform configuration, sweeps,
output, bus triggering, Sync configuration and output, Arbitrary operations
and CSV inspection, dual-channel operations, Software Sequences, Basic
Workflows, advanced-mode and settings readback, and sine amplitude updates,
including the `plan_*` planning exports (`plan_dual_channel`,
`plan_software_sequence`, `plan_basic_workflow`) alongside their `run_*`
counterparts. The complete export list is `__all__` in
`wavegen_tool_core/__init__.py`. This README is a public API overview with
minimal call shapes; complete signatures are defined by the code and the
contracts.

Some model-registry, capability, and multi-profile simulator helpers remain in
their focused Core submodules. Downstream adapters should prefer the package
root where an operation is exported and must not import underscore-prefixed
implementation helpers or construct SCPI directly.

## Testing

Core tests are hardware-free by default. Use dry-run, simulator, or fake VISA
sessions for planning, validation, routing, safety, and error-path coverage.
See the repository [Testing Guidelines](../testing-guidelines.md).

## Independent Settings Readback

- Core exports `query_waveform_settings` (`WaveformSettingsResult`), `query_output_settings` (`OutputSettingsResult`) and `query_sync_settings` (`SyncSettingsResult`).
- These query current settings independently of the configuration result, without writes, output changes, unit changes, or error-queue draining.
- Waveform and Output are channel-scoped; Sync is instrument-scoped and returns the actual source channel.
- Basic waveform readback returns the active function and applicable settings only; amplitude retains its reported unit, voltage levels are in volts, and phase is normalized to degrees.
- Advanced Mode readback retains its active-only contract and reports Burst phase in degrees.
- When `internal_function` is `prbs`, the existing `internal_frequency_hz` field represents bit rate in bit/s; valid AM depth up to 120% is readable without expanding configuration admission.
- These settings readback operations are available in simulation and explicit contributor live validation, not Product Live. For simulation, pass `resource=...` with `resource_manager_factory=...` using a simulator factory; for contributor live validation, pass `resource=...` with `support_policy_mode="validation"`.
- Existing status, Arbitrary catalog and dual-channel inspection retain their own contracts.

## Core Integration

`wavegen_tool_core` is the shared instrument boundary for the CLI and future
adapters. A caller supplies operation inputs and handles presentation; Core
owns identity, capability lookup, request admission, SCPI planning and
execution, VISA/backend handling, simulation, and instrument safety.

### Public Import Boundary

Core is installed by the single root `wavegen-tool` distribution and imported
as `wavegen_tool_core`. Core must not import the CLI or WebUI packages.

Prefer names exported from the package root for configuration/result types,
structured errors, identity and backend helpers, simulator primitives, and
instrument operations, including Arbitrary, dual-channel, Software Sequence,
Basic Workflow, Sync, advanced-mode and settings-readback operations and the
`plan_*` planning exports. The complete export list is `__all__` in
`wavegen_tool_core/__init__.py`; this overview gives minimal call shapes, and
complete signatures are defined by the code and the contracts. Focused
helpers that are not exported, including the full model/capability registry and multi-profile simulator factory, remain in
their Core submodules. Underscore-prefixed helpers and internal SCPI builders
are not adapter APIs.

Adapters must not reimplement model matching, capability decisions, SCPI,
VISA sessions, selected-channel guards, or output safety.

### Planning Model and Physical Identity

Dry-run and simulator callers select one exact registered model ID:

- `keysight-33510b`
- `keysight-33512b`
- `keysight-33521b`

This is a planning identity only. It must not be presented as the detected
identity of physical hardware.

For live operation, Core opens only the explicit resource and queries `*IDN?`.
The response must contain exactly four non-empty fields. In normal Product
mode, its manufacturer/model must resolve to a Product Live scope. The explicit
contributor validation mode may additionally admit the registered 33510B route.
Accepted manufacturers are `Keysight Technologies` and
`Agilent Technologies`.

An expected model ID supplied by an adapter is a guard. It must equal the
canonical model ID resolved from the live identity. It cannot replace or
override that identity.

### Capability Lookup and Admission

Resolve a canonical model ID before capability lookup or model-specific
planning. Core owns the current channel counts and frequency limits described
in [Supported Models](supported-models.md).

Validate the complete request before hardware writes. Admission includes the
model, channel, waveform values, voltage representation, modulation or burst
option group, sweep/list parameters, output settings, trigger routing, and all
applicable safety constraints. Invalid partial option groups and mutually
exclusive modes fail before execution.

The CLI defaults selected-channel commands to Channel 1, but callers must still
pass the selected channel to Core. Channel 2 is invalid for 33521B. On a
two-channel live instrument, Core queries frequency coupling, voltage coupling,
and both tracking states before independent state-changing operations. Any
enabled, indeterminate, or failed guard fails closed; Core does not change
those states.

### Support Policy

Normal Product Live support is limited to 33512B and 33521B. The registered
33510B profile supports hardware-free planning and has a validation-only
contributor route. That route does not authorize normal Product Live operation
and cannot update support metadata automatically.

Callers must not infer support from a related model, successful dry-run,
simulator behavior, a VISA resource string, or an installed backend.

### Dry-run Boundary

Dry-run validates the selected registered model and returns a structured,
ordered command plan with `executed` false. It must not create a VISA resource
manager, open a resource, query identity, send SCPI, or mutate a device.

Use dry-run for inspection and hardware-free tests. Do not describe it as
real-instrument validation.

### Arbitrary Operations

`run_arbitrary(command, arguments, model=...)` plans without VISA. Use
`run_arbitrary(command, arguments, resource=..., backend=...,
resource_manager_factory=...)` with a simulator factory to execute in
simulation. Physical VISA execution is limited to Core's explicit contributor
validation mode: pass `resource=...` with
`support_policy_mode="validation"`.
The command and argument keys use
the [Worker Arbitrary contract](../contracts/wavegen-worker-contract.md#command-arguments).
Core opens the CSV for upload. Use `read_arbitrary_sequence_file(path)` when
the sequence document comes from a local JSON file.

- Use the public `inspect_arbitrary_csv(path, preview_max_points=2000)` helper for file-only inspection.
- It uses the same CSV parser as upload and returns an immutable `ArbitraryCsvInspection` with `sample_count`, `min_sample`, `max_sample`, `allocation_points` (128-point alignment), `preview_representation` and `preview`.
- Statistics use the parsed Float32 values.
- Preview entries are (zero-based index, value) pairs in index order: `samples` returns all samples when they fit the budget, `min-max` retains endpoints and interior bucket extrema within the budget, and `none` returns no samples.
- The budget is 0 (statistics only) or an integer from 4 to 10000.
- Invalid files and budgets raise `WaveformParameterError`.
- Inspection does not access VISA, mutate the simulator or validate model support, available instrument memory, name conflicts or physical playback.
- Upload still validates the file and instrument independently; adapters should retain the inspected file content unchanged until upload.

- Use the selected-channel memory catalog and free-point query for metadata.
- Uploads require the selected output to be off and do not change the selection.
- For USB waveform uploads, Core adds time based on the encoded binary block size to the VISA timeout for both the write and the completion query.
- Core restores the original timeout before reading back the upload or handling a transfer failure.
- Configure and clear operations turn off the selected output.
- Confirm a clear with `confirm_clear=True`.
- A clear reloads the default Arbitrary waveform.
- Consult the [Keysight Trueform Programming Guide](https://www.keysight.com/us/en/assets/9018-03714/service-manuals/9018-03714.pdf) for the underlying DATA, FUNCtion, FORMat, and TRIGger command semantics.

### Software Sequences

Call `run_software_sequence(document, model=...)` for a hardware-free plan.
Supply `resource=...` with `resource_manager_factory=...` using a simulator
factory to execute the same document in simulation, or `resource=...` with
`support_policy_mode="validation"` and `expected_model_id=...` for contributor
live validation. See the [document format](../contracts/wavegen-worker-contract.md#software-sequences).

- Call `run_basic_workflow(action, arguments, model=...)` to plan a named basic workflow.
- Use `resource=...` with `resource_manager_factory=...` for simulation, the normal Core execution options for admitted live execution, or `support_policy_mode="validation"` with `expected_model_id=...` for contributor live validation.
- The argument object uses the [Worker workflow fields](../contracts/wavegen-worker-contract.md#basic-workflows) with output confirmation handled by the calling adapter.
- Core callers can pass a `threading.Event` as `cancel_event` to `run_software_sequence` or `run_basic_workflow`; it is checked between operations and wakes a wait.

- Both functions accept an optional `progress_callback` receiving an immutable `WorkflowProgress` snapshot.
- Executed runs report phases `preflight`, `execution` and `cleanup`, each with `checkpoint` of `started` or `completed`.
- Execution snapshots include 1-based `current_loop`, `current_step` and `current_action`; those fields are None outside execution. `completed_step_executions`, `execution_units` and `completed_loops` use the existing counters.
- Only successful steps advance the completed counts.
- Frequency Step reports the single native List operation, not estimated frequency-point progress.
- Planning calls do not invoke the callback.
- Invalid requests may fail before any observation; preflight failures do not start execution.
- Cleanup completion means the cleanup attempt returned, not that OFF was confirmed.
- The existing result or exception is authoritative.

- Callbacks run synchronously on the calling thread and must be fast, nonblocking, and must not perform instrument I/O or reenter Core.
- Ordinary callback exceptions are isolated; KeyboardInterrupt is not ignored.
- Use the existing cancel event to request cancellation.
- Keep only the latest snapshot if displaying progress; do not accumulate unbounded history.
- A slow callback can delay execution or cleanup.
- No CLI or Worker progress events are added by this Python API.
- For amplitude updates, `update_sine_amplitude` requires an enabled sine in Vpp and uses the detected channel, load, and offset to validate the single voltage write.
- The calling workflow owns final safe-off cleanup.

Core validates the whole sequence before the first setting write and verifies
that the outputs it will control start OFF. A Bus trigger expands the initial
check to every main output. Each step uses its existing Core operation with
its own instrument session. Other controllers can change the instrument
between steps, and host waits do not confirm completion of instrument
triggers or waveform playback.

Core tracks each channel before attempting ON and tries to turn it OFF and
verify readback at completion, failure, or controllable interruption. Failed
cleanup is reported even when all steps completed. Earlier settings and
Arbitrary memory changes persist unless an operator changes them.

### Simulator Boundary

Simulator mode uses Core's in-memory resource manager and state. Registered
profiles provide deterministic planning and selected-channel behavior; callers
that need state across calls must reuse the same simulator state/factory.

The Worker is a separate adapter with its own command contract. Its dry-run and
simulator requests accept registered planning model IDs. The first admitted
simulate job binds one persistent model-aware Core simulator state; dry-run
does not bind it, and later requests cannot silently switch models.

Worker live admission follows Core Product support. Detected identity remains
authoritative and an optional `expected_model_id` is only a mismatch guard.
Do not infer Worker command exposure from the broader Direct Core/CLI surface.

### Live Resource and Backend Boundary

Live callers must provide one exact resource. Core classifies and validates the
resource transport and normalized backend before creating a resource manager:

| Selector | Normalized backend | Direct live transport scope |
| --- | --- | --- |
| omitted, empty, or `system` (case-insensitive) | `system_visa` | USB, TCPIP/LAN |
| `@py` | `pyvisa_py` | TCPIP/LAN only |
| `@bt` | `pyvisa_bt` | None |

`system` explicitly selects IVI (`@ivi`); `@py` explicitly selects PyVISA-py.
`PYVISA_LIBRARY` cannot override the selected wrapper or specify a custom VISA
library for Wavegen. Backend load failures do not trigger fallback. GPIB,
ASRL, PXI, VXI, unknown
transports, and unsupported backend/transport combinations are rejected for
direct identify and control.

Normal live control must not scan, guess, infer, or auto-select a resource.
Resource enumeration happens only when a caller explicitly invokes the
resource-listing diagnostic. Live-only discovery checks USB, TCPIP and ASRL
candidates on the `system` backend and TCPIP candidates only on `@py`;
discovering an ASRL resource does not grant identify or control support for
it. Listing a resource does not admit it for direct control.

### SCPI Planning and Execution

Core owns command construction, ordering, writes, bounded queries,
verification, timeout/session handling, and cleanup for its operations.
Adapters own argument parsing, user confirmation, text/JSON/JSONL rendering,
process exit mapping, and adapter-specific artifacts.

Live state-changing operations configure only the selected channel. Waveform
and output configuration begin by turning that output off and leave it off.
Only an explicit output-on operation enables output. Identification, status,
error reads, and configuration do not implicitly enable output, and Core does
not use `*RST`.

For system VISA USB sessions, cleanup also attempts return-to-local before
closing the resource and resource manager. Cleanup failures remain structured
Core errors and must not be hidden by an adapter.

## Related Documentation

- [Core integration](#core-integration)
- [Supported models](supported-models.md)
- [CLI guide](../cli/README.md)
- [Testing guidelines](../testing-guidelines.md)
- [Worker contract](../contracts/wavegen-worker-contract.md)
