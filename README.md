# Field kit

Field kit gives fictional client engagements shared repository controls, synthetic fixtures, design tokens, and a tamper-evident evidence format. A consuming project generates a repeatable synthetic case bank, packages an example or captured run, verifies the published bytes and scores offline, and renders the appropriate demo label in light and dark themes. The kit starts no server and makes no model calls.

Every client and fixture here is a **Demo · fictional client** using **Synthetic data**. The recording fixtures are examples, not measured model results. Visitor text has a separate temporary-processing label.

```mermaid
flowchart LR
  Seed[Public seed] --> Data[Synthetic records and separate oracles]
  Data --> Writer[Recording writer]
  Evidence[Approved source bytes] --> Writer
  Writer --> Bundle[Manifest and content-addressed payloads]
  Bundle --> Verify[Schema, digest graph and score verification]
  Verify --> Replay[Read-only replay and labels]
  Bundle --> Clearance[Local signed clearance]
  Clearance --> Tag[Release-tag validation]
```

## Adopt the kit

**Prerequisites:** Python `>=3.12,<3.14` (managed via `uv`), `uv` in the tested range `>=0.9.26,<0.11.0`, Node.js `24.8.0`, and `npm` `11.6.0` on macOS `arm64` or Linux `x86_64`. Primary development uses the pinned `3.12.12` standalone build; compatibility tests run locally on `3.13.11` via `FIELD_PYTHON=3.13.11`.

```sh
scripts/setup.sh fullstack
scripts/verify.sh
```

`scripts/setup.sh` obtains the digest-pinned Python build in `.toolchain/`, installs Python dependencies with `uv sync --locked`, installs root web dependencies (including `devDependencies` even when `NODE_ENV=production` is set) with `npm ci --include=dev --ignore-scripts`, checks the loaded SQLite contract, runs `scripts/setup-guardrail-tools.sh` to provision `.toolchain/guardrails/`, and installs the local `.toolchain/bin/gitleaks` scanner. `packages/design` maintains its own `npm ci --include=dev` lockfile. Every setup preflight check prints its cause and how to fix it. **Setup never modifies Git identity, commit signing, or `core.hooksPath` for a normal user.**

Maintainers who author commits in this repository or a consuming checkout opt into repo-local identity (`pb-commits-it`), SSH commit signing, and `.githooks` activation explicitly (passing `--signing-key` or setting `FIELD_SIGNING_KEY`):

```sh
scripts/maintainer-setup.sh . --signing-key /path/to/signing-key.pub
```

`scripts/maintainer-setup.sh` writes only `--local` Git configuration (never `--global`) and chains any existing global `core.hooksPath` under `fieldkit.chainedHooksPath`.

A consuming repository installs the Python wheel or TypeScript package from a pinned kit commit and locks that dependency. The Python wheel is under `dist/`; the TypeScript build and declarations are in the same directory, with package entry points declared in `package.json`.

```sh
/path/to/field-kit/scripts/install-guardrails.sh /path/to/project
python3 /path/to/field-kit/scripts/scaffold_ci.py python /path/to/project
# Choose python, web-static or fullstack for the code the project actually uses
# (installs local toolchain and guardrail files only; zero GitHub Actions workflows).
# Maintainers then opt into local commit identity, signing and hooks:
/path/to/project/scripts/maintainer-setup.sh /path/to/project --signing-key /path/to/signing-key.pub
```

The project supplies its own dependency manifests and lockfiles first, and starts its documentation from `templates/README.project.md` (checked with `uv run --locked field-kit readme-lint README.md` so every project includes a plain-language introduction, a screenshot slot, Prerequisites, and a `Limits` section with zero internal jargon). Scaffolding copies only the chosen local toolchain and guardrail profile (with zero GitHub Actions workflows) and refuses conflicting files, pre-existing workflow files, or irrelevant ecosystem lockfiles.

## Local host guards and negative fault controls

Long-running local model recorders use `fieldkit.host_guard` (`load_host_guard_config`, `HostGuard`) configured through a gitignored `host-guard.local.toml` file. Copy `host-guard.example.toml` to `host-guard.local.toml` on a recording host to configure a local pause-signal file, a `MemAvailable` floor, or an IANA-timezone maintenance window; when `host-guard.local.toml` is absent, all host-specific checks are disabled. `host-guard.local.toml` is both ignored by Git and blocked by `scripts/guardrails.py`.

Negative security and fault-injection checks belong in `tests/`, never as boolean or mode switches on production verifiers or request handlers. Use `fieldkit.fault_harness` (`FaultCase`, `run_fault_suite`) to exercise unmodified production gates from test fixtures, and run `uv run --locked field-kit fault-audit src` in verification scripts to reject test-only fault or mutant parameters in production modules.

## Design system and dark theme

`packages/design` (`@field-kit/design`) provides the shared tokens, subset OFL fonts, marks, hub bar, and maker's plate. `tokens/tokens.json` declares both the light paper palettes and the cyanotype-night dark palette (`night.*`), verified against WCAG 2.x AA contrast minimums (`4.5:1` for text, `3:1` for graphics). Importing `@field-kit/design/css/index.css` enables `color-scheme: light dark` and switches `--fk-bg`, `--fk-surface`, `--fk-fg`, `--fk-border`, `--fk-focus-ring`, and client surface/accent variables automatically under `@media (prefers-color-scheme: dark)` as well as explicit `[data-theme="dark"]` / `[data-theme="light"]` overrides.

## Work with evidence

