# Changelog

## Unreleased (`fix/template-hygiene`)

### Security and privacy
- **Git identity & hook isolation (`scripts/setup.sh`, `scripts/install_guardrails.py`, `scripts/maintainer-setup.sh`):** `scripts/setup.sh` and `scripts/install-guardrails.sh` no longer set `user.name`, `user.email`, commit signing, `core.hooksPath`, or `fieldkit.chainedHooksPath` in a user's clone. Repo-local maintainer identity, SSH signing, and `.githooks` activation moved to explicit opt-in `scripts/maintainer-setup.sh` (`--local` only).
- **Local host-guard configuration (`python/fieldkit/host_guard.py`, `host-guard.example.toml`):** Added `load_host_guard_config` and `HostGuard` reading gitignored `host-guard.local.toml` (also blocked from commits by `scripts/guardrails.py`). Committed neutral `host-guard.example.toml` with zero real times and zero timezone hints; host guards stay disabled when `host-guard.local.toml` is absent.
- **Test-only fault harness (`python/fieldkit/fault_harness.py`, `field-kit fault-audit`):** Added `FaultCase`, `run_fault_suite`, and AST scanner `audit_production_switches` (`field-kit fault-audit`) to keep negative fault/mutant switches out of production security code.

### Developer experience and design
- **Tested `uv` range & actionable diagnostics (`scripts/setup.sh`, `scripts/setup-guardrail-tools.sh`, `scripts/check_runtime.py`, `scripts/check_workflows.py`, `scripts/scaffold_ci.py`, `scripts/install_gitleaks.py`):** Accepted tested `uv` range `>=0.9.26,<0.11.0` instead of failing on exact `0.9.26`, replaced bare `FAIL` outputs with `FAIL: <cause>. Fix: <remediation>`, and added `--include=dev` to `npm ci` so `NODE_ENV=production` never drops `devDependencies`.
- **Dark theme in `@field-kit/design` (`packages/design/tokens/tokens.json`, `packages/design/css/base.css`):** Added WCAG AA verified cyanotype-night (`night.*`) colour tokens (`#0a1834` ground, `#e9e6dd` ink, `#ee5c40` signal) and wired semantic light/dark CSS custom properties via `@media (prefers-color-scheme: dark)` and `[data-theme="dark"]` / `[data-theme="light"]`.
- **Project README template & linter (`templates/README.project.md`, `python/fieldkit/readme_lint.py`, `field-kit readme-lint`):** Added a standalone project README template with plain-language opening, screenshot slot, `Prerequisites`, `Quickstart`, and `Limits` sections, plus a CLI linter rejecting internal programme jargon (`ADR 010`, `Client A–E`, `Project N`, `Slice N`).
