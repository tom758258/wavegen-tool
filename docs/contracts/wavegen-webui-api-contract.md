# Wavegen WebUI Contract

## Local session and Host identity

The foreground job API is local to one browser host process. The server binds
to IPv4 loopback. API calls use a same-origin session cookie issued by the
index page. The server checks the Host and browser request origin. A job ID
selects a job within this local session. Health and context snapshots include a
non-secret host generation (`host_id`). All POST requests must provide the
current generation in `X-Wavegen-Host`; a missing or mismatched generation
returns HTTP 409 `stale_host`, even if the cookie and numeric context revision
are valid. Observation requests with that header must match as well. The
browser pins its generation on startup and requires a page reload after
host/session loss; old results, authorization and subscriptions are discarded,
not carried over.

### Mutation epoch and reconciliation

Health and context include a host-wide monotonic `mutation_epoch`. Every POST
also carries `X-Wavegen-Mutation-Epoch`; admission checks it in the endpoint
before changing state, with no intervening await. A stale epoch returns 409
`stale_mutation`. `POST /api/reconcile` fences the supplied epoch: if current,
it advances the epoch, if already older it returns the current epoch unchanged.
The fence is idempotent for an old epoch, needs the same local session and host
checks, and is permitted during an active job. It neither cancels an admitted
job nor changes context revision or instrument state. A delayed POST from a
fenced epoch cannot subsequently be admitted. It also invalidates any other
unadmitted requests from that epoch; affected tabs reconcile rather than replay.

## Launcher-owned Host lifecycle

The optional Launcher owns a separate loopback Host process. Its private
control pipes carry lifecycle messages; no HTTP shutdown endpoint is exposed.
Before shutdown preparation the Host fences delayed mutations by advancing
the existing mutation epoch, closes admission, requests cooperative cancellation
where supported, and waits for admitted work, file inspection, and Offline
Review background readers to drain. A cancelled HTTP request does not
release a Review reader's ownership before its thread finishes. Discard,
context replacement and terminal Job cleanup still revoke tokens normally,
but defer physical deletion of a path until its last Review reader finishes.
A non-cancellable call is allowed to complete. Timeout does not cancel the
underlying task or permit new work. Returning to controls is allowed only
after drain and advances the epoch again. Existing browser tabs periodically
observe the local health epoch and reconcile from the authoritative observation
when it changes, including idle Launcher transitions. Local GET requests,
including response decoding and the observation/job-detail reads needed for
reconciliation, have a bounded deadline. A failed observation leaves controls
uncertain until a later successful reconciliation. Initial loading also retries
these bounded reads while controls remain unavailable. Once the first Host
generation is pinned, an initialization retry cannot adopt a different Host;
host/session loss still requires reloading the page. POST reply deadlines
cover transport and response decoding as well: ordinary admission and fence
replies have a 15-second deadline; file input, workflow import, and Offline
Review have a longer 120-second deadline. These are client reply deadlines,
not instrument or job execution limits. An abandoned reply is ambiguous;
the tab must fence and reconcile rather than replay. A later local Health
observation from the same pinned Host with a strictly newer epoch can confirm
a lost fence reply. Otherwise the fence remains unconfirmed and controls
remain locked. Once an ambiguous mutation has a confirmed fence, the tab
may retry the remaining reads without replaying the mutation. These reads
do not query the instrument.
Context also includes the non-secret monotonic file generation
(`file_generation`). A failed shutdown that revokes staged inputs advances
this generation; tabs invalidate affected CSV bindings and their Reviews
without clearing unrelated drafts. New staging cannot bypass an unresolved
whole-directory cleanup.

If the Launcher has not received a private control acknowledgment, Retry
checks the recorded outcome for that request ID without repeating the
command. If the ordered control channel confirms that the request was not
processed, a new explicit operator action is required. Return to controls
must wait for a confirmed outcome and completed drain; it cannot undo a
committed shutdown. An unresponsive Host remains
unconfirmed, not force-terminated. Browser reopening requires verified owned
Host identity and does not block the Launcher event loop. Each Health check
has one absolute deadline for both the session and health HTTP exchanges,
including headers and body, so a slowly replying peer cannot indefinitely
block the private control reader. An initial valid child readiness message
permits bounded Health verification retries; if
verification remains unsuccessful, safely stopping that child permits another
startup attempt from the Launcher. No unverified child URL is opened.

