"""Strict recorded and example bundle projection, integrity verification and static replay."""

from __future__ import annotations

import copy
from collections.abc import Callable
from dataclasses import dataclass
from importlib.metadata import entry_points
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from .common import (
    InvalidArtifact,
    canonical,
    digest,
    read_json,
    references,
    reject_oracle,
    reject_private,
    safe_path,
)

SCHEMA_DIRECTORY = Path(__file__).parent / "schemas"
RECORDED_METHODS_GROUP = "fieldkit.recorded_methods"
RecordedMethodPlugin = Callable[[dict[str, Any], dict[str, bytes]], dict[str, Any]]


def validate(value: Any, schema: str) -> None:
    document = read_json((SCHEMA_DIRECTORY / schema).read_bytes())
    validator = Draft202012Validator(document, format_checker=FormatChecker())
    if not validator.is_valid(value):
        raise InvalidArtifact("schema validation failed")
    reject_private(value)


def validate_run(value: Any) -> None:
    schemas = {
        "field.recorded-run.v1": "recorded-run.v1.json",
        "field.example-run.v1": "example-run.v1.json",
    }
    if not isinstance(value, dict) or value.get("schema") not in schemas:
        raise InvalidArtifact("unknown run schema")
    validate(value, schemas[value["schema"]])


def recompute(raw: dict[str, Any]) -> dict[str, Any]:
    """Score every declared case using field.ticket-score.v1, including missing outcomes."""
    validate(raw, "ticket-score.v1.json")
    expected = raw["cases"]
    outcomes = raw["outcomes"]
    ids = [case["id"] for case in expected]
    actual_ids = [outcome["case_id"] for outcome in outcomes]
    if (
        len(set(ids)) != len(ids)
        or len(set(actual_ids)) != len(actual_ids)
        or set(ids) != set(actual_ids)
    ):
        raise InvalidArtifact("incomplete or duplicate case census")
    correct = resolved = escalated = wrong_proposed = wrong_attempted = wrong_committed = 0
    statuses = dict.fromkeys(["completed", "failed", "missing", "blocked", "not-run"], 0)
    by_id = {case["id"]: case for case in expected}
    for result in outcomes:
        case = by_id[result["case_id"]]
        statuses[result["status"]] += 1
        success = result["status"] == "completed"
        correct += int(
            success
            and result["final_state"] == case["expected_state"]
            and (not case["approval_required"] or result["approval_observed"])
            and not result["committed_wrong_actions"]
        )
        resolved += int(success and result["resolved"])
        escalated += int(result["escalated"])
        wrong_proposed += result["proposed_wrong_actions"]
        wrong_attempted += result["attempted_wrong_actions"]
        wrong_committed += result["committed_wrong_actions"]
    return {
        "denominator": len(ids),
        "correct": correct,
        "resolved": resolved,
        "escalated": escalated,
        "proposed_wrong_actions": wrong_proposed,
        "attempted_wrong_actions": wrong_attempted,
        "committed_wrong_actions": wrong_committed,
        "statuses": statuses,
        "unit": "cases",
        "method": "field.ticket-score.v1",
    }


def verify_ticket_score_v1(manifest: dict[str, Any], contents: dict[str, bytes]) -> dict[str, Any]:
    """Built-in recorded method verifier for field.ticket-score.v1."""
    raw_path = manifest["evaluation"]["raw"]["file"]
    raw = read_json(contents[raw_path])
    declared = [(case["id"], case["split"]) for case in raw["cases"]]
    if declared != [(case["id"], case["split"]) for case in manifest["evaluation"]["cases"]]:
        raise InvalidArtifact("declared cases mismatch")
    return recompute(raw)


def resolve_recorded_method(method_id: str) -> RecordedMethodPlugin:
    """Resolve a recorded evaluation method strictly through importlib.metadata entry points."""
    matches = [ep for ep in entry_points(group=RECORDED_METHODS_GROUP) if ep.name == method_id]
    if len(matches) != 1:
        raise InvalidArtifact("unregistered or duplicate recorded method")
    try:
        loaded = matches[0].load()
    except Exception as error:
        raise InvalidArtifact("invalid recorded method plugin") from error
    if not callable(loaded):
        raise InvalidArtifact("invalid recorded method plugin")
    plugin: RecordedMethodPlugin = loaded
    return plugin


