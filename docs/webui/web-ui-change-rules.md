# WebUI Change Rules

The WebUI owns browser interaction, the local HTTP API, and foreground job
admission. Core owns instrument identity, supported models, capabilities, VISA,
SCPI, simulation, validation, and output safety. Use Core's public APIs from
the WebUI and keep the CLI and Worker independent.

The [WebUI contract](http-contract.md) defines session,
context, and job behavior. Keep HTTP and SSE subscribers free of instrument
I/O. Discovery requires an explicit action. Live jobs use the operator's exact
resource and Core Product Live policy. Preserve structured errors and keep
resource names and raw identities out of job history and event payloads.

Keep readback, editable fields, and job results distinct. Theme, language,
and navigation are presentation controls. Keep English and Traditional
Chinese controls usable with a keyboard. Follow the
[testing guidelines](../testing-guidelines.md) and exercise changed WebUI
behavior with fake VISA or the Core simulator.
