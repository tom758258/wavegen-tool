# Wavegen Worker Contract

Worker schema version: `3`

Manifest and lifecycle-client schema version: `2`

Compatibility policy: `v3-only`

This contract defines Wavegen-specific command admission and command semantics.
It is used with the [Common Worker Protocol](common-worker-protocol.md), the
[Common CLI JSON / JSONL Contract](common-cli-jsonl-contract.md), and the
[Wavegen CLI JSON / JSONL Contract](wavegen-cli-jsonl-contract.md), and the
[Wavegen Orchestrator Workflows](wavegen-orchestrator-workflows.md). Common
envelope and lifecycle rules are not repeated here.

The current Worker implementation includes a local HTTP control plane, one
background command runner, and minimal local lifecycle clients. The Worker
does not create per-job artifacts.

## Command Envelope

`POST /command` requests are JSON objects with exactly these allowed top-level
fields:

- `schema_version`: required exact integer token `3`.
- `command`: required non-empty string.
- `arguments`: optional object; omitted means `{}`.
- `job_id`: optional string.
- `context`: required object.

Unknown top-level fields are rejected. Context is supplied per request.

## Startup and Request Modes

Worker startup mode is either `live` or `simulate`.

| Worker startup mode | Accepted request modes |
| --- | --- |
| `live` | `live`, `dry_run` |
| `simulate` | `simulate`, `dry_run` |

Other combinations are rejected.

| Request context mode | Required fields | Forbidden fields |
| --- | --- | --- |
| `live` | `mode`; optional `expected_model_id` | `planning_model_id` |
| `simulate` | `mode`, `planning_model_id` | `expected_model_id` |
| `dry_run` | `mode`, `planning_model_id` | `expected_model_id` |

`planning_model_id` and `expected_model_id`, when present, must be exact model
IDs registered by Core. The Worker does not maintain a second Product model
allowlist.

For live requests, Core opens only the explicit startup resource, resolves the
detected `*IDN?` manufacturer/model, and applies Product support policy.
`expected_model_id` is an optional mismatch guard; it cannot replace detected
identity. Omitting it does not select or imply 33521B. Product Live supports
the 33510B, 33512B, and 33521B within each model's capabilities and the
connection scope in Supported Models; the 33512B requires the `system`
backend. There is no Worker validation-policy bypass.

For simulator and dry-run requests, `planning_model_id` may select 33510B,
33512B, or 33521B. This planning context is not a physical identity claim and
does not expand Product Live support. Unknown context fields are rejected.

## Supported Commands

All domain commands accepted by `POST /command` are `async_job` commands
under `common.async_jobs` contract version 1. Manifest declares
`execution.model="multi_job"` and `execution.context_binding="per_command"`,
with these Common features, and its top-level `commands` object declares
every supported Worker domain command below as `{"kind": "async_job"}`.
`GET /status`, `POST /stop`, and `POST /cancel` are lifecycle HTTP
endpoints and are not entries in the Manifest commands table.

Supported commands are:

- `identify`
- `status`
- `read-errors`
- `readback-advanced`
- `readback-waveform`
- `readback-output`
- `readback-sync`
- `configure-sine`
- `configure-square`
- `configure-ramp`
- `configure-triangle`
- `configure-sine-sweep`
- `configure-square-sweep`
- `configure-ramp-sweep`
- `configure-triangle-sweep`
- `configure-pulse`
- `configure-dc`
- `configure-noise`
- `configure-prbs`
- `configure-sine-list-sweep`
- `configure-square-list-sweep`
- `configure-ramp-list-sweep`
- `configure-triangle-list-sweep`
- `configure-output`
- `output`
- `configure-sync`
- `sync-output`
- `trigger`
- `upload-arbitrary`
- `configure-arbitrary`
- `configure-arbitrary-sequence`
- `list-arbitrary-memory`
- `clear-arbitrary-memory`
- `run-software-sequence`
- `run-timed-output`
- `run-amplitude-ramp`
- `run-output-cycle`
- `run-waveform-sequence`
- `run-frequency-step`
- `apply-quick-output-preset`
- `phase-sync`
- `configure-frequency-coupling`
- `configure-voltage-coupling`
- `configure-tracking`
- `configure-combine`
- `update-coupled-frequency`
- `update-coupled-voltage`
- `configure-tracked-waveform`
- `dual-channel-status`

