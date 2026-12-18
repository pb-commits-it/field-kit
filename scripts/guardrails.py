#!/usr/bin/env python3
"""Repository hooks and their CI checks; diagnostics never include scanned text."""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KIT / "python"))
from fieldkit.name_check import DEFAULT_DENYLIST, check_bytes, check_text  # noqa: E402

NAME = "pb-commits-it"
EMAIL = "288492227+pb-commits-it@users.noreply.github.com"
ZERO = "0" * 40
_TOOLS = (
    "claude",
    "chatgpt",
    "gpt",
    "copilot",
    "cursor",
    "codex",
    "gemini",
    "grok",
    "windsurf",
    "aider",
    "tabnine",
    "replit",
    "devin",
)
ATTRIBUTION = re.compile(r"(?im)^.*(?:co-authored-by\s*:|generated\s+(?:with|by)\b).*$")
ASSISTANT = re.compile(r"\b(?:" + "|".join(_TOOLS) + r")\b", re.I)
FORBIDDEN = re.compile(
    r"(?:^|/)(?:\.env(?:\..*)?|id_(?:rsa|ed25519)|credentials(?:\..*)?|"
    r"secrets?(?:\..*)?|private|raw-runs)(?:/|$)|\.(?:pem|key|p12|pfx)$",
    re.I,
)


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], check=True, capture_output=True).stdout


def identity() -> bool:
    expected = f"{NAME} <{EMAIL}> "
    return all(
        git("var", key).decode().startswith(expected)
        for key in ("GIT_AUTHOR_IDENT", "GIT_COMMITTER_IDENT")
    )


def message_ok(data: bytes) -> bool:
    text = data.decode("utf-8", errors="strict")
    return not (ATTRIBUTION.search(text) or ASSISTANT.search(text))


def diff_ok(data: bytes) -> bool:
    # Tool mentions in policy/tests are content, not attribution. Commit messages are stricter.
    text = data.decode("utf-8", errors="strict")
    return not ATTRIBUTION.search(text)


def fleet(hook: str, args: list[str], data: bytes | None) -> bool:
    path = Path.home() / ".config/git/hooks-fleet" / hook
    if not path.exists():
        return True
    if not os.access(path, os.X_OK):
        return False
    # Capture output: a legacy scanner must not echo sensitive matches through this hook.
    result = subprocess.run([str(path), *args], input=data, capture_output=True)
    return result.returncode == 0


def commits(revisions: list[str]) -> list[str]:
    return git("rev-list", "--reverse", *revisions).decode().splitlines()


def history(revisions: list[str], private: bool, denylist: Path) -> bool:
    sequence = commits(revisions)
    if not sequence:
        return True
    if private and not check_text("", denylist):
        return False
    seen: set[bytes] = set()
    for sha in sequence:
        fields = git("show", "-s", "--format=%an%x00%ae%x00%cn%x00%ce%x00%B", sha).split(b"\0", 4)
        if fields[:4] != [NAME.encode(), EMAIL.encode(), NAME.encode(), EMAIL.encode()]:
            return False
        if not message_ok(fields[4]) or (private and not check_bytes(fields[4], denylist)):
            return False
        diff = git("diff-tree", "--root", "--no-commit-id", "-p", "--no-ext-diff", sha)
        if not diff_ok(diff):
            return False
        for entry in git("ls-tree", "-r", "-z", sha).split(b"\0"):
            if not entry:
                continue
            meta, path = entry.split(b"\t", 1)
            mode, kind, oid = meta.split()
            if kind != b"blob" or mode == b"120000" or FORBIDDEN.search(path.decode()):
                return False
            if private and not check_bytes(path, denylist):
                return False
            if oid not in seen:
                body = git("cat-file", "blob", oid.decode())
                if private and not check_bytes(body, denylist):
                    return False
                seen.add(oid)
    scanner = Path.cwd() / ".toolchain/bin/gitleaks"
    result = subprocess.run(
        [
            str(scanner) if scanner.is_file() else "gitleaks",
            "git",
            "--no-banner",
            "--redact",
            "--exit-code",
            "1",
            "--log-opts=" + " ".join(revisions),
            ".",
        ],
        capture_output=True,
    )
    return result.returncode == 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("check", choices=["pre-commit", "commit-msg", "pre-push", "history"])
    parser.add_argument("args", nargs="*")
    parser.add_argument("--denylist", type=Path, default=DEFAULT_DENYLIST)
    parser.add_argument("--private", action="store_true")
    ns = parser.parse_args()
    try:
        original = Path(ns.args[0]).read_bytes() if ns.check == "commit-msg" else None
        incoming = sys.stdin.buffer.read() if ns.check == "pre-push" else None
        if ns.check != "history" and not fleet(ns.check, ns.args, incoming):
            raise ValueError("fleet")
        if ns.check == "pre-commit":
            ok = identity()
        elif ns.check == "commit-msg":
            ok = (
                identity()
                and message_ok(original or b"")
                and message_ok(Path(ns.args[0]).read_bytes())
            )
        elif ns.check == "pre-push":
            ok = True
            for line in (incoming or b"").decode().splitlines():
                _, local, _, remote = line.split()
                if local == ZERO:
                    continue
                if not re.fullmatch(r"[0-9a-f]{40}", local + ""):
                    raise ValueError("sha")
                revisions = [local]
                if remote != ZERO:
                    if not re.fullmatch(r"[0-9a-f]{40}", remote):
                        raise ValueError("sha")
                    git("cat-file", "-e", remote + "^{commit}")
                    revisions.append("^" + remote)
                ok = history(revisions, True, ns.denylist) and ok
        else:
            if not ns.args or any(arg.startswith("-") for arg in ns.args):
                raise ValueError("range")
            ok = history(ns.args, ns.private, ns.denylist)
        print("PASS" if ok else "FAIL")
        return 0 if ok else 1
    except (OSError, ValueError, UnicodeError, subprocess.SubprocessError):
        print("FAIL")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
