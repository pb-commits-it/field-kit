#!/usr/bin/env python3
"""Repository hooks and their CI checks; diagnostics never include scanned text."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import types
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
# Load only this installation's support files, without shadowing an application's package.
support = types.ModuleType("_fieldkit_hook")
support.__path__ = [str(KIT / "python/fieldkit")]
sys.modules[support.__name__] = support
from _fieldkit_hook.binaries import MANIFEST as BINARY_MANIFEST  # noqa: E402
from _fieldkit_hook.binaries import (  # noqa: E402
    BinaryFailure,
    font_projection,
    is_binary,
    manifest_entries,
)
from _fieldkit_hook.local_checks import (  # noqa: E402
    DEFAULT_ATTRIBUTION_TERMS,
    DEFAULT_SETUP_TERMS,
    setup_history,
    setup_staged,
    setup_tree,
)
from _fieldkit_hook.name_check import DEFAULT_DENYLIST, check_bytes, check_text  # noqa: E402

NAME = "pb-commits-it"
EMAIL = "288492227+pb-commits-it@users.noreply.github.com"
ZERO = "0" * 40
ATTRIBUTION = re.compile(r"(?im)^\s*(?:co-authored-by\s*:|generated\s+(?:with|by)\b)")
LOCAL_TERMS: Path | None = None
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
    return not ATTRIBUTION.search(text) and (LOCAL_TERMS is None or check_text(text, LOCAL_TERMS))


def diff_ok(data: bytes) -> bool:
    text = data.decode("utf-8", errors="replace")
    return all(
        not ATTRIBUTION.search(line[1:])
        for line in text.splitlines()
        if line.startswith("+") and not line.startswith("+++")
    )


def chained_hook(hook: str, args: list[str], data: bytes | None) -> bool:
    configured = subprocess.run(
        ["git", "config", "--path", "--get", "fieldkit.chainedHooksPath"],
        capture_output=True,
        text=True,
    )
    if configured.returncode == 1:
        return True
    if configured.returncode != 0 or not configured.stdout.strip():
        return False
    directory = Path(configured.stdout.strip()).expanduser().resolve()
    if directory == (Path.cwd() / ".githooks").resolve():
        return False
    path = directory / hook
    if not path.exists():
        return True
    if not os.access(path, os.X_OK):
        return False
    result = subprocess.run([str(path), *args], input=data, capture_output=True)
    return result.returncode == 0


def commits(revisions: list[str]) -> list[str]:
    return git("rev-list", "--reverse", *revisions).decode().splitlines()


def ref_ok(ref: str, private: bool, denylist: Path) -> bool:
    return message_ok(ref.encode()) and (not private or check_text(ref, denylist))


def tag_ok(revision: str, private: bool, denylist: Path) -> bool:
    oid = git("rev-parse", "--verify", revision).decode().strip()
    while git("cat-file", "-t", oid).strip() == b"tag":
        raw = git("cat-file", "tag", oid)
        header, message = raw.split(b"\n\n", 1)
        fields = dict(line.split(b" ", 1) for line in header.splitlines())
        if not fields.get(b"tagger", b"").startswith(f"{NAME} <{EMAIL}> ".encode()):
            return False
        if not message_ok(message) or not ref_ok(fields[b"tag"].decode(), private, denylist):
            return False
        if private and not check_bytes(message, denylist):
            return False
        scanner = Path.cwd() / ".toolchain/bin/gitleaks"
        result = subprocess.run(
            [
                str(scanner) if scanner.is_file() else "gitleaks",
                "stdin",
                "--no-banner",
                "--redact",
                "--exit-code",
                "1",
            ],
            input=raw,
            capture_output=True,
        )
        if result.returncode:
            return False
        oid = fields[b"object"].decode()
    return git("cat-file", "-t", oid).strip() == b"commit"


def history(revisions: list[str], private: bool, denylist: Path) -> bool:
    for revision in revisions:
        if revision.startswith("^"):
            continue
        tip = revision.rsplit("..", 1)[-1]
        if not tag_ok(tip, private, denylist):
            return False
    sequence = commits(revisions)
    if not sequence:
        return True
    if private and not check_text("", denylist):
        return False
    seen: set[bytes] = set()
    bodies: dict[bytes, bytes] = {}
    for sha in sequence:
        fields = git("show", "-s", "--format=%an%x00%ae%x00%cn%x00%ce%x00%B", sha).split(b"\0", 4)
        parents = git("show", "-s", "--format=%P", sha).split()
        author_ok = fields[:2] == [NAME.encode(), EMAIL.encode()]
        committer_ok = fields[2:4] == [NAME.encode(), EMAIL.encode()]
        web_merge = len(parents) >= 2 and fields[2:4] == [b"GitHub", b"noreply@github.com"]
        if not author_ok or not (committer_ok or web_merge):
            if web_merge and not author_ok:
                print(
                    "FAIL: merge author must use the personal noreply identity; enable email privacy"
                )
            return False
        if not message_ok(fields[4]) or (private and not check_bytes(fields[4], denylist)):
            return False
        diff = git("diff-tree", "--root", "--no-commit-id", "-p", "--no-ext-diff", sha)
        if not diff_ok(diff):
            return False
        tree: dict[str, tuple[bytes, bytes, bytes]] = {}
        for entry in git("ls-tree", "-r", "-z", sha).split(b"\0"):
            if not entry:
                continue
            meta, raw_path = entry.split(b"\t", 1)
            mode, kind, oid = meta.split()
            path = raw_path.decode("utf-8")
            if kind != b"blob" or mode == b"120000" or FORBIDDEN.search(path):
                return False
            if private and not check_text(path, denylist):
                return False
            tree[path] = (mode, kind, oid)

        def read_tree(
            path: str, current_tree: dict[str, tuple[bytes, bytes, bytes]] = tree
        ) -> bytes:
            if path not in current_tree:
                raise BinaryFailure(path, "missing file in the same tree")
            oid = current_tree[path][2]
            if oid not in bodies:
                bodies[oid] = git("cat-file", "blob", oid.decode())
            return bodies[oid]

        entries = manifest_entries(
            read_tree(BINARY_MANIFEST) if BINARY_MANIFEST in tree else None,
            read_tree,
            denylist if private else None,
        )
        projections = {}
        for path, entry in entries.items():
            projections[path] = font_projection(
                path, read_tree(path), entry, denylist if private else None
            )
        for path, (_, _, oid) in tree.items():
            body = read_tree(path)
            if is_binary(path, body):
                if path not in projections:
                    raise BinaryFailure(
                        path, "missing font manifest entry or unsupported binary kind"
                    )
                if not diff_ok(b"+" + projections[path].encode().replace(b"\n", b"\n+")):
                    return False
            elif oid not in seen:
                if not diff_ok(b"+" + body.replace(b"\n", b"\n+")):
                    return False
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
    global LOCAL_TERMS
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "check", choices=["pre-commit", "commit-msg", "pre-push", "history", "setup"]
    )
    parser.add_argument("args", nargs="*")
    parser.add_argument("--denylist", type=Path, default=DEFAULT_DENYLIST)
    parser.add_argument("--private", action="store_true")
    parser.add_argument("--ref")
    parser.add_argument("--attribution-terms", type=Path, default=DEFAULT_ATTRIBUTION_TERMS)
    parser.add_argument("--setup-terms", type=Path, default=DEFAULT_SETUP_TERMS)
    parser.add_argument("--staged", action="store_true")
    parser.add_argument("--tree", action="store_true")
    ns = parser.parse_args()
    try:
        original = Path(ns.args[0]).read_bytes() if ns.check == "commit-msg" else None
        incoming = sys.stdin.buffer.read() if ns.check == "pre-push" else None
        if ns.check not in {"history", "setup"} and not chained_hook(ns.check, ns.args, incoming):
            raise ValueError("chained hook failed")
        if ns.check != "history" or ns.private:
            if not check_text("", ns.setup_terms):
                raise ValueError("local setup policy unavailable")
            if ns.check != "setup":
                if not check_text("", ns.attribution_terms):
                    raise ValueError("local attribution policy unavailable")
                LOCAL_TERMS = ns.attribution_terms
        if (ns.staged or ns.tree) and ns.check != "setup":
            raise ValueError("staged option requires setup check")
        if ns.check == "pre-commit":
            ok = identity() and setup_staged(ns.setup_terms)
        elif ns.check == "commit-msg":
            ok = (
                identity()
                and message_ok(original or b"")
                and message_ok(Path(ns.args[0]).read_bytes())
                and check_bytes(original or b"", ns.setup_terms)
                and check_bytes(Path(ns.args[0]).read_bytes(), ns.setup_terms)
            )
        elif ns.check == "pre-push":
            ok = True
            for line in (incoming or b"").decode().splitlines():
                local_ref, local, remote_ref, remote = line.split()
                if not all(ref_ok(ref, True, ns.denylist) for ref in [local_ref, remote_ref]):
                    ok = False
                if not check_text(remote_ref, ns.setup_terms):
                    ok = False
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
                ok = (
                    history(revisions, True, ns.denylist)
                    and setup_history(local, ns.setup_terms)
                    and ok
                )
        elif ns.check == "setup":
            if len(ns.args) > 1 or any(arg.startswith("-") for arg in ns.args):
                raise ValueError("setup expects one commit")
            ok = (
                setup_staged(ns.setup_terms, tree=ns.tree)
                if ns.staged
                else (setup_tree if ns.tree else setup_history)(
                    ns.args[0] if ns.args else "HEAD", ns.setup_terms
                )
            )
        else:
            if not ns.args or any(arg.startswith("-") for arg in ns.args):
                raise ValueError("range")
            ok = (not ns.ref or ref_ok(ns.ref, ns.private, ns.denylist)) and history(
                ns.args, ns.private, ns.denylist
            )
        print("PASS" if ok else "FAIL")
        return 0 if ok else 1
    except BinaryFailure as error:
        print(f"FAIL {json.dumps(error.path)}: {error.reason}")
        return 1
    except (OSError, ValueError, UnicodeError, subprocess.SubprocessError):
        print("FAIL")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
