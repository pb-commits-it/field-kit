"""Template hygiene regression tests: git identity isolation, uv range, actionable FAILs,
npm --include=dev, local host-guard config, test-only fault harness, and README template."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _make_fake_bin(
    bin_dir: Path,
    *,
    uv_version: str = "0.10.10",
    node_version: str = "v24.8.0",
    npm_version: str = "11.6.0",
    include_uv: bool = True,
    include_node: bool = True,
    include_npm: bool = True,
) -> Path:
    """Create stub toolchain binaries that log invocations without network access."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    log_path = bin_dir / "invocations.jsonl"

    for tool in ("git", "uname", "dirname", "cut", "cat", "printf", "sed", "pwd", "sh", "tr"):
        found = shutil.which(tool)
        if found and not (bin_dir / tool).exists():
            (bin_dir / tool).symlink_to(found)
    (bin_dir / "python3").symlink_to(sys.executable)

    if include_uv:
        uv_script = bin_dir / "uv"
        uv_script.write_text(
            "#!/usr/bin/env python3\n"
            "import json, sys\n"
            f"log = {str(log_path)!r}\n"
            "with open(log, 'a', encoding='utf-8') as fh:\n"
            "    fh.write(json.dumps({'tool': 'uv', 'argv': sys.argv[1:]}) + '\\n')\n"
            "if sys.argv[1:] == ['--version']:\n"
            f"    print('uv {uv_version}')\n"
            "    sys.exit(0)\n"
            "sys.exit(0)\n",
            encoding="utf-8",
        )
        uv_script.chmod(0o755)

    if include_node:
        node_script = bin_dir / "node"
        node_script.write_text(
            "#!/usr/bin/env python3\n"
            "import sys\n"
            "if sys.argv[1:] == ['--version']:\n"
            f"    print({node_version!r})\n"
            "    sys.exit(0)\n"
            "sys.exit(0)\n",
            encoding="utf-8",
        )
        node_script.chmod(0o755)

    if include_npm:
        npm_script = bin_dir / "npm"
        npm_script.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, sys\n"
            f"log = {str(log_path)!r}\n"
            "with open(log, 'a', encoding='utf-8') as fh:\n"
            "    fh.write(json.dumps({\n"
            "        'tool': 'npm',\n"
            "        'argv': sys.argv[1:],\n"
            "        'NODE_ENV': os.environ.get('NODE_ENV'),\n"
            "    }) + '\\n')\n"
            "if sys.argv[1:] == ['--version']:\n"
            f"    print({npm_version!r})\n"
            "    sys.exit(0)\n"
            "sys.exit(0)\n",
            encoding="utf-8",
        )
        npm_script.chmod(0o755)

    return log_path


def _clone_setup_sandbox(tmp_path: Path) -> Path:
    repo = tmp_path / "sandbox"
    repo.mkdir(parents=True, exist_ok=True)
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(tmp_path / "home"),
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
    }
    subprocess.run(
        ["git", "init", "-b", "main"], cwd=repo, env=env, check=True, capture_output=True
    )
    for rel in (
        ".node-version",
        ".python-version",
        "scripts/setup.sh",
        "scripts/setup-guardrail-tools.sh",
        "scripts/install-guardrails.sh",
        "scripts/install_guardrails.py",
        "scripts/guardrails.py",
        ".githooks/pre-commit",
        ".githooks/commit-msg",
        ".githooks/pre-push",
        "python/fieldkit/name_check.py",
        "python/fieldkit/local_checks.py",
        "python/fieldkit/binaries.py",
        "python/fieldkit/schemas/binaries.v1.json",
        "toolchain/font-requirements.txt",
        "toolchain/runtime.json",
        "toolchain/runtime-3.13.json",
    ):
        src = ROOT / rel
        if src.exists():
            dst = repo / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
    # Stub install_gitleaks.py and check_runtime.py so setup.sh exercises its own logic offline
    (repo / "scripts/install_gitleaks.py").write_text(
        "#!/usr/bin/env python3\nprint('PASS')\n", encoding="utf-8"
    )
    (repo / "scripts/check_runtime.py").write_text(
        "#!/usr/bin/env python3\nprint('PASS')\n", encoding="utf-8"
    )
    return repo


