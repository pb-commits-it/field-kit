"""Authenticated local name clearance without putting the private policy in CI."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from .common import InvalidArtifact, canonical, digest, read_json, safe_path
from .name_check import DEFAULT_DENYLIST, POLICY_VERSION, check_bytes, check_candidate, check_text
from .recorded import validate

SCHEMA = "field.clearance.v1"


def inventory(root: Path, paths: list[str]) -> list[dict[str, Any]]:
    if not paths or len(set(paths)) != len(paths):
        raise InvalidArtifact("empty or duplicate artifact inventory")
    result = []
    for name in sorted(paths):
        content = safe_path(root, name).read_bytes()
        result.append({"path": name, "bytes": len(content), "sha256": digest(content)})
    return result


def issue(
    candidate: str,
    root: Path,
    paths: list[str],
    private_key: Path,
    key_id: str,
    denylist: Path = DEFAULT_DENYLIST,
) -> dict[str, Any]:
    """Sign an exact text artifact inventory after the local private scan passes."""
    if not candidate.strip() or not key_id or check_candidate(candidate, denylist) != "pass":
        raise InvalidArtifact("clearance failed")
    if private_key.resolve().is_relative_to(root.resolve()) or denylist.resolve().is_relative_to(
        root.resolve()
    ):
        raise InvalidArtifact("private inputs must be external")
    entries = inventory(root, paths)
    for entry in entries:
        if not check_text(entry["path"], denylist) or not check_bytes(
            safe_path(root, entry["path"]).read_bytes(), denylist
        ):
            raise InvalidArtifact("clearance failed")
    key = serialization.load_pem_private_key(private_key.read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise InvalidArtifact("unsupported signing key")
    payload = {
        "schema": SCHEMA,
        "candidate": candidate,
        "policy": POLICY_VERSION,
        "artifact_set_sha256": digest(canonical(entries)),
        "result": "pass",
        "key_id": key_id,
    }
    return {**payload, "signature": base64.b64encode(key.sign(canonical(payload))).decode("ascii")}


def verify_receipt(
    receipt: dict[str, Any],
    candidate: str,
    root: Path,
    paths: list[str],
    trusted_keys: dict[str, str],
) -> None:
    validate(receipt, "clearance.v1.json")
    required = {
        "schema",
        "candidate",
        "policy",
        "artifact_set_sha256",
        "result",
        "key_id",
        "signature",
    }
    if set(receipt) != required or any(not isinstance(value, str) for value in receipt.values()):
        raise InvalidArtifact("malformed clearance receipt")
    if (
        receipt["schema"] != SCHEMA
        or receipt["policy"] != POLICY_VERSION
        or receipt["result"] != "pass"
    ):
        raise InvalidArtifact("invalid clearance decision")
    if receipt["candidate"] != candidate or not candidate.strip():
        raise InvalidArtifact("candidate changed")
    if receipt["artifact_set_sha256"] != digest(canonical(inventory(root, paths))):
        raise InvalidArtifact("artifact inventory changed")
    if receipt["key_id"] not in trusted_keys:
        raise InvalidArtifact("untrusted issuer")
    try:
        key_bytes = base64.b64decode(trusted_keys[receipt["key_id"]], validate=True)
        signature = base64.b64decode(receipt["signature"], validate=True)
        payload = {key: value for key, value in receipt.items() if key != "signature"}
        Ed25519PublicKey.from_public_bytes(key_bytes).verify(signature, canonical(payload))
    except (ValueError, InvalidSignature) as error:
        raise InvalidArtifact("unauthenticated clearance") from error


def verify_release(manifest_path: Path, trusted_keys_path: Path) -> None:
    """Tag CI binds both the signed clearance and exact publication inventory."""
    root = manifest_path.parent
    manifest = read_json(manifest_path.read_bytes())
    validate(manifest, "release.v1.json")
    required = {"schema", "candidate", "artifacts", "clearance"}
    if (
        not isinstance(manifest, dict)
        or set(manifest) != required
        or manifest["schema"] != "field.release.v1"
    ):
        raise InvalidArtifact("invalid release manifest")
    clearance = manifest["clearance"]
    if not isinstance(clearance, dict) or set(clearance) != {"path", "bytes", "sha256"}:
        raise InvalidArtifact("invalid clearance binding")
    paths = [entry["path"] for entry in manifest["artifacts"]]
    if clearance["path"] in paths or manifest_path.name in paths:
        raise InvalidArtifact("recursive release inventory")
    if manifest["artifacts"] != inventory(root, paths):
        raise InvalidArtifact("release artifact mismatch")
    receipt_bytes = safe_path(root, clearance["path"]).read_bytes()
    if len(receipt_bytes) != clearance["bytes"] or digest(receipt_bytes) != clearance["sha256"]:
        raise InvalidArtifact("clearance receipt changed")
    trusted = read_json(trusted_keys_path.read_bytes())
    if (
        not isinstance(trusted, dict)
        or not trusted
        or any(not isinstance(k, str) or not isinstance(v, str) for k, v in trusted.items())
    ):
        raise InvalidArtifact("trusted issuers not configured")
    verify_receipt(read_json(receipt_bytes), manifest["candidate"], root, paths, trusted)
