from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import subprocess

import pytest
from test_guardrails import (
    ROOT,
    run,
)


@pytest.fixture
def upgrade_source(repository, tmp_path):
    target, env, _ = repository
    spec = importlib.util.spec_from_file_location(
        "installer", ROOT / "scripts/install_guardrails.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    source = tmp_path / "kit-source"
    assert (
        subprocess.run(
            ["git", "clone", "--shared", str(ROOT), str(source)], env=env, capture_output=True
        ).returncode
        == 0
    )
    # A temporary local kit commit gives the upgrade an exact destination identity.
    for relative in [
        *module.PATHS,
        "scripts/install_guardrails.py",
        "scripts/install-guardrails.sh",
    ]:
        path = source / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / relative, path)
    for key, value in [
        ("user.name", "pb-commits-it"),
        ("user.email", "288492227+pb-commits-it@users.noreply.github.com"),
    ]:
        assert run(source, env, "git", "config", key, value).returncode == 0
    assert run(source, env, "git", "add", ".").returncode == 0
    changes = run(source, env, "git", "diff", "--cached", "--quiet").returncode
    assert changes in {0, 1}
    if changes:
        assert (
            run(
                source,
                env,
                "git",
                "-c",
                "core.hooksPath=/dev/null",
                "commit",
                "-m",
                "Update temporary installer contract",
            ).returncode
            == 0
        )
    previous_paths = [
        ".githooks/pre-commit",
        ".githooks/commit-msg",
        ".githooks/pre-push",
        "scripts/guardrails.py",
        "python/fieldkit/name_check.py",
    ]
    for relative in previous_paths:
        old = subprocess.run(
            ["git", "show", f"c8baa70:{relative}"],
            cwd=source,
            env=env,
            capture_output=True,
            check=True,
        ).stdout
        (target / relative).write_bytes(old)
    # The repository fixture installed current sources; use a separate empty target for the
    # historical installation so files not present in that installer remain absent.
    old_target = tmp_path / "old-target"
    old_target.mkdir()
    assert run(old_target, env, "git", "init", "-b", "main").returncode == 0
    for relative in previous_paths:
        path = old_target / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((target / relative).read_bytes())
    assert run(old_target, env, "git", "config", "core.hooksPath", ".githooks").returncode == 0
    return source, old_target, env, previous_paths


def upgrade(source, target, env, previous="c8baa70"):
    return run(
        target,
        env,
        str(source / "scripts/install-guardrails.sh"),
        "--upgrade-from",
        previous,
        str(target),
    )


def test_exact_installed_version_upgrades_with_file_receipts(upgrade_source):
    source, target, env, paths = upgrade_source
    before = {path: (target / path).read_bytes() for path in paths}
    result = upgrade(source, target, env)
    assert result.returncode == 0, result.stdout
    receipts = [json.loads(line) for line in result.stdout.splitlines() if line.startswith("{")]
    assert receipts
    head = run(source, env, "git", "rev-parse", "HEAD").stdout.strip()
    old = run(source, env, "git", "rev-parse", "c8baa70").stdout.strip()
    for receipt in receipts:
        assert receipt["from_commit"] == old and receipt["to_commit"] == head
        assert (
            receipt["after_sha256"]
            == hashlib.sha256((source / receipt["file"]).read_bytes()).hexdigest()
        )
        if receipt["file"] in before:
            assert receipt["before_sha256"] == hashlib.sha256(before[receipt["file"]]).hexdigest()
    for path in paths:
        assert (target / path).read_bytes() == (source / path).read_bytes()


@pytest.mark.parametrize(
    "failure", ["local-edit", "unknown-commit", "missing-commit", "legacy", "missing-file"]
)
def test_upgrade_refuses_unknown_or_modified_installations_without_partial_writes(
    upgrade_source, failure
):
    source, target, env, paths = upgrade_source
    previous = "c8baa70"
    if failure == "local-edit":
        (target / paths[-1]).write_text("local customization\n")
    elif failure == "unknown-commit":
        previous = "f" * 40
    elif failure == "missing-commit":
        previous = ""
    elif failure == "legacy":
        (target / paths[0]).write_text("#!/bin/sh\n# existing legacy hook\n")
    else:
        (target / paths[-1]).rename(target / "preserved-name-check.py")
    before = {path: (target / path).read_bytes() for path in paths if (target / path).exists()}
    result = upgrade(source, target, env, previous)
    assert result.returncode != 0
    for path, body in before.items():
        assert (target / path).read_bytes() == body
    if failure in {"local-edit", "missing-file"}:
        assert paths[-1] in result.stdout
    if failure == "legacy":
        assert paths[0] in result.stdout


def test_default_legacy_hook_is_preserved(upgrade_source):
    source, target, env, _ = upgrade_source
    assert run(target, env, "git", "config", "--unset", "core.hooksPath").returncode == 0
    hook = target / ".git/hooks/pre-commit"
    hook.write_text("#!/bin/sh\n# pre-existing local hook\n")
    result = upgrade(source, target, env)
    assert result.returncode != 0 and ".git/hooks/pre-commit" in result.stdout
    assert hook.read_text() == "#!/bin/sh\n# pre-existing local hook\n"


def test_upgrade_refuses_a_file_not_owned_by_the_previous_installer(upgrade_source, monkeypatch):
    source, target, env, _ = upgrade_source
    spec = importlib.util.spec_from_file_location(
        "ownership_installer", source / "scripts/install_guardrails.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    actual_git = module.git

    def metadata(root, *args, optional=False):
        result = actual_git(root, *args, optional=optional)
        if args[0] == "show" and args[1].endswith(":scripts/install_guardrails.py"):
            # Simulate a prior installer that did not own this otherwise identical file.
            return result.replace(b'".githooks/pre-push",', b"")
        return result

    monkeypatch.setattr(module, "git", metadata)
    before = (target / ".githooks/pre-push").read_bytes()
    with pytest.raises(ValueError, match=".githooks/pre-push"):
        module.install(source, target, "c8baa70")
    assert (target / ".githooks/pre-push").read_bytes() == before
