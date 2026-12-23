from __future__ import annotations

import hashlib
import os
import shutil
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
    policies = home / ".config/field-deployment"
    policies.mkdir(parents=True)
    (policies / "attribution-terms.txt").write_text("TestWriterQuasar\nTestHelperNova\n")
    (policies / "setup-terms.txt").write_text("PrivateSetupQuasar\n")
    env = {
        "PATH": str(ROOT / ".toolchain/bin") + os.pathsep + os.environ["PATH"],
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
    subprocess.run(
        [str(ROOT / "scripts/maintainer-setup.sh"), "--no-sign", str(repo)],
        env=env,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "fieldkit.chainedHooksPath", str(home / ".config/git/base-hooks")],
        cwd=repo,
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
        assert result.returncode != 0 and result.stdout.startswith("FAIL:")


@pytest.mark.parametrize(
    "message",
    [
        "Co-" + "authored-by: Example <nobody@example.invalid>",
        "Built with TestWriterQuasar",
        "Generated " + "by a helper",
        "Use tEsThElPeRnOvA",
    ],
)
def test_messages_reject_forbidden_original_even_after_prior_strips(
    repository: tuple[Path, dict[str, str], Path],
    message: str,
) -> None:
    repo, env, _ = repository
    prior = Path(env["HOME"]) / ".config/git/base-hooks"
    prior.mkdir(parents=True)
    hook = prior / "commit-msg"
    hook.write_text(
        '#!/bin/sh\nprintf "Safe revised text\\n" > "$1"\nprintf "called\\n" > prior-called\n'
    )
    hook.chmod(0o755)
    source = repo / "message"
    source.write_text(message)
    result = run(repo, env, ".githooks/commit-msg", str(source))
    assert (repo / "prior-called").exists()
    assert source.read_text() == "Safe revised text\n"
    assert result.returncode != 0 and result.stdout.startswith("FAIL:")
    source.write_text("Add useful feature\n")
    assert run(repo, env, ".githooks/commit-msg", str(source)).returncode == 0


def test_all_hooks_propagate_prior_failure(repository: tuple[Path, dict[str, str], Path]) -> None:
    repo, env, _ = repository
    directory = Path(env["HOME"]) / ".config/git/base-hooks"
    directory.mkdir(parents=True)
    for name in ["pre-commit", "commit-msg", "pre-push"]:
        hook = directory / name
        hook.write_text("#!/bin/sh\nexit 9\n")
        hook.chmod(0o755)
        message = repo / "message"
        message.write_text("Add feature")
        args = [str(message)] if name == "commit-msg" else []
        assert run(repo, env, f".githooks/{name}", *args, data="").returncode != 0


def test_pre_push_passes_and_replays_stdin_to_prior(
    repository: tuple[Path, dict[str, str], Path],
) -> None:
    repo, env, denylist = repository
    sha = commit(repo, env)
    directory = Path(env["HOME"]) / ".config/git/base-hooks"
    directory.mkdir(parents=True)
    hook = directory / "pre-push"
    hook.write_text("#!/bin/sh\ncat > prior-input\n")
    hook.chmod(0o755)
    result = push_check(repo, env, denylist, sha)
    assert result.returncode == 0 and result.stdout.strip() == "PASS"
    assert sha in (repo / "prior-input").read_text()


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
    assert result.returncode != 0 and result.stdout.startswith("FAIL:")
    assert "PrivateTestQuasar" not in result.stdout + result.stderr
    assert "scope=revision " + sha in result.stdout


def test_history_checks_intermediate_commits(repository: tuple[Path, dict[str, str], Path]) -> None:
    repo, env, denylist = repository
    commit(repo, env, "PrivateTestQuasar\n")
    clean = commit(repo, env, "safe final text\n")
    assert push_check(repo, env, denylist, clean).returncode != 0


@pytest.mark.parametrize("scanner", ["missing", "failed"])
def test_scanner_failure_reports_check_and_revision_without_subprocess_output(repository, scanner):
    repo, env, _ = repository
    sha = commit(repo, env)
    tools = repo.parent / "isolated-tools"
    tools.mkdir()
    (tools / "git").symlink_to(shutil.which("git"))
    if scanner == "failed":
        executable = tools / "gitleaks"
        executable.write_text('#!/bin/sh\necho "PrivateTestQuasar" >&2\nexit 7\n')
        executable.chmod(0o755)
    result = run(
        repo, env | {"PATH": str(tools)}, sys.executable, "scripts/guardrails.py", "history", "HEAD"
    )
    assert result.returncode != 0
    assert "history secret scanner" in result.stdout and sha in result.stdout
    assert ("unavailable" if scanner == "missing" else "exit 7") in result.stdout
    assert "PrivateTestQuasar" not in result.stdout + result.stderr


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


@pytest.mark.parametrize("kind", ["web-merge", "web-single", "wrong-author", "other-committer"])
def test_web_flow_identity_requires_merge_and_personal_author(repository, kind):
    repo, env, denylist = repository
    first = commit(repo, env)
    second = commit(repo, env, "next example\n")
    tree = run(repo, env, "git", "rev-parse", "HEAD^{tree}").stdout.strip()
    overrides = {"GIT_COMMITTER_NAME": "GitHub", "GIT_COMMITTER_EMAIL": "noreply@github.com"}
    if kind == "wrong-author":
        overrides["GIT_AUTHOR_EMAIL"] = "wrong@example.invalid"
    if kind == "other-committer":
        overrides["GIT_COMMITTER_NAME"] = "Other"
    parents = ["-p", second] + ([] if kind == "web-single" else ["-p", first])
    sha = run(
        repo, env | overrides, "git", "commit-tree", tree, *parents, data="Merge example\n"
    ).stdout.strip()
    result = push_check(repo, env, denylist, sha)
    assert (result.returncode == 0) == (kind == "web-merge")
    if kind == "wrong-author":
        assert "enable email privacy" in result.stdout


@pytest.mark.parametrize(
    "author_name,author_email,web_committer,merge,passes",
    [
        ("Paul", IDENTITY, True, True, True),
        ("Paul", "wrong@example.invalid", True, True, False),
        ("Paul", IDENTITY, True, False, False),
        ("Paul", IDENTITY, False, False, False),
        ("Paul", IDENTITY, False, True, False),
        ("TestWriterQuasar", IDENTITY, True, True, False),
        ("PrivateTestQuasar", IDENTITY, True, True, False),
        ("Generated " + "by Example", IDENTITY, True, True, False),
    ],
)
def test_web_merge_profile_name_is_scoped_and_scanned(
    repository, author_name, author_email, web_committer, merge, passes
):
    repo, env, denylist = repository
    first = commit(repo, env)
    second = commit(repo, env, "next example\n")
    tree = run(repo, env, "git", "rev-parse", "HEAD^{tree}").stdout.strip()
    overrides = {"GIT_AUTHOR_NAME": author_name, "GIT_AUTHOR_EMAIL": author_email}
    if web_committer:
        overrides |= {"GIT_COMMITTER_NAME": "GitHub", "GIT_COMMITTER_EMAIL": "noreply@github.com"}
    parents = ["-p", second] + (["-p", first] if merge else [])
    created = run(
        repo, env | overrides, "git", "commit-tree", tree, *parents, data="Merge example\n"
    )
    assert created.returncode == 0
    sha = created.stdout.strip()
    result = push_check(repo, env, denylist, sha)
    assert (result.returncode == 0) == passes
    if not passes:
        assert result.stdout.startswith("FAIL:") and sha in result.stdout
        assert author_name not in result.stdout + result.stderr
    if passes or author_name.startswith("Generated "):
        # Hosted history has no local lists; its generic attribution check remains active.
        public = run(repo, env, sys.executable, "scripts/guardrails.py", "history", sha)
        assert (public.returncode == 0) == passes


@pytest.mark.parametrize(
    "kind", ["valid", "tagger", "message", "private-message", "private-ref", "attributed-ref"]
)
def test_annotated_tag_checks_object_and_pushed_ref(repository, kind):
    repo, env, denylist = repository
    commit(repo, env)
    name = "v0.1.0"
    message = "Release example"
    tag_env = env
    if kind == "tagger":
        tag_env = env | {"GIT_COMMITTER_EMAIL": "wrong@example.invalid"}
    elif kind == "message":
        message = "Generated " + "by " + "TestWriterQuasar"
    elif kind == "private-message":
        message = "PrivateTestQuasar"
    elif kind == "private-ref":
        name += "-PrivateTestQuasar"
    elif kind == "attributed-ref":
        name += "-" + "TestWriterQuasar"
    assert run(repo, tag_env, "git", "tag", "-a", name, "-m", message).returncode == 0
    oid = run(repo, env, "git", "rev-parse", name).stdout.strip()
    ref = "refs/tags/" + name
    for args, data in [
        (["pre-push", "--denylist", str(denylist)], f"{ref} {oid} {ref} {'0' * 40}\n"),
        (["history", oid, "--ref", ref, "--private", "--denylist", str(denylist)], None),
    ]:
        result = run(repo, env, sys.executable, "scripts/guardrails.py", *args, data=data)
        assert (result.returncode == 0) == (kind == "valid"), result.stdout
        assert "PrivateTestQuasar" not in result.stdout + result.stderr


def test_tag_ci_checks_annotation_even_when_event_sha_is_peeled(repository):
    import json

    repo, env, _ = repository
    sha = commit(repo, env)
    assert (
        run(
            repo,
            env | {"GIT_COMMITTER_EMAIL": "wrong@example.invalid"},
            "git",
            "tag",
            "-a",
            "v0.1.0",
            "-m",
            "Release example",
        ).returncode
        == 0
    )
    event = repo / "event.json"
    event.write_text(json.dumps({"before": "0" * 40, "after": sha, "ref": "refs/tags/v0.1.0"}))
    result = run(
        repo,
        env | {"GITHUB_EVENT_PATH": str(event)},
        sys.executable,
        str(ROOT / "scripts/ci_history.py"),
    )
    assert result.returncode != 0


def test_public_history_handles_technical_prose_and_reports_unsupported_binary(repository):
    repo, env, _ = repository
    commit(repo, env, "Synthetic IDs are generated " + "by the seeded LCG.\n")
    assert (
        run(repo, env, sys.executable, "scripts/guardrails.py", "history", "HEAD").returncode == 0
    )
    (repo / "example.ebcdic").write_bytes("EXAMPLE CLAIM 000123".encode("cp037"))
    assert run(repo, env, "git", "add", "example.ebcdic").returncode == 0
    assert (
        run(
            repo,
            env,
            "git",
            "-c",
            "core.hooksPath=/dev/null",
            "commit",
            "-m",
            "Add legacy encoding fixture",
        ).returncode
        == 0
    )
    result = run(repo, env, sys.executable, "scripts/guardrails.py", "history", "HEAD")
    assert result.returncode != 0 and "example.ebcdic" in result.stdout
    assert "UnicodeDecodeError" not in result.stdout + result.stderr


def test_public_history_still_rejects_attribution_in_source(repository):
    repo, env, _ = repository
    commit(repo, env, "Generated " + "by " + "TestWriterQuasar\n")
    assert (
        run(repo, env, sys.executable, "scripts/guardrails.py", "history", "HEAD").returncode != 0
    )


def test_installed_policy_is_not_shadowed_by_an_external_package(repository, tmp_path):
    repo, env, policy = repository
    external = tmp_path / "external/fieldkit"
    external.mkdir(parents=True)
    (external / "__init__.py").write_text("")
    (external / "name_check.py").write_text(
        "from pathlib import Path\nDEFAULT_DENYLIST=Path('absent')\ndef check_text(*args): return True\ndef check_bytes(*args): return True\n"
    )
    sha = commit(repo, env, "PrivateTestQuasar\n")
    result = push_check(repo, env | {"PYTHONPATH": str(external.parent)}, policy, sha)
    assert result.returncode != 0
