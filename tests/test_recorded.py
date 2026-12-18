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


def test_missing_and_failing_method_plugins_are_rejected_and_registered_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from importlib.metadata import EntryPoint

    import fieldkit.recorded as recorded_mod

    manifest, payloads = example_inputs()
    custom_method = "example.custom-score.v1"
    for target in (manifest["evaluation"], manifest["evaluation"]["aggregates"]):
        target["method"] = custom_method
    manifest["provenance"]["scorer"] = custom_method
    manifest["evaluation"]["aggregates"] = {
        "denominator": 2,
        "method": custom_method,
        "passed": 1,
    }

    # 1. Missing plugin -> rejected
    with pytest.raises(InvalidArtifact, match="unregistered"):
        write_bundle(tmp_path / "missing-plugin", manifest, payloads)

    # 1b. Duplicate plugin registrations -> rejected
    monkeypatch.setattr(
        recorded_mod,
        "entry_points",
        lambda *, group: [
            EntryPoint(name=custom_method, value="fake:one", group=group),
            EntryPoint(name=custom_method, value="fake:two", group=group),
        ],
    )
    with pytest.raises(InvalidArtifact, match="duplicate"):
        write_bundle(tmp_path / "dup-plugin", manifest, payloads)

    # 1c. Broken import on EntryPoint.load() -> wrapped as InvalidArtifact
    monkeypatch.setattr(
        recorded_mod,
        "entry_points",
        lambda *, group: [
            EntryPoint(name=custom_method, value="nonexistent_pkg_xyz:fn", group=group)
        ],
    )
    with pytest.raises(InvalidArtifact, match="invalid recorded method plugin"):
        write_bundle(tmp_path / "broken-import-plugin", manifest, payloads)

    # 1d. Non-callable plugin object -> rejected
    monkeypatch.setattr(EntryPoint, "load", lambda self: "not-callable")
    with pytest.raises(InvalidArtifact, match="invalid recorded method plugin"):
        write_bundle(tmp_path / "noncallable-plugin", manifest, payloads)

    # 2a. Plugin raising validation failure -> rejected
    def _failing_plugin(m: dict, c: dict[str, bytes]) -> dict:
        raise ValueError("plugin validation failed")

    monkeypatch.setattr(EntryPoint, "load", lambda self: _failing_plugin)
    with pytest.raises(InvalidArtifact, match="validation failed"):
        write_bundle(tmp_path / "failing-plugin", manifest, payloads)

    # 2b. Plugin returning mismatched aggregates (including bool vs int) -> rejected
    monkeypatch.setattr(
        EntryPoint,
        "load",
        lambda self: lambda m, c: {"denominator": 2, "method": custom_method, "passed": True},
    )
    with pytest.raises(InvalidArtifact, match="aggregate mismatch"):
        write_bundle(tmp_path / "bool-vs-int-plugin", manifest, payloads)

    # 2c. Valid registered plugin -> accepted
    monkeypatch.setattr(
        EntryPoint,
        "load",
        lambda self: lambda m, c: {"denominator": 2, "method": custom_method, "passed": 1},
    )
    ok_path = write_bundle(tmp_path / "valid-plugin", manifest, payloads)
    assert verify(ok_path).manifest["evaluation"]["method"] == custom_method


def test_bundle_without_trace_projection_is_accepted_and_mismatched_projection_rejected(
    tmp_path: Path,
) -> None:
    # 3. Omitted projection (not null) is accepted
    manifest, payloads = example_inputs()
    manifest["payload"]["trace"].pop("projection")
    payloads.pop("trace")
    no_proj_path = write_bundle(tmp_path / "no-projection", manifest, payloads)
    verified = verify(no_proj_path)
    assert "projection" not in verified.manifest["payload"]["trace"]
    assert invoke(no_proj_path).returncode == 0

    # Null projection remains rejected
    null_manifest, null_payloads = example_inputs()
    null_manifest["payload"]["trace"]["projection"] = None
    null_payloads.pop("trace")
    with pytest.raises(InvalidArtifact):
        write_bundle(tmp_path / "null-projection", null_manifest, null_payloads)

    # 4. Present projection that disagrees with trace.events is still rejected
    bad_manifest, bad_payloads = example_inputs()
    trace_doc = json.loads(bad_payloads["trace"]["body"])
    trace_doc["events"] = trace_doc["events"][:1]
    bad_payloads["trace"]["body"] = canonical(trace_doc)
    with pytest.raises(InvalidArtifact, match="trace projection mismatch"):
        write_bundle(tmp_path / "mismatched-projection", bad_manifest, bad_payloads)


