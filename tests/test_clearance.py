from __future__ import annotations

import base64
import subprocess
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fieldkit.clearance import inventory, issue, verify_receipt, verify_release
from fieldkit.common import InvalidArtifact, canonical, digest, read_json


@pytest.fixture
def release(tmp_path: Path) -> tuple[Path, Path]:
    root = tmp_path / "public"
    root.mkdir()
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
        "support distributor demo", root, ["example.txt"], private, "test-issuer", policy
    )
    receipt_bytes = canonical(receipt)
    (root / "clearance.json").write_bytes(receipt_bytes)
    manifest = {
        "schema": "field.release.v1",
        "candidate": "support distributor demo",
        "artifacts": inventory(root, ["example.txt"]),
        "clearance": {
            "path": "clearance.json",
            "bytes": len(receipt_bytes),
            "sha256": digest(receipt_bytes),
        },
    }
    (root / "release.json").write_bytes(canonical(manifest))
    trusted = tmp_path / "trusted.json"
    trusted.write_bytes(
        canonical({"test-issuer": base64.b64encode(key.public_key().public_bytes_raw()).decode()})
    )
    return root / "release.json", trusted


def test_authenticated_example_clearance_passes(release: tuple[Path, Path]) -> None:
    manifest, trusted = release
    verify_release(manifest, trusted)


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
    root = path.parent
    manifest = read_json(path.read_bytes())
    receipt = read_json((root / "clearance.json").read_bytes())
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
        (root / "clearance.json").write_bytes(raw)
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
            "--trusted-keys",
            str(trust),
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0 and result.stdout.strip() == "FAIL"


def test_self_asserted_json_is_not_clearance(tmp_path: Path) -> None:
    with pytest.raises(InvalidArtifact):
        verify_receipt({"result": "pass"}, "example", tmp_path, [], {})


def test_web_profile_validates_the_same_signature_and_fails_tampering(
    release: tuple[Path, Path],
) -> None:
    manifest, trusted = release
    script = Path(__file__).resolve().parents[1] / "scripts/verify-clearance.mjs"
    command = ["node", str(script), str(manifest), str(trusted)]
    assert subprocess.run(command, capture_output=True).returncode == 0
    (manifest.parent / "example.txt").write_text("changed after clearance")
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode != 0 and result.stdout.strip() == "FAIL"
