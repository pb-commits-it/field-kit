from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
from test_guardrails import ROOT, commit, push_check, run

BASELINE = ".field/setup-baseline.json"


@pytest.fixture
def setup_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(tmp_path / "home"),
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
    }
    assert run(repo, env, "git", "init", "-b", "main").returncode == 0
    for key, value in [
        ("user.name", "pb-commits-it"),
        ("user.email", "288492227+pb-commits-it@users.noreply.github.com"),
    ]:
        assert run(repo, env, "git", "config", key, value).returncode == 0
    (repo / "example.txt").write_text("Legacy PrivateSetupQuasar content\n")
    assert run(repo, env, "git", "add", ".").returncode == 0
    assert (
        run(repo, env, "git", "commit", "-m", "Earlier PrivateSetupQuasar message").returncode == 0
    )
    baseline = run(repo, env, "git", "rev-parse", "HEAD").stdout.strip()
    (repo / ".field").mkdir()
    (repo / BASELINE).write_text(
        json.dumps({"schema": "field.setup-baseline.v1", "commit": baseline})
    )
    assert run(repo, env, "git", "add", ".field").returncode == 0
    assert run(repo, env, "git", "commit", "-m", "Record content baseline").returncode == 0
    terms = tmp_path / "fake-setup.txt"
    terms.write_text("PrivateSetupQuasar\n")
    return repo, env, terms, baseline


def setup_check(repo, env, terms, *args):
    return run(
        repo,
        env,
        sys.executable,
        str(ROOT / "scripts/guardrails.py"),
        "setup",
        *args,
        "--setup-terms",
        str(terms),
    )


def test_setup_baseline_excludes_earlier_content_and_messages(setup_repo):
    repo, env, terms, _ = setup_repo
    assert setup_check(repo, env, terms, "HEAD").returncode == 0
    (repo / "other.txt").write_text("Ordinary nginx SQLite text\n")
    assert run(repo, env, "git", "add", "other.txt").returncode == 0
    assert setup_check(repo, env, terms, "--staged").returncode == 0
    assert run(repo, env, "git", "commit", "-m", "Add ordinary content").returncode == 0
    assert setup_check(repo, env, terms, "HEAD").returncode == 0


@pytest.mark.parametrize(
    "variant",
    [
        "PrivateSetupQuasar",
        "PRIVATESETUPQUASAR",
        "++PrivateSetupQuasar",
        "PrivateSetupQuasar LLC",
        "ＰｒｉｖａｔｅＳｅｔｕｐＱｕａｓａｒ",
    ],
)
def test_setup_rejects_staged_and_intermediate_new_content_without_disclosure(setup_repo, variant):
    repo, env, terms, _ = setup_repo
    (repo / "new.txt").write_text(variant + "\n")
    assert run(repo, env, "git", "add", "new.txt").returncode == 0
    staged = setup_check(repo, env, terms, "--staged")
    assert staged.returncode != 0 and staged.stdout.startswith("FAIL:")
    assert run(repo, env, "git", "commit", "-m", "Add temporary test content").returncode == 0
    (repo / "new.txt").write_text("Now ordinary content\n")
    assert run(repo, env, "git", "commit", "-am", "Replace temporary test content").returncode == 0
    result = setup_check(repo, env, terms, "HEAD")
    assert result.returncode != 0 and result.stdout.startswith("FAIL:")
    assert variant not in result.stdout + result.stderr


@pytest.mark.parametrize(
    "failure",
    [
        "message",
        "missing-policy",
        "empty-policy",
        "missing-baseline",
        "changed-baseline",
        "deleted-baseline",
        "symlink",
        "malformed-baseline",
    ],
)
def test_setup_check_fails_closed(setup_repo, failure):
    repo, env, terms, original = setup_repo
    baseline = repo / BASELINE
    if failure == "message":
        assert (
            run(
                repo, env, "git", "commit", "--allow-empty", "-m", "New PrivateSetupQuasar message"
            ).returncode
            == 0
        )
    elif failure == "missing-policy":
        terms = terms.with_name("absent.txt")
    elif failure == "empty-policy":
        terms.write_text("")
    elif failure == "missing-baseline":
        baseline.rename(repo / "saved-baseline.json")
    elif failure == "changed-baseline":
        current = run(repo, env, "git", "rev-parse", "HEAD").stdout.strip()
        baseline.write_text(json.dumps({"schema": "field.setup-baseline.v1", "commit": current}))
        assert run(repo, env, "git", "commit", "-am", "Move baseline fixture").returncode == 0
    elif failure == "deleted-baseline":
        assert run(repo, env, "git", "rm", "--cached", BASELINE).returncode == 0
    elif failure == "symlink":
        saved = repo / "saved-baseline.json"
        baseline.rename(saved)
        baseline.symlink_to(saved)
    else:
        baseline.write_text(
            '{"commit":"'
            + original
            + '","commit":"'
            + original
            + '","schema":"field.setup-baseline.v1"}'
        )
    result = setup_check(repo, env, terms, "HEAD")
    assert result.returncode != 0 and result.stdout.startswith("FAIL:")