def test_setup_never_touches_git_identity_signing_or_hooks_for_normal_user(tmp_path: Path) -> None:
    repo = _clone_setup_sandbox(tmp_path)
    bin_dir = tmp_path / "fake-bin"
    _make_fake_bin(bin_dir, uv_version="0.9.26")
    env = {
        "PATH": str(bin_dir),
        "HOME": str(tmp_path / "home"),
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
    }
    res = subprocess.run(
        ["sh", str(repo / "scripts/setup.sh"), "fullstack"],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stdout + res.stderr

    cfg = subprocess.run(
        ["git", "-C", str(repo), "config", "--local", "--list"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    for forbidden_key in (
        "user.name=",
        "user.email=",
        "user.signingkey=",
        "commit.gpgsign=",
        "gpg.format=",
        "core.hookspath=",
        "fieldkit.chainedhookspath=",
    ):
        assert forbidden_key not in cfg.lower(), (
            f"setup.sh wrote {forbidden_key!r} into .git/config:\n{cfg}"
        )


def test_install_guardrails_leaves_identity_and_hooks_untouched_until_maintainer_setup(
    tmp_path: Path,
) -> None:
    target = tmp_path / "consumer"
    target.mkdir()
    home = tmp_path / "home"
    ssh_dir = home / ".ssh"
    git_cfg_dir = home / ".config/git"
    ssh_dir.mkdir(parents=True)
    git_cfg_dir.mkdir(parents=True)
    pub_key = ssh_dir / "test_signing_key.pub"
    signers = git_cfg_dir / "allowed_signers"
    pub_key.write_text("synthetic-signing-pub-placeholder\n", encoding="utf-8")
    signers.write_text("synthetic-allowed-signers-placeholder\n", encoding="utf-8")

    global_cfg = tmp_path / "global.gitconfig"
    preceding_hooks = tmp_path / "global-hooks"
    preceding_hooks.mkdir()
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(home),
        "GIT_CONFIG_GLOBAL": str(global_cfg),
        "GIT_CONFIG_NOSYSTEM": "1",
    }
    subprocess.run(
        ["git", "config", "--global", "core.hooksPath", str(preceding_hooks)],
        env=env,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "init", "-b", "main"], cwd=target, env=env, check=True, capture_output=True
    )

    # 1. Ordinary install-guardrails.sh installs files ONLY; never alters local git identity/hooks.
    install_res = subprocess.run(
        [str(ROOT / "scripts/install-guardrails.sh"), str(target)],
        cwd=target,
        env=env,
        capture_output=True,
        text=True,
    )
    assert install_res.returncode == 0, install_res.stdout + install_res.stderr
    local_after_install = subprocess.run(
        ["git", "-C", str(target), "config", "--local", "--list"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.lower()
    assert "user.name=" not in local_after_install
    assert "user.email=" not in local_after_install
    assert "core.hookspath=" not in local_after_install

    # 2. Explicit opt-in maintainer-setup.sh configures repo-local identity, signing, and hooks,
    #    and never writes global git config.
    maint_script = ROOT / "scripts/maintainer-setup.sh"
    assert maint_script.is_file(), "scripts/maintainer-setup.sh is missing"
    global_before = global_cfg.read_bytes()
    maint_res = subprocess.run(
        [str(maint_script), str(target), "--signing-key", str(pub_key)],
        cwd=target,
        env=env,
        capture_output=True,
        text=True,
    )
    assert maint_res.returncode == 0, maint_res.stdout + maint_res.stderr
    assert global_cfg.read_bytes() == global_before

    def _local_get(key: str) -> str:
        return subprocess.run(
            ["git", "-C", str(target), "config", "--local", "--get", key],
            env=env,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()

    assert _local_get("user.name") == "pb-commits-it"
    assert _local_get("user.email") == "288492227+pb-commits-it@users.noreply.github.com"
    assert _local_get("gpg.format") == "ssh"
    assert _local_get("commit.gpgsign") == "true"
    assert _local_get("user.signingkey") == str(pub_key)
    assert _local_get("gpg.ssh.allowedSignersFile") == str(signers)
    assert _local_get("core.hooksPath") == ".githooks"
    assert _local_get("fieldkit.chainedHooksPath") == str(preceding_hooks.resolve())

    # 2b. FIELD_SIGNING_KEY environment variable also works without --signing-key.
    subprocess.run(
        ["git", "-C", str(target), "config", "--local", "--unset", "user.signingkey"],
        env=env,
        check=True,
        capture_output=True,
    )
    env_maint = subprocess.run(
        [str(maint_script), str(target)],
        cwd=target,
        env={**env, "FIELD_SIGNING_KEY": str(pub_key)},
        capture_output=True,
        text=True,
    )
    assert env_maint.returncode == 0, env_maint.stdout + env_maint.stderr
    assert _local_get("user.signingkey") == str(pub_key)

    # 3. Unset signing key (neither --signing-key nor FIELD_SIGNING_KEY nor --no-sign) fails closed.
    unset_maint = subprocess.run(
        [str(maint_script), str(target)],
        cwd=target,
        env=env,
        capture_output=True,
        text=True,
    )
    unset_combined = unset_maint.stdout + unset_maint.stderr
    assert unset_maint.returncode != 0
    assert "FAIL:" in unset_combined and "Fix:" in unset_combined

    # 4. Explicit missing signing key path without --no-sign fails closed with cause + fix.
    pub_key.unlink()
    bad_maint = subprocess.run(
        [str(maint_script), str(target), "--signing-key", str(pub_key)],
        cwd=target,
        env=env,
        capture_output=True,
        text=True,
    )
    combined = bad_maint.stdout + bad_maint.stderr
    assert bad_maint.returncode != 0
    assert "FAIL:" in combined and "Fix:" in combined


def test_maintainer_setup_requires_explicit_signing_key_and_neutral_copy(tmp_path: Path) -> None:
    maint_script = ROOT / "scripts/maintainer-setup.sh"
    src = maint_script.read_text(encoding="utf-8")
    assert "${HOME}/.ssh/id_" not in src
    assert ".ssh/id_" not in src
    assert "point global core.hooksPath to a separate global hooks directory instead." in src

    help_res = subprocess.run(
        [str(maint_script), "--help"], capture_output=True, text=True, check=False
    )
    assert help_res.returncode == 0
    assert "FIELD_SIGNING_KEY" in help_res.stdout
    assert "FIELD_ALLOWED_SIGNERS" in help_res.stdout

    # Self-chaining global core.hooksPath refusal uses neutral wording.
    target = tmp_path / "self-chain"
    target.mkdir()
    home = tmp_path / "home"
    (home / ".ssh").mkdir(parents=True)
    (home / ".ssh/id_ed25519.pub").write_text("synthetic-pub\n", encoding="utf-8")
    global_cfg = tmp_path / "global.gitconfig"
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(home),
        "GIT_CONFIG_GLOBAL": str(global_cfg),
        "GIT_CONFIG_NOSYSTEM": "1",
    }
    subprocess.run(
        ["git", "init", "-b", "main"], cwd=target, env=env, check=True, capture_output=True
    )
    subprocess.run(
        [str(ROOT / "scripts/install-guardrails.sh"), str(target)],
        cwd=target,
        env=env,
        check=True,
        capture_output=True,
    )
    # Implicit signing key is refused even if ~/.ssh/id_ed25519.pub exists.
    no_key = subprocess.run(
        [str(maint_script), str(target)], cwd=target, env=env, capture_output=True, text=True
    )
    assert no_key.returncode != 0 and "FAIL:" in no_key.stdout and "Fix:" in no_key.stdout

    subprocess.run(
        ["git", "config", "--global", "core.hooksPath", str(target / ".githooks")],
        env=env,
        check=True,
        capture_output=True,
    )
    self_chain = subprocess.run(
        [str(maint_script), str(target), "--no-sign"],
        cwd=target,
        env=env,
        capture_output=True,
        text=True,
    )
    out = self_chain.stdout + self_chain.stderr
    assert self_chain.returncode != 0
    assert "FAIL:" in out and "Fix:" in out
    assert "point global core.hooksPath to a separate global hooks directory instead." in out


@pytest.mark.parametrize("uv_ver", ["0.9.26", "0.9.30", "0.10.0", "0.10.10"])
def test_setup_accepts_tested_uv_range_and_passes_include_dev_to_npm_ci(
    tmp_path: Path, uv_ver: str
) -> None:
    repo = _clone_setup_sandbox(tmp_path / uv_ver)
    bin_dir = tmp_path / f"bin-{uv_ver}"
    log_path = _make_fake_bin(bin_dir, uv_version=uv_ver)
    env = {
        "PATH": str(bin_dir),
        "HOME": str(tmp_path / "home"),
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
        "NODE_ENV": "production",
    }
    res = subprocess.run(
        ["sh", str(repo / "scripts/setup.sh"), "fullstack"],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, f"setup.sh rejected tested uv {uv_ver}: {res.stdout}{res.stderr}"
    invocations = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]
    npm_ci_calls = [
        item for item in invocations if item["tool"] == "npm" and item["argv"][:1] == ["ci"]
    ]
    assert npm_ci_calls, "setup.sh did not invoke npm ci"
    assert "--include=dev" in npm_ci_calls[0]["argv"], (
        f"npm ci called without --include=dev under NODE_ENV=production: {npm_ci_calls[0]}"
    )


@pytest.mark.parametrize(
    "scenario,profile,extra_env,bin_kwargs,expected_cause",
    [
        ("bad-profile", "bogus", {}, {}, "bogus"),
        ("missing-uv", "python", {}, {"include_uv": False}, "uv"),
        ("old-uv", "python", {}, {"uv_version": "0.8.4"}, "0.8.4"),
        ("untested-new-uv", "python", {}, {"uv_version": "0.11.0"}, "0.11.0"),
        ("bad-python", "python", {"FIELD_PYTHON": "3.11.9"}, {}, "3.11.9"),
        ("missing-node", "web-static", {}, {"include_node": False}, "node"),
        ("wrong-node", "web-static", {}, {"node_version": "v20.11.0"}, "v20.11.0"),
        ("missing-npm", "web-static", {}, {"include_npm": False}, "npm"),
        ("wrong-npm", "web-static", {}, {"npm_version": "10.2.0"}, "10.2.0"),
    ],
)
def test_every_setup_fail_prints_cause_and_fix_never_bare_fail(
    tmp_path: Path,
    scenario: str,
    profile: str,
    extra_env: dict[str, str],
    bin_kwargs: dict[str, object],
    expected_cause: str,
) -> None:
    repo = _clone_setup_sandbox(tmp_path / scenario)
    bin_dir = tmp_path / f"bin-{scenario}"
    _make_fake_bin(bin_dir, **bin_kwargs)  # type: ignore[arg-type]
    env = {
        "PATH": str(bin_dir),
        "HOME": str(tmp_path / "home"),
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
        **extra_env,
    }
    res = subprocess.run(
        ["sh", str(repo / "scripts/setup.sh"), profile],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
    )
    output = (res.stdout + res.stderr).strip()
    assert res.returncode != 0
    assert output != "FAIL", f"{scenario}: setup.sh printed bare FAIL"
    assert "FAIL:" in output, f"{scenario}: missing 'FAIL:' prefix in {output!r}"
    assert "Fix:" in output, f"{scenario}: missing 'Fix:' guidance in {output!r}"
    assert expected_cause in output, f"{scenario}: missing cause {expected_cause!r} in {output!r}"


def test_helper_scripts_print_cause_and_fix_on_failure(tmp_path: Path) -> None:
    # 1. setup-guardrail-tools.sh with out-of-range uv
    repo = _clone_setup_sandbox(tmp_path / "guard-tools")
    bin_dir = tmp_path / "bin-old-uv"
    _make_fake_bin(bin_dir, uv_version="0.9.10")
    res_gt = subprocess.run(
        ["sh", str(repo / "scripts/setup-guardrail-tools.sh")],
        cwd=repo,
        env={"PATH": str(bin_dir)},
        capture_output=True,
        text=True,
    )
    out_gt = (res_gt.stdout + res_gt.stderr).strip()
    assert res_gt.returncode != 0 and "FAIL:" in out_gt and "Fix:" in out_gt and "0.9.10" in out_gt

    # 2. check_runtime.py with mismatched pin
    bad_pin = tmp_path / "bad-pin.json"
    pin_data = json.loads((ROOT / "toolchain/runtime.json").read_text(encoding="utf-8"))
    pin_data["sqlite"] = "0.0.0"
    bad_pin.write_text(json.dumps(pin_data), encoding="utf-8")
    res_rt = subprocess.run(
        [sys.executable, str(ROOT / "scripts/check_runtime.py"), "--pin", str(bad_pin)],
        capture_output=True,
        text=True,
    )
    out_rt = (res_rt.stdout + res_rt.stderr).strip()
    assert res_rt.returncode != 0 and "FAIL:" in out_rt and "Fix:" in out_rt

    # 3. scaffold_ci.py on non-repo directory
    empty_dir = tmp_path / "not-a-repo"
    empty_dir.mkdir()
    res_sc = subprocess.run(
        [sys.executable, str(ROOT / "scripts/scaffold_ci.py"), "python", str(empty_dir)],
        capture_output=True,
        text=True,
    )
    out_sc = (res_sc.stdout + res_sc.stderr).strip()
    assert res_sc.returncode != 0 and "FAIL:" in out_sc and "Fix:" in out_sc


def test_host_guard_example_is_neutral_and_guard_disabled_when_local_toml_absent(
    tmp_path: Path,
) -> None:
    import datetime as dt
    from zoneinfo import ZoneInfo

    from fieldkit.host_guard import HostGuard, is_in_maintenance_window, load_host_guard_config

    example_path = ROOT / "host-guard.example.toml"
    assert example_path.is_file(), "host-guard.example.toml missing at repo root"
    raw_example = example_path.read_text(encoding="utf-8")
    parsed_example = tomllib.loads(raw_example)
    assert parsed_example["guard"]["enabled"] is False

    # Neutrality checks: placeholder times (HH:MM) and Area/Location only; zero real clock times or IANA zones
    assert parsed_example["maintenance_window"]["start"] == "HH:MM"
    assert parsed_example["maintenance_window"]["end"] == "HH:MM"
    assert parsed_example["maintenance_window"]["timezone"] == "Area/Location"
    assert not re.search(r"\b\d{1,2}:\d{2}\b", raw_example), (
        f"host-guard.example.toml contains a clock time:\n{raw_example}"
    )
    for slash_token in re.findall(r"\b[A-Z][a-z]+/[A-Z][A-Za-z_]+\b", raw_example):
        assert slash_token == "Area/Location", (
            f"host-guard.example.toml contains real timezone hint {slash_token!r}"
        )

    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "host-guard.local.toml" in gitignore

    # Absent host-guard.local.toml -> guard is clearly disabled with a status message and never pauses
    absent_cfg = load_host_guard_config(root=tmp_path)
    assert absent_cfg.enabled is False
    assert absent_cfg.disabled_reason is not None
    assert "disabled" in absent_cfg.disabled_reason
    disabled_guard = HostGuard.from_config(
        absent_cfg,
        now_fn=lambda: dt.datetime(2026, 6, 15, 13, 30, tzinfo=dt.UTC),
        mem_available_fn=lambda: 1,
        pre_window_margin_seconds=3600.0,
    )
    assert "disabled" in disabled_guard.status_message()
    assert disabled_guard.check_boundary() is None
    assert disabled_guard.check_mid_item() is None

    # Present host-guard.local.toml with synthetic window (13:15-14:45 Europe/London)
    local_toml = tmp_path / "host-guard.local.toml"
    pause_sig = tmp_path / "pause.signal"
    local_toml.write_text(
        "[guard]\n"
        "enabled = true\n"
        f"pause_signal_file = {str(pause_sig)!r}\n"
        "min_mem_available_mib = 4096\n\n"
        "[maintenance_window]\n"
        "enabled = true\n"
        'timezone = "Europe/London"\n'
        'start = "13:15"\n'
        'end = "14:45"\n',
        encoding="utf-8",
    )
    active_cfg = load_host_guard_config(root=tmp_path)
    assert active_cfg.enabled is True
    assert active_cfg.window_enabled is True
    tz = ZoneInfo("Europe/London")

    # Pre-window margin pauses at boundary (13:14:30 with 60s margin) but NOT mid-item
    margin_guard = HostGuard.from_config(
        active_cfg,
        now_fn=lambda: dt.datetime(2026, 6, 15, 13, 14, 30, tzinfo=tz),
        mem_available_fn=lambda: 8192 * 1024 * 1024,
        pre_window_margin_seconds=60.0,
    )
    assert margin_guard.check_boundary() == "maintenance_window"
    assert margin_guard.check_mid_item() is None

    # Inside window pauses both boundary and mid-item
    in_win_guard = HostGuard.from_config(
        active_cfg,
        now_fn=lambda: dt.datetime(2026, 6, 15, 13, 30, tzinfo=tz),
        mem_available_fn=lambda: 8192 * 1024 * 1024,
    )
    assert in_win_guard.check_boundary() == "maintenance_window"
    assert in_win_guard.check_mid_item() == "maintenance_window"

    # Low memory and pause signal
    low_mem_guard = HostGuard.from_config(
        active_cfg,
        now_fn=lambda: dt.datetime(2026, 6, 15, 10, 0, tzinfo=tz),
        mem_available_fn=lambda: 2048 * 1024 * 1024,
    )
    assert low_mem_guard.check_boundary() == "low_memory"

    pause_sig.write_text("pause\n", encoding="utf-8")
    sig_guard = HostGuard.from_config(
        active_cfg,
        now_fn=lambda: dt.datetime(2026, 6, 15, 10, 0, tzinfo=tz),
        mem_available_fn=lambda: 8192 * 1024 * 1024,
    )
    assert sig_guard.check_boundary() == "pause_signal"

    # Overnight window + DST spring-forward check in Europe/London (2027-03-28 01:00 -> 02:00 BST)
    assert is_in_maintenance_window(
        dt.datetime(2027, 3, 28, 0, 59, tzinfo=tz),
        tz=tz,
        start=dt.time(1, 30),
        end=dt.time(2, 30),
        pre_window_margin_seconds=120.0,
    )

    # Explicit missing path fails closed
    with pytest.raises(ValueError, match="not found"):
        load_host_guard_config(path=tmp_path / "does-not-exist.toml")


def test_fault_harness_keeps_switches_out_of_production_code(tmp_path: Path) -> None:
    from fieldkit.fault_harness import FaultCase, audit_production_switches, run_fault_suite

    # 1. field-kit's own production package must have 0 fault/mutant switch violations
    assert audit_production_switches([ROOT / "python/fieldkit"]) == []

    # 2. A production file introducing fault/mutant/bypass parameters or fields is flagged
    bad_src = tmp_path / "src/pkg"
    bad_src.mkdir(parents=True)
    (bad_src / "verifier.py").write_text(
        "from dataclasses import dataclass\n\n"
        "@dataclass\n"
        "class VerifyOptions:\n"
        "    allow_alg_none: bool = False\n"
        "    drop_spend_cap: bool = False\n\n"
        "def check_request(payload: dict, *, fault_control: str | None = None) -> bool:\n"
        "    return True\n",
        encoding="utf-8",
    )
    violations = audit_production_switches([bad_src])
    assert len(violations) == 3
    joined = "\n".join(violations)
    assert "allow_alg_none" in joined
    assert "drop_spend_cap" in joined
    assert "fault_control" in joined

    # 3. CLI entrypoint `field-kit fault-audit` exits nonzero on violations and 0 on clean code
    bad_cli = subprocess.run(
        [sys.executable, "-m", "fieldkit.cli", "fault-audit", str(bad_src)],
        capture_output=True,
        text=True,
    )
    assert bad_cli.returncode != 0 and "fault_control" in bad_cli.stdout
    ok_cli = subprocess.run(
        [sys.executable, "-m", "fieldkit.cli", "fault-audit", str(ROOT / "python/fieldkit")],
        capture_output=True,
        text=True,
    )
    assert ok_cli.returncode == 0 and ok_cli.stdout.strip() == "PASS"

    # 4. Test-side FaultCase runner exercises an unmodified production verifier via test fixtures
    def prod_verify_cap(amount_cents: int) -> None:
        if amount_cents >= 50_000:
            raise ValueError("cap_exceeded")

    summary = run_fault_suite(
        [
            FaultCase(
                name="over_cap_fixture_rejected",
                run=lambda: prod_verify_cap(50_000),
                expect_exception=ValueError,
                expect_match="cap_exceeded",
            )
        ]
    )
    assert summary["passed"] == 1 and summary["failed"] == 0

    with pytest.raises(AssertionError, match="escaped"):
        run_fault_suite(
            [
                FaultCase(
                    name="uncaught_mutant",
                    run=lambda: prod_verify_cap(100),
                    expect_exception=ValueError,
                )
            ]
        )


def test_readme_template_kit_readme_and_changelog_hygiene(tmp_path: Path) -> None:
    from fieldkit.readme_lint import lint_project_readme

    template_path = ROOT / "templates/README.project.md"
    assert template_path.is_file(), "templates/README.project.md is missing"
    template_text = template_path.read_text(encoding="utf-8")

    # Rendered template with placeholders replaced must pass project README lint with 0 errors
    rendered = (
        template_text.replace("<repo-slug>", "example-service")
        .replace("<Fictional Company Name>", "Cotter & Key")
        .replace("<one-sentence fictional trade>", "fictional industrial parts distributor")
        .replace("<seed-id>", "example-seed-v1")
    )
    assert lint_project_readme(rendered) == []

    # Jargon, missing screenshot, or missing Limits section must each fail lint_project_readme
    for bad_snippet, expected_rule in [
        ("Standalone per ADR 010.", "internal_jargon"),
        ("Built for Client E scoping.", "internal_jargon"),
        ("Part of Project 7 console.", "internal_jargon"),
        ("Added in Slice 8.", "internal_jargon"),
    ]:
        errs = lint_project_readme(rendered + "\n" + bad_snippet + "\n")
        assert any(expected_rule in e for e in errs), f"Failed to flag {bad_snippet!r}: {errs}"

    no_limits = re.sub(r"(?ms)^## Limits\b.*", "", rendered)
    assert any("limits_section" in e for e in lint_project_readme(no_limits))
    no_shot = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", rendered)
    assert any("screenshot" in e for e in lint_project_readme(no_shot))

    # field-kit's own README.md must have zero internal "project N" / "Client A-E" / "ADR 010" jargon
    # and document maintainer-setup.sh + host-guard.local.toml + accurate recorded-method contract
    kit_readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert not re.search(r"(?i)\bprojects?\s+\d+\b", kit_readme), (
        "field-kit README.md still contains internal 'project N' numbering"
    )
    assert "maintainer-setup.sh" in kit_readme
    assert "host-guard.local.toml" in kit_readme
    assert "host-guard.example.toml" in kit_readme
    assert not re.search(r"recording schemas[^.]*fieldkit\.recorded_methods", kit_readme, re.S)
    assert "llm.chat.v1" in kit_readme
    assert "scoring methods" in kit_readme
    assert "hosted CI execution" not in kit_readme
    assert "never copied into a repository or CI" not in kit_readme

    adr_008 = (ROOT / "docs/adr/008-licensed-font-projections.md").read_text(encoding="utf-8")
    assert "No third-party font" not in adr_008
    assert "brotli 1.2.1" in adr_008
    assert "https://pypi.org/project/brotli/1.2.1/" in adr_008
    assert "1.2.0" not in adr_008

    adr_101 = (ROOT / "docs/adr/101-design-system.md").read_text(encoding="utf-8")
    assert "Status: proposed" not in adr_101
    assert "until the branches merge" not in adr_101
    assert "after the branches merge" not in adr_101

    deploy_readme = (ROOT / "templates/deploy/README.md").read_text(encoding="utf-8")
    assert "no active application or session-authority implementation" not in deploy_readme

    changelog = ROOT / "CHANGELOG.md"
    assert changelog.is_file(), "CHANGELOG.md is missing"
    changelog_text = changelog.read_text(encoding="utf-8")
    assert "maintainer-setup.sh" in changelog_text
    assert "host-guard.local.toml" in changelog_text
    assert "fix/template-hygiene" not in changelog_text
    assert "Added a SHA-pinned" not in changelog_text


def test_readme_lint_gate_codes_non_enumerating_and_external_policy(tmp_path: Path) -> None:
    from fieldkit.readme_lint import lint_project_readme

    lint_src = (ROOT / "python/fieldkit/readme_lint.py").read_text(encoding="utf-8")
    assert not re.search(r"G-\(\?:", lint_src), (
        "readme_lint.py must not enumerate internal gate names in a regex alternation"
    )
    assert r"\bG-[A-Z]{3,}\b" in lint_src

    template_text = (ROOT / "templates/README.project.md").read_text(encoding="utf-8")
    rendered = (
        template_text.replace("<repo-slug>", "example-service")
        .replace("<Fictional Company Name>", "Cotter & Key")
        .replace("<one-sentence fictional trade>", "fictional industrial parts distributor")
        .replace("<seed-id>", "example-seed-v1")
    )

    for gated in ("Approved at G-ALPHA.", "Cleared G-BRAVO."):
        errs = lint_project_readme(rendered + "\n" + gated + "\n")
        assert any("internal_jargon" in e for e in errs), f"Failed to flag {gated!r}: {errs}"

    for benign in ("G-force sensor", "G-20 dataset", "g-zip archive", "G-Suite export"):
        assert lint_project_readme(rendered + "\n" + benign + "\n") == [], (
            f"False positive on benign token {benign!r}"
        )

    policy = tmp_path / "extra-terms.txt"
    policy.write_text(
        "# owner-managed synthetic policy\nBlockedTokenQuasar\nBlocked Phrase Quasar\n",
        encoding="utf-8",
    )
    assert lint_project_readme(rendered, extra_terms=policy) == []

    policy_errs = lint_project_readme(rendered + "\nBlockedTokenQuasar\n", extra_terms=policy)
    assert any("internal_jargon" in e for e in policy_errs)
    assert all("BlockedTokenQuasar" not in e for e in policy_errs)

    wrapped_errs = lint_project_readme(
        rendered + "\nNotes for Blocked Phrase\nQuasar teams.\n", extra_terms=policy
    )
    assert any("internal_jargon" in e for e in wrapped_errs)
    assert all(token not in e for e in wrapped_errs for token in ("Blocked", "Phrase", "Quasar"))

    with pytest.raises(ValueError):
        lint_project_readme(rendered, extra_terms=tmp_path / "absent-policy.txt")

    empty_policy = tmp_path / "empty.txt"
    empty_policy.write_text("# comments only\n\n", encoding="utf-8")
    with pytest.raises(ValueError):
        lint_project_readme(rendered, extra_terms=empty_policy)

    clean_file = tmp_path / "README-clean.md"
    clean_file.write_text(rendered, encoding="utf-8")
    ok_cli = subprocess.run(
        [
            sys.executable,
            "-m",
            "fieldkit.cli",
            "readme-lint",
            str(clean_file),
            "--extra-terms",
            str(policy),
        ],
        capture_output=True,
        text=True,
    )
    assert ok_cli.returncode == 0 and ok_cli.stdout.strip() == "PASS"

    bad_file = tmp_path / "README-bad.md"
    bad_file.write_text(rendered + "\nBlockedTokenQuasar\n", encoding="utf-8")
    bad_cli = subprocess.run(
        [
            sys.executable,
            "-m",
            "fieldkit.cli",
            "readme-lint",
            str(bad_file),
            "--extra-terms",
            str(policy),
        ],
        capture_output=True,
        text=True,
    )
    assert bad_cli.returncode == 1
    assert "FAIL:" in bad_cli.stdout
    assert "BlockedTokenQuasar" not in bad_cli.stdout + bad_cli.stderr

    wrapped_file = tmp_path / "README-wrapped.md"
    wrapped_file.write_text(
        rendered + "\nNotes for Blocked Phrase\nQuasar teams.\n", encoding="utf-8"
    )
    wrapped_cli = subprocess.run(
        [
            sys.executable,
            "-m",
            "fieldkit.cli",
            "readme-lint",
            str(wrapped_file),
            "--extra-terms",
            str(policy),
        ],
        capture_output=True,
        text=True,
    )
    assert wrapped_cli.returncode == 1
    assert "FAIL:" in wrapped_cli.stdout
    for token in ("Blocked", "Phrase", "Quasar"):
        assert token not in wrapped_cli.stdout + wrapped_cli.stderr

    missing_cli = subprocess.run(
        [
            sys.executable,
            "-m",
            "fieldkit.cli",
            "readme-lint",
            str(clean_file),
            "--extra-terms",
            str(tmp_path / "absent-policy.txt"),
        ],
        capture_output=True,
        text=True,
    )
    assert missing_cli.returncode == 1
    assert missing_cli.stdout.strip() == "FAIL"
    assert "absent-policy.txt" not in missing_cli.stdout + missing_cli.stderr


def test_no_internal_programme_references_in_docs_or_code() -> None:
    targets = [
        *sorted((ROOT / "docs/adr").glob("*.md")),
        ROOT / "templates/deploy/README.md",
        ROOT / "python/fieldkit/session.py",
        ROOT / "packages/design/README.md",
        ROOT / "packages/design/src/marks.ts",
        ROOT / "packages/design/tokens/tokens.json",
        ROOT / "packages/design/src/tokens.ts",
        ROOT / "packages/design/tools/subset_fonts.py",
        ROOT / "packages/design/fonts/SOURCES.json",
        ROOT / "packages/design/test/fonts.test.ts",
        ROOT / "packages/design/test/hub-bar.test.ts",
        ROOT / "packages/design/test/tokens.test.ts",
    ]
    banned = [
        re.compile(r"(?i)\bprojects?\s+#?\d+\b"),
        re.compile(r"(?i)\bp\d{2}/"),
        re.compile(r"(?i)\bplatform(?:'s\s+pinned)?\s+ADR\b"),
        re.compile(r"(?i)\bADR\s+\d+\s*§"),
        re.compile(r"\bN-\d{2}\b"),
        re.compile(r"(?i)Engagement\s+[A-E]\b"),
        re.compile(r"(?i)\bClients?\s+[A-E]\b"),
        re.compile(r"(?i)\bplatform\s+operations\b"),
    ]
    hits: list[str] = []
    for path in targets:
        text = path.read_text(encoding="utf-8")
        rel = path.relative_to(ROOT).as_posix()
        for lineno, line in enumerate(text.splitlines(), 1):
            for pat in banned:
                if pat.search(line):
                    hits.append(f"{rel}:{lineno}: matched {pat.pattern}")
    adr_102 = (ROOT / "docs/adr/102-session-authority.md").read_text(encoding="utf-8")
    if re.search(r"\(ADR\s+\d+\)", adr_102):
        hits.append("docs/adr/102-session-authority.md: matched parenthetical ADR reference")
    assert hits == [], "Internal programme references remain:\n" + "\n".join(hits)


def test_package_manifests_declare_spdx_licenses() -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["project"].get("license") == "MIT"
    assert pyproject["project"].get("license-files") == ["LICENSE"]

    root_pkg = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    assert root_pkg.get("private") is True
    assert root_pkg.get("license") == "MIT"

    design_pkg = json.loads((ROOT / "packages/design/package.json").read_text(encoding="utf-8"))
    assert design_pkg.get("private") is True
    assert design_pkg.get("license") == "MIT AND OFL-1.1"
