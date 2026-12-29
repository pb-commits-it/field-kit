#!/usr/bin/env python3
"""Fail-closed zero-workflows policy enforcer (hosted GitHub Actions permanently disabled)."""

from __future__ import annotations

import argparse
from pathlib import Path


def check_with_reason(root: Path) -> tuple[bool, str]:
    root = root.resolve()
    github_dir = root / ".github"
    workflows_dir = github_dir / "workflows"
    try:
        if github_dir.is_symlink():
            return (
                False,
                ".github: symlink in .github/workflows path. "
                "Fix: remove workflow symlinks and keep .github/workflows free of hosted GitHub Actions files.",
            )
        if workflows_dir.is_symlink():
            return (
                False,
                ".github/workflows: symlink in .github/workflows path. "
                "Fix: remove workflow symlinks and keep .github/workflows free of hosted GitHub Actions files.",
            )
        if not workflows_dir.exists():
            return True, ""
        if not workflows_dir.is_dir():
            return (
                False,
                ".github/workflows: expected absent or empty directory. "
                "Fix: remove .github/workflows; hosted GitHub Actions is permanently disabled.",
            )
        found_files: list[str] = []
        for entry in sorted(workflows_dir.rglob("*")):
            rel = entry.relative_to(root).as_posix()
            if entry.is_symlink():
                return (
                    False,
                    f"{rel}: symlink in .github/workflows path. "
                    "Fix: remove workflow symlinks and keep .github/workflows free of hosted GitHub Actions files.",
                )
            if not entry.is_dir():
                found_files.append(rel)
        if found_files:
            listed = ", ".join(found_files)
            return (
                False,
                f"tracked GitHub Actions workflow(s) found under .github/workflows: {listed}. "
                "Fix: remove all files under .github/workflows/; hosted GitHub Actions is permanently disabled "
                "and checks run locally via scripts/verify.sh.",
            )
        return True, ""
    except OSError as error:
        return (
            False,
            f".github/workflows: unable to inspect workflow path ({error}). "
            "Fix: remove .github/workflows; hosted GitHub Actions is permanently disabled.",
        )


def check(root: Path) -> bool:
    ok, _ = check_with_reason(root)
    return ok


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("root", nargs="?", type=Path, default=Path("."))
    args = parser.parse_args()
    ok, reason = check_with_reason(args.root)
    print("PASS" if ok else f"FAIL: {reason}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
