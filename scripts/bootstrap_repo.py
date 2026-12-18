"""Draft initial-main procedure. External publication requires explicit human approval."""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

from github_controls import ACCOUNT, account, apply_rulesets, repository

KIT = Path(__file__).resolve().parents[1]
EMAIL = "288492227+pb-commits-it@users.noreply.github.com"


def run(*args: str, cwd: Path) -> str:
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def prepare(target: Path, license_file: Path | None) -> None:
    # TODO: Paul must choose a license. No license is supplied or inferred by this kit.
    if license_file is None or not license_file.is_file() or not license_file.read_text().strip():
        raise ValueError("Paul must select a license before preparing main")
    if target.exists():
        raise ValueError("bootstrap target must be a new directory")
    license_text = license_file.read_text()
    target.mkdir(parents=True)
    run("git", "init", "-b", "main", cwd=target)
    run(str(KIT / "scripts/install-guardrails.sh"), str(target), cwd=target)
    (target / "README.md").write_text(
        "# Project\n\nImplementation follows through reviewed pull requests.\n"
    )
    (target / ".gitignore").write_text(".env\n.venv/\n.toolchain/\nnode_modules/\n.build/\n")
    (target / "LICENSE").write_text(license_text)
    run("git", "add", "--", "README.md", ".gitignore", "LICENSE", cwd=target)
    run("git", "commit", "-m", "Initialize project", cwd=target)
    # Installed guardrails deliberately remain untracked until the first reviewed PR.


def publish(target: Path, repo: str, approved: bool) -> None:
    if not approved:
        raise ValueError("explicit first-publication approval required")
    repo = repository(repo)
    if run("git", "branch", "--show-current", cwd=target) != "main":
        raise ValueError("bootstrap requires main")
    commits = run("git", "rev-list", "--parents", "HEAD", cwd=target).splitlines()
    if len(commits) != 1 or len(commits[0].split()) != 1:
        raise ValueError("bootstrap requires only a root commit")
    sha = commits[0]
    if set(run("git", "ls-tree", "-r", "--name-only", "HEAD", cwd=target).splitlines()) != {
        "README.md",
        ".gitignore",
        "LICENSE",
    }:
        raise ValueError("unexpected bootstrap content")
    expected = f"{ACCOUNT}\n{EMAIL}\n{ACCOUNT}\n{EMAIL}"
    if run("git", "show", "-s", "--format=%an%n%ae%n%cn%n%ce", "HEAD", cwd=target) != expected:
        raise ValueError("bootstrap identity differs")
    if run("git", "diff", "HEAD", "--", cwd=target):
        raise ValueError("tracked bootstrap files changed")
    run(str(KIT / "scripts/install-guardrails.sh"), str(target), cwd=target)
    account()
    remote = f"https://github.com/{repo}.git"
    if run("git", "ls-remote", remote, cwd=target):
        raise ValueError("remote must have no refs")
    run("git", "push", remote, "refs/heads/main:refs/heads/main", cwd=target)
    # The only push precedes immediate application AND verified readback. Failure stops here.
    apply_rulesets(repo, KIT / "templates/rulesets")
    observed = run("git", "ls-remote", remote, "refs/heads/main", cwd=target).split()
    if observed != [sha, "refs/heads/main"]:
        raise ValueError("initial main was not confirmed")


def main() -> int:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    local = commands.add_parser("prepare")
    local.add_argument("target", type=Path)
    local.add_argument("--license-file", type=Path)
    public = commands.add_parser("publish")
    public.add_argument("target", type=Path)
    public.add_argument("repo")
    public.add_argument("--first-publication-approved", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            prepare(args.target.resolve(), args.license_file)
        else:
            publish(args.target.resolve(), args.repo, args.first_publication_approved)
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
