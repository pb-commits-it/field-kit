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
    assert (target / "LICENSE").read_text() == license_file.read_text()
    with pytest.raises(ValueError):
        bootstrap.prepare(target, license_file)


@pytest.mark.parametrize(
    "failure", ["none", "approval", "nonempty-remote", "readback", "identity", "non-root"]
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
        if args[:2] == ("git", "rev-list"):
            return sha + (" " + "b" * 40 if failure == "non-root" else "")
        if args[:2] == ("git", "ls-tree"):
            return "README.md\n.gitignore\nLICENSE"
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

    def rulesets(repo, directory):
        calls.append(("apply-and-readback", repo))
        if failure == "readback":
            raise ValueError("mock readback rejected")

    monkeypatch.setattr(bootstrap, "run", run)
    monkeypatch.setattr(bootstrap, "account", lambda: calls.append(("account",)))
    monkeypatch.setattr(bootstrap, "apply_rulesets", rulesets)
    if failure == "none":
        bootstrap.publish(tmp_path, "pb-commits-it/example", True)
        push = next(i for i, call in enumerate(calls) if call[:2] == ("git", "push"))
        assert calls[push + 1][0] == "apply-and-readback"
        assert calls[push][-1] == "refs/heads/main:refs/heads/main"
        assert sum(call[:2] == ("git", "push") for call in calls) == 1
    else:
        with pytest.raises(ValueError):
            bootstrap.publish(tmp_path, "pb-commits-it/example", failure != "approval")
        if failure != "readback":
            assert not any(call[:2] == ("git", "push") for call in calls)
        else:
            assert calls[-1][0] == "apply-and-readback"


def test_bootstrap_missing_license_and_publication_approval_exit_nonzero(tmp_path):
    for args in [
        ["prepare", str(tmp_path / "new")],
        ["publish", str(tmp_path), "pb-commits-it/example"],
    ]:
        result = subprocess.run(
            [str(ROOT / "scripts/bootstrap-repo.sh"), *args], capture_output=True, text=True
        )
        assert result.returncode != 0 and result.stdout.startswith("FAIL")
    assert not (tmp_path / "new").exists()
