# Wavegen WebUI Contract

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

## Device and job requests

- `GET /api/health` reports application identity, version, and foreground
  availability.
- `GET /api/models` returns registered model data projected from Core.
- `GET /api/context` returns the current selection and latest readback.
  `POST /api/context` changes the selection. `POST /api/authorization` sets
  Live write authorization. Mutating requests include the current revision.
- `POST /api/jobs` submits one of `scan`, `identify`, `read-status`, or
  `configure-sine`. It returns HTTP 202 and a job snapshot. Context changes
  and new jobs get HTTP 409 while a job is active. A busy or stopping job owns
  the slot through Core cleanup and any requested readback.
- `GET /api/jobs` lists recent job snapshots.
- `GET /api/jobs/{job_id}` returns the current snapshot and result.
  `POST /api/jobs/{job_id}/cancel` requests cancellation for queued jobs
  and running Read Status batches. A running Core call completes before
  cancellation is observed. The final result distinguishes completion,
  cancellation, and failure.

Live authorization belongs to the current context. Live with a nonempty
resource defaults to authorized on selection. Changing the backend requires
explicit reauthorization. Live configuration also requires successful
identification. Expected model is a Core mismatch guard. Explicit discovery
returns a selectable resource list through job detail and does not select a
device. Simulation keeps one model-specific state per host. Dry-run generates
a plan only.

Successful Live identification and successful Simulate or Live Sine
configuration request status readback in the same job. Operation and refresh
outcomes are distinct. A refresh cleanup failure fails the job without erasing
successful operation evidence. Readback sources retain last attempt and last
success timestamps separately, with context revisions; failed refreshes retain
previous data only as stale. Known identity loss invalidates current identity,
authorization and readback even when cancellation was requested. Recent job records are bounded and held in memory for
the lifetime of the host.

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
marks cached state uncertain, reconciles existing host snapshots and observes
any active job without replaying the POST. A failed reconciliation keeps the
controls locked until event-driven recovery; a peer job is not attributed to
the uncertain submission. On initialization,
focus and cross-tab state notifications, the client reconciles history and
context snapshots; it marks cached readback uncertain during reconciliation.
Same-origin tabs exchange change notifications only, not instrument data or
write authorization. These checks are event-driven, not periodic polling.
Clearing a selected resource changes the context without identifying or scanning.
The client retains at most 64 per-context/channel Sine drafts in memory.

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
text are not returned.
