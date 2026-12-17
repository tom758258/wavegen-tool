# Agent Instructions

These instructions define long-term, repository-specific boundaries for agents
working on Wavegen Tool. Global agent rules already cover communication,
planning, simple and surgical changes, and text-file hygiene.

## 1. Project Context

- Read the affected code and the relevant documentation before changing
  behavior. Use the root `README.md` and `pyproject.toml` when the task concerns
  installation, packaging, entry points, dependencies, or repository layout.
- Read the relevant files in `docs/contracts/` before changing CLI/WebUI
  adapter behavior, worker or subprocess orchestration, JSON/JSONL schemas, or
  HTTP control/status contracts.
- Preserve machine-mode stdout as structured JSON or JSONL only. Human-readable
  diagnostics belong in text mode or stderr; do not emit plain-text lifecycle
  output on machine-mode stdout.
- Get user confirmation before changing contract-defined queue admission or
  rejection semantics, worker lifecycle or HTTP control behavior, process exit
  meanings, run correlation, or artifact path, privacy, redaction, publication,
  or ownership rules.
- Read `docs/webui/web-ui-change-rules.md` before changing WebUI static files or
  in-app UI behavior.

## 2. Distribution And Import Boundaries

- The root `pyproject.toml` is the single distribution metadata boundary for
  `wavegen-tool`. Do not recreate component-local distributions or introduce a
  `wavegen_tool.*` namespace without explicit user approval.
- Get user confirmation before changing public packaging boundaries: package
  name or version, dependencies or optional dependency groups, console scripts
  or entry points, build system, or Core/CLI/WebUI component ownership. Tool
  configuration such as pytest, ruff, or mypy may be changed when the requested
  task clearly includes it.
- Preserve the import packages `wavegen_tool_core`, `wavegen_tool_cli`, and
  `wavegen_tool_webui`.
- Core must not import CLI or WebUI. CLI and WebUI may depend on Core, but must
  not depend on each other.

## 3. Multi-Vendor Extension Boundary

- Keep the product identity and shared architecture vendor-neutral.
  Implementation details and user documentation may remain vendor- or
  model-specific where accurate. Validation evidence may also remain vendor-
  or model-specific, but belongs in private or separately shared review
  artifacts, not tracked public documentation.
- Keep model identification, capabilities, drivers, validation, and
  instrument-command differences in Core. Live identity comes from detected
  `*IDN?`; no model override is allowed. Unknown, unregistered, unsupported, or
  mismatched vendors, models, profiles, drivers, or live scopes fail closed.
  Dry-run and simulator paths may use an explicitly selected registered
  profile.
- CLI, Worker, and WebUI must use Core identity, capability, driver, safety, and
  instrument-command behavior. They must not copy model-specific branches or
  create parallel SCPI, parsing, hardware, or safety implementations.
- These rules constrain future changes. Do not pre-build abstractions for an
  unsupported second vendor or refactor reasonable current model-specific code
  without a concrete requirement.

## 4. Instrument Safety

- Treat changes that can affect live waveform generation as high risk. Get user
  confirmation before changing SCPI behavior, output behavior, VISA timeout
  defaults, trigger/wait strategy, binary transfer, model safety limits, or
  cleanup behavior.
- Keep real output off by default. Connection, identification, diagnostics,
  queries, and waveform configuration must not enable output implicitly;
  output-on must remain explicit. Do not use `*RST`, preset, setup recall, or
  other broad state-changing operations during normal control or hardware-free
  validation. The explicitly initiated Real Live Full Suite is the sole exception:
  it performs a bounded `*RST` before each independent case, after confirming
  all outputs are off, and verifies completion and safe-off state.
- Real hardware access is explicit and opt-in. One-shot Direct CLI live access
  requires either a user-supplied `--resource` or the operator-set
  `WAVEGEN_TOOL_RESOURCE` environment variable; `--resource` takes precedence.
  Worker Live and live validation scripts still require explicit resource
  arguments. Do not infer, guess, or scan for resources; only explicit
  discovery commands may open enumerated resources. Never commit real
  resources, serial numbers, private IDN data, or private lab addresses.