Only successful cleanup and explicit acknowledgment of any unconfirmed output
permit a normal Launcher shutdown. Unknown, stale or ON output, including
unconfirmed Live output from earlier contexts, is not treated as OFF.
Warnings derive from existing local observations, not extra instrument reads.
The ledger uses existing Core model/serial and per-channel output evidence,
scoped to the explicit connection, in process memory only. An opt-in,
in-process Core workflow observer records the actual identified operation
targets, Status observations (including failed reads), and independent OFF
verification, before the later refresh. Direct operations also preserve
known identity on failed output reads or writes before public error
redaction. Evidence belongs to the device and channel that actually supplied
it, not to the aggregate readback from multiple sessions.
The evidence is coalesced per identity and channel, independently of the
bounded, redacted workflow summary. It does not change instrument commands,
session handling, or public workflow results. Neither a prior candidate
nor a later refresh identifies the execution target. Even successful
cleanup on another device cannot discharge that target's risk. Only fresh
OFF evidence for the same identified device discharges its channel risk.
An affected channel without reliable execution evidence remains a warning.
Neither serials nor ledger entries appear in public results or lifecycle messages. A drain timeout or
temporary-file cleanup failure can be retried without replaying a job.
Workflow output-cleanup errors remain failed job results. A known output-only
write or verification failure without session-cleanup evidence does not
permanently block shutdown: existing output evidence and warnings determine
whether operator acknowledgment is needed. Unclassified cleanup errors and
unconfirmed Core session cleanup still fail closed. A completed Core call has
no retained session handle that the Host can safely retry. The private control
reply distinguishes this condition (`core_cleanup_unconfirmed`) from retryable
cleanup errors; normal closure remains blocked, even after returning to controls
or a later successful operation. Retry checks the shutdown condition, not the
failed instrument operation. No later output observation proves that an earlier
session closed successfully.
The Launcher reports successful closure only after its own Host exits.

## Device and job requests

- `GET /api/health` reports application identity, version, and foreground
  availability.
- `GET /api/models` returns registered model data projected from Core.
  `product_live_connections` lists supported Product Live transports by
  WebUI backend (`system` or `@py`); for example, the 33512B lists only
  `system` connections and an empty `@py` list. This
  offline display metadata does not select a backend, establish identity or
  authorize an operation.
- `GET /api/context` returns the current selection, latest readback, and
  foreground `availability` (`ready`, `busy`, or `stopping`).
  `POST /api/context` changes the selection. `POST /api/authorization` sets
  Live write authorization. These mutating requests include the current
  revision; reconcile and cancel carry only the mutation epoch.
- `POST /api/jobs` submits a supported foreground action and returns HTTP 202
  and a job snapshot. Context changes and new jobs get HTTP 409 while a job is
  active. A busy or stopping job owns the slot through Core cleanup and any
  requested readback, including explicit Output OFF.
- The request includes `revision` and `action`. Arguments are strict objects
  where applicable; unknown fields are rejected.

| Action | Arguments | Modes |
| --- | --- | --- |
| `scan`, `identify` | None | Live |
| `system-information-snapshot` | None | Live (identified resource), Simulate |
| `read-status` | None | Live, Simulate |
| `configure-{sine,square,ramp,triangle,pulse,dc,noise,prbs}` | Core waveform arguments, including optional supported modulation/burst objects and channel | Live (admitted settings), Simulate, Dry-run |
| `configure-{sine,square,ramp,triangle}-{sweep,list-sweep}` | Core sweep arguments, channel | Live (admitted settings), Simulate, Dry-run |
| `configure-output` | Selected channel and explicit partial output fields | Live (admitted settings), Simulate, Dry-run |
| `configure-sync` | `source_channel`, `mode`, `polarity` | Live, Simulate, Dry-run |
| `sync-output` | `state` (on/off); explicit `confirm_output: true` for ON | Live, Simulate |
| `readback-waveform`, `readback-output` | Selected channel | Live, Simulate |
| `readback-sync` | Empty arguments object | Live, Simulate |
| `read-settings` | Selected channel | Live, Simulate |
| `status`, `readback-advanced` | `channel` (integer) | Live, Simulate |
| `output` | `channel` (integer), `enabled` (boolean), optional `confirm_output` (boolean; required true for ON) | Live, Simulate |
| `trigger` | None | Live, Simulate |
| `read-errors` | Optional `max_reads` (integer 1–100, default 20) | Live, Simulate |
| `dual-channel-status` | None | Live, Simulate, Dry-run (two-channel profiles only) |

