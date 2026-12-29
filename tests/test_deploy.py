from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "templates/deploy/nginx_scratch.py"


@pytest.fixture
def fixture(tmp_path: Path) -> tuple[Path, Path, Path]:
    source = tmp_path / "live-fixture"
    (source / "conf.d").mkdir(parents=True)
    (source / "sites-available").mkdir()
    (source / "sites-enabled").mkdir()
    (source / "nginx.conf").write_text(
        f"pid {source}/nginx.pid;\nevents {{ }}\nhttp {{ include {source}/conf.d/*.conf; include {source}/sites-enabled/*; }}\n"
    )
    (source / "conf.d/default.conf").write_text(
        "server { listen 80 default_server; server_name example.invalid; location /existing-app/ { return 200; } }\n"
    )
    (source / "sites-available/extra.conf").write_text(
        "server { listen 80; server_name extra.example.invalid; }\n"
    )
    (source / "sites-enabled/extra.conf").symlink_to(source / "sites-available/extra.conf")
    candidate = tmp_path / "candidate.conf"
    candidate.write_text("server { listen 80; server_name field.example.invalid; }\n")
    binary = tmp_path / "nginx-fixture"
    binary.write_text("""#!/usr/bin/env python3
import json,sys
from pathlib import Path
arguments=sys.argv[1:]
if arguments==['-h']:
 print('nginx version: fixture 1.24\\n  -e filename  error log')
 sys.exit(0)
config=Path(arguments[arguments.index('-c')+1])
root=config.parent
assert '-p' not in arguments and '-e' in arguments
assert '-t' in arguments and config.parent==root
assert (root/'field-candidate.conf').is_file()
assert 'field-candidate.conf' in config.read_text() or 'field.drbee.me.conf' in config.read_text()
(root/'fixture-command.json').write_text(json.dumps(arguments))
""")
    binary.chmod(0o755)
    return source, candidate, binary


def invoke(
    source: Path, candidate: Path, scratch: Path, binary: Path
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--source",
            str(source),
            "--candidate",
            str(candidate),
            "--scratch",
            str(scratch),
            "--nginx",
            str(binary),
        ],
        capture_output=True,
        text=True,
    )


def test_scratch_fixture_is_separate_and_preserves_live_files(
    fixture: tuple[Path, Path, Path], tmp_path: Path
) -> None:
    source, candidate, binary = fixture
    before = {
        p.relative_to(source).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in source.rglob("*")
        if p.is_file()
    }
    scratch = tmp_path / "scratch"
    result = invoke(source, candidate, scratch, binary)
    assert result.returncode == 0 and result.stdout.strip() == "PASS"
    after = {
        p.relative_to(source).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in source.rglob("*")
        if p.is_file()
    }
    assert before == after
    config = (scratch / "nginx.conf").read_text()
    assert str(source) not in config
    assert str(scratch / "conf.d/default.conf") in config
    assert str(scratch / "sites-available/extra.conf") in config
    assert "/existing-app/" in (scratch / "conf.d/default.conf").read_text()
    assert (scratch / "fixture-command.json").exists()


@pytest.mark.parametrize(
    "failure", ["nginx-rejects", "missing-include", "cycle", "existing-scratch", "unrendered"]
)
def test_scratch_failure_exits_nonzero(
    fixture: tuple[Path, Path, Path], tmp_path: Path, failure: str
) -> None:
    source, candidate, binary = fixture
    scratch = tmp_path / "scratch"
    if failure == "nginx-rejects":
        binary.write_text("#!/bin/sh\nexit 1\n")
    elif failure == "missing-include":
        (source / "nginx.conf").write_text("events {} http { include absent.conf; }\n")
    elif failure == "cycle":
        (source / "conf.d/default.conf").write_text("include nginx.conf;\n")
    elif failure == "existing-scratch":
        scratch.mkdir()
    elif failure == "unrendered":
        candidate.write_text("server { listen @PORT@; }\n")
    result = invoke(source, candidate, scratch, binary)
    assert result.returncode != 0 and result.stdout.strip() == "FAIL"