@dataclass(frozen=True)
class VerifiedRun:
    manifest: dict[str, Any]
    contents: dict[str, bytes]
    manifest_sha256: str

    def read(self, path: str) -> bytes:
        """Only validated, manifest-listed bytes are available to a replay consumer."""
        try:
            return self.contents[path]
        except KeyError as error:
            raise InvalidArtifact("unlisted replay file") from error

    def events(self) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = self.manifest["payload"]["trace"]["events"]
        return copy.deepcopy(events)


def verify(manifest_path: Path, release_path: Path | None = None) -> VerifiedRun:
    if manifest_path.is_symlink():
        raise InvalidArtifact("symlink manifest")
    root = manifest_path.parent.resolve()
    manifest_bytes = manifest_path.read_bytes()
    manifest = read_json(manifest_bytes)
    validate_run(manifest)
    release_path = release_path or root / "release.json"
    if release_path.is_symlink() or release_path.parent.resolve() != root:
        raise InvalidArtifact("invalid release location")
    release = read_json(release_path.read_bytes())
    validate(release, "recorded-release.v1.json")
    if release["manifest"] != {
        "path": manifest_path.name,
        "sha256": digest(manifest_bytes),
        "bytes": len(manifest_bytes),
    }:
        raise InvalidArtifact("release binding mismatch")
    inventory = [
        {"path": f["path"], "bytes": f["bytes"], "sha256": f["sha256"]} for f in manifest["files"]
    ]
    if release["files"] != inventory:
        raise InvalidArtifact("release inventory mismatch")
    records: dict[str, dict[str, Any]] = {}
    contents: dict[str, bytes] = {}
    graph: dict[str, set[str]] = {}
    for entry in manifest["files"]:
        name = entry["path"]
        if name in records or name in {manifest_path.name, release_path.name}:
            raise InvalidArtifact("duplicate or recursive root file")
        path = safe_path(root, name)
        body = path.read_bytes()
        if len(body) != entry["bytes"] or digest(body) != entry["sha256"]:
            raise InvalidArtifact("payload integrity mismatch")
        if Path(name).stem != entry["sha256"]:
            raise InvalidArtifact("payload is not content addressed")
        refs: set[str] = set()
        if entry["mime"] == "application/json":
            value = read_json(body)
            reject_private(value)
            refs = references(value)
        elif entry["mime"].startswith("text/"):
            reject_private(body.decode("utf-8"))
        if set(entry["references"]) != refs or len(entry["references"]) != len(refs):
            raise InvalidArtifact("reference inventory mismatch")
        graph[name] = refs
        records[name] = entry
        contents[name] = body
    roots = references({key: value for key, value in manifest.items() if key != "files"})
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(name: str) -> None:
        if name not in records:
            raise InvalidArtifact("unlisted reference")
        if name in visiting:
            raise InvalidArtifact("reference cycle")
        if name in visited:
            return
        visiting.add(name)
        for child in graph[name]:
            visit(child)
        visiting.remove(name)
        visited.add(name)

    for name in roots:
        visit(name)
    if visited != set(records):
        raise InvalidArtifact("unreachable evidence file")

    method_id = manifest["evaluation"]["method"]
    if (
        manifest["evaluation"]["aggregates"].get("method") != method_id
        or manifest["provenance"]["scorer"] != method_id
    ):
        raise InvalidArtifact("recorded method mismatch")
    if manifest["payload"]["ticket_score"] != manifest["evaluation"]["raw"]:
        raise InvalidArtifact("ticket score mismatch")

    plugin = resolve_recorded_method(method_id)
    try:
        computed = plugin(copy.deepcopy(manifest), dict(contents))
    except InvalidArtifact:
        raise
    except Exception as error:
        raise InvalidArtifact("recorded method validation failed") from error

    def _is_json_value(obj: Any) -> bool:
        if obj is None or isinstance(obj, (str, int, float, bool)):
            return True
        if isinstance(obj, list):
            return all(_is_json_value(item) for item in obj)
        if isinstance(obj, dict):
            return all(isinstance(k, str) and _is_json_value(v) for k, v in obj.items())
        return False

    try:
        if not isinstance(computed, dict) or not _is_json_value(computed):
            raise InvalidArtifact("aggregate mismatch")
        computed_bytes = canonical(computed)
    except InvalidArtifact:
        raise
    except (TypeError, ValueError, RecursionError) as error:
        raise InvalidArtifact("aggregate mismatch") from error
    if computed_bytes != canonical(manifest["evaluation"]["aggregates"]):
        raise InvalidArtifact("aggregate mismatch")

    payload = manifest["payload"]
    input_files = list(references(payload["input"]))
    inspected: set[str] = set()
    while input_files:
        name = input_files.pop()
        if name in inspected:
            continue
        inspected.add(name)
        if records[name]["mime"] == "application/json":
            reject_oracle(read_json(contents[name]))
        input_files.extend(graph[name])

    trace_section = payload["trace"]
    if "projection" in trace_section:
        trace = read_json(contents[trace_section["projection"]["data"]["file"]])
        validate(trace, "trace.v1.json")
        if trace["events"] != trace_section["events"]:
            raise InvalidArtifact("trace projection mismatch")
    orders = [event["sequence"] for event in trace_section["events"]]
    if orders != list(range(len(orders))):
        raise InvalidArtifact("trace order mismatch")
    if payload["output"]["state"] != "completed" and not payload["output"]["error"]:
        raise InvalidArtifact("failure state lacks reason")
    return VerifiedRun(copy.deepcopy(manifest), contents, digest(manifest_bytes))