Waveform and sweep configuration use the existing Core structured argument
contract, including amplitude/offset or high/low voltage, applicable
carrier-specific fields, nested modulation/burst options, and optional
trigger parameters. Verification is available only for applicable operations.
Unknown fields and incorrect JSON types are rejected; Core validates model
capabilities and physical limits. Dry-run returns plans without readback.
Sync configuration and Sync ON/OFF are supported in Product Live within the model and connection scope; Sync ON requires write authorization and explicit confirmation.

All Live operations remain subject to Core Product Live policy. Selected
Output OFF does not accept a group channel. Invalid new selected-channel or
dual-status requests are rejected before execution. Dry-run dual status returns
a plan, not observed topology. Error-queue reading is an explicit bounded
drain: result codes, `has_errors`, `read_count`, `max_reads`,
`empty_confirmed`, and `limit_reached` distinguish reading from queue state.
A failed drain can retain these fields in the job result when replies were
already consumed. The job remains failed and its error describes the failure.
Raw instrument error text is excluded from generic browser results.
- `GET /api/observation` captures `context`, bounded recent `jobs` (newest
  first), and the current retained `scan_job_id` (or null) together on the
  owning event loop without yielding. The active job, history, readback and
  Scan identifier are one point-in-time observation. It contains no transient
  Scan resource list or generic job result/error details. The browser uses it
  for initialization and reconciliation instead of combining separate reads.
