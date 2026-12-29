"""Initial-main publication and history connection after explicit owner approval."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

from github_controls import (
    ACCOUNT,
    account,
    apply_rulesets,
    apply_settings,
    create_private_repository,
    main_rules_reported,
    repository,
    set_public,
)

KIT = Path(__file__).resolve().parents[1]
EMAIL = "288492227+pb-commits-it@users.noreply.github.com"
DOCUMENTS = {"README.md", ".gitignore", "LICENSE"}
IGNORE = b".env\n.venv/\n.toolchain/\nnode_modules/\n.build/\n"
MERGE_MESSAGE = "Connect implementation history to initial main"


def run(*args: str, cwd: Path) -> str:
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def blob(target: Path, sha: str, path: str) -> bytes:
    return subprocess.run(
        ["git", "show", f"{sha}:{path}"], cwd=target, check=True, capture_output=True
    ).stdout


def readme(name: str) -> bytes:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name):
        raise ValueError("invalid repository name")
    return f"# {name}\n\nImplementation follows through reviewed pull requests.\n".encode()


def remote_url(repo: str) -> str:
    return f"https://github.com/{repository(repo)}.git"


def prepare(target: Path, license_file: Path | None, repo_name: str | None = None) -> None:
    # TODO for each adoption: supply the exact license file selected by the owner.
    if license_file is None or not license_file.is_file() or not license_file.read_bytes().strip():
        raise ValueError("repository owner must select a license before preparing main")
    if target.exists():
        raise ValueError("bootstrap target must be a new directory")
    heading = readme(repo_name or target.name)
    license_bytes = license_file.read_bytes()
    target.mkdir(parents=True)
    run("git", "init", "-b", "main", cwd=target)
    run(str(KIT / "scripts/install-guardrails.sh"), str(target), cwd=target)
    (target / "README.md").write_bytes(heading)
    (target / ".gitignore").write_bytes(IGNORE)
    (target / "LICENSE").write_bytes(license_bytes)
    run("git", "add", "--", "README.md", ".gitignore", "LICENSE", cwd=target)
    run("git", "commit", "-m", "Initialize project", cwd=target)
    # Installed guardrails deliberately remain untracked until the first reviewed PR.


def bootstrap_root(target: Path, sha: str, name: str) -> None:
    commits = run("git", "rev-list", "--parents", sha, cwd=target).splitlines()
    if len(commits) != 1 or len(commits[0].split()) != 1:
        raise ValueError("bootstrap requires only a root commit")
    entries = run("git", "ls-tree", "-r", sha, cwd=target).splitlines()
    if len(entries) != 3 or {line.split("\t")[-1] for line in entries} != DOCUMENTS:
        raise ValueError("unexpected bootstrap content")
    if any(not line.startswith("100644 blob ") for line in entries):
        raise ValueError("bootstrap documents must be ordinary files")
    expected = f"{ACCOUNT}\n{EMAIL}\n{ACCOUNT}\n{EMAIL}"
    if run("git", "show", "-s", "--format=%an%n%ae%n%cn%n%ce", sha, cwd=target) != expected:
        raise ValueError("bootstrap identity differs")
    if blob(target, sha, "README.md") != readme(name) or blob(target, sha, ".gitignore") != IGNORE:
        raise ValueError("bootstrap stub differs")
    if not blob(target, sha, "LICENSE").strip():
        raise ValueError("bootstrap license is empty")


def checked_root(target: Path, repo: str, evidence: Path) -> str:
    """Validate the local bootstrap root and an empty evidence directory; return the root SHA."""
    if run("git", "branch", "--show-current", cwd=target) != "main":
        raise ValueError("bootstrap requires main")
    sha = run("git", "rev-parse", "HEAD", cwd=target)
    bootstrap_root(target, sha, repo.split("/")[1])
    if run("git", "diff", "HEAD", "--", cwd=target):
        raise ValueError("tracked bootstrap files changed")
    if evidence.exists() and any(evidence.iterdir()):
        raise ValueError("publication evidence directory must be empty")
    return sha


def push_main(target: Path, repo: str) -> str:
    """Push the root to an empty remote main exactly once; return the remote URL."""
    remote = remote_url(repo)
    if run("git", "ls-remote", remote, cwd=target):
        raise ValueError("remote must have no refs")
    run("git", "push", remote, "refs/heads/main:refs/heads/main", cwd=target)
    return remote


def confirm_main(target: Path, remote: str, sha: str) -> None:
    observed = run("git", "ls-remote", remote, "refs/heads/main", cwd=target).split()
    if observed != [sha, "refs/heads/main"]:
        raise ValueError("initial main was not confirmed")


def publish(target: Path, repo: str, approved: bool, evidence: Path) -> None:
    if not approved:
        raise ValueError("explicit first-publication approval required")
    repo = repository(repo)
    sha = checked_root(target, repo, evidence)
    evidence.mkdir(parents=True, exist_ok=True)
    run(str(KIT / "scripts/install-guardrails.sh"), str(target), cwd=target)
    account()
    remote = push_main(target, repo)
    # No retry: the only push precedes immediate application AND verified readback.
    apply_rulesets(repo, KIT / "templates/rulesets", evidence)
    apply_settings(repo, evidence)
    confirm_main(target, remote, sha)
    (evidence / "main.json").write_text(json.dumps({"repository": repo, "sha": sha}) + "\n")


def create_private(
    target: Path, repo: str, approved: bool, evidence: Path, description: str | None = None
) -> None:
    """Create the repository private, push the root once, apply and read back every control.

    Nothing here changes visibility. Controls GitHub withholds while private are recorded
    in controls.json; `make-public` later re-applies everything and tolerates nothing.
    """
    if not approved:
        raise ValueError("explicit private creation approval required")
    repo = repository(repo)
    sha = checked_root(target, repo, evidence)
    evidence.mkdir(parents=True, exist_ok=True)
    run(str(KIT / "scripts/install-guardrails.sh"), str(target), cwd=target)
    account()
    repository_id = create_private_repository(repo, description, evidence)
    remote = push_main(target, repo)
    # No retry: the only push precedes immediate application AND verified readback.
    rulesets = apply_rulesets(repo, KIT / "templates/rulesets", evidence, private=True)
    settings = apply_settings(repo, evidence, private=True)
    template = json.loads((KIT / "templates/rulesets/main.json").read_text())
    reported = main_rules_reported(repo, rulesets.get("branch"), template, evidence, private=True)
    confirm_main(target, remote, sha)
    controls = {
        "repository": repo,
        "repository_id": repository_id,
        "private": True,
        "rulesets": {
            name: "configured" if ruleset_id is not None else "unavailable_while_private"
            for name, ruleset_id in rulesets.items()
        },
        "settings": settings,
        "main_rules_reported_by_github": reported,
    }
    (evidence / "controls.json").write_text(json.dumps(controls, indent=2) + "\n")
    main = {"repository": repo, "repository_id": repository_id, "private": True, "sha": sha}
    (evidence / "main.json").write_text(json.dumps(main) + "\n")


def make_public(repo: str, approved: bool, repository_id: int, evidence: Path) -> None:
    """Switch the named private repository public, then re-apply and read back every control."""
    if not approved:
        raise ValueError("explicit publication approval required")
    repo = repository(repo)
    if evidence.exists() and any(evidence.iterdir()):
        raise ValueError("publication evidence directory must be empty")
    evidence.mkdir(parents=True, exist_ok=True)
    account()
    set_public(repo, repository_id, evidence)
    rulesets = apply_rulesets(repo, KIT / "templates/rulesets", evidence)
    settings = apply_settings(repo, evidence)
    template = json.loads((KIT / "templates/rulesets/main.json").read_text())
    main_rules_reported(repo, rulesets.get("branch"), template, evidence, private=False)
    controls = {
        "repository": repo,
        "repository_id": repository_id,
        "private": False,
        "rulesets": {name: "configured" for name in rulesets},
        "settings": settings,
        "main_rules_reported_by_github": True,
    }
    (evidence / "public.json").write_text(json.dumps(controls, indent=2) + "\n")


def guard_history(target: Path, sha: str, branch: str, denylist: Path | None) -> None:
    interpreter = KIT / ".toolchain/guardrails/bin/python"
    args = [
        str(interpreter) if interpreter.is_file() else "python3",
        str(KIT / "scripts/guardrails.py"),
        "history",
        sha,
        "--private",
        "--ref",
        f"refs/heads/{branch}",
    ]
    if denylist is not None:
        args.extend(["--denylist", str(denylist)])
    run(*args, cwd=target)


def connect(target: Path, repo: str, branch: str, denylist: Path | None = None) -> None:
    repo = repository(repo)
    if Path(run("git", "rev-parse", "--show-toplevel", cwd=target)).resolve() != target.resolve():
        raise ValueError("connect must run at the repository root")
    run("git", "check-ref-format", "--branch", branch, cwd=target)
    if branch == "main" or run("git", "branch", "--show-current", cwd=target) != branch:
        raise ValueError("connect requires the named implementation branch checked out")
    if run("git", "status", "--porcelain", "--untracked-files=all", cwd=target):
        raise ValueError("connect requires a clean working tree and index")
    for key in ("GIT_AUTHOR_IDENT", "GIT_COMMITTER_IDENT"):
        if not run("git", "var", key, cwd=target).startswith(f"{ACCOUNT} <{EMAIL}> "):
            raise ValueError("connect requires the personal noreply identity")
    before = run("git", "rev-parse", "HEAD", cwd=target)
    run("git", "fetch", "--no-tags", remote_url(repo), "refs/heads/main", cwd=target)
    main = run("git", "rev-parse", "--verify", "FETCH_HEAD^{commit}", cwd=target)
    bootstrap_root(target, main, repo.split("/")[1])
    ancestry = subprocess.run(
        ["git", "merge-base", "--is-ancestor", main, before], cwd=target, capture_output=True
    )
    if ancestry.returncode == 0:
        raise ValueError("branch already contains published main")
    if ancestry.returncode != 1:
        raise ValueError("cannot verify branch ancestry")
    paths = set(run("git", "ls-tree", "-r", "--name-only", before, cwd=target).splitlines())
    for name in DOCUMENTS:
        path = target / name
        if (path.exists() or path.is_symlink()) and (
            name not in paths or path.is_symlink() or not path.is_file()
        ):
            raise ValueError(f"unowned or non-file branch document: {name}")
    merged = {name: blob(target, main, name) for name in DOCUMENTS}
    for name in DOCUMENTS & paths:
        path = target / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"not an ordinary branch document: {name}")
        body = blob(target, before, name)
        if name == "LICENSE" and body != merged[name]:
            raise ValueError("branch LICENSE differs from published main")
        if name == "README.md":
            merged[name] = body
        elif name == ".gitignore":
            # Exact lines, stable first occurrence, branch lines before main lines.
            merged[name] = (
                b"\n".join(dict.fromkeys(body.splitlines() + merged[name].splitlines())) + b"\n"
            )
    # Validate both histories before mutation, then the actual two-parent result.
    guard_history(target, before, branch, denylist)
    guard_history(target, main, branch, denylist)
    result = subprocess.run(
        [
            "git",
            "-c",
            "rerere.enabled=false",
            "merge",
            "--no-commit",
            "--no-ff",
            "--allow-unrelated-histories",
            "--no-overwrite-ignore",
            main,
        ],
        cwd=target,
        capture_output=True,
    )
    conflicts = set(run("git", "diff", "--name-only", "--diff-filter=U", cwd=target).splitlines())
    if result.returncode not in (0, 1) or not conflicts <= DOCUMENTS:
        raise ValueError("unexpected merge failure; inspect the preserved merge state")
    if run("git", "rev-parse", "--verify", "MERGE_HEAD", cwd=target) != main:
        raise ValueError("unexpected merge state")
    for name, body in merged.items():
        (target / name).write_bytes(body)
    run("git", "add", "--", *sorted(DOCUMENTS), cwd=target)
    run("git", "commit", "-m", MERGE_MESSAGE, cwd=target)
    head = run("git", "rev-parse", "HEAD", cwd=target)
    if run("git", "show", "-s", "--format=%P", head, cwd=target).split() != [before, main]:
        raise ValueError("unexpected connected parents")
    guard_history(target, head, branch, denylist)
    print(json.dumps({"branch": branch, "before": before, "main": main, "head": head}))


def main() -> int:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    local = commands.add_parser("prepare")
    local.add_argument("target", type=Path)
    local.add_argument("--license-file", type=Path)
    local.add_argument("--repo-name")
    public = commands.add_parser("publish")
    public.add_argument("target", type=Path)
    public.add_argument("repo")
    public.add_argument("--first-publication-approved", action="store_true")
    public.add_argument("--evidence-directory", type=Path, required=True)
    private = commands.add_parser("create-private")
    private.add_argument("target", type=Path)
    private.add_argument("repo")
    private.add_argument("--private-creation-approved", action="store_true")
    private.add_argument("--evidence-directory", type=Path, required=True)
    private.add_argument("--description")
    visibility = commands.add_parser("make-public")
    visibility.add_argument("repo")
    visibility.add_argument("--publication-approved", action="store_true")
    visibility.add_argument("--repository-id", type=int, required=True)
    visibility.add_argument("--evidence-directory", type=Path, required=True)
    connection = commands.add_parser("connect")
    connection.add_argument("repo")
    connection.add_argument("branch")
    connection.add_argument("--denylist", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            prepare(args.target.resolve(), args.license_file, args.repo_name)
        elif args.command == "publish":
            publish(
                args.target.resolve(),
                args.repo,
                args.first_publication_approved,
                args.evidence_directory.resolve(),
            )
        elif args.command == "create-private":
            create_private(
                args.target.resolve(),
                args.repo,
                args.private_creation_approved,
                args.evidence_directory.resolve(),
                args.description,
            )
        elif args.command == "make-public":
            make_public(
                args.repo,
                args.publication_approved,
                args.repository_id,
                args.evidence_directory.resolve(),
            )
        else:
            connect(Path.cwd(), args.repo, args.branch, args.denylist)
        print("PASS")
        return 0
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        if isinstance(error, ValueError):
            print(f"FAIL: {error}")
        else:
            print("FAIL")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