Dry-run accepts every `configure-*` command and the Arbitrary upload, list,
and clear commands, plus Software Sequence and all Basic Workflow commands.
Dry-run also accepts explicit dual-channel operations including group output.
Submit `sync-output` and `trigger` in live or simulate mode.
Trigger sends an instrument-wide Bus trigger and accepts an empty arguments object.

The read-only `readback-advanced` command accepts an optional channel
(default 1), requires no `allow_output_writes` authorization, and returns
`advanced_mode` and `settings` in its normal terminal job result.
It is supported in live and simulate contexts, not dry_run. It cannot
configure a mode or broaden model/transport admission. For active Counted Burst
or ordinary Sweep, `settings.trigger_delay_s` reports the stored delay in seconds.

## Command Arguments

Arguments use `snake_case`. Unknown argument fields and missing required fields
are rejected.

`identify` does not allow argument fields.

`status`, `readback-advanced`, `output`, all `configure-*` commands except
`configure-sync`, and the Arbitrary upload, list, and clear commands accept
optional `channel`, defaulting to integer `1`. Worker admission requires a
non-boolean positive integer. Core owns the supported channel domain and model-specific
channel count: 33510B and 33512B admit Channels 1 and 2, while 33521B rejects
Channel 2. The Worker does not maintain a model/channel allowlist.

`read-errors` accepts optional `max_reads`, default `20`. It must be a
non-boolean integer from `1` through `100`. Execution drains the instrument
error queue. A failed drain keeps `result` null. When available,
`error.details.domain_error.error_queue` contains consumed codes in `errors`,
`has_errors`, `read_count`, `max_reads`, `empty_confirmed` and `limit_reached`.
It omits raw replies and instrument messages.
`identify` and `read-errors` reject `channel` as an unknown or
inapplicable argument.

Waveform arguments and defaults are shown below. For the voltage-bearing
waveforms and sweeps, callers provide exactly one of these mutually exclusive
voltage forms: `amplitude_vpp` with optional `offset_v`, or paired
`high_level_v` and `low_level_v`. Admission rejects mixed forms and unpaired
`high_level_v` / `low_level_v`.

| Command | Required arguments | Optional defaults |
| --- | --- | --- |
| `configure-sine` | `frequency_hz`, voltage form | `offset_v=0` (form A only), `phase_deg=0.0`, `load="50"` |
| `configure-square` | `frequency_hz`, voltage form | `offset_v=0` (form A only), `phase_deg=0.0`, `duty_cycle_percent=50`, `load="50"` |
| `configure-ramp` | `frequency_hz`, voltage form | `offset_v=0` (form A only), `phase_deg=0.0`, `symmetry_percent=100`, `load="50"` |
| `configure-triangle` | `frequency_hz`, voltage form | `offset_v=0` (form A only), `phase_deg=0.0`, `load="50"` |
| `configure-pulse` | `frequency_hz`, voltage form, `pulse_width_s` | `offset_v=0` (form A only), `phase_deg=0.0`, edge form, `load="50"` |
| `configure-dc` | `voltage_v` | `load="50"` |
| `configure-noise` | `bandwidth_hz`, voltage form | `offset_v=0` (form A only), `load="50"` |
| `configure-prbs` | `bit_rate_bps`, voltage form | `offset_v=0` (form A only), `pattern="PN7"`, `edge_time_s=8.4e-9`, `load="50"` |

Pulse accepts either shared `edge_time_s` (default `1e-8`) or paired
`leading_edge_s` and `trailing_edge_s`; the two forms are mutually exclusive.
Sine, square, ramp, triangle, pulse, and all four sweep commands accept
optional `phase_deg`, defaulting to `0.0`. Noise and PRBS do not.

