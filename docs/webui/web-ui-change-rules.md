# WebUI Change Rules

The WebUI owns browser interaction, the local HTTP API, and foreground job
admission. Core owns instrument identity, supported models, capabilities, VISA,
SCPI, simulation, validation, and output safety. Use Core's public APIs from
the WebUI and keep the CLI and Worker independent.

The [WebUI contract](http-contract.md) defines session,
context, and job behavior. Keep HTTP and SSE subscribers free of instrument
I/O. Reconcile context, active job, recent history and current Scan identity
from one authoritative observation, not separate snapshots. Discovery requires an explicit action. Live jobs use the operator's exact
resource and Core Product Live policy. Preserve structured errors and keep
resource names and raw identities out of generic job history and event payloads.
Explicit Scan may retain only the latest current-context resource-selection
list separately, in local session memory; see the HTTP contract.

Keep readback, editable fields, and job results distinct. Theme, language,
and navigation are presentation controls. Keep English and Traditional
Chinese controls usable with a keyboard. Follow the
[testing guidelines](../testing-guidelines.md) and exercise changed WebUI
behavior with fake VISA or the Core simulator.
