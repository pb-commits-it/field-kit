from __future__ import annotations

import hashlib
import io
import json
import sys

import pytest
from fieldkit.binaries import BinaryFailure, font_projection, manifest_entries
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from test_guardrails import (
    run,
)


def synthetic_font(suffix: str, description: str = "Synthetic test-only font") -> bytes:
    builder = FontBuilder(1000, isTTF=suffix != "otf")
    builder.setupGlyphOrder([".notdef", "A"])
    builder.setupCharacterMap({65: "A"})
    if suffix == "otf":
        pen = T2CharStringPen(600, None)
        glyph = pen.getCharString()
        builder.setupCFF(
            "LicensedSpec-Regular",
            {"FullName": "LicensedSpec Regular", "FamilyName": "LicensedSpec", "Weight": "Regular"},
            {".notdef": glyph, "A": glyph},
            {},
        )
    else:
        pen = TTGlyphPen(None)
        glyph = pen.glyph()
        builder.setupGlyf({".notdef": glyph, "A": glyph})
    builder.setupHorizontalMetrics({".notdef": (600, 0), "A": (600, 0)})
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupNameTable(
        {
            "familyName": "LicensedSpec",
            "styleName": "Regular",
            "uniqueFontIdentifier": "SyntheticSpec-1",
            "fullName": "LicensedSpec Regular",
            "psName": "LicensedSpec-Regular",
            "version": "Version 1.0",
            "description": description,
            "licenseDescription": "Synthetic test metadata",
        }
    )
    builder.setupOS2(sTypoAscender=800, sTypoDescender=-200, usWinAscent=800, usWinDescent=200)
    builder.setupPost()
    builder.setupMaxp()
    if suffix in {"woff", "woff2"}:
        builder.font.flavor = suffix
    output = io.BytesIO()
    builder.save(output)
    return output.getvalue()


def entry_for(path: str, body: bytes) -> dict:
    return {
        "path": path,
        "sha256": hashlib.sha256(body).hexdigest(),
        "bytes": len(body),
        "kind": "font",
        "license": "OFL-1.1",
        "license_path": "licenses/font.txt",
        "source_url": "https://example.invalid/font-source",
        "upstream_version": "synthetic-1",
    }


@pytest.mark.parametrize("suffix", ["ttf", "otf", "woff", "woff2"])
def test_synthetic_fonts_pass_history_with_bound_manifest(repository, suffix):
    repo, env, policy = repository
    name = "fonts/example." + suffix
    body = synthetic_font(suffix)
    (repo / "fonts").mkdir()
    (repo / name).write_bytes(body)
    (repo / "licenses").mkdir()
    (repo / "licenses/font.txt").write_text("Synthetic test license text\n")
    (repo / ".field").mkdir(exist_ok=True)
    (repo / ".field/binaries.json").write_text(
        json.dumps({"schema": "field.binaries.v1", "files": [entry_for(name, body)]})
    )
    assert run(repo, env, "git", "add", "fonts", "licenses", ".field").returncode == 0
    assert (
        run(
            repo,
            env,
            "git",
            "-c",
            "core.hooksPath=/dev/null",
            "commit",
            "-m",
            "Add synthetic font fixture",
        ).returncode
        == 0
    )
    for private in [False, True]:
        args = ["--private", "--denylist", str(policy)] if private else []
        result = run(repo, env, sys.executable, "scripts/guardrails.py", "history", "HEAD", *args)
        assert result.returncode == 0, result.stdout


@pytest.mark.parametrize(
    "failure",
    [
        "digest",
        "missing-entry",
        "missing-license",
        "license",
        "kind",
        "projection",
        "private-name",
        "trial",
        "demo",
        "evaluation",
        "noncommercial",
    ],
)
def test_binary_failures_name_path_and_exit_nonzero(repository, failure):
    repo, env, policy = repository
    name = "fonts/example.woff2"
    description = {
        "private-name": "PrivateTestQuasar",
        "trial": "TRIAL font",
        "demo": "DemoFont",
        "evaluation": "Evaluation version",
        "noncommercial": "Not-for-commercial use",
    }.get(failure, "Synthetic test-only font")
    body = b"invalid font" if failure == "projection" else synthetic_font("woff2", description)
    item = entry_for(name, body)
    if failure == "digest":
        item["sha256"] = "0" * 64
    if failure == "missing-license":
        item["license_path"] = "licenses/absent.txt"
    if failure == "license":
        item["license"] = "LicenseRef-Unknown"
    if failure == "kind":
        item["kind"] = "image"
    (repo / "fonts").mkdir()
    (repo / name).write_bytes(body)
    (repo / "licenses").mkdir()
    (repo / "licenses/font.txt").write_text("Synthetic test license text\n")
    (repo / ".field").mkdir(exist_ok=True)
    (repo / ".field/binaries.json").write_text(
        json.dumps(
            {"schema": "field.binaries.v1", "files": [] if failure == "missing-entry" else [item]}
        )
    )
    assert run(repo, env, "git", "add", "fonts", "licenses", ".field").returncode == 0
    assert (
        run(
            repo,
            env,
            "git",
            "-c",
            "core.hooksPath=/dev/null",
            "commit",
            "-m",
            "Add synthetic font fixture",
        ).returncode
        == 0
    )
    result = run(
        repo,
        env,
        sys.executable,
        "scripts/guardrails.py",
        "history",
        "HEAD",
        "--private",
        "--denylist",
        str(policy),
    )
    assert result.returncode != 0 and name in result.stdout, result.stdout
    assert "PrivateTestQuasar" not in result.stdout + result.stderr


