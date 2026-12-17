# WebUI Change Rules

## Ownership And Safety

The WebUI owns browser interaction, the local HTTP API, and foreground job
admission. Core owns instrument identity, supported models, capabilities, VISA,
SCPI, simulation, validation, and output safety. Use Core's public APIs from
the WebUI and keep the CLI and Worker independent.

- The [WebUI contract](../contracts/wavegen-webui-api-contract.md) defines session, context, and job behavior.
- Keep HTTP and SSE subscribers free of instrument I/O.
- Reconcile context, active job, recent history and current Scan identity from one authoritative observation, not separate snapshots.
- Discovery requires an explicit action.
- Live jobs use the operator's exact resource and Core Product Live policy.
- Preserve structured errors and keep resource names and raw identities out of generic job history and event payloads.
- Explicit Scan may retain only the latest current-context resource-selection list separately, in local session memory; see the HTTP contract.

## Interaction And State

Keep readback, editable fields, and job results distinct. Theme, language,
and navigation are presentation controls.

- Use existing button styles for the intended action, not the current state: blue for apply, enable, run and trigger; neutral for read, review and local auxiliary actions; red for stop, disable and destructive actions.
- Diagnostics may retain blue because it consumes error-queue entries.
- Keep existing state and admission semantics when combining controls.
- Put identical selection help once below the checkboxes and share its accessible description.
- Use the existing responsive two-column layout for ordinary fields, including a lone field; keep tables, charts, step cards and long guidance full width.
- Preview should add information rather than repeat existing summaries.

## Localization

Keep English and Traditional Chinese controls usable with a keyboard.

## Verification

Follow the [Testing Guidelines](../testing-guidelines.md) and exercise changed WebUI
behavior with fake VISA or the Core simulator.

- Check every workspace directly affected by a shared presentation change.