@pytest.mark.parametrize("policy", ["attribution-terms.txt", "setup-terms.txt"])
def test_local_hooks_require_both_owner_policies(repository, policy):
    repo, env, names = repository
    sha = commit(repo, env)
    path = Path(env["HOME"]) / ".config/field-deployment" / policy
    path.rename(path.with_suffix(".saved"))
    assert run(repo, env, ".githooks/pre-commit").returncode != 0
    message = repo / "message.txt"
    message.write_text("Add ordinary content\n")
    assert run(repo, env, ".githooks/commit-msg", str(message)).returncode != 0
    assert push_check(repo, env, names, sha).returncode != 0


def test_destination_ref_is_checked_without_exposing_local_branch_name(repository):
    repo, env, names = repository
    sha = commit(repo, env)
    for remote, expected in [("kit/foundation", 0), ("PrivateSetupQuasar", 1)]:
        result = run(
            repo,
            env,
            sys.executable,
            "scripts/guardrails.py",
            "pre-push",
            "--denylist",
            str(names),
            data=f"refs/heads/PrivateSetupQuasar {sha} refs/heads/{remote} {'0' * 40}\n",
        )
        assert (result.returncode != 0) == bool(expected)
        assert "PrivateSetupQuasar" not in result.stdout + result.stderr


def test_non_private_generic_attribution_checks_do_not_read_local_terms(repository):
    repo, env, _ = repository
    commit(repo, env)
    policies = Path(env["HOME"]) / ".config/field-deployment"
    policies.rename(policies.with_name("saved-policies"))
    result = run(repo, env, sys.executable, "scripts/guardrails.py", "history", "HEAD")
    assert result.returncode == 0
    (repo / "example.txt").write_text("Generated " + "with a test helper\n")
    assert (
        run(
            repo,
            env,
            "git",
            "-c",
            "core.hooksPath=/dev/null",
            "commit",
            "-am",
            "Add attribution fixture",
        ).returncode
        == 0
    )
    result = run(repo, env, sys.executable, "scripts/guardrails.py", "history", "HEAD")
    assert result.returncode != 0 and result.stdout.startswith("FAIL:")


def test_full_tree_check_includes_unchanged_legacy_text(setup_repo):
    repo, env, terms, _ = setup_repo
    assert setup_check(repo, env, terms, "HEAD").returncode == 0
    result = setup_check(repo, env, terms, "HEAD", "--tree")
    assert result.returncode != 0 and result.stdout.startswith("FAIL:")
    (repo / "example.txt").write_text("Ordinary public content\n")
    assert run(repo, env, "git", "add", "example.txt").returncode == 0
    assert setup_check(repo, env, terms, "--staged", "--tree").returncode == 0
    assert run(repo, env, "git", "commit", "-m", "Use ordinary public wording").returncode == 0
    assert setup_check(repo, env, terms, "HEAD", "--tree").returncode == 0


def test_installer_records_inherited_hook_path_only_in_private_configuration(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    directory = tmp_path / "preceding-hooks"
    directory.mkdir()
    config = tmp_path / "global-config"
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(tmp_path / "home"),
        "GIT_CONFIG_GLOBAL": str(config),
        "GIT_CONFIG_NOSYSTEM": "1",
    }
    assert (
        run(repo, env, "git", "config", "--global", "core.hooksPath", str(directory)).returncode
        == 0
    )
    assert run(repo, env, "git", "init", "-b", "main").returncode == 0
    result = run(repo, env, str(ROOT / "scripts/install-guardrails.sh"), str(repo))
    assert result.returncode == 0, result.stdout
    assert (
        run(repo, env, "git", "config", "--local", "--get", "fieldkit.chainedHooksPath").returncode
        != 0
    )
    maint = run(repo, env, str(ROOT / "scripts/maintainer-setup.sh"), "--no-sign", str(repo))
    assert maint.returncode == 0, maint.stdout
    assert run(
        repo, env, "git", "config", "--local", "--get", "fieldkit.chainedHooksPath"
    ).stdout.strip() == str(directory)
    baseline = json.loads((repo / BASELINE).read_text())
    assert baseline == {"schema": "field.setup-baseline.v1", "commit": "0" * 40}
    for path in [repo / "scripts/guardrails.py", repo / "python/fieldkit/local_checks.py"]:
        assert str(directory) not in path.read_text()