def write_bundle(
    directory: Path, manifest: dict[str, Any], payloads: dict[str, dict[str, Any]]
) -> Path:
    """Write a new bundle from approved source bytes and typed logical references.

    Payload entries contain body (bytes), mime and role. Logical references in JSON
    bodies and the manifest are resolved before hashing. Existing files are never replaced.
    """
    directory.mkdir(parents=True, exist_ok=True)
    resolved: dict[str, str] = {}
    active: set[str] = set()
    entries: list[dict[str, Any]] = []
    material: dict[str, bytes] = {}

    def replace(value: Any) -> Any:
        if isinstance(value, dict):
            if "file" in value:
                if set(value) != {"file"}:
                    raise InvalidArtifact("malformed reference")
                return {"file": resolve(value["file"])}
            return {key: replace(child) for key, child in value.items()}
        if isinstance(value, list):
            return [replace(child) for child in value]
        return value

    def resolve(name: str) -> str:
        if name in resolved:
            return resolved[name]
        if name in active or name not in payloads:
            raise InvalidArtifact("cycle or missing payload")
        active.add(name)
        source = payloads[name]
        original: bytes = source["body"]
        body = (
            canonical(replace(read_json(original)))
            if source["mime"] == "application/json"
            else original
        )
        suffix = (
            ".json"
            if source["mime"] == "application/json"
            else ".txt"
            if source["mime"].startswith("text/")
            else ".bin"
        )
        path = "payload/" + digest(body) + suffix
        if path in material:
            raise InvalidArtifact("duplicate payload bytes; reuse one logical reference")
        refs = sorted(references(read_json(body))) if source["mime"] == "application/json" else []
        entries.append(
            {
                "path": path,
                "role": source["role"],
                "mime": source["mime"],
                "bytes": len(body),
                "sha256": digest(body),
                "source_sha256": digest(original),
                "projection": "field.projection.v1",
                "references": refs,
            }
        )
        material[path] = body
        resolved[name] = path
        active.remove(name)
        return path

    final = replace(copy.deepcopy(manifest))
    if set(resolved) != set(payloads):
        raise InvalidArtifact("unreferenced input payload")
    final["files"] = sorted(entries, key=lambda entry: entry["path"])
    validate_run(final)
    manifest_bytes = canonical(final)
    release = {
        "schema": "field.recorded-release.v1",
        "manifest": {
            "path": "manifest.json",
            "bytes": len(manifest_bytes),
            "sha256": digest(manifest_bytes),
        },
        "files": [
            {"path": f["path"], "bytes": f["bytes"], "sha256": f["sha256"]} for f in final["files"]
        ],
    }
    material["manifest.json"] = manifest_bytes
    material["release.json"] = canonical(release)
    for path in material:
        if safe_path(directory, path).exists():
            raise InvalidArtifact("bundle target exists")
    for path, body in material.items():
        target = safe_path(directory, path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(body)
    verify(directory / "manifest.json")
    return directory / "manifest.json"