Waveform numeric ranges, load values, patterns, and SCPI planning rules are
owned by the existing Core `dry_run_*` functions. The Worker does not duplicate
those rules.

Sweep arguments and defaults are:

| Command | Required arguments | Optional defaults |
| --- | --- | --- |
| `configure-sine-sweep` | `start_frequency_hz`, `stop_frequency_hz`, `spacing`, `sweep_time_s`, voltage form | `offset_v=0` (form A only), `hold_time_s=0`, `return_time_s=0`, `phase_deg=0.0`, `load="50"` |
| `configure-square-sweep` | `start_frequency_hz`, `stop_frequency_hz`, `spacing`, `sweep_time_s`, voltage form | `offset_v=0` (form A only), `hold_time_s=0`, `return_time_s=0`, `phase_deg=0.0`, `duty_cycle_percent=50`, `load="50"` |
| `configure-ramp-sweep` | `start_frequency_hz`, `stop_frequency_hz`, `spacing`, `sweep_time_s`, voltage form | `offset_v=0` (form A only), `hold_time_s=0`, `return_time_s=0`, `phase_deg=0.0`, `symmetry_percent=100`, `load="50"` |
| `configure-triangle-sweep` | `start_frequency_hz`, `stop_frequency_hz`, `spacing`, `sweep_time_s`, voltage form | `offset_v=0` (form A only), `hold_time_s=0`, `return_time_s=0`, `phase_deg=0.0`, `load="50"` |

Sweep numeric ranges, spacing, trigger source, and SCPI planning rules are
owned by the existing Core `dry_run_*_sweep` functions. The Worker does not
duplicate those rules.

Ordinary sweeps accept `trigger_source` (`"immediate"` by default, `"bus"`,
`"timer"`, or `"external"`). Timer requires `trigger_timer_s`. Only External
accepts `trigger_slope` (`"positive"` by default or `"negative"`) and requires
omitting `trigger_timer_s`. An explicit JSON `null` for that field is invalid
with External. Successful results and dry-run plans report the
programmed or planned `trigger_slope`, with `null` for other sources. Worker
supports External Sweep in Product Live, dry-run, and simulation within the
model and connection scope. List Sweeps use `frequencies_hz` (a JSON array)
and the same voltage, phase, load and carrier options as their ordinary
sweep counterparts. With Immediate, supply `dwell_s`. With Bus, omit it.

Ordinary Sweeps accept top-level `trigger_delay_s`. Counted Burst uses
`burst.trigger_delay_s`. Supply a JSON number from 0 through 1000 in exact
4 ns increments, or omit the field to leave the instrument's setting in
place. Explicit `null` is rejected. Gated Burst and List Sweeps reject this
field. Valid delays, including explicit zero, are accepted in Product Live,
dry-run, and simulation.
Successful ordinary Sweep and Counted Burst results report the normalized
delay in their corresponding fields, or `null` when omitted.

Static advanced options are nested JSON objects. Sine, Square, Ramp, and
Triangle accept `am`, `fm`, `pm`, `fsk`, `bpsk`, `sum`, and `burst`.
Pulse accepts `am`, `pwm`, `sum`, and `burst`. PRBS accepts `burst`.
Core validates which combinations the carrier supports.

| Field | Object members |
| --- | --- |
| `am` | `modulation_frequency_hz`, `depth_percent`, optional `am_type` (`"normal"` or `"dssc"`), optional `shape` |
| `fm` | `modulation_frequency_hz`, `deviation_hz`, optional `shape` |
| `pm` | `modulation_frequency_hz`, `deviation_deg`, optional `shape` |
| `fsk` | `hop_frequency_hz`, `rate_hz` |
| `bpsk` | `phase_shift_deg`, `rate_hz` |
| `pwm` | `modulation_frequency_hz`, `deviation_s`, optional `shape` |
| `sum` | `modulation_frequency_hz`, `amplitude_percent`, optional `shape` |
| `burst` (Counted) | `mode: "counted"`, `count`, optional `period_s`, `trigger_source`, `trigger_timer_s`, `trigger_slope`, `start_phase_deg`, `trigger_delay_s` |
| `burst` (Gated) | `mode: "gated"`, optional `polarity`, `start_phase_deg` |