- `GET /api/jobs` lists recent job snapshots.
- `GET /api/jobs/{job_id}` returns the current snapshot and result.
  `POST /api/jobs/{job_id}/cancel` requests cancellation for queued jobs,
  running Read Status or Read Settings batches, and running workflows other
  than Quick Output Preset (see [Workflow operations](#workflow-operations)).
  Read batches observe cancellation between Core calls. Workflows observe
  cooperative cancellation at Core checkpoints, including interruptible
  scheduled waits; an in-flight instrument call is not forcibly interrupted.
  The foreground slot remains reserved through cleanup and readback. The final
  result distinguishes completion, cancellation, and failure.

Live authorization belongs to the current context. Live with a nonempty
resource defaults to authorized on selection. Changing the backend requires
explicit reauthorization. Live configuration, Output ON and Bus Trigger require write authorization.
Output ON additionally requires explicit confirmation. Independent Output OFF
does not require write authorization; it still requires the same foreground
reservation, identity and Core safety checks. Unknown or stale output state
does not imply OFF and does not block an explicit authorized ON request.
Read-only operations and explicit error-queue drains do not require write
authorization. Instrument actions other than discovery and identification require
successful identification. Expected model is a Core mismatch guard. Explicit discovery
returns a selectable resource list through a separate `scan_resources` field
on the latest current-context Scan detail. It is transient local selection data,
not a generic historical result; historical Scan results retain only the count.
A new Scan or context revision discards the previous selection data. No Scan
automatically selects a device. Inactive selection fields are ignored for context
changes, including the planning model in Live and Live connection fields in
planning modes; they cannot silently restore revoked authorization. Simulation keeps one model-specific state per host. Dry-run generates
a plan only.

Successful Live identification requests aggregate status readback in the same
job. The independent system information snapshot uses the existing Core
identity query without starting a new identification generation or refreshing
channel settings. It returns only the canonical model, channel count and
Live transport; no raw identity or resource is published. Its completion
time is the system information read time. Dry-run does not execute it. Waveform configuration refreshes affected Basic and Advanced sources and
full waveform settings; other-channel modulation can affect both channels.
Output Setup refreshes Basic and full output settings. Selected Output
changes refresh Basic and invalidate old full output and waveform settings.
Sync operations refresh Sync settings. Read Settings refreshes Basic and
Advanced for the selected channel and full waveform settings. Explicit full settings queries refresh their own
sources. Contradictory newer observations invalidate overlapping older
evidence without synthesizing missing fields.
Aggregate status reads Basic and Advanced for each supported channel;
dual-channel models also read topology. Individual status and advanced
requests query only their own source. An observed carrier or active-mode
transition can invalidate older companion evidence without querying it,
including when an aggregate read is cancelled after a successful source.
A selected write or observed channel change can invalidate the cached full
topology snapshot; it is not implicitly refreshed. Conversely, a fresh
topology observation can invalidate contradictory Basic evidence, and a
confirmed carrier change can invalidate older Advanced evidence. Carrier
transitions are compared with the last known carrier from Basic or topology,
not repeatedly against an older stale snapshot. If a successful Sine write
cannot refresh Basic, its applied carrier is a private comparison anchor for
later observations, not an independent readback. A cancellation before
execution does not invalidate existing readback evidence. A Basic
read that agrees with a newer topology does not invalidate that topology
merely because the previous Basic read was stale. Topology does not
synthesize a Basic or Advanced result. Unaffected sources retain their
existing evidence and timestamps. A running selected read does not
mark unrelated sources stale; context uncertainty remains conservative.
Bus Trigger is one instrument-wide
operation and does not assert playback completion. Diagnostics is never part of
automatic status refresh. Operation and refresh outcomes are distinct. A refresh cleanup failure fails the job without erasing
successful operation evidence. Readback sources retain last attempt and last
success timestamps separately, with context revisions; failed refreshes retain
previous data only as stale. Aggregate readback `complete` means the batch
finished, and `ok` additionally requires all sources to succeed; cancelled
or zero-source batches cannot report `ok=true`. Known identity loss invalidates current identity,
authorization and readback even when cancellation was requested. Recent job records are bounded and held in memory for
the lifetime of the host. Job snapshots retain safe model/channel provenance,
monotonic creation sequence and UTC creation/completion timestamps; browsing
history does not change execution order or current context. A Scan has no
selected model/channel; Identify reports its resolved model only if available.
Context and observation also provide `latest_results`: retained job IDs keyed
by action, action:channel, or action:channel:variant (for modulation and
burst configuration) for successful operations in the selected
mode/model/resource/backend context. Live results also belong to the current
private identification generation: a new selection, loss of identity or a
new identification invalidates previous Live latest references, even when the
model is unchanged. Authorization changes alone do not invalidate them.
Older results remain in session history. This conservative boundary does not
detect an unannounced same-model instrument replacement between operations.
They refer to historical operation evidence, not current readback. A successful operation followed by failed
refresh remains eligible; a failed operation cannot replace it. Results age
out with the existing bounded job history. Fetching detail does not execute
instrument I/O.

## Server-Sent Events

`GET /api/events?job_id=...&host=...` requires the current host generation and returns `text/event-stream` for an admitted job.
Each update has an `id`, an `event` name, and a JSON `data` payload with the
job ID, action, mode, status, revision, and cancellation availability. Events
are `accepted`, `started`, `cancel_requested`, `finished`, `failed`, and
`cancelled`. The stream sends the latest state immediately after subscription
or reconnection. Clients can recover a fast completion even when the job
finishes before the connection opens. The terminal state ends the stream.
The client retains terminal notifications and fetches the JSON job detail
for results and errors. A failed detail request can be retried against the
existing job record, without resubmitting the operation. A lost or undecodable
mutation response is an uncertain outcome, not proof of rejection. The browser
marks cached state uncertain and fences the original mutation epoch before
reconciling existing host snapshots. If the fence response is lost, retrying
only the same fence is safe; a successful fence excludes subsequent admission
of the uncertain POST, but does not identify it as accepted or rejected. The
browser observes any active job without replaying the original POST. A failed
fence or reconciliation keeps the
controls locked until event-driven recovery; a peer job is not attributed to
the uncertain submission. On initialization,
focus and cross-tab state notifications, the client reconciles a single
authoritative observation snapshot; it marks cached readback uncertain during
reconciliation. A snapshot is coherent at capture, not a guarantee that no
peer can change state afterward. The current Scan identifier selects the only
eligible detail for discovery choices. A mismatched identifier or a current
detail without selection data invalidates cached choices; subsequent state
notifications recover the latest retained selection without scanning again.
Same-origin tabs exchange change notifications only, not instrument data or
write authorization. These checks are event-driven, not periodic polling.
Clearing a selected resource changes the context without identifying or scanning.
The client retains at most 64 per-context/channel/command/carrier drafts in
memory. Preview computation and copying readback into a draft are local
operations and never submit an instrument job.

Health, job queries, SSE, and browser disconnects are observation operations.
A disconnected browser can subscribe again while the job record is available.
A browser disconnect does not request cancellation. Explicit Cancel is the
only browser action that requests cancellation. Host shutdown drains the active
job, stopping admission and requesting cooperative cancellation where supported
before waiting for existing streams. Noncancellable operations drain normally.
Structured Core errors include the safe output-state evidence, if supplied by
Core, the applicable channel and operation/readback stage, and cleanup failure
indicator. An absent output state is not evidence of OFF; an operation-reported
state is not an independent physical observation. Raw exception and identity
text are not returned. Known parameter or verification failures may include an
optional allowlisted diagnostic `reason` identifier for localized presentation,
including file inspection failures. If a `configure-output` update fails or
is interrupted after an attempt to disable voltage limits, the error can
include `output_limits_unconfirmed`.
Check the load, both bounds and limit state before enabling output.
The error code, HTTP status and operation outcome remain authoritative.
Unmatched diagnostics omit `reason`.


## Dual channel and Arbitrary operations

The existing `POST /api/jobs` endpoint accepts the Core structured
arguments for frequency and voltage coupling configuration and updates,
tracking and tracked waveform configuration, combine, phase-sync,
Arbitrary playback, catalog, clear and native sequence. These operations,
and `output` with `channel: "all"`, are admitted in Live, Simulate, and
Dry-run on applicable models. Live write operations require write
authorization. Group ON requires `confirm_output: true`;
Clear requires `confirm_clear: true` in every mode. The group result is
keyed separately as `output:all` with affected channels in the job snapshot.
A failed group operation retains its safe per-channel post-failure observations
in the job detail's `error.refresh` when those queries were attempted. They
remain distinct from the mutable current readback and do not mark the job
successful.
Tracked waveform results identify channel and waveform variant. Phase Sync
uses an empty arguments object. All writes use the same foreground slot
and Core safety rules. No operation auto-releases topology.

`POST /api/arbitrary/files/csv/{channel}?revision={revision}` accepts
the raw selected CSV bytes. It uses the existing local session, host,
mutation-epoch and context gates before and after bounded reception and
Core inspection. The response includes an opaque `file_token` and
`inspection` (sample count, min/max, allocation points, indexed bounded
preview and non-authorizing `source_id`). The source identifier is distinct
from the file token and is retained only with a verified simulator upload's
bounded catalog provenance; live catalogs never retain it (live
`known_segments` stays empty, so simulator provenance is never presented as
live memory evidence, and live uploads never write simulator records). It
cannot authorize file access. It does not establish instrument
capacity. There is at most one
staged CSV per channel and one incoming file request per host. Browser
paths are never accepted or returned. Upload arguments are exactly
`channel`, `name`, and `file_token`; the host resolves the current
token and transfers temporary-file ownership to the admitted job.
Terminal jobs, including queued cancellation, remove their temporary
input. A new selection, explicit discard via
`POST /api/arbitrary/discard` (revision, channel, file_token), replacement,
or host shutdown releases remaining staged files. A new CSV reception
revokes the previous same-channel token before inspecting the new bytes,
including when the replacement is invalid; sequence import does not replace
a CSV. A failed deletion leaves any old token revoked. Failed deletion
of staged, incoming (including JSON) or completed Job inputs retains a
non-authorizing cleanup record. Selection and subsequent file reception
retry pending cleanup; new file allocation fails with `file_cleanup_error`
while unresolved deletion would allow residue to accumulate. Previously
staged valid inputs remain independently scoped. Shutdown cleans the
host-owned directory. If a committed
context selection encounters such a failure, its successful response still
contains the authoritative new context plus `warning: {"code":"file_cleanup_error"}`.
The token is not a job history or SSE field. A lost mutation response is reconciled without
replaying an upload. The maximum CSV transport size follows the Core row
and sample limits. File validation is Core-owned, with no instrument I/O.
The shared file admission gate distinguishes an unsupported channel
(`unsupported_channel`) from a registered model lacking Arbitrary capability
(`operation_not_admitted` with reason `arbitrary_unsupported`); both remain
HTTP 400.

`POST /api/arbitrary/files/sequence/{channel}?revision={revision}`
accepts bounded version-one JSON bytes using the same gates. Core parses
and plans the document without accessing memory or executing it. It
returns the validated editable document with canonical playback defaults.
Sequence application uses the existing `document` argument and selected
channel. File inspection is not a playback operation.

Readback adds the selected-channel `{channel}:catalog` source. It includes
Core catalog names, free points and truncation; only verified uploads in
the same simulator model and channel can contribute sample provenance. A
live catalog contributes names, free points and truncation only.
Compact verified upload identifiers and sample counts are bounded by the
simulator's finite segment memory, independently of the bounded preview arrays
(which may be evicted without removing verified upload evidence). When the Core
catalog is truncated, verified uploads may also appear in `known_segments`
outside its `names` list; the list and its truncation flag remain unchanged.
A complete catalog removes absent provenance; successful or uncertain Clear
invalidates it, while confirmed pre-write guard rejection retains it. The UI identifies these supplemental entries as
verified uploads, not a complete memory listing. Core still checks the full
catalog for existence and ambiguity on playback or sequence application.
CSV playback eligibility uses matching current catalog provenance in
Simulate, not retained job history; a missing or different source
identifier is not proof of the staged input. In Live, where the catalog
carries no provenance, eligibility instead requires the explicit upload
job admitted by this page for that staged CSV to have finished successfully
in the same context (same channel, segment name and staged source identifier).
The page reconciles the retained job and current catalog together. A failed
observation pauses eligibility until a fresh observation confirms both. A
later Clear on that channel, a new Identify, an expired upload record, or a
complete catalog missing the segment invalidates the earlier upload evidence,
including when the name later reappears. A truncated catalog alone does not
disprove the confirmed upload. Core rechecks existence and ambiguity on playback.
Selecting the segment through the Memory source remains available from the
live catalog names alone. Successful operations refresh affected sources within the
same job; uncertain state is invalidated rather than synthesized. Dry-run
returns plans only and does not change simulator, readback or catalog.

## Workflow operations

The existing job endpoint accepts `apply-quick-output-preset`,
`run-timed-output`, `run-output-cycle`, `run-amplitude-ramp`,
`run-frequency-step`, `run-waveform-sequence`, and `run-software-sequence`.
Basic workflow arguments follow Core, with an outer channel. Software Sequence
uses `arguments.document` (version 1, steps, optional loop_count) and an optional
`arguments.file_bindings` object mapping one-based upload step indices to
opaque tokens. An outer `arguments.confirm_output: true` is required whenever
any step enables output; confirmation is not part of exported documents.
Core validates the complete sequence, model and policy before instrument writes.
Live requires write authorization for every sequence containing a write,
including OFF-only sequences.
The existing foreground admission, identity, context, epoch and session rules
apply to the entire job; direct output operations cannot bypass the busy slot.

`POST /api/workflows/review` accepts the same action, revision and arguments
as submission. It returns host_id, revision, mutation_epoch and an offline
`review` with Core plan counters, one-loop steps, affected channels, total
scheduled wait seconds, writes, enables_output and contains_trigger. Review
never accesses an instrument or executes a job and is not an authorization.
The browser identifies planned error-queue drains, memory changes (including
conditional built-in loading), and channel relationship effects from the reviewed steps.
`POST /api/workflows/import` accepts revision, action (Timed Output, Waveform
Sequence or Software Sequence), channel and JSON text bounded to 16 MiB of
UTF-8 data. The browser uses the same bound for file selection and validates
the exact exported document, using compact JSON when needed. It returns
host_id, revision, mutation_epoch and document, with an optional
workflow_context_mismatch warning. Invalid documents are rejected with a safe
reason and one-based document step position when available; a document valid
for a different registered model or mode may remain editable. The browser
requires explicit confirmation before replacing a workflow draft, including
a nested native sequence document. Imported paths
are never opened. Both endpoints use the existing session and mutation fence
checks and do not acquire the execution slot. Review rechecks the mutation
epoch, context revision and availability after offline planning, before returning
either a plan or a planning refusal. Review also rechecks the original staged
CSV bindings; a discarded binding returns the existing `invalid_file_token`
error even if the context and mutation epoch have not changed. Review does
not transfer file ownership. Known capability refusals retain their
structured error code and safe reason; the browser may display applicable limits
from Core capability metadata. Frequency and bandwidth refusals distinguish
carrier, sweep, list, noise, internal modulation, FSK hop and FM deviation
constraints. Model-wide limits are not presented as shape-dependent or
carrier-dependent limits. Ramp and Triangle frequency refusals (including
Sweep and List Sweep) use the separate Core waveform limit rather than the
model-wide carrier limit.

`POST /api/arbitrary/files/workflow-csv/{channel}?revision={revision}`
uses the same bounded raw CSV inspection as standalone file staging, but
allows separate tokens for multiple upload steps (at most 250 staged workflow
inputs). A token is bound to its channel, revision and workflow scope. A
sequence must bind every upload step to a distinct current token. Only after
job admission are all referenced files transferred to that job; terminal
cleanup, explicit discard, context change and shutdown release them under the
existing file ownership rules. Replacing a workflow CSV revokes the previous step binding before receiving the
new bytes, including on rejection. The browser retains current drafts owning
staged CSV tokens until the input is released or the context changes.
A workflow CSV receipt may also include a client-generated discard-only
`receipt` query parameter (`receipt-` followed by 32 lowercase hexadecimal
digits). It is scoped to the same channel and revision, and can be supplied
as `file_token` to the existing discard endpoint after a lost response.
It never authorizes review or execution; only the host-issued token does.
Reconciliation fences late receipt; the browser retains the discard handle
without replaying the upload. Standalone CSV replacement behavior is unchanged.
Neither tokens, receipts nor temporary paths appear in snapshots, history or results.

The existing SSE stream carries an optional `progress` object on workflow
snapshots (phase, checkpoint, loop, step, action, completed step executions,
execution units and completed loops, as supplied by Core). It is a bounded
latest snapshot, not a replay log. Stop uses the existing cancel endpoint and
keeps the foreground slot until cleanup finishes. Running Quick Output Preset
is not cancellable. Final results retain Core counters, at most 200 step
results, a failed step when supplied, and cleanup attempted/confirmed channels
and structured errors. Verified simulator CSV provenance is retained for
completed upload steps even beyond the public 200-result detail limit.
Failed cleanup is not successful cancellation. Offline
plans have no cleanup or new readback. Readback is refreshed only through
applicable queries; unconfirmed affected sources remain stale. Workflow refresh
and invalidation follow completed steps, potentially state-changing failed
steps and actual output cleanup attempts, not the whole submitted document.
CSV upload refreshes its channel catalog only; independent Output refreshes
Basic and invalidates overlapping output settings, waveform and topology
observations. Explicit status, advanced, catalog or topology reads refresh
only completed read sources, including in mixed sequences, without repeating
error-queue drains or querying unexecuted steps after cancellation or failure. An
attempted read that fails records an error for its source, retaining previous
successful data only as stale; the failed read is not retried for refresh,
even if an earlier step read the same source. Offline step-planning
rejections preserve the context and prior observations; a failed instrument
preflight invalidates affected observations without extra writes or queries.
A channel-specific initial OFF guard failure invalidates that channel's
overlapping output observations and topology, not other channels' untouched
settings or unexecuted catalog changes.
If a workflow confirms a main output
OFF but a subsequent Basic refresh fails, the separate `CH:output-evidence`
source (numeric channel prefix) retains that output-only confirmation, not a
synthesized Basic result. A newer successful Basic, topology, waveform or
output settings observation takes precedence over conflicting older output
evidence. Evidence derived from topology, waveform or output settings becomes
stale when its source becomes stale; an unrelated failed read does not revoke
an independent cleanup confirmation. Affected writes or later Basic attempts
invalidate older evidence.
A completed workflow remains eligible for latest successful operation results
if only its subsequent refresh fails; an unsuccessful or cancelled sequence
does not replace it. Raw diagnostic text and host-local paths are not returned.
