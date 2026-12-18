from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from example_bundle import example_inputs
from fieldkit.common import InvalidArtifact, canonical, digest, read_json
from fieldkit.recorded import recompute, verify, write_bundle


def invoke(path: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "fieldkit.cli", "recorded", "verify", str(path)],
        capture_output=True,
        text=True,
    )


def rebind(path: Path, manifest: dict) -> None:
    path.write_bytes(canonical(manifest))
    release_path = path.parent / "release.json"
    release = read_json(release_path.read_bytes())
    release["manifest"] = {
        "path": path.name,
        "bytes": path.stat().st_size,
        "sha256": digest(path.read_bytes()),
    }
    release["files"] = [
        {"path": f["path"], "bytes": f["bytes"], "sha256": f["sha256"]} for f in manifest["files"]
    ]
    release_path.write_bytes(canonical(release))


def test_example_roundtrip_replay_and_census(tmp_path: Path) -> None:
    manifest, payloads = example_inputs()
    path = write_bundle(tmp_path, manifest, payloads)
    bundle = verify(path)
    assert invoke(path).returncode == 0
    assert bundle.manifest["evaluation"]["aggregates"]["denominator"] == 2
    assert bundle.manifest["evaluation"]["aggregates"]["statuses"]["missing"] == 1
    assert (
        bundle.manifest["payload"]["timing"]["requests"][0]["received_ns"] == "1797465600000000001"
    )
    assert bundle.events()[1]["state"] == "missing"
    with pytest.raises(InvalidArtifact):
        bundle.read("unlisted.txt")
    for entry in bundle.manifest["files"]:
        assert digest(bundle.read(entry["path"])) == entry["sha256"]


@pytest.mark.parametrize(
    "failure",
    [
        "payload-bytes",
        "missing-payload",
        "missing-release",
        "release-binding",
        "aggregate",
        "unknown-field",
        "private-field",
        "unsafe-nanoseconds",
        "traversal",
        "symlink",
        "duplicate-file",
        "unlisted-reference",
        "unsupported-profile",
        "null-reason",
        "missing-case",
        "trace-order",
    ],
)
def test_each_invalid_example_bundle_exits_nonzero(tmp_path: Path, failure: str) -> None:
    source, payloads = example_inputs()
    path = write_bundle(tmp_path, source, payloads)
    manifest = read_json(path.read_bytes())
    if failure == "payload-bytes":
        (tmp_path / manifest["files"][0]["path"]).write_bytes(b"tampered")
    elif failure == "missing-payload":
        manifest["files"][0]["path"] = "payload/" + "f" * 64 + ".json"
        rebind(path, manifest)
    elif failure == "missing-release":
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "fieldkit.cli",
                "recorded",
                "verify",
                str(path),
                "--release",
                str(tmp_path / "absent.json"),
            ],
            capture_output=True,
            text=True,
        )
        assert result.returncode != 0
        return
    elif failure == "release-binding":
        manifest["identity"]["run_id"] = "changed"
        path.write_bytes(canonical(manifest))
    else:
        if failure == "aggregate":
            manifest["evaluation"]["aggregates"]["correct"] += 1
        elif failure == "unknown-field":
            manifest["unexpected"] = True
        elif failure == "private-field":
            manifest["payload"]["engine"]["launch_env"] = {"example": "private"}
        elif failure == "unsafe-nanoseconds":
            manifest["payload"]["timing"]["requests"][0]["received_ns"] = 1797465600000000001
        elif failure == "traversal":
            manifest["files"][0]["path"] = "../outside.json"
        elif failure == "symlink":
            target = tmp_path / "alias"
            target.symlink_to(tmp_path / "payload", target_is_directory=True)
            manifest["files"][0]["path"] = manifest["files"][0]["path"].replace(
                "payload/", "alias/"
            )
        elif failure == "duplicate-file":
            manifest["files"].append(manifest["files"][0])
        elif failure == "unlisted-reference":
            manifest["payload"]["input"]["ticket"] = {"file": "absent.json"}
        elif failure == "unsupported-profile":
            manifest["payload"]["profile"] = "ci.airgap.v1"
        elif failure == "null-reason":
            manifest["payload"]["tokens"]["engine"]["reason"] = None
        elif failure == "missing-case":
            manifest["evaluation"]["cases"] = manifest["evaluation"]["cases"][:1]
        elif failure == "trace-order":
            manifest["payload"]["trace"]["events"][0]["sequence"] = 3
        rebind(path, manifest)
    result = invoke(path)
    assert result.returncode != 0 and result.stdout.strip() == "FAIL"


