"""Authenticated local name clearance without exposing the private policy."""

from __future__ import annotations

import base64
import re
import subprocess
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from .binaries import MANIFEST as BINARY_MANIFEST
from .binaries import BinaryFailure, font_projection, is_binary, manifest_entries
from .common import InvalidArtifact, canonical, digest, read_json, safe_path
from .name_check import DEFAULT_DENYLIST, POLICY_VERSION, check_bytes, check_candidate, check_text
from .recorded import validate

SCHEMA = "field.clearance.v1"
MANIFEST = "release/release.json"
RECEIPT = "release/clearance.json"


def repository_root(path: Path) -> Path:
    result = subprocess.run(
        ["git", "-C", str(path), "rev-parse", "--show-toplevel"],
        check=True,
        capture_output=True,
        text=True,
    )
    return Path(result.stdout.strip()).resolve()


def publication_paths(root: Path) -> list[str]:
    """Inventory is derived independently, never selected by the release document."""
    if root.resolve() != repository_root(root):
        raise InvalidArtifact("publication root must be the repository root")
    result = subprocess.run(
        ["git", "-C", str(root), "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        check=True,
        capture_output=True,
    )
    names = set(result.stdout.decode("utf-8").split("\0")) - {"", MANIFEST, RECEIPT}
    # The release directory is always published, including ignored build/download files.
    release = root / "release"
    if release.is_symlink():
        raise InvalidArtifact("symlink in publication")
    if release.exists():
        for path in release.rglob("*"):
            if path.is_symlink():
                raise InvalidArtifact("symlink in publication")
            if path.is_file():
                names.add(path.relative_to(root).as_posix())
    return sorted(names - {MANIFEST, RECEIPT})


def release_name(value: str) -> bool:
    return (
        isinstance(value, str)
        and re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.-]+)?", value) is not None
    )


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
    *,
    release_id: str,
) -> dict[str, Any]:
    """Sign an exact text artifact inventory after the local private scan passes."""
    if not candidate.strip() or not key_id or check_candidate(candidate, denylist) != "pass":
        raise InvalidArtifact("clearance failed")
    if private_key.resolve().is_relative_to(root.resolve()) or denylist.resolve().is_relative_to(
        root.resolve()
    ):
        raise InvalidArtifact("private inputs must be external")
    if not release_name(release_id) or sorted(paths) != publication_paths(root):
        raise InvalidArtifact("incomplete publication inventory or invalid release identity")
    if not check_text(release_id, denylist):
        raise InvalidArtifact("clearance failed")
    entries = inventory(root, paths)
    tracked = set(
        subprocess.run(
            ["git", "-C", str(root), "ls-files", "--cached", "-z"], check=True, capture_output=True
        )
        .stdout.decode()
        .split("\0")
    )

    def read_tracked(name: str) -> bytes:
        if name not in tracked:
            raise BinaryFailure(name, "manifest and license files must be tracked")
        return safe_path(root, name).read_bytes()

    binary_entries = manifest_entries(
        read_tracked(BINARY_MANIFEST) if BINARY_MANIFEST in paths else None, read_tracked, denylist
    )
    for name, entry in binary_entries.items():
        font_projection(name, safe_path(root, name).read_bytes(), entry, denylist)
    for entry in entries:
        name = entry["path"]
        body = safe_path(root, name).read_bytes()
        if not check_text(name, denylist):
            raise InvalidArtifact("clearance failed")
        if is_binary(name, body):
            font_projection(name, body, binary_entries.get(name), denylist)
        elif not check_bytes(body, denylist):
            raise InvalidArtifact("clearance failed")
    key = serialization.load_pem_private_key(private_key.read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise InvalidArtifact("unsupported signing key")
    payload = {
        "schema": SCHEMA,
        "release_id": release_id,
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
    release_id: str,
) -> None:
    validate(receipt, "clearance.v1.json")
    required = {
        "schema",
        "release_id",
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
    if receipt["release_id"] != release_id or not release_name(release_id):
        raise InvalidArtifact("release identity changed")
    if sorted(paths) != publication_paths(root):
        raise InvalidArtifact("incomplete publication inventory")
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


def verify_release(manifest_path: Path, trusted_keys_path: Path, tag: str) -> None:
    """Offline release-tag verification binds both the signed clearance and exact publication inventory."""
    root = repository_root(manifest_path.parent)
    if (
        manifest_path.name != "release.json"
        or manifest_path.parent.name != "release"
        or manifest_path.parent.parent.resolve() != root
    ):
        raise InvalidArtifact("release manifest must use the fixed repository path")
    manifest = read_json(safe_path(root, MANIFEST).read_bytes())
    validate(manifest, "release.v1.json")
    required = {"schema", "release_id", "candidate", "artifacts", "clearance"}
    if (
        not isinstance(manifest, dict)
        or set(manifest) != required
        or manifest["schema"] != "field.release.v1"
    ):
        raise InvalidArtifact("invalid release manifest")
    if manifest["release_id"] != tag or not release_name(tag):
        raise InvalidArtifact("tag does not match release")
    clearance = manifest["clearance"]
    if not isinstance(clearance, dict) or set(clearance) != {"path", "bytes", "sha256"}:
        raise InvalidArtifact("invalid clearance binding")
    paths = [entry["path"] for entry in manifest["artifacts"]]
    if clearance["path"] != RECEIPT or paths != publication_paths(root):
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
    verify_receipt(read_json(receipt_bytes), manifest["candidate"], root, paths, trusted, tag)
