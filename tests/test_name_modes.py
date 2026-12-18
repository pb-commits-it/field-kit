from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from fieldkit.name_check import check_candidate, check_text

ROOT = Path(__file__).resolve().parents[1]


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
    tracked = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    ).stdout
    for name in set(tracked.decode().split("\0")) - {""}:
        path = ROOT / name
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
