from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

from fieldkit.name_check import check_candidate, check_text

ROOT = Path(__file__).resolve().parents[1]


def scanned_files(root: Path) -> list[Path]:
    """Every tracked or unignored file the content check reads as text.

    Font binaries bound by `.field/binaries.json` (path and SHA-256, ADR 008) are skipped: they aren't text, and
    the name policy checks them through their name-table projection. Any other file, including an unlisted binary
    or a listed font whose bytes no longer match, is read as text, so it still fails closed.
    """
    listed = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=root,
        check=True,
        capture_output=True,
    ).stdout
    manifest = root / ".field" / "binaries.json"
    bound: dict[str, str] = {}
    if manifest.is_file():
        for entry in json.loads(manifest.read_text()).get("files", []):
            if entry.get("kind") == "font":
                bound[entry["path"]] = entry["sha256"]
    paths = []
    for name in sorted(set(listed.decode().split("\0")) - {""}):
        path = root / name
        if name in bound and hashlib.sha256(path.read_bytes()).hexdigest() == bound[name]:
            continue
        paths.append(path)
    return paths


def test_the_content_scan_skips_only_fonts_the_manifest_binds(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "fonts").mkdir(parents=True)
    (repo / ".field").mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / "README.md").write_text("text\n")
    bound = b"wOF2\x00\x01\xff\xfe not text"
    (repo / "fonts" / "bound.woff2").write_bytes(bound)
    (repo / "fonts" / "unlisted.woff2").write_bytes(b"wOF2\x00\x02\xff")
    (repo / "fonts" / "changed.woff2").write_bytes(b"wOF2\x00\x03\xff")
    entries = [
        {"path": "fonts/bound.woff2", "sha256": hashlib.sha256(bound).hexdigest(), "kind": "font"},
        {"path": "fonts/changed.woff2", "sha256": "0" * 64, "kind": "font"},
    ]
    (repo / ".field" / "binaries.json").write_text(
        json.dumps({"schema": "field.binaries.v1", "files": entries})
    )
    names = {p.relative_to(repo).as_posix() for p in scanned_files(repo)}
    assert (
        "fonts/bound.woff2" not in names
    )  # bound by path and digest: checked through its projection instead
    assert {
        "README.md",
        ".field/binaries.json",
        "fonts/unlisted.woff2",
        "fonts/changed.woff2",
    } <= names


def test_content_accepts_source_ordinary_language_and_technology(tmp_path: Path) -> None:
    # Construct an obviously fictional test token without embedding it in scanned source.
    token = "".join(map(chr, [90, 101, 112, 104, 121, 114, 81, 117, 97, 115, 97, 114]))
    policy = tmp_path / "test-only.txt"
    policy.write_text(token + " LLC\n")
    assert check_text(
        "An ordinary paragraph describes a useful service and its health checks.", policy
    )
    assert check_text("nginx systemd SQLite pidfd Preact Vite Python Node GitHub", policy)
    assert check_text(
        json.dumps(
            {
                "url": "https://example.invalid/cpython-build.tar.gz",
                "sha256": "a" * 64,
                "build": "20260114",
            }
        ),
        policy,
    )
    for path in scanned_files(ROOT):
        assert check_text(path.read_text(), policy)
    assert check_text("prefix" + token + "suffix", policy)
    for variant in [
        token,
        token.upper(),
        "-".join(token),
        " ".join(token),
        token + " Incorporated",
        "".join(chr(ord(c) + 0xFEE0) for c in token),
    ]:
        assert not check_text("Example before " + variant + " after.", policy)
    assert check_candidate(token, policy) == "fail"
    assert check_candidate(token[:-1] + "x", policy) == "review"
    assert check_candidate(token.replace("Q", "K").replace("u", "w"), policy) == "review"


def test_candidate_review_returns_nonzero_without_disclosure(tmp_path: Path) -> None:
    policy = tmp_path / "test-only.txt"
    policy.write_text("TestQuasar\n")
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "fieldkit.cli",
            "name-check",
            "--mode",
            "candidate",
            "--denylist",
            str(policy),
        ],
        input="TestQuazer",
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0 and result.stdout.strip() == "REVIEW"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "fieldkit.cli",
            "name-check",
            "--mode",
            "content",
            "--denylist",
            str(policy),
        ],
        input="TestQuazer",
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0 and result.stdout.strip() == "PASS"


def test_shared_suffix_token_and_unicode_cases(tmp_path: Path) -> None:
    policy = tmp_path / "test-only.txt"
    for case in json.loads((ROOT / "tests/fixtures/name-modes.json").read_text()):
        policy.write_text(case["policy"] + "\n")
        assert check_text(case["text"], policy) == case["content"]
        assert check_candidate(case["candidate"], policy) == case["decision"]