def test_writer_rejects_cycle_and_unreachable_files(tmp_path: Path) -> None:
    manifest, payloads = example_inputs()
    payloads["received"]["body"] = canonical({"next": {"file": "received"}})
    with pytest.raises(InvalidArtifact):
        write_bundle(tmp_path / "cycle", manifest, payloads)
    manifest, payloads = example_inputs()
    payloads["extra"] = {"body": b"unreachable", "mime": "text/plain", "role": "evidence"}
    with pytest.raises(InvalidArtifact):
        write_bundle(tmp_path / "extra", manifest, payloads)


def test_raw_census_rejects_absent_outcomes() -> None:
    _, payloads = example_inputs()
    raw = json.loads(payloads["score"]["body"])
    raw["outcomes"] = raw["outcomes"][:1]
    with pytest.raises(InvalidArtifact):
        recompute(raw)


def test_writer_refuses_existing_bundle(tmp_path: Path) -> None:
    manifest, payloads = example_inputs()
    path = write_bundle(tmp_path, manifest, payloads)
    before = path.read_bytes()
    with pytest.raises(InvalidArtifact):
        write_bundle(tmp_path, manifest, payloads)
    assert path.read_bytes() == before


def test_inference_input_cannot_contain_structured_gold(tmp_path: Path) -> None:
    manifest, payloads = example_inputs()
    payloads["ticket"]["body"] = canonical({"synthetic": True, "answer_key": "credit"})
    with pytest.raises(InvalidArtifact):
        write_bundle(tmp_path, manifest, payloads)


def test_example_without_required_trace_projection_is_rejected() -> None:
    fixture = Path(__file__).parent / "fixtures/recorded-example/manifest.json"
    assert invoke(fixture).returncode != 0


@pytest.mark.parametrize(
    "mismatch", ["recorded-example", "example-true", "example-date", "wrong-schema", "empty-reason"]
)
def test_schema_labels_and_recording_time_cannot_disagree(tmp_path, mismatch):
    manifest, payloads = example_inputs()
    path = write_bundle(tmp_path, manifest, payloads)
    manifest = read_json(path.read_bytes())
    if mismatch == "recorded-example":
        manifest["schema"] = "field.recorded-run.v1"
        manifest["labels"].pop("example")
        manifest["labels"]["recorded"] = True
        manifest["identity"].pop("recorded_at_unavailable_reason")
        manifest["identity"]["recorded_at"] = "2026-12-18T00:00:00Z"
    elif mismatch == "example-true":
        manifest["labels"]["recorded"] = True
    elif mismatch == "example-date":
        manifest["identity"]["recorded_at"] = "2026-12-18T00:00:00Z"
    elif mismatch == "wrong-schema":
        manifest["schema"] = "field.recorded-run.v1"
    else:
        manifest["identity"]["recorded_at_unavailable_reason"] = "  "
    rebind(path, manifest)
    assert invoke(path).returncode != 0


def test_verifier_reports_the_example_schema(tmp_path):
    manifest, payloads = example_inputs()
    path = write_bundle(tmp_path, manifest, payloads)
    assert invoke(path).stdout.strip() == "PASS field.example-run.v1"


def test_recording_contract_retains_captured_envelope(tmp_path):
    from fieldkit.recorded import validate_run

    # In-memory schema-contract input, not a claim that a model run was captured.
    manifest = read_json(
        (Path(__file__).parent / "fixtures/recorded-trace-example/manifest.json").read_bytes()
    )
    manifest["schema"] = "field.recorded-run.v1"
    manifest["labels"].pop("example")
    manifest["labels"]["recorded"] = True
    manifest["identity"].pop("recorded_at_unavailable_reason")
    manifest["identity"]["recorded_at"] = "2026-12-18T00:00:00Z"
    manifest["provenance"]["evidence_kind"] = "captured"
    validate_run(manifest)
    example, payloads = example_inputs()
    example["schema"] = manifest["schema"]
    example["labels"] = manifest["labels"]
    example["identity"] = manifest["identity"]
    example["provenance"]["evidence_kind"] = "captured"
    path = write_bundle(tmp_path, example, payloads)
    assert invoke(path).stdout.strip() == "PASS field.recorded-run.v1"