def test_deployment_templates_encode_five_owners_and_static_routes() -> None:
    config = (ROOT / "templates/deploy/field-tls.conf").read_text()
    for prefix in ["support", "claims", "plant", "bank", "scoping"]:
        assert f"location = /{prefix}/" in config
    for slug in [
        "durable-approval-gate",
        "pii-masking-proxy",
        "permissioned-retrieval",
        "mcp-erp-bridge",
        "agent-delegation-broker",
    ]:
        assert f"/run/field/{slug}/app.sock" in config
    assert "default_server" not in config and "map_hash_bucket_size" not in config
    unit = (ROOT / "templates/deploy/field-owner.service.in").read_text()
    for rule in [
        "PrivateNetwork=yes",
        "RestrictAddressFamilies=AF_UNIX",
        "ProtectSystem=strict",
        "Slice=field.slice",
        "MemorySwapMax=0",
        "Group=field-@SLUG@",
    ]:
        assert rule in unit


def test_scratch_preserves_modules_order_and_replaces_existing_vhost(fixture, tmp_path):
    source, candidate, binary = fixture
    (source / "modules-enabled").mkdir()
    (source / "modules-enabled/example.conf").write_text("load_module modules/ngx_example.so;\n")
    config = source / "nginx.conf"
    config.write_text("include modules-enabled/*.conf;\n" + config.read_text())
    (source / "conf.d/00-http-tuning.conf").write_text("map_hash_bucket_size 128;\n")
    original = source / "conf.d/field.drbee.me.conf"
    original.write_text("server { server_name old.example.invalid; }\n")
    scratch = tmp_path / "updated-scratch"
    assert invoke(source, candidate, scratch, binary).returncode == 0
    rendered = (scratch / "nginx.conf").read_text()
    assert (
        rendered.index("00-http-tuning.conf")
        < rendered.index("default.conf")
        < rendered.index("field.drbee.me.conf")
    )
    assert "field-candidate.conf" not in rendered
    assert (scratch / "conf.d/field.drbee.me.conf").read_text() == candidate.read_text()
    assert "old.example.invalid" in original.read_text()
    assert (
        scratch / "modules-enabled/example.conf"
    ).read_text() == "load_module modules/ngx_example.so;\n"


def test_nginx_without_e_flag_fixture_uses_supported_options(fixture, tmp_path):
    source, candidate, binary = fixture
    binary.write_text(
        binary.read_text()
        .replace(
            "print('nginx version: fixture 1.24\\n  -e filename  error log')",
            "print('nginx version: fixture legacy')",
        )
        .replace("'-e' in arguments", "'-e' not in arguments")
    )
    assert invoke(source, candidate, tmp_path / "scratch-legacy", binary).returncode == 0


def test_nginx_existing_field_include_can_use_os_ancestor_alias(fixture, tmp_path):
    source, candidate, binary = fixture
    alias = tmp_path / "ancestor"
    alias.symlink_to(tmp_path, target_is_directory=True)
    original = source / "conf.d/field.drbee.me.conf"
    original.write_text("server { server_name old.example.invalid; }\n")
    config = source / "nginx.conf"
    config.write_text(config.read_text().replace(str(source), str(alias / source.name)))
    scratch = tmp_path / "alias-scratch"
    assert invoke(alias / source.name, candidate, scratch, binary).returncode == 0
    assert (scratch / "conf.d/field.drbee.me.conf").read_text() == candidate.read_text()
    assert "field-candidate.conf" not in (scratch / "nginx.conf").read_text()


def test_deploy_docs_and_fixtures_neutral() -> None:
    co_tenant = "arc" + "ade"
    legacy_ver = "1." + "18"
    for rel in ("templates/deploy/README.md", "tests/test_deploy.py"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert co_tenant not in text.lower(), f"{rel} still mentions co-tenant route"
        assert legacy_ver not in text, f"{rel} still discloses specific legacy nginx version"
