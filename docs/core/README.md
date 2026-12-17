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
- See [Core Integration](integration.md) for the callback and preview contracts.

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

## Validation

Core tests are hardware-free by default. Use dry-run, simulator, or fake VISA
sessions for planning, validation, routing, safety, and error-path coverage.
See the repository [Testing Guidelines](../testing-guidelines.md).

```powershell
uv run python -m pytest tests/core -q -p no:cacheprovider --basetemp .tmp_tests/core
```

## Independent Settings Readback

- Core exports `query_waveform_settings` (`WaveformSettingsResult`), `query_output_settings` (`OutputSettingsResult`) and `query_sync_settings` (`SyncSettingsResult`).
- These query current settings independently of the configuration result, without writes, output changes, unit changes, or error-queue draining.
- Waveform and Output are channel-scoped; Sync is instrument-scoped and returns the actual source channel.
- Basic waveform readback returns the active function and applicable settings only; amplitude retains its reported unit, voltage levels are in volts, and phase is normalized to degrees.
- Advanced Mode readback retains its active-only contract and reports Burst phase in degrees.
- When `internal_function` is `prbs`, the existing `internal_frequency_hz` field represents bit rate in bit/s; valid AM depth up to 120% is readable without expanding configuration admission.
- These settings readback operations are available in simulation and explicit contributor live validation, not Product Live. For simulation, pass `resource=...` with `resource_manager_factory=...` using a simulator factory; for contributor live validation, pass `resource=...` with `support_policy_mode="validation"`.
- Existing status, Arbitrary catalog and dual-channel inspection retain their own contracts.

## Documentation

- [Core Integration](integration.md)
- [Supported Models](supported-models.md)
- [CLI README](../cli/README.md)
- [Testing Guidelines](../testing-guidelines.md)
- [Wavegen Worker Contract](../contracts/wavegen-worker-contract.md)
- [Changelog](../../CHANGELOG.md)