@pytest.mark.parametrize(
    "bad_seed",
    [
        True,
        False,
        1.5,
        -1,
        None,
        "",
        "   ",
        "seed with spaces",
        "\ufeffseed",
        "example-seed-v1\n",
        "\nexample-seed-v1",
        ["seed"],
        {"seed": "v1"},
    ],
)
def test_public_seed_accepts_string_or_integer_and_rejects_other_types(
    tmp_path: Path, bad_seed: object
) -> None:
    from fieldkit.recorded import validate_run

    manifest, payloads = example_inputs()
    manifest["provenance"]["public_seed"] = "example-seed-v1"
    path = write_bundle(tmp_path / "valid-seed", manifest, payloads)
    written_manifest = read_json(path.read_bytes())
    validate_run(written_manifest)
    assert verify(path).manifest["provenance"]["public_seed"] == "example-seed-v1"

    invalid_manifest = json.loads(canonical(written_manifest))
    invalid_manifest["provenance"]["public_seed"] = bad_seed
    with pytest.raises(InvalidArtifact):
        validate_run(invalid_manifest)


@pytest.mark.parametrize("schema_kind", ["example", "recorded"])
def test_public_seed_trailing_newline_rejected_in_both_schemas(
    tmp_path: Path, schema_kind: str
) -> None:
    from fieldkit.recorded import validate_run

    manifest, payloads = example_inputs()
    if schema_kind == "recorded":
        manifest["schema"] = "field.recorded-run.v1"
        manifest["labels"].pop("example")
        manifest["labels"]["recorded"] = True
        manifest["identity"].pop("recorded_at_unavailable_reason")
        manifest["identity"]["recorded_at"] = "2026-12-18T00:00:00Z"
        manifest["provenance"]["evidence_kind"] = "captured"
    manifest["provenance"]["public_seed"] = "example-seed-v1"
    valid_path = write_bundle(tmp_path / f"valid-{schema_kind}", manifest, payloads)
    written = read_json(valid_path.read_bytes())
    validate_run(written)

    trailing_nl = json.loads(canonical(written))
    trailing_nl["provenance"]["public_seed"] = "example-seed-v1\n"
    with pytest.raises(InvalidArtifact):
        validate_run(trailing_nl)


@pytest.mark.parametrize(
    "bad_return_kind",
    ["set", "nan", "int_key", "nested_int_key", "tuple_int_key", "cycle"],
)
def test_non_json_plugin_return_raises_invalid_artifact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bad_return_kind: str
) -> None:
    from importlib.metadata import EntryPoint

    import fieldkit.recorded as recorded_mod

    cyclic: dict[object, object] = {"denominator": 2, "method": "example.custom-score.v1"}
    cyclic["self"] = cyclic
    cases: dict[str, dict[object, object]] = {
        "set": {"denominator": 2, "method": "example.custom-score.v1", "passed": {1}},
        "nan": {"denominator": 2, "method": "example.custom-score.v1", "passed": float("nan")},
        "int_key": {1: 2, "method": "example.custom-score.v1"},
        "nested_int_key": {
            "denominator": 2,
            "method": "example.custom-score.v1",
            "passed": 1,
            "extra": {1: 2},
        },
        "tuple_int_key": {
            "denominator": 2,
            "method": "example.custom-score.v1",
            "passed": 1,
            "extra": ({1: 2},),
        },
        "cycle": cyclic,
    }
    bad_return = cases[bad_return_kind]

    manifest, payloads = example_inputs()
    custom_method = "example.custom-score.v1"
    for target in (manifest["evaluation"], manifest["evaluation"]["aggregates"]):
        target["method"] = custom_method
    manifest["provenance"]["scorer"] = custom_method
    manifest["evaluation"]["aggregates"] = {
        "denominator": 2,
        "method": custom_method,
        "passed": 1,
    }
    if bad_return_kind == "nested_int_key":
        manifest["evaluation"]["aggregates"]["extra"] = {"1": 2}
    elif bad_return_kind == "tuple_int_key":
        manifest["evaluation"]["aggregates"]["extra"] = [{"1": 2}]
    monkeypatch.setattr(
        recorded_mod,
        "entry_points",
        lambda *, group: [EntryPoint(name=custom_method, value="fake:plugin", group=group)],
    )
    monkeypatch.setattr(EntryPoint, "load", lambda self: lambda m, c: bad_return)
    with pytest.raises(InvalidArtifact, match="aggregate mismatch"):
        write_bundle(tmp_path / "non-json-plugin", manifest, payloads)


def test_support_policy_v1_is_packaged_and_strict() -> None:
    from importlib.resources import files

    policy_bytes = files("fieldkit").joinpath("policies/support-policy.v1.json").read_bytes()
    policy = read_json(policy_bytes)
    assert digest(canonical(policy)) == (
        "26c4399f7ccf2b47cc7e509ffcc37d9e20f37888f7af7b194c0b23a68373f195"
    )
    assert policy["policy_id"] == "support-policy.v1"
    assert policy["threshold_cents"] == 50000
    assert policy["threshold_inclusive"] is True
    assert policy["return_window_days"] == 30
    assert policy["operations"] == ["credit", "return"]
