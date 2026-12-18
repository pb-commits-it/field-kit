from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def bootstrap(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location(
        "bootstrap_repo", ROOT / "scripts/bootstrap_repo.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_prepare_stages_only_root_documents_after_installing_hooks(
    bootstrap, tmp_path, monkeypatch
):
    calls = []
    monkeypatch.setattr(bootstrap, "run", lambda *args, cwd: calls.append(args) or "")
    license_file = tmp_path / "chosen-example-license.txt"
    license_file.write_text("Test-only license supplied by the caller.\n")
    target = tmp_path / "new"
    bootstrap.prepare(target, license_file)
    assert calls[0] == ("git", "init", "-b", "main")
    assert calls[1][0].endswith("install-guardrails.sh")
    assert calls[2] == ("git", "add", "--", "README.md", ".gitignore", "LICENSE")
    assert calls[3] == ("git", "commit", "-m", "Initialize project")
    assert {p.name for p in target.iterdir()} == {"README.md", ".gitignore", "LICENSE"}
    assert (target / "LICENSE").read_bytes() == license_file.read_bytes()
    assert (target / "README.md").read_text().startswith("# new\n")
    with pytest.raises(ValueError):
        bootstrap.prepare(target, license_file)


@pytest.mark.parametrize(
    "failure",
    ["none", "approval", "nonempty-remote", "readback", "settings", "identity", "non-root"],
)
def test_mock_publication_orders_single_main_push_before_verified_rulesets(
    bootstrap, tmp_path, monkeypatch, failure
):
    calls = []
    sha = "a" * 40

    def run(*args, cwd):
        calls.append(args)
        if args[:3] == ("git", "branch", "--show-current"):
            return "main"
        if args[:2] == ("git", "rev-parse"):
            return sha
        if args[:2] == ("git", "rev-list"):
            return sha + (" " + "b" * 40 if failure == "non-root" else "")
        if args[:2] == ("git", "ls-tree"):
            return "\n".join(f"100644 blob {sha}\t{name}" for name in bootstrap.DOCUMENTS)
        if args[:2] == ("git", "show"):
            return (
                "wrong"
                if failure == "identity"
                else f"{bootstrap.ACCOUNT}\n{bootstrap.EMAIL}\n{bootstrap.ACCOUNT}\n{bootstrap.EMAIL}"
            )
        if args[:2] == ("git", "ls-remote"):
            return (
                sha + "\trefs/heads/main" if len(args) == 4 or failure == "nonempty-remote" else ""
            )
        return ""

    def rulesets(repo, directory, evidence):
        calls.append(("apply-and-readback", repo))
        if failure == "readback":
            raise ValueError("mock readback rejected")

    def settings(repo, evidence):
        calls.append(("settings-and-readback", repo))
        if failure == "settings":
            raise ValueError("mock settings rejected")

    monkeypatch.setattr(bootstrap, "apply_settings", settings)
    monkeypatch.setattr(
        bootstrap,
        "blob",
        lambda target, sha, name: {
            "README.md": bootstrap.readme("example"),
            ".gitignore": bootstrap.IGNORE,
            "LICENSE": b"Test license\n",
        }[name],
    )
    monkeypatch.setattr(bootstrap, "run", run)
    monkeypatch.setattr(bootstrap, "account", lambda: calls.append(("account",)))
    monkeypatch.setattr(bootstrap, "apply_rulesets", rulesets)
    if failure == "none":
        bootstrap.publish(tmp_path, "pb-commits-it/example", True, tmp_path / "evidence")
        push = next(i for i, call in enumerate(calls) if call[:2] == ("git", "push"))
        assert calls[push + 1][0] == "apply-and-readback"
        assert calls[push + 2][0] == "settings-and-readback"
        assert calls[push][-1] == "refs/heads/main:refs/heads/main"
        assert sum(call[:2] == ("git", "push") for call in calls) == 1
    else:
        with pytest.raises(ValueError):
            bootstrap.publish(
                tmp_path, "pb-commits-it/example", failure != "approval", tmp_path / "evidence"
            )
        if failure not in {"readback", "settings"}:
            assert not any(call[:2] == ("git", "push") for call in calls)
        else:
            assert calls[-1][0] == (
                "apply-and-readback" if failure == "readback" else "settings-and-readback"
            )


def test_bootstrap_missing_license_and_publication_approval_exit_nonzero(tmp_path):
    for args in [
        ["prepare", str(tmp_path / "new")],
        [
            "publish",
            str(tmp_path),
            "pb-commits-it/example",
            "--evidence-directory",
            str(tmp_path / "evidence"),
        ],
    ]:
        result = subprocess.run(
            [str(ROOT / "scripts/bootstrap-repo.sh"), *args], capture_output=True, text=True
        )
        assert result.returncode != 0 and result.stdout.startswith("FAIL")
    assert not (tmp_path / "new").exists()


@pytest.fixture
def connection(bootstrap, tmp_path, monkeypatch):
    # All histories and the fetched remote are throwaway local repositories.
    home = tmp_path / "home"
    policies = home / ".config/field-deployment"
    policies.mkdir(parents=True)
    (policies / "attribution-terms.txt").write_text("TestWriterQuasar\n")
    (policies / "setup-terms.txt").write_text("PrivateSetupQuasar\n")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for key in ["GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL"]:
        monkeypatch.delenv(key, raising=False)
    main = tmp_path / "published"
    branch = tmp_path / "implementation"
    for path, name in [(main, "main"), (branch, "topic")]:
        path.mkdir()
        bootstrap.run("git", "init", "-b", name, cwd=path)
        bootstrap.run("git", "config", "user.name", bootstrap.ACCOUNT, cwd=path)
        bootstrap.run("git", "config", "user.email", bootstrap.EMAIL, cwd=path)
    (main / "README.md").write_bytes(bootstrap.readme("example"))
    (main / ".gitignore").write_bytes(bootstrap.IGNORE)
    (main / "LICENSE").write_bytes(b"Test-only license\r\n")
    bootstrap.run("git", "add", ".", cwd=main)
    bootstrap.run("git", "commit", "-m", "Initialize project", cwd=main)
    (branch / "README.md").write_bytes(b"# Detailed example\n")
    (branch / ".gitignore").write_bytes(b"dist/\n.venv/\n.build/\n.toolchain/\n")
    (branch / "example.txt").write_text("Ordinary example content\n")
    bootstrap.run("git", "add", ".", cwd=branch)
    bootstrap.run("git", "commit", "-m", "Add implementation", cwd=branch)
    # Use the real pinned scanner; no network or private policy access.
    (branch / ".toolchain/bin").mkdir(parents=True)
    (branch / ".toolchain/bin/gitleaks").symlink_to(ROOT / ".toolchain/bin/gitleaks")
    denylist = tmp_path / "fake-policy.txt"
    denylist.write_text("PrivateTestQuasar\n")
    monkeypatch.setattr(bootstrap, "remote_url", lambda repo: str(main))
    return main, branch, denylist


def test_connect_preserves_existing_commits_merges_documents_and_checks_history(
    bootstrap, connection, monkeypatch
):
    main, branch, denylist = connection
    before = bootstrap.run("git", "rev-parse", "HEAD", cwd=branch)
    original = bootstrap.run("git", "cat-file", "commit", before, cwd=branch)
    calls = []
    real_history = bootstrap.guard_history

    def observed_history(*args):
        calls.append(args[1])
        real_history(*args)

    monkeypatch.setattr(bootstrap, "guard_history", observed_history)
    bootstrap.connect(branch, "pb-commits-it/example", "topic", denylist)
    head = bootstrap.run("git", "rev-parse", "HEAD", cwd=branch)
    root = bootstrap.run("git", "rev-parse", "HEAD", cwd=main)
    assert calls == [before, root, head]
    assert (
        bootstrap.run("git", "show", "-s", "--format=%P", "HEAD", cwd=branch) == f"{before} {root}"
    )
    assert bootstrap.run("git", "cat-file", "commit", before, cwd=branch) == original
    assert (branch / "README.md").read_bytes() == b"# Detailed example\n"
    assert (
        branch / ".gitignore"
    ).read_bytes() == b"dist/\n.venv/\n.build/\n.toolchain/\n.env\nnode_modules/\n"
    assert (branch / "LICENSE").read_bytes() == (main / "LICENSE").read_bytes()
    assert bootstrap.run("git", "status", "--porcelain", cwd=branch) == ""
    with pytest.raises(ValueError, match="already contains"):
        bootstrap.connect(branch, "pb-commits-it/example", "topic", denylist)
    assert bootstrap.run("git", "rev-parse", "HEAD", cwd=branch) == head


@pytest.mark.parametrize(
    "failure",
    [
        "wrong-branch",
        "dirty",
        "index",
        "license",
        "extra-file",
        "second-commit",
        "identity",
        "stub",
        "symlink",
        "policy",
    ],
)
def test_connect_refuses_unsafe_inputs_before_merge(bootstrap, connection, failure):
    main, branch, denylist = connection
    if failure in {"dirty", "index"}:
        (branch / "example.txt").write_text("Local uncommitted edit\n")
        if failure == "index":
            bootstrap.run("git", "add", "example.txt", cwd=branch)
    elif failure == "license":
        (branch / "LICENSE").write_text("Different test license\n")
        bootstrap.run("git", "add", "LICENSE", cwd=branch)
        bootstrap.run("git", "commit", "-m", "Add license", cwd=branch)
    elif failure in {"extra-file", "second-commit", "identity", "stub", "symlink"}:
        # Rewrite only the synthetic fixture root to construct malformed inputs.
        if failure == "extra-file":
            (main / "extra.txt").write_text("Unexpected file\n")
        elif failure == "stub":
            (main / "README.md").write_text("# Wrong project\n")
        elif failure == "symlink":
            (main / "LICENSE").rename(main / "saved-license")
            (main / "LICENSE").symlink_to("README.md")
        bootstrap.run("git", "add", "README.md", "LICENSE", cwd=main)
        if failure == "extra-file":
            bootstrap.run("git", "add", "extra.txt", cwd=main)
        if failure == "identity":
            bootstrap.run("git", "config", "user.email", "wrong@example.invalid", cwd=main)
        args = ["git", "commit", "--allow-empty", "-m", "Change fixture"]
        if failure != "second-commit":
            args.extend(["--amend", "--reset-author"])
        bootstrap.run(*args, cwd=main)
    elif failure == "policy":
        denylist.write_text("PrivateTestQuasar\nordinary\n")
    before = bootstrap.run("git", "rev-parse", "HEAD", cwd=branch)
    with pytest.raises((ValueError, subprocess.SubprocessError)):
        bootstrap.connect(
            branch,
            "pb-commits-it/example",
            "wrong" if failure == "wrong-branch" else "topic",
            denylist,
        )
    assert bootstrap.run("git", "rev-parse", "HEAD", cwd=branch) == before
    result = subprocess.run(
        ["git", "rev-parse", "--verify", "MERGE_HEAD"], cwd=branch, capture_output=True
    )
    assert result.returncode != 0


def test_connect_keeps_identical_license(bootstrap, connection):
    main, branch, denylist = connection
    (branch / "LICENSE").write_bytes((main / "LICENSE").read_bytes())
    bootstrap.run("git", "add", "LICENSE", cwd=branch)
    bootstrap.run("git", "commit", "-m", "Add selected license", cwd=branch)
    bootstrap.connect(branch, "pb-commits-it/example", "topic", denylist)
    assert (branch / "LICENSE").read_bytes() == (main / "LICENSE").read_bytes()
