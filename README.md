# Field kit

Field kit gives fictional client engagements the same repository controls, synthetic fixtures and evidence format. A project can generate a repeatable case bank, package an example or captured run, verify the published bytes and scores, and show the appropriate demo label. The kit starts no server and makes no model calls.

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

The supported Python range is `>=3.12,<3.14`. Primary development uses the pinned 3.12.12 standalone build; compatibility tests also run on 3.13.11. Node 24.8.0 and npm 11.6.0 are build tools. Install uv 0.9.26 and the pinned Node/npm versions, then run:

```sh
scripts/setup.sh fullstack
scripts/verify.sh
```

Setup obtains the digest-pinned Python build in `.toolchain/`, installs Python dependencies with `uv sync --locked`, installs web dependencies with `npm ci --ignore-scripts`, checks the loaded SQLite contract and installs the local hooks. Nothing changes global Git identity or toolchain settings. Build outputs are ignored.

A consuming repository installs the Python wheel or TypeScript package from a pinned kit release/commit and locks that dependency. Until publication is approved, use local built artifacts. The Python wheel is under `dist/`; the TypeScript build and declarations are in the same directory, with package entry points declared in `package.json`.

```sh
/path/to/field-kit/scripts/install-guardrails.sh /path/to/project
python3 /path/to/field-kit/scripts/scaffold_ci.py python /path/to/project
# Choose python, web-static or fullstack for the code the project actually uses.
```

The project supplies its own dependency manifests and lockfiles first. Scaffolding copies only the chosen workflow/toolchain profile and refuses conflicting files or irrelevant ecosystem lockfiles. Python projects must include the kit CLI and their lint/type/test tools in their locked dependencies. Web projects define `lint`, `typecheck`, `test` and `build` npm scripts. Hooks use the system Python standard library; that does not add a Python application environment to a web-only project.

## Work with evidence

```sh
uv run --locked field-kit recorded verify tests/fixtures/recorded-trace-example/manifest.json
```

The example fixture verifies as `PASS field.example-run.v1`; it is not a recording. Real captured bundles use `field.recorded-run.v1`. TypeScript readers use `bundle.isRecorded` to select Example or Recorded labels; pass `{ evidence: bundle.isRecorded, example: !bundle.isRecorded }` to the functional label helper. Both schemas receive the same integrity and score checks. See [ADR 007](docs/adr/007-example-envelopes.md).

Python exports `fieldkit.recorded.write_bundle`, `verify` and the returned replay reader. TypeScript exports `writeBundle`, `verify` and `VerifiedRun`. Both use the schemas under `python/fieldkit/schemas/`. Nanosecond timestamps remain decimal strings. Unavailable metrics retain null values and reasons. Per-case scoring evidence accounts for failures and missing attempts; published totals are recomputed locally. The verifier does not recreate historical inference or independently adjudicate scoring annotations.

`fieldkit.synthetic.generate(seed, split)` and the TypeScript `generate` function produce byte-identical data for the same public seed and split. Their records cover people, companies, orders, tickets, claims and documents. Development and held-out scenario families and identifiers are separate; expected actions stay in the oracle collection, outside inference records. The fixture policy requires approval at or above 10,000 minor units; it is an example policy, not project 7's runtime configuration.

Import `@field-kit/core/demo-label` and call `registerDemoLabel()` to register `<field-demo-label>`. Set `kind` to synthetic, visitor, model, ci or ingestion. Recording labels require an explicit evidence decision; example inputs use `example`. The component contains functional text only, with no visual design system.

The generic trace projection uses `field.trace.v1`. Downstream trace compatibility is not yet validated. No downstream schema is available to validate against. The trace projection is versioned so that an adapter can be added when a contract is published. Its compatibility boundary is in [ADR 002](docs/adr/002-recorded-evidence.md).

## Repository and release controls

