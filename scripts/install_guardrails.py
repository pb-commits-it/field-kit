"""Install the same hook sources without changing global Git or existing legacy hooks."""

import shutil
import subprocess
import sys
from pathlib import Path


def main() -> int:
    try:
        source, target = (Path(p).resolve() for p in sys.argv[1:])
        paths = [
            ".githooks/pre-commit",
            ".githooks/commit-msg",
            ".githooks/pre-push",
            "scripts/guardrails.py",
            "python/fieldkit/name_check.py",
        ]
        current = subprocess.run(
            ["git", "-C", str(target), "config", "--local", "--get", "core.hooksPath"],
            capture_output=True,
            text=True,
        )
        if current.returncode == 0 and current.stdout.strip() not in (
            ".githooks",
            str(Path.home() / ".config/git/hooks-fleet"),
        ):
            raise ValueError("existing hook path needs explicit integration")
        for relative in paths:
            old, new = source / relative, target / relative
            if new.exists() and new.read_bytes() != old.read_bytes():
                raise ValueError("existing file differs")
        for relative in paths:
            old, new = source / relative, target / relative
            if old != new and not new.exists():
                new.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(old, new)
            if relative.startswith(".githooks/"):
                new.chmod(new.stat().st_mode | 0o111)
        for key, value in [
            ("user.name", "pb-commits-it"),
            ("user.email", "288492227+pb-commits-it@users.noreply.github.com"),
            ("core.hooksPath", ".githooks"),
        ]:
            subprocess.run(
                ["git", "-C", str(target), "config", "--local", key, value],
                check=True,
                capture_output=True,
            )
        print("PASS")
        return 0
    except (OSError, ValueError, subprocess.SubprocessError):
        print("FAIL")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
