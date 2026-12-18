from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path

import pytest
from fieldkit.name_check import check_candidate, check_text

ROOT = Path(__file__).resolve().parents[1]
IDENTITY = "288492227+pb-commits-it@users.noreply.github.com"


@pytest.fixture
def repository(tmp_path: Path) -> tuple[Path, dict[str, str], Path]:
    repo = tmp_path / "repository"
    repo.mkdir()
    home = tmp_path / "home"
    home.mkdir()
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(home),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
    }
    subprocess.run(
        ["git", "init", "-b", "main"], cwd=repo, env=env, check=True, capture_output=True
    )
    subprocess.run(
        [str(ROOT / "scripts/install-guardrails.sh"), str(repo)],
        env=env,
        check=True,
        capture_output=True,
    )
    denylist = tmp_path / "test-only-list.txt"
    denylist.write_text("PrivateTestQuasar\n")
    return repo, env, denylist


def run(
    repo: Path, env: dict[str, str], *args: str, data: str | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, cwd=repo, env=env, input=data, text=True, capture_output=True)


def commit(repo: Path, env: dict[str, str], content: str = "example\n") -> str:
    (repo / "example.txt").write_text(content)
    assert run(repo, env, "git", "add", "example.txt").returncode == 0
    result = run(repo, env, "git", "commit", "-m", "Add example content")
    assert result.returncode == 0, result.stderr
    return run(repo, env, "git", "rev-parse", "HEAD").stdout.strip()


def push_check(
    repo: Path, env: dict[str, str], denylist: Path, sha: str
) -> subprocess.CompletedProcess[str]:
    return run(
        repo,
        env,
        sys.executable,
        "scripts/guardrails.py",
        "pre-push",
        "--denylist",
        str(denylist),
        data=f"refs/heads/main {sha} refs/heads/main {'0' * 40}\n",
    )


def test_identity_passes_and_rejects_author_and_committer(
    repository: tuple[Path, dict[str, str], Path],
) -> None:
    repo, env, _ = repository
    assert run(repo, env, ".githooks/pre-commit").returncode == 0
    for variable in ["GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"]:
        result = run(repo, env | {variable: "wrong@example.invalid"}, ".githooks/pre-commit")
        assert result.returncode != 0 and result.stdout.strip() == "FAIL"


@pytest.mark.parametrize(
    "message",
    [
        "Co-" + "authored-by: Example <nobody@example.invalid>",
        "Built with " + "Co" + "dex",
        "Generated " + "by a helper",
        "Use " + "cHaT" + "gPt",
    ],
)
def test_messages_reject_forbidden_original_even_after_fleet_strips(
    repository: tuple[Path, dict[str, str], Path],
    message: str,
) -> None:
    repo, env, _ = repository
    fleet = Path(env["HOME"]) / ".config/git/hooks-fleet"
    fleet.mkdir(parents=True)
    hook = fleet / "commit-msg"
    hook.write_text(
        '#!/bin/sh\nprintf "Safe revised text\\n" > "$1"\nprintf "called\\n" > fleet-called\n'
    )
    hook.chmod(0o755)
    source = repo / "message"
    source.write_text(message)
    result = run(repo, env, ".githooks/commit-msg", str(source))
    assert (repo / "fleet-called").exists()
    assert source.read_text() == "Safe revised text\n"
    assert result.returncode != 0 and result.stdout.strip() == "FAIL"
    source.write_text("Add useful feature\n")
    assert run(repo, env, ".githooks/commit-msg", str(source)).returncode == 0


def test_all_hooks_propagate_fleet_failure(repository: tuple[Path, dict[str, str], Path]) -> None:
    repo, env, _ = repository
    directory = Path(env["HOME"]) / ".config/git/hooks-fleet"
    directory.mkdir(parents=True)
    for name in ["pre-commit", "commit-msg", "pre-push"]:
        hook = directory / name
        hook.write_text("#!/bin/sh\nexit 9\n")
        hook.chmod(0o755)
        message = repo / "message"
        message.write_text("Add feature")
        args = [str(message)] if name == "commit-msg" else []
        assert run(repo, env, f".githooks/{name}", *args, data="").returncode != 0


