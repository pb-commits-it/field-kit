from __future__ import annotations

import base64
import subprocess
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fieldkit.clearance import inventory, issue, publication_paths, verify_receipt, verify_release
from fieldkit.common import InvalidArtifact, canonical, digest, read_json


@pytest.fixture
def release(tmp_path: Path) -> tuple[Path, Path]:
    root = tmp_path / "public"
    root.mkdir()
    subprocess.run(["git", "init", "-b", "main", str(root)], check=True, capture_output=True)
    (root / "release").mkdir()
    (root / "example.txt").write_text("Demo · fictional client\nSynthetic data\n")
    key = Ed25519PrivateKey.generate()
    private = tmp_path / "ephemeral-key.pem"
    private.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    policy = tmp_path / "test-only.txt"
    policy.write_text("PrivateTestQuasar\n")
    receipt = issue(
        "support distributor demo",
        root,
        ["example.txt"],
        private,
        "test-issuer",
        policy,
        release_id="v0.1.0",
    )
    receipt_bytes = canonical(receipt)
    (root / "release/clearance.json").write_bytes(receipt_bytes)
    manifest = {
        "schema": "field.release.v1",
        "release_id": "v0.1.0",
        "candidate": "support distributor demo",
        "artifacts": inventory(root, ["example.txt"]),
        "clearance": {
            "path": "release/clearance.json",
            "bytes": len(receipt_bytes),
            "sha256": digest(receipt_bytes),
        },
    }
    (root / "release/release.json").write_bytes(canonical(manifest))
    trusted = tmp_path / "trusted.json"
    trusted.write_bytes(
        canonical({"test-issuer": base64.b64encode(key.public_key().public_bytes_raw()).decode()})
    )
    return root / "release/release.json", trusted


def test_authenticated_example_clearance_passes(release: tuple[Path, Path]) -> None:
    manifest, trusted = release
    verify_release(manifest, trusted, "v0.1.0")


@pytest.mark.parametrize(
    "failure",
    [
        "stale-artifact",
        "wrong-candidate",
        "forged-signature",
        "unknown-issuer",
        "missing-receipt",
        "malformed",
        "empty-trust",
    ],
)
def test_clearance_failure_exits_nonzero(release: tuple[Path, Path], failure: str) -> None:
    path, trust = release
    root = path.parent.parent
    manifest = read_json(path.read_bytes())
    receipt = read_json((root / "release/clearance.json").read_bytes())
    if failure == "stale-artifact":
        (root / "example.txt").write_text("changed\n")
    elif failure == "wrong-candidate":
        manifest["candidate"] = "different example"
    elif failure == "missing-receipt":
        manifest["clearance"]["path"] = "absent.json"
    elif failure == "empty-trust":
        trust.write_text("{}")
    else:
        if failure == "forged-signature":
            receipt["signature"] = base64.b64encode(b"0" * 64).decode()
        elif failure == "unknown-issuer":
            receipt["key_id"] = "unknown"
        elif failure == "malformed":
            receipt["extra"] = "not allowed"
        raw = canonical(receipt)
        (root / "release/clearance.json").write_bytes(raw)
        manifest["clearance"].update(bytes=len(raw), sha256=digest(raw))
    path.write_bytes(canonical(manifest))
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "fieldkit.cli",
            "clearance",
            "verify",
            str(path),
            "--tag",
            "v0.1.0",
            "--trusted-keys",
            str(trust),
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0 and result.stdout.strip() == "FAIL"


def test_self_asserted_json_is_not_clearance(tmp_path: Path) -> None:
    with pytest.raises(InvalidArtifact):
        verify_receipt({"result": "pass"}, "example", tmp_path, [], {}, "v0.1.0")