All hooks run the configured preceding hook first. Identity checks require the personal noreply author and committer; only an actual merge may use GitHub’s exact web-flow committer, with the personal noreply author email still required. In that case the profile author name may differ, but it must pass attribution and private-name checks; all other author names remain exact. Enable the account’s email privacy setting before web merges. Message checks reject attribution, assistant names and co-author trailers. Push checks inspect pushed ref names, annotated tag objects and every pushed commit, including intermediate snapshots, and run gitleaks, forbidden-path checks and the local confidential name checker. Missing policies and scanner failures return nonzero. Content scans match normalized token/phrase boundaries without fuzzy comparisons. Proposed-name screening is separate and returns REVIEW for fuzzy resemblance; REVIEW blocks clearance. Name checks emit only a decision and never disclose matching text. Binary files need a tracked `field.binaries.v1` manifest. Only licensed fonts with matching bytes and a passing name-table projection are admitted; other binary kinds still fail closed. See [ADR 008](docs/adr/008-licensed-font-projections.md).

Local hooks require owner-managed `~/.config/field-deployment/attribution-terms.txt` and `setup-terms.txt`, in addition to the private name list used for publication scans. These files are never copied into a repository or CI. Attribution terms apply to messages and refs; CI checks generic attribution lines without any private terms. Missing or empty local policies fail closed. The installer records an inherited hook directory in local Git configuration (`fieldkit.chainedHooksPath`), preserving hook chaining without embedding that directory in source.

The setup check uses `.field/setup-baseline.json` (`field.setup-baseline.v1`) to record the repository's tip at adoption. Stage this file with the adopting change. A new repository records the all-zero commit value and checks from its root. Once committed, changing or deleting the baseline is refused. `scripts/guardrails.py setup HEAD` checks messages and added content after that baseline, including intermediate commits; `--staged` checks the index before committing. `scripts/guardrails.py setup HEAD --tree` additionally checks the entire current tracked tree before publication. Font additions use the same licensed-font projection. The baseline scopes a check; it does not authorize publication or claim earlier content is cleared. See [ADR 009](docs/adr/009-local-publication-policies.md).

Workflows are JSON-formatted YAML so the policy checker can parse them strictly with the standard library. They use full Action commit pins, read-only default permissions, GitHub-hosted runners and no credential-bearing fork workflow. The three profiles have the same named checks. Python test matrices cover both supported interpreters. Release workflows independently derive the complete publication inventory from the repository and `release/`, validate the exact event tag and signed receipt, and use the public trust registry from protected `main`; the private list and signing key never enter CI.

`scripts/bootstrap-repo.sh` implements the initial main procedure in [ADR 006](docs/adr/006-initial-main-and-web-merges.md). First obtain the owner's license and publication decision. `prepare NEW_DIRECTORY --repo-name REPO --license-file APPROVED_FILE` preserves the license bytes and creates only the three root documents, with `REPO` as the README heading. `publish DIRECTORY pb-commits-it/REPO --first-publication-approved --evidence-directory NEW_EVIDENCE_DIRECTORY` pushes main once, applies and reads back the rulesets and repository settings, and records the remote SHA. It refuses existing local targets, populated remotes and nonempty evidence directories. Any failed step stops the procedure. For a repository that stays private until after its first merge, `create-private DIRECTORY pb-commits-it/REPO --private-creation-approved --evidence-directory NEW_EVIDENCE_DIRECTORY` creates it private, pushes main once and applies the same controls, recording any control GitHub withholds from a private repository instead of skipping it. It never changes visibility. `make-public pb-commits-it/REPO --publication-approved --repository-id ID --evidence-directory NEW_EVIDENCE_DIRECTORY` is the separate publication step: it switches that exact repository public, then re-applies and reads back every control with nothing tolerated.

From a clean implementation checkout, `scripts/bootstrap-repo.sh connect pb-commits-it/REPO BRANCH` fetches the published main and validates the single bootstrap root. It connects the two histories with one merge, preserves the branch README, combines `.gitignore` lines with branch lines first, and requires any existing LICENSE to match main byte for byte. Both inputs and the resulting history pass the private guardrails. An already connected branch is refused. Existing commits and timestamps are unchanged. Push the resulting branch only within the owner's publication scope, with an explicit public destination such as `git push origin HEAD:refs/heads/kit/foundation`; the new head needs its own independent review before a merge.