`start_phase_deg` defaults to 0.0 and accepts −360.0 through +360.0 degrees
in 0.1-degree increments, including nonzero values in Product Live. The successful configuration result
includes the normalized `burst.start_phase_deg`. Ordinary waveform
`phase_deg` remains 0 when Burst is enabled.

The nested `shape` is `"sine"` by default and also accepts `"square"`,
`"up-ramp"`, `"triangle"`, and `"down-ramp"`.
The modulation object's required members must accompany `shape`.
For example, an AM object can be
`{"modulation_frequency_hz": 1000, "depth_percent": 50, "shape": "up-ramp"}`.
Core rejects other values before any configuration writes.

`verify_readback` is an optional boolean for these static advanced
configurations, ordinary sweeps and List Sweeps. Successful live or simulated
verification reports `readback_verified: true` in the terminal result.
Verification queries Trigger Delay only when explicitly supplied. Dry-run
validates and plans the configuration only.

`configure-output` accepts partial updates to `load`, `polarity`,
`voltage_limit_low`, `voltage_limit_high`, `voltage_limits_enabled`,
and `autorange_enabled`. The last two are booleans. Enabling voltage limits
requires both bounds. When a load change omits `voltage_limits_enabled`,
execution must confirm limits are OFF before writing. A dry run cannot
confirm the current state.

`configure-sync` requires integer `source_channel` (1 or 2, subject to model
support), `mode` (`"normal"` or `"carrier"`), and `polarity` (`"normal"` or
`"inverted"`). It verifies Sync OFF before changing settings and leaves it OFF.
`sync-output` requires `state` (`"on"` or `"off"`) and accepts optional boolean
`confirm_output`. Both commands address the global front-panel Sync connector
and reject `channel`. Results expose `sync_state` and `commands`. Configuration
also reports `source_channel`, `sync_mode`, and `polarity`. An executed success
includes `readback_verified: true`. Dry-run `configure-sync` reports
`executed: false`; `sync-output` is not admitted in dry-run.
Sync configuration and Sync ON/OFF are supported in Product Live under the
live model and connection policy.