def test_unreviewed_binary_kind_fails_closed(repository):
    repo, env, _ = repository
    (repo / "example.pdf").write_bytes(b"%PDF-1.7\nsynthetic test fixture\n")
    assert run(repo, env, "git", "add", "example.pdf").returncode == 0
    assert (
        run(
            repo,
            env,
            "git",
            "-c",
            "core.hooksPath=/dev/null",
            "commit",
            "-m",
            "Add format refusal fixture",
        ).returncode
        == 0
    )
    result = run(repo, env, sys.executable, "scripts/guardrails.py", "history", "HEAD")
    assert result.returncode != 0 and "example.pdf" in result.stdout


def test_font_manifest_is_checked_in_every_tree_even_when_blob_unchanged(repository):
    repo, env, policy = repository
    name = "fonts/example.ttf"
    body = synthetic_font("ttf")
    (repo / "fonts").mkdir()
    (repo / name).write_bytes(body)
    (repo / "licenses").mkdir()
    (repo / "licenses/font.txt").write_text("Synthetic test license\n")
    (repo / ".field").mkdir(exist_ok=True)
    manifest = repo / ".field/binaries.json"
    manifest.write_text(
        json.dumps({"schema": "field.binaries.v1", "files": [entry_for(name, body)]})
    )
    assert run(repo, env, "git", "add", "fonts", "licenses", ".field").returncode == 0
    assert (
        run(
            repo,
            env,
            "git",
            "-c",
            "core.hooksPath=/dev/null",
            "commit",
            "-m",
            "Add bound font fixture",
        ).returncode
        == 0
    )
    manifest.write_text(json.dumps({"schema": "field.binaries.v1", "files": []}))
    assert run(repo, env, "git", "add", ".field").returncode == 0
    assert (
        run(
            repo,
            env,
            "git",
            "-c",
            "core.hooksPath=/dev/null",
            "commit",
            "-m",
            "Remove fixture declaration",
        ).returncode
        == 0
    )
    assert (
        run(
            repo,
            env,
            sys.executable,
            "scripts/guardrails.py",
            "history",
            "HEAD",
            "--private",
            "--denylist",
            str(policy),
        ).returncode
        != 0
    )


def test_projection_requires_valid_manifest_and_font_bytes(tmp_path):
    policy = tmp_path / "fake.txt"
    policy.write_text("PrivateTestQuasar\n")
    with pytest.raises(BinaryFailure):
        manifest_entries(b'{"schema":"wrong","files":[]}', lambda _: b"license", policy)
    with pytest.raises(BinaryFailure):
        font_projection("image.png", b"binary", None, policy)


def test_clearance_uses_font_projection_and_binds_binary_inventory(repository, tmp_path):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from fieldkit.clearance import issue, publication_paths

    repo, env, policy = repository
    name = "fonts/example.woff2"
    body = synthetic_font("woff2")
    (repo / "fonts").mkdir()
    (repo / name).write_bytes(body)
    (repo / "licenses").mkdir()
    (repo / "licenses/font.txt").write_text("Synthetic test license\n")
    (repo / ".field").mkdir(exist_ok=True)
    path = repo / ".field/binaries.json"
    path.write_text(json.dumps({"schema": "field.binaries.v1", "files": [entry_for(name, body)]}))
    assert run(repo, env, "git", "add", "fonts", "licenses", ".field").returncode == 0
    key = tmp_path / "ephemeral-key.pem"
    key.write_bytes(
        Ed25519PrivateKey.generate().private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    # Only these public fixture files are cleared, including the installed guardrail sources.
    receipt = issue(
        "licensed typography example",
        repo,
        publication_paths(repo),
        key,
        "test-issuer",
        policy,
        release_id="v0.1.0",
    )
    assert receipt["result"] == "pass"
    rejected = synthetic_font("woff2", "TRIAL font")
    (repo / name).write_bytes(rejected)
    path.write_text(
        json.dumps({"schema": "field.binaries.v1", "files": [entry_for(name, rejected)]})
    )
    with pytest.raises(BinaryFailure):
        issue(
            "licensed typography example",
            repo,
            publication_paths(repo),
            key,
            "test-issuer",
            policy,
            release_id="v0.1.0",
        )

    result = run(
        repo,
        env,
        sys.executable,
        "-m",
        "fieldkit.cli",
        "clearance",
        "issue",
        "--root",
        str(repo),
        "--candidate",
        "licensed typography example",
        "--release-id",
        "v0.1.0",
        "--key",
        str(key),
        "--key-id",
        "test-issuer",
        "--denylist",
        str(policy),
        "--out",
        str(repo / "release/clearance.json"),
    )
    assert result.returncode != 0 and name in result.stdout
