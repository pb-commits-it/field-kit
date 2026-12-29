#!/usr/bin/env python3
"""Fail-closed zero-workflows policy enforcer (hosted GitHub Actions permanently disabled)."""

from __future__ import annotations

import argparse
import os
import stat
from pathlib import Path


def _raise(error: OSError) -> None:
    raise error


def check_with_reason(root: Path) -> tuple[bool, str]:
    try:
        resolved = root.resolve()
        if not resolved.is_dir():
            return False, f"{root}: not a directory. Fix: pass the repository root."
        github_dir = resolved / ".github"
        try:
            github_stat = os.lstat(github_dir)
        except FileNotFoundError:
            return True, ""
        if stat.S_ISLNK(github_stat.st_mode):
            return (
                False,
                ".github: symlink in .github/workflows path. "
                "Fix: remove workflow symlinks and keep .github/workflows free of hosted GitHub Actions files.",
            )
        if not stat.S_ISDIR(github_stat.st_mode):
            return True, ""
        workflows_dir = github_dir / "workflows"
        try:
            workflows_stat = os.lstat(workflows_dir)
        except FileNotFoundError:
            return True, ""
        if stat.S_ISLNK(workflows_stat.st_mode):
            return (
                False,
                ".github/workflows: symlink in .github/workflows path. "
                "Fix: remove workflow symlinks and keep .github/workflows free of hosted GitHub Actions files.",
            )
        if not stat.S_ISDIR(workflows_stat.st_mode):
            return (
                False,
                ".github/workflows: expected absent or empty directory. "
                "Fix: remove .github/workflows; hosted GitHub Actions is permanently disabled.",
            )
        found_files: list[str] = []
        for dirpath, dirnames, filenames in os.walk(
            workflows_dir, onerror=_raise, followlinks=False
        ):
            current = Path(dirpath)
            dirnames.sort()
            for name in dirnames:
                entry = current / name
                if stat.S_ISLNK(os.lstat(entry).st_mode):
                    rel = entry.relative_to(resolved).as_posix()
                    return (
                        False,
                        f"{rel}: symlink in .github/workflows path. "
                        "Fix: remove workflow symlinks and keep .github/workflows free of hosted GitHub Actions files.",
                    )
            for name in sorted(filenames):
                entry = current / name
                rel = entry.relative_to(resolved).as_posix()
                if stat.S_ISLNK(os.lstat(entry).st_mode):
                    return (
                        False,
                        f"{rel}: symlink in .github/workflows path. "
                        "Fix: remove workflow symlinks and keep .github/workflows free of hosted GitHub Actions files.",
                    )
                found_files.append(rel)
        if found_files:
            listed = ", ".join(sorted(found_files))
            return (
                False,
                f"hosted GitHub Actions workflow file(s) found under .github/workflows: {listed}. "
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