## 5. Testing And Validation

- Follow [Testing Guidelines](docs/testing-guidelines.md). Default tests must
  run without hardware; use simulators or fake instruments for command,
  validation, trigger-routing, and error-path coverage.
- Prioritize tests that protect important system behavior, public contracts,
  cross-component integration, and safety boundaries. Test each contract
  primarily at its owning layer; avoid redundant cross-layer coverage unless
  needed to verify actual integration behavior.
- Do not automatically add permanent regression tests for every minor bug fix.
  Prefer improving or consolidating existing coverage. Avoid tests coupled to
  private implementation details, source text, incidental execution order, or
  non-contractual wording unless they protect an explicit contract or safety
  requirement. Keep test complexity and maintenance cost proportional to risk.
- Run pytest from the repository root. Run the narrowest relevant checks first,
  then broader no-hardware tests when practical.
- Keep validation cases, fixtures, trial parameters, sampling and observation,
  acceptance checks, and reporting in `scripts/`, including Python helpers.
  These are optional contributor tools. The installed product must run without
  them, external measurement instruments, or other instrument tools.
- Use normal CLI commands or shared Core operations within the authorized
  scope. Product Live and Contributor Validation use the same Core execution,
  required readback, and cleanup for equivalent operations. Contributor
  authorization still requires the normal parameter, detected identity, and
  safety checks.
- Use representative values in validation cases. Product limits follow Core
  capabilities and safety rules. Sharing the execution path lets the same
  validation procedure run when Product Live support is granted.
- Use `.tmp_tests/` for intentional test and validation artifacts.
- Real-instrument validation must be explicit, opt-in, bounded, and use a VISA
  resource supplied by the user. Never infer, scan for, or guess a resource for
  unattended live validation. Do not describe dry-run, simulator, mocked, or
  plan-only results as real-instrument validation.
- If the full test suite is blocked by environment permissions, report the
  limitation and the focused checks that ran. Live validation is not a
  substitute and should run only when live behavior is in scope and approved.
- Report every failed, skipped, blocked, or unexecuted verification step.

## 6. Documentation Boundary

- Keep tracked documentation durable, public, and free of temporary planning,
  transient validation, review, or promotion status, private operator context,
  and run-specific validation results, records, evidence, or artifacts.
- Keep `USER_GUIDE.md` files operator-facing. Keep setup, build, maintainer,
  validation workflow and requirements, and detailed engineering material in
  `README.md` or focused contributor documentation. Include in `USER_GUIDE.md`
  only the minimum information required for normal user operation.
- English documentation is the default. Keep English and Traditional Chinese
  documentation semantically aligned and update both together. Only the root
  README language pair provides cross-language navigation; localized component
  READMEs and User Guides link only to same-language counterparts.
  WebUI/Desktop Help follows the UI language; CLI Help follows `--lang`.
  Traditional Chinese User Guides use Chinese-first UI labels with the exact
  English labels in parentheses at headings, key steps or first use; preserve
  machine identifiers and avoid repeated annotations in ordinary prose. The
  bundled offline Help is generated from the canonical bilingual guides and
  supported-models documents: follow the generation workflow in
  `docs/help/README.md` and use the existing generator, which rewrites both
  the CLI and WebUI/Desktop Help bundles together, then verify with its
  check mode. Generated Help HTML must not be manually maintained as a
  second documentation source.
- English-only exceptions with no Traditional Chinese counterpart are
  `AGENTS.md`, `docs/testing-guidelines.md`, `docs/CONTRIBUTING.md`,
  `docs/architecture/monorepo-layout.md`, `docs/contracts/`,
  `docs/help/README.md`, and `docs/webui/web-ui-change-rules.md`.
- Do not place personal filesystem paths, real VISA resources, instrument
  serial numbers, private lab addresses, or link-local/private network
  addresses in tracked public documentation.
- Operator-facing and product-support documentation must not include internal
  phase names, candidate evidence, unperformed validation, review or promotion
  status or plans, or temporary laboratory-specific context.