| Arbitrary command | Arguments in addition to the optional `channel` |
| --- | --- |
| `upload-arbitrary` | `name`, `path` as an absolute Worker-host-local CSV path |
| `configure-arbitrary` | `name` (string), `sample_rate_hz` and `amplitude_vpp` (numbers), optional `offset_v` (number, default `0`), `load` (string or number, default `"50"`), and `load_builtin` (boolean, default `false`) |
| `configure-arbitrary-sequence` | `document` as a JSON object using the [sequence format](../cli/README.md#arbitrary-waveforms-and-sequences) |
| `list-arbitrary-memory` | None |
| `clear-arbitrary-memory` | Exact boolean `confirm_clear: true` |

Upload admission checks the path shape. The background job opens and validates
the CSV, so HTTP 202 indicates acceptance and the terminal job result reports
the outcome. Sequence input is supplied directly in `document`. Upload
results expose metadata such as name and sample count. Memory listing
reports `names`, `free_points`, and `catalog_truncated`. Dry-run does
not inspect device memory or verify references to loaded waveforms.
With `load_builtin: true`, `name` selects a supported [Keysight built-in waveform](../cli/README.md#arbitrary-waveforms-and-sequences).
The simulator result includes `builtin_loaded: true` when the waveform was
loaded, or `builtin_loaded: false` when the existing built-in was reused.
Arbitrary execution is available in Product Live and simulation on models
with Arbitrary support; the 33510B rejects Arbitrary operations.

`output` requires `enabled`, which must be a boolean. Optional
`confirm_output`, when present, must also be a boolean. `confirm_output` is an
admission safety field and is not passed to Core.

### Dual-channel arguments

These operations are admitted in `live`, `dry_run`, and `simulate` within
each model's capabilities. Dual-only commands require a registered
two-channel model. `phase-sync` also accepts the single-channel model.

| Action | Arguments |
| --- | --- |
| `phase-sync`, `dual-channel-status` | Empty object |
| `output` (joint) | `channel: "all"`, boolean `enabled` |
| `configure-frequency-coupling` | `state: "on"`, `mode: "ratio"` and numeric `ratio`, or `mode: "offset"` and numeric `offset_hz`; optional integer `reference_channel` (default 1); for OFF supply only `state: "off"` |
| `update-coupled-frequency` | Numeric `frequency_hz`, optional integer `channel` (default 1) |
| `configure-voltage-coupling` | `state: "on"\|"off"` |
| `update-coupled-voltage` | Numeric `amplitude_vpp`, `offset_v`, optional integer `channel` (default 1) |
| `configure-tracking` | `mode: "on"\|"off"\|"invert"`, optional integer `reference_channel` (default 1) |
| `configure-tracked-waveform` | Static `waveform` name and nested `arguments` using the corresponding existing waveform arguments |
| `configure-combine` | Receiver integer `channel`, `source: "ch1"\|"ch2"\|"none"` (never itself) |

For AM, FM, PM, PWM and Sum objects, optional `source` defaults to
`"internal"`. With `"ch1"` or `"ch2"`, omit `modulation_frequency_hz` and
`shape`, retain the required depth/deviation/amplitude, and use the other
channel. Both affected outputs must
be OFF for joint configuration or coupled updates. Tracking activation also
requires Sync OFF and verifies its reference-channel source and OFF state.
Tracked Pulse readback uses the existing Pulse timing and phase checks on both
channels. Tracking rejects active Arbitrary waveform settings and volatile Arbitrary catalogs containing anything other than the default built-in EXP_RISE entry on either channel. Coupled frequency changes require CW frequency mode and valid resulting modulation and pulse timing. Mixed DC/non-DC voltage coupling cannot verify equal amplitudes; coupled amplitude/offset updates require two non-DC waveforms. Two DC channels may use voltage coupling for offset settings. Group output results
contain `output_states` keyed by string channel number; joint status and
topology configuration return `channel_status`, `frequency_coupling` and
`voltage_coupling`. A dry-run describes commands and intent, not measured
instrument state.

### Software Sequences

`run-software-sequence` takes `arguments.document` as a JSON object and optional
boolean `arguments.confirm_output`. The document has integer `version: 1`,
`steps` with 1–250 entries, and optional integer `loop_count` with a default of
1 and a maximum of 10,000. The total number of step executions may be at most
1,000,000. Each step contains an `action` and optional object `arguments`.
Unknown fields are rejected.

The allowed step actions are:

- `configure-sine`, `configure-square`, `configure-ramp`, `configure-triangle`,
  `configure-pulse`, `configure-dc`, `configure-noise`, and `configure-prbs`,
  including the advanced options documented above;
- the four ordinary Sweep and four List Sweep configuration commands;
- `configure-output`, `output`, `trigger`, `status`, `readback-advanced`,
  `read-errors`, and `wait`;
- the explicit dual-channel actions and other-channel modulation documented above, within their model and execution-mode scope;
- `upload-arbitrary`, `configure-arbitrary`, `configure-arbitrary-sequence`,
  and `list-arbitrary-memory`.

Steps use the argument names above. `wait` takes finite non-negative numeric
`seconds` within the host timer range. It represents a host delay. A global
Bus trigger checks both main outputs at entry on dual-channel models. Software
sequences exclude Sync, memory clear, nested software sequences, and arbitrary
instrument commands. Dry-run shows intent for actions that need runtime I/O
and omits device readbacks.

The Worker requires an absolute Worker-host-local CSV path for
`upload-arbitrary`. CSV content is opened and validated in the background
job. Native Arbitrary Sequence uses a separate version 1 document inside its
step. Upload and native sequence creation require `loop_count: 1`, and a
document cannot create the same name twice on the same channel.

For a live software sequence, any write step, including an explicit OFF,
requires Worker startup with `--allow-output-writes`. A step with
`output.enabled: true` also requires outer `arguments.confirm_output: true`.
Worker uses Product Live policy; Arbitrary, dual-channel, and
other-channel modulation steps follow the detected model's capabilities.
Other model, feature, and output-state checks complete before
the sequence sends any setting writes. A stopped Worker drains the admitted
sequence through its normal completion and output cleanup. Check the dry-run
total wait before admitting a long-running job.

Success uses the [Software Sequence result](wavegen-cli-jsonl-contract.md#software-sequence-results).
On failure, the Common Error carries sequence details at
`error.details.domain_error.sequence` when available. HTTP 202 acknowledges
the async job. Check the terminal event or `last_job` for the outcome.

### Basic Workflows

All workflows take an optional integer `channel` (default 1) and use the
[Software Sequence result](wavegen-cli-jsonl-contract.md#software-sequence-results).

| Command | Required arguments | Additional optional arguments |
| --- | --- | --- |
| `run-timed-output` | `waveform`, `duration_s` | |
| `run-amplitude-ramp` | `start_vpp`, `stop_vpp`, `step_vpp`, `dwell_s` | `frequency_hz` |
| `run-output-cycle` | `on_s`, `off_s`, `cycles` | |
| `run-waveform-sequence` | `waveforms` | |
| `run-frequency-step` | `start_frequency_hz`, `stop_frequency_hz`, `frequency_step_hz`, `dwell_s` | `amplitude_vpp`, `offset_v`, `load` |
| `apply-quick-output-preset` | `preset` | |

`waveform` is a static configuration step with `action` and `arguments`.
Its channel is supplied by the outer request. `waveforms` is an array of
objects containing `waveform` and `duration_s`. `preset` is `sine`, `square`,
or `triangle`. The CLI guide documents limits and parameters for the
[six workflows](../cli/README.md#basic-workflows).

Live workflows require `--allow-output-writes`. Workflows that turn output
on also require `arguments.confirm_output: true`. The preset keeps the
output OFF. Amplitude Ramp is supported in Worker Live, simulation, and
dry-run. Cancellation is supported for Amplitude Ramp,
Frequency Step, and Software Sequence.

## Live Write Safety

The following admission safety gate applies only when `context.mode` is `live`:

- Read-only commands, including `list-arbitrary-memory`, can be admitted
  without `allow_output_writes`.
- Every `configure-*` command, `trigger`, `upload-arbitrary`, and
  `clear-arbitrary-memory` require `allow_output_writes=True`.
- Clear also requires `confirm_clear: true` in live, simulate, and dry-run
  contexts. It applies to all volatile segments and sequences on the selected
  channel.
- `output` with `enabled=false` is always allowed.
- `output` with `enabled=true` requires both `allow_output_writes=True` and
  `confirm_output=true`.
- `sync-output` with `state="off"` is admitted without `allow_output_writes`.
  `state="on"` requires both `allow_output_writes=True` and `confirm_output=true`.

Simulation and dry-run admission does not require live write authorization.
Output off is an explicit safe-domain command. `POST /stop` only controls
the Worker lifecycle. A normal live shutdown workflow explicitly turns off
each connector it enabled before stopping the Worker.

## Lifecycle Boundaries

`GET /status` is lifecycle status only. It does not execute a Wavegen Core
command or perform VISA I/O. Instrument status must be requested with
`command="status"`; current Advanced Mode settings use `command="readback-advanced"`.

`POST /stop` follows the Common lifecycle contract and does not change the
command admission rules above. The Worker does not create per-job artifacts.

## Worker Startup

The standalone entry point is `wavegen-tool worker`. Its options are:

- `--mode live|simulate` (required).
- `--resource`, required for `live` and forbidden for `simulate`.
- `--backend`, defaulting to `system`; live values use Core backend,
  transport, and connection-scope validation, while simulation permits only
  `system`.
- `--control-port`, an integer from `0` through `65535`, defaulting to `0`.
- `--allow-output-writes`, disabled by default.

The control plane binds only to `127.0.0.1`. Startup validation does not create
a ResourceManager, open a session, or probe a live instrument. A `ready` event
means that the HTTP server is serving lifecycle requests; it does not mean
that a physical instrument has been connected or identified. Startup usage
errors exit with code `2`; an unrecoverable bind or runtime failure exits with
code `3`.

## Runtime and Execution

The Worker has one active job slot. An accepted job is `queued` or `running`;
while either state is active, another command is rejected with HTTP `409` and
`reason="busy"`. New commands are rejected with `reason="stopping"` after a
stop request.

Simulation binds one `Simulated33521BState(model_id=...)` lazily when the first
simulate job is actually admitted. Job reservation and first binding are
atomic. Rejected busy or stopping requests and every dry-run request leave the
binding unchanged. Later simulate requests must use the bound planning model;
the Worker does not silently switch models. Each simulated command uses the
bound state's model-aware resource and Core simulator factory. State is not
reset when a manager or session closes.

A later simulate request with a different planning model is rejected before
queueing with HTTP `400` and `error.code="invalid_context"`. A request already
rejected as busy or stopping does not bind or mutate simulator state.

A live Worker retains only its explicit resource and backend. Each command
uses the existing Core per-command VISA open, authoritative identity,
Product-policy admission, execution, verification, and cleanup lifecycle.

All admitted dry-run commands use the existing Core `dry_run_*` functions and
do not create a live or simulated session. Results are serialized as stable
JSON objects and are retained in the terminal job event and `last_job`.
Selected-channel results retain Core's canonical integer `channel` field.

## HTTP Control Plane

`GET /status` is memory-only lifecycle status. It does not execute a Core
command, perform VISA I/O, or access simulator state. Instrument status must
be requested with `POST /command` and `command="status"`.

`POST /command` performs request admission and returns HTTP `202` only after the
single active slot has been reserved. The background runner performs the
domain command. Admission errors return HTTP `400`; busy and stopping
requests return HTTP `409`.

For a live request without `expected_model_id`, HTTP admission performs only
model-independent validation and does not open VISA. Model-specific channel,
capability, and range validation follows authoritative identity resolution in
the background Core operation. Such failures are terminal failed jobs after
HTTP 202, not HTTP 400 admission failures. Supplying an expected guard does not
make it the detected model or change Product policy.

`POST /stop` accepts an empty body, `{}`, or an object containing only optional
integer-token `schema_version: 3` and string `reason`. It rejects invalid bodies
with HTTP 400 and a validation Common Error. Success retains HTTP 202 with
`status="accepted"`, `run_id`, schema 3, and `error=null`. It is idempotent while the
server is reachable. It requests cooperative shutdown, allows an accepted job to
finish, then stops the runner and HTTP server. It does not reconnect, query
the instrument, execute `set_output`, or modify simulator output state.
Output off remains an explicit command and should be submitted before a
normal live shutdown.

### Job Cancellation

Wavegen exposes `POST /cancel` at the `cancel_url` in ready and HTTP status.
It implements [Common Job Cancellation v1](common-worker-protocol.md#optional-job-cancellation)
for `run-software-sequence`, `run-amplitude-ramp`, and `run-frequency-step`. Submit schema version 3
and the `worker_job_id` from job admission, with an optional string `reason`.
HTTP 202 acknowledges the request. HTTP 409 rejects a job that is absent,
terminal, or non-cancellable. Cancellation wakes a sequence wait and takes
effect at a safe checkpoint after an in-flight instrument operation returns.
The job performs its output cleanup and the Worker remains available. A job
that observes cancellation and completes cleanup reports `cancelled`. An
execution or cleanup failure reports `failed` and retains the diagnostics.
If the job completes before observing cancellation it reports `succeeded`.

## JSONL Events

Worker stdout contains only compact JSONL event objects. Events are
`ready`, `job_accepted`, `job_started`, `job_finished`,
`stop_requested`, `error`, and `summary`. Every event uses schema version `3`,
service `wavegen-tool`, the Worker `run_id`, and an UTC timestamp. The `ready`
event includes the actual control port and loopback URLs. `summary` includes
`ok`, `fatal_error`, the intended exit code, and accepted, succeeded, failed,
and cancelled counters. Fatal Worker error events use `scope="worker"` and `fatal=true`.
Human diagnostics are written to stderr.

Successful, failed, and cancelled jobs emit exactly one `job_finished` on normal,
controllable paths, with `state`, `ok`, `result`, and `error`. Domain failures
use an execution Common Error and retain the original diagnostics in
`error.details.domain_error`; unexpected runner errors use category `worker`.
The terminal and `last_job` retain the same fixed `timestamp_utc`, identity,
state, result, and error. `active_job` has a queued/running state timestamp.
Only the latest terminal is retained.

Ready and HTTP status declare `common.async_jobs` and `common.job_cancel`,
both at contract version 1, along with the same URLs and `run_id`.
HTTP status adds Common `worker_state` and `fatal_error` alongside Wavegen's
`ready/busy/stopping/error` diagnostic `status`. Busy remains Common
`worker_state="running"` with `fatal_error=null`: control readiness does not
mean a command slot is available. Status remains memory-only.

Command responses follow the Common v3 envelope including `kind`,
`worker_job_id`, and Common `error`. Rejections retain `reason` as a diagnostic;
validation, admission, and request-handler errors use their respective Common
categories and HTTP 400, 409, and 500. Accepted responses have
`kind="async_job"` and `error=null`; HTTP 202 confirms admission only.

## Lifecycle Clients

The local lifecycle clients are `send-command`, `worker-status`, `wait-ready`,
and `worker-stop`. They require a numeric `--port` and connect only to
`http://127.0.0.1:<port>`; they do not accept arbitrary host, URL, TLS, or
remote connection options.

`send-command` validates only its local JSON syntax and object shape, submits
one schema-3 request to `POST /command`, and exits after the Worker accepts or
rejects it. It does not wait for job completion or retry a busy Worker.
`worker-status` reads the memory-only `GET /status` response. It returns exit
code `0` for `ready`, `busy`, and `stopping`, and exit code `3` for `error` or
client/runtime failures.

`wait-ready` polls `GET /status` until the Wavegen diagnostic is `ready`
(and Common state is running without a fatal error) or its bounded deadline.
It may retry connection failures and `busy`, but stops immediately for `stopping`,
`error`, or an invalid response. `worker-stop` submits `{}` to `POST /stop`
and does not wait for process exit or execute automatic output off.

With `--json`, each client emits exactly one compact schema-2 JSON object.
The complete Worker v3 response is retained under `worker_response`. Existing
convenience fields remain available; Worker fields cannot replace Client
`ok`, string `error`, `message`, exit code, or request diagnostics.
`worker-stop` accepts both Common HTTP 200 and 202 acknowledgements.
Client-created results include `ok`, `exit_code` when unsuccessful, and the
available `client_command`, `method`, `url`, `endpoint`, `timeout_ms`,
`elapsed_ms`, `request_sent`, `reachable`, `http_status`, and `error_phase`
diagnostics. Client usage and HTTP 400 errors use exit code `2`; connection,
timeout, invalid-response, HTTP 409/404/5xx, fatal Worker status, and readiness
timeout errors use exit code `3`.

These clients do not provide `wait-job`, cancellation, artifacts, automatic
busy retry, process termination, resource discovery, or remote URL support.

## Independent settings readback commands

`readback-waveform` and `readback-output` accept optional `channel` (default 1); `readback-sync` takes empty arguments and returns the instrument-wide source channel. All three are async jobs in live and simulate contexts, require no output-write authorization, and reject dry_run contexts. Terminal results carry Core structured settings and identity. See the [Direct CLI JSON contract](wavegen-cli-jsonl-contract.md#independent-settings-readback-results) for the settings keys. These do not alter Worker lifecycle status or existing Software Sequence operations.
