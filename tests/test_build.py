"""Exercise the published entrypoint after an incremental build, not source imports."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_incremental_build_replaces_schemas_and_enforces_example_honesty(tmp_path):
    for directory in ["packages/typescript/src", "python/fieldkit/schemas"]:
        shutil.copytree(ROOT / directory, tmp_path / directory)
    (tmp_path / "scripts").mkdir()
    shutil.copy2(ROOT / "scripts/copy-schemas.mjs", tmp_path / "scripts/copy-schemas.mjs")
    for name in ["package.json", "tsconfig.json", "tsconfig.build.json"]:
        shutil.copy2(ROOT / name, tmp_path / name)
    (tmp_path / "node_modules").symlink_to(ROOT / "node_modules", target_is_directory=True)
    source = tmp_path / "python/fieldkit/schemas"
    destination = tmp_path / "dist/schemas"
    destination.mkdir(parents=True)
    for schema in source.iterdir():
        (destination / schema.name).write_text("{}\n")
    (destination / "obsolete.v1.json").write_text("{}\n")
    for _ in range(2):
        result = subprocess.run(
            ["npm", "run", "build"], cwd=tmp_path, capture_output=True, text=True
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert {p.name: p.read_bytes() for p in destination.iterdir()} == {
            p.name: p.read_bytes() for p in source.iterdir()
        }
    # Retain old generated outputs outside the built package, without deleting them.
    assert any((tmp_path / ".build/schema-archives").glob("*/schemas/obsolete.v1.json"))
    result = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            """
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { validateRun, verify } from './dist/recorded-run.js';
const example = JSON.parse(readFileSync(process.argv[1]));
assert.equal(verify(process.argv[1]).isRecorded, false);
example.schema = 'field.recorded-run.v1';
example.labels.recorded = true;
example.labels.example = false;
example.identity.recorded_at = '2026-12-17T00:00:00Z';
delete example.identity.recorded_at_unavailable_reason;
assert.throws(() => validateRun(example), /Schema validation failed/);
""",
            str(ROOT / "tests/fixtures/recorded-trace-example/manifest.json"),
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
