#!/bin/sh
set -eu
cd "$(dirname -- "$0")/.."
uv lock --check
uv run --locked ruff check .
uv run --locked ruff format --check python scripts tests templates/deploy
uv run --locked mypy
uv run --locked python scripts/check_runtime.py --output .build/runtime.json
python3 scripts/check_workflows.py .
uv run --locked pytest
npm run lint
npm run typecheck
npm run test
uv build --no-sources
npm run build
uv run --locked field-kit recorded verify tests/fixtures/recorded-trace-example/manifest.json