TypeScript builds always copy a fresh schema set. Prior generated schema directories are retained under ignored `.build/schema-archives/`, outside `dist`, so incremental builds cannot package obsolete definitions.

`templates/rulesets/` contains unapplied rulesets; the PR rule allows merge commits only. `scripts/apply-rulesets.sh pb-commits-it/<repo>` is a human-authorized later operation: it applies and reads back both rulesets. Do not run it as part of setup. The release tags start locked, including creation; a later approved release window must explicitly authorize tag creation. The initial public trust registry is empty, so tag clearance fails until an approved public key is provisioned.

`scripts/post-review-status.sh pb-commits-it/<repo> <pr-number> <review.json>` is also a later local operation, never a CI step. It selects the named account, checks the current head SHA, and posts the fixed `review/independent` status only for the matching review. The required family and model come from owner-managed `~/.config/field-deployment/review-policy.json`, with nonempty `reviewer_family` and `reviewer_model` fields. A missing or malformed policy blocks the operation before any API call. The builder family must differ; the public status description contains only the verdict and short commit SHA. The required receipt shape and trust boundaries are in [ADR 003](docs/adr/003-clearance-and-review.md). For clearance, use `field-kit clearance issue --root . --candidate NAME --release-id vX.Y.Z --key EXTERNAL_KEY --key-id APPROVED_ID --out release/clearance.json` after staging every public artifact. The manifest at `release/release.json` binds that receipt and the independently derived inventory. Validate with `field-kit clearance verify release/release.json --trusted-keys TRUST_REGISTRY --tag vX.Y.Z`; the Node equivalent takes the tag as its final positional argument. A changed file set, candidate or tag requires fresh clearance.

These tools have only been exercised against a mock API; no GitHub enforcement is claimed.

## Evidence and limits

Tests cover hook acceptance/rejection, old-commit contamination, bundle corruption and missing references, release signatures and stale receipts, workflow policy failures, explicit-account API requests, synthetic determinism, web-component behavior and scratch nginx configuration handling. `scripts/verify.sh` runs lint, types, tests, builds and the actual recording verifier, stopping on any failed command. It is the project verification entrypoint.

The first secret-test token was exempted by the scanner; the fixture now uses a reproducible high-entropy fake and verifies a nonzero exit. An npm lock update omitted native optional dependencies; regenerating the lock in an empty build directory restored a successful frozen install. Neither result is treated as a passing check until its failing case was rerun.

Deployment templates in [templates/deploy](templates/deploy/README.md) remain drafts. Their fixture tests do not prove server syntax, Linux isolation, ext4 crash recovery, capacity or certificate renewal. Resource limits remain unrendered until measured by the owning project. The CI airgap and ingestion recording profiles belong to projects 2 and 3 and are rejected by the current verifier. Public naming clearance, signing-key provisioning, active GitHub rulesets, actual hosted CI, publication and server deployment remain later approved operations.

To upgrade an existing kit installation, use
`scripts/install-guardrails.sh --upgrade-from c8baa70 /path/to/consumer` from a
clean, committed kit checkout. The previous commit must exist locally. The prior installer’s declared file list establishes ownership. Every
existing installed file must belong to that installer and exactly match that commit; local modifications,
missing old files, unknown versions and legacy hooks stop the entire preflight
without replacing files. New kit files are installed only into absent paths.
Each replacement prints its path, previous/current kit commits and before/after
SHA-256 digests. The private list is never an installed file and is never printed
or hashed. Ordinary installation still refuses differing files.

After installation or upgrade, run `scripts/setup-guardrail-tools.sh` in the
consumer repository with uv 0.9.26. It installs the pinned font tools into the
ignored `.toolchain/guardrails` environment used by the hooks. Missing font tools
fail closed when a font needs projection. CI provisions the same tool requirements
for all three profiles, without adding a Python application lock to web-only repos.
Consumers with existing workflows must also integrate the updated profile’s history
job; the guardrail upgrade does not overwrite custom workflow files.