def test_pre_push_passes_and_replays_stdin_to_fleet(
    repository: tuple[Path, dict[str, str], Path],
) -> None:
    repo, env, denylist = repository
    sha = commit(repo, env)
    directory = Path(env["HOME"]) / ".config/git/hooks-fleet"
    directory.mkdir(parents=True)
    hook = directory / "pre-push"
    hook.write_text("#!/bin/sh\ncat > fleet-input\n")
    hook.chmod(0o755)
    result = push_check(repo, env, denylist, sha)
    assert result.returncode == 0 and result.stdout.strip() == "PASS"
    assert sha in (repo / "fleet-input").read_text()


@pytest.mark.parametrize(
    "failure", ["secret", "denylisted", "forbidden-path", "wrong-history", "missing-list"]
)
def test_pre_push_failure_exits_nonzero(
    repository: tuple[Path, dict[str, str], Path],
    failure: str,
) -> None:
    repo, env, denylist = repository
    content = "example\n"
    if failure == "secret":
        content = (
            'api_key = "'
            + "gh"
            + "p_"
            + hashlib.sha256(b"synthetic credential rejection fixture").hexdigest()[:36]
            + '"\n'
        )
    elif failure == "denylisted":
        content = "PrivateTestQuasar\n"
    sha = commit(repo, env, content)
    if failure == "forbidden-path":
        (repo / ".env").write_text("EXAMPLE=example\n")
        assert run(repo, env, "git", "add", ".env").returncode == 0
        assert run(repo, env, "git", "commit", "-m", "Add local settings").returncode == 0
        sha = run(repo, env, "git", "rev-parse", "HEAD").stdout.strip()
    elif failure == "wrong-history":
        # Create an adversarial commit object without invoking hooks; the push check must catch it.
        tree = run(repo, env, "git", "rev-parse", "HEAD^{tree}").stdout.strip()
        sha = run(
            repo,
            env | {"GIT_AUTHOR_EMAIL": "wrong@example.invalid"},
            "git",
            "commit-tree",
            tree,
            "-p",
            sha,
            data="Add historical change\n",
        ).stdout.strip()
    elif failure == "missing-list":
        denylist = denylist.parent / "absent"
    result = push_check(repo, env, denylist, sha)
    assert result.returncode != 0 and result.stdout.strip() == "FAIL"
    assert "PrivateTestQuasar" not in result.stdout + result.stderr


def test_history_checks_intermediate_commits(repository: tuple[Path, dict[str, str], Path]) -> None:
    repo, env, denylist = repository
    commit(repo, env, "PrivateTestQuasar\n")
    clean = commit(repo, env, "safe final text\n")
    assert push_check(repo, env, denylist, clean).returncode != 0


def test_names_fail_closed_and_normalize(tmp_path: Path) -> None:
    policy = tmp_path / "test-only.txt"
    assert not check_text("safe", policy)
    policy.write_text("")
    assert not check_text("safe", policy)
    policy.write_text("Test Quasar LLC\n")
    assert check_text("fictional distributor example", policy)
    assert check_text("test quazer", policy)
    assert check_candidate("Test Quasar LLC", policy) == "fail"
    assert check_candidate("Tast Quasar", policy) == "fail"
    assert check_candidate("TestQuazer", policy) == "review"
    for value in [
        "Tést Quasar Incorporated",
        "TEST-QUASAR",
        "test quasar subsidiary",
    ]:
        assert not check_text(value, policy)


def test_install_fails_without_overwriting_existing_files(
    repository: tuple[Path, dict[str, str], Path],
) -> None:
    repo, env, _ = repository
    target = repo / ".githooks/pre-commit"
    target.write_text("existing custom hook\n")
    result = run(repo, env, str(ROOT / "scripts/install-guardrails.sh"), str(repo))
    assert result.returncode != 0
    assert target.read_text() == "existing custom hook\n"