```sh
uv run --locked field-kit recorded verify tests/fixtures/recorded-trace-example/manifest.json
```

The example fixture verifies as `PASS field.example-run.v1`; it is not a recording. Real captured bundles use `field.recorded-run.v1`. TypeScript readers use `bundle.isRecorded` to select Example or Recorded labels; pass `{ evidence: bundle.isRecorded, example: !bundle.isRecorded }` to the functional label helper. Both schemas receive the same integrity and score checks. See [ADR 007](docs/adr/007-example-envelopes.md).

Python exports `fieldkit.recorded.write_bundle`, `verify` and the returned replay reader. TypeScript exports `writeBundle`, `verify` and `VerifiedRun`. Both use the schemas under `python/fieldkit/schemas/`. Nanosecond timestamps remain decimal strings. Unavailable metrics retain null values and reasons. Per-case scoring evidence accounts for failures and missing attempts; published totals are recomputed locally. The verifier does not recreate historical inference or independently adjudicate scoring annotations.

`fieldkit.synthetic.generate(seed, split)` and the TypeScript `generate` function produce byte-identical data for the same public seed and split. Their records cover people, companies, orders, tickets, claims and documents. Development and held-out scenario families and identifiers are separate; expected actions stay in the oracle collection, outside inference records. The fixture policy requires approval at or above 10,000 minor units; it is a standalone example policy rather than any consumer's live service configuration.

Import `@field-kit/core/demo-label` and call `registerDemoLabel()` to register `<field-demo-label>`. Set `kind` to synthetic, visitor, model, ci or ingestion. Recording labels require an explicit evidence decision; example inputs use `example`.

The generic trace projection uses `field.trace.v1`. Downstream trace compatibility is not yet validated because no downstream schema is published yet; see [ADR 002](docs/adr/002-recorded-evidence.md).

## Repository and release controls

When enabled via `scripts/maintainer-setup.sh`, all hooks run any configured preceding hook first. Identity checks require the personal noreply author and committer; only an actual merge may use GitHub's exact web-flow committer, with the personal noreply author email still required. Message checks reject attribution, assistant names and co-author trailers. Push checks inspect pushed ref names, annotated tag objects and every pushed commit, including intermediate snapshots, and run gitleaks, forbidden-path checks and the local confidential name checker. Missing policies and scanner failures return nonzero. Name checks emit only a decision and never disclose matching text. Binary files need a tracked `field.binaries.v1` manifest; only licensed fonts with matching bytes and a passing name-table projection are admitted ([ADR 008](docs/adr/008-licensed-font-projections.md)).

Local maintainer hooks require owner-managed `~/.config/field-deployment/attribution-terms.txt` and `setup-terms.txt`, in addition to the private name list used for publication scans. These files are never copied into a repository.

The setup check uses `.field/setup-baseline.json` (`field.setup-baseline.v1`) to record the repository's tip at adoption ([ADR 009](docs/adr/009-local-publication-policies.md)).

Hosted GitHub Actions is permanently disabled across this kit and its consumer profiles. `scripts/check_workflows.py` (invoked by `scripts/verify.sh`) enforces the fail-closed zero-workflows policy, rejecting any files or symlinks under `.github/workflows/`.

`scripts/bootstrap-repo.sh` implements the initial main procedure in [ADR 006](docs/adr/006-initial-main-and-web-merges.md). `templates/rulesets/` contains unapplied rulesets; `scripts/apply-rulesets.sh pb-commits-it/<repo>` and `scripts/post-review-status.sh pb-commits-it/<repo> <pr-number> <review.json>` ([ADR 003](docs/adr/003-clearance-and-review.md)) are human-authorized later operations, never setup steps.

## Evidence and limits

Tests cover setup isolation, `uv` version-range handling, actionable failure diagnostics, local host-guard configuration, production fault-switch auditing, README linting, dark-theme contrast, hook acceptance/rejection, bundle corruption, release signatures, zero-workflow policy checks, synthetic determinism, web-component behavior and scratch nginx configuration handling. `scripts/verify.sh` runs lint, types, tests, builds and the recording verifier, stopping on any failed command.

Deployment templates in [templates/deploy](templates/deploy/README.md) remain drafts. Their fixture tests do not prove server syntax, Linux isolation, ext4 crash recovery, capacity or certificate renewal. Both `field.recorded-run.v1` and `field.example-run.v1` fix `identity.profile` and `payload.profile` to `llm.chat.v1`; other domain-specific recording envelopes require separate schemas and are rejected by the current validator. Consumer packages register additional evaluation scoring methods via the `fieldkit.recorded_methods` Python entry-point group (or `VerifyOptions.methods` in TypeScript), and bundles referencing an unregistered scoring method fail closed. Verification runs offline locally via `scripts/verify.sh` and local secret scans (gitleaks); while `field-kit` itself is published, public naming clearance, release-clearance signing-key provisioning (`release/trusted-clearance-keys.json` starts empty `{}`), active GitHub rulesets, and server deployment remain explicit owner-approved operations for releases and adopting repositories.

To upgrade an existing kit installation, run `scripts/install-guardrails.sh --upgrade-from <prior-kit-sha> /path/to/consumer` from a clean, committed kit checkout, followed by `scripts/setup-guardrail-tools.sh` in the consumer repository with `uv` (`>=0.9.26,<0.11.0`). Maintainers who want local commit hooks and SSH signing active in a fresh clone run `scripts/maintainer-setup.sh /path/to/consumer --signing-key /path/to/signing-key.pub` (or set `FIELD_SIGNING_KEY`).