def test_web_profile_validates_the_same_signature_and_fails_tampering(
    release: tuple[Path, Path],
) -> None:
    manifest, trusted = release
    script = Path(__file__).resolve().parents[1] / "scripts/verify-clearance.mjs"
    command = ["node", str(script), str(manifest), str(trusted), "v0.1.0"]
    assert subprocess.run(command, capture_output=True).returncode == 0
    (manifest.parent.parent / "example.txt").write_text("changed after clearance")
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode != 0 and result.stdout.strip() == "FAIL"


@pytest.mark.parametrize(
    "change",
    ["outside-release", "unlisted-release", "ignored-release", "tag", "incomplete-inventory"],
)
def test_both_verifiers_bind_complete_publication(release, change):
    manifest, trusted = release
    root = manifest.parent.parent
    tag = "v0.1.0"
    if change == "outside-release":
        (root / "README.md").write_text("PrivateTestQuasar\n")
    elif change == "unlisted-release":
        (root / "release/unlisted.txt").write_text("PrivateTestQuasar\n")
    elif change == "ignored-release":
        exclude = root / ".git/info/exclude"
        exclude.write_text("release/unlisted.txt\n")
        (root / "release/unlisted.txt").write_text("PrivateTestQuasar\n")
    elif change == "tag":
        tag = "v0.2.0"
    else:
        data = read_json(manifest.read_bytes())
        data["artifacts"] = []
        manifest.write_bytes(canonical(data))
    commands = [
        [
            sys.executable,
            "-m",
            "fieldkit.cli",
            "clearance",
            "verify",
            str(manifest),
            "--trusted-keys",
            str(trusted),
            "--tag",
            tag,
        ],
        [
            "node",
            str(Path(__file__).resolve().parents[1] / "scripts/verify-clearance.mjs"),
            str(manifest),
            str(trusted),
            tag,
        ],
    ]
    for command in commands:
        result = subprocess.run(command, capture_output=True, text=True)
        assert result.returncode != 0 and result.stdout.strip() == "FAIL"


def test_issuance_refuses_subset_and_subdirectory(release):
    manifest, _ = release
    root = manifest.parent.parent
    assert publication_paths(root) == ["example.txt"]
    (root / "README.md").write_text("An example\n")
    with pytest.raises(InvalidArtifact):
        issue(
            "example",
            root,
            ["example.txt"],
            root.parent / "ephemeral-key.pem",
            "test-issuer",
            root.parent / "test-only.txt",
            release_id="v0.1.0",
        )
    with pytest.raises(InvalidArtifact):
        publication_paths(root / "release")


@pytest.mark.parametrize("kind", ["duplicate-key", "malformed-signature"])
def test_web_clearance_rejects_malformed_signed_document(release, kind):
    manifest_path, trusted = release
    manifest = read_json(manifest_path.read_bytes())
    path = manifest_path.parent / "clearance.json"
    raw = path.read_bytes()
    if kind == "duplicate-key":
        raw = b'{"result":"pass",' + raw[1:]
    else:
        receipt = read_json(raw)
        receipt["signature"] += "!"
        raw = canonical(receipt)
    path.write_bytes(raw)
    manifest["clearance"].update(bytes=len(raw), sha256=digest(raw))
    manifest_path.write_bytes(canonical(manifest))
    result = subprocess.run(
        [
            "node",
            str(Path(__file__).resolve().parents[1] / "scripts/verify-clearance.mjs"),
            str(manifest_path),
            str(trusted),
            "v0.1.0",
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0 and result.stdout.strip() == "FAIL"


def test_clearance_accepts_an_alias_above_repository_root(release, tmp_path):
    manifest, trusted = release
    alias = tmp_path / "ancestor"
    alias.symlink_to(manifest.parent.parent.parent, target_is_directory=True)
    path = alias / manifest.parent.parent.name / "release/release.json"
    verify_release(path, trusted, "v0.1.0")
    result = subprocess.run(
        [
            "node",
            str(Path(__file__).resolve().parents[1] / "scripts/verify-clearance.mjs"),
            str(path),
            str(trusted),
            "v0.1.0",
        ],
        capture_output=True,
    )
    assert result.returncode == 0
