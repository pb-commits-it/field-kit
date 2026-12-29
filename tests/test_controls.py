from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load_controls() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "github_controls", ROOT / "scripts/github_controls.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def command(
    script: str, *args: str, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / script), *args],
        capture_output=True,
        text=True,
        env=env,
    )


def _sample_sha_pinned_workflow() -> str:
    return json.dumps(
        {
            "permissions": {"contents": "read"},
            "on": {"push": {}},
            "jobs": {
                "check": {
                    "runs-on": "ubuntu-24.04",
                    "steps": [{"uses": "actions/checkout@" + "a" * 40}],
                }
            },
        }
    )


@pytest.mark.parametrize(
    "violation",
    [
        "ci-yml",
        "release-yaml",
        "nested-yml",
        "empty-file-in-workflows",
        "non-dir-workflows",
    ],
)
def test_workflow_policy_fails_nonzero(tmp_path: Path, violation: str) -> None:
    folder = tmp_path / ".github/workflows"
    if violation == "non-dir-workflows":
        folder.parent.mkdir(parents=True)
        folder.write_text("not a directory\n")
    else:
        folder.mkdir(parents=True)
        if violation == "ci-yml":
            (folder / "ci.yml").write_text(_sample_sha_pinned_workflow())
        elif violation == "release-yaml":
            (folder / "release.yaml").write_text(_sample_sha_pinned_workflow())
        elif violation == "nested-yml":
            nested = folder / "nested"
            nested.mkdir()
            (nested / "extra.yml").write_text(_sample_sha_pinned_workflow())
        elif violation == "empty-file-in-workflows":
            (folder / "notes.txt").write_text("")
    result = command("check_workflows.py", str(tmp_path))
    assert result.returncode != 0 and result.stdout.startswith("FAIL:") and "Fix:" in result.stdout
    assert "permanently disabled" in result.stdout


def test_no_hosted_workflows_or_ci_templates_shipped(tmp_path: Path) -> None:
    workflows_dir = ROOT / ".github/workflows"
    assert not list(workflows_dir.glob("*.y*ml")) if workflows_dir.exists() else True
    assert not (ROOT / "templates/ci").exists()
    assert not (ROOT / "scripts/ci_history.py").exists()
    root_result = command("check_workflows.py", str(ROOT))
    assert root_result.returncode == 0 and root_result.stdout.strip() == "PASS"

    absent_repo = tmp_path / "absent"
    absent_repo.mkdir()
    absent_result = command("check_workflows.py", str(absent_repo))
    assert absent_result.returncode == 0 and absent_result.stdout.strip() == "PASS"

    empty_dir_repo = tmp_path / "empty-dir"
    (empty_dir_repo / ".github/workflows").mkdir(parents=True)
    empty_result = command("check_workflows.py", str(empty_dir_repo))
    assert empty_result.returncode == 0 and empty_result.stdout.strip() == "PASS"


@pytest.fixture
def mock_api(tmp_path: Path) -> tuple[dict[str, str], Path]:
    home = tmp_path / "home"
    policies = home / ".config/field-deployment"
    policies.mkdir(parents=True)
    (policies / "review-policy.json").write_text(
        json.dumps({"reviewer_family": "family-b", "reviewer_model": "model-x"})
    )
    executable = tmp_path / "gh"
    executable.write_text("""#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
args=sys.argv[1:]
folder=Path(os.environ['MOCK_API_DIRECTORY'])
with (folder/'calls.jsonl').open('a') as stream: stream.write(json.dumps(args)+'\\n')
scenario=os.environ.get('MOCK_SCENARIO','pass')
if args[:2]==['auth','switch']: sys.exit(0)
if args==['api','user']:
 print(json.dumps({'login':'wrong' if scenario=='wrong-account' else 'pb-commits-it'})); sys.exit(0)
if '/pulls/' in args[-1]:
 print(json.dumps({'state':'open','head':{'sha':'b'*40 if scenario=='stale' else 'a'*40},'base':{'repo':{'full_name':'pb-commits-it/example'}}})); sys.exit(0)
if '--method' in args:
 body=json.load(sys.stdin)
 if '/statuses/' in ' '.join(args):
  (folder/'status.json').write_text(json.dumps(body)); print(json.dumps(body)); sys.exit(0)
 counter=folder/'counter'
 number=int(counter.read_text())+1 if counter.exists() else 1
 counter.write_text(str(number))
 (folder/f'rule-{number}.json').write_text(json.dumps(body))
 print(json.dumps({'id':number})); sys.exit(0)
endpoint=args[-1]
if '?per_page=' in endpoint: print('[]'); sys.exit(0)
number=endpoint.rsplit('/',1)[-1]
body=json.loads((folder/f'rule-{number}.json').read_text())
if scenario=='readback-mismatch': body['enforcement']='disabled'
for rule in body['rules']:
 if scenario=='server-defaults' and 'parameters' in rule: rule['parameters']['server_default']=True
 if scenario=='merge-method-mismatch' and rule['type']=='pull_request': rule['parameters']['allowed_merge_methods']=['merge','squash']
if scenario=='bypass-added': body['bypass_actors']=[{'actor_id':1,'actor_type':'Integration','bypass_mode':'always'}]
if scenario=='extra-rule': body['rules'].append({'type':'update'})
print(json.dumps(body))
""")
    executable.chmod(0o755)
    review = tmp_path / "review.json"
    review.write_text(
        json.dumps(
            {
                "schema": "field.review.v1",
                "reviewed_sha": "a" * 40,
                "builder_family": "family-a",
                "reviewer_family": "family-b",
                "reviewer_model": "model-x",
                "verdict": "PASS",
            }
        )
    )
    return {
        "PATH": str(tmp_path) + os.pathsep + os.environ["PATH"],
        "MOCK_API_DIRECTORY": str(tmp_path),
        "HOME": str(home),
    }, review


def test_review_status_mock_posts_exact_head(mock_api: tuple[dict[str, str], Path]) -> None:
    env, review = mock_api
    result = command(
        "github_controls.py", "review", "pb-commits-it/example", "7", str(review), env=env
    )
    assert result.returncode == 0
    calls = (review.parent / "calls.jsonl").read_text()
    assert '"--user", "pb-commits-it"' in calls
    assert "/statuses/" + "a" * 40 in calls
    status = json.loads((review.parent / "status.json").read_text())
    assert status["context"] == "review/independent"
    assert status["description"] == "Independent review PASS on aaaaaaa"


@pytest.mark.parametrize(
    "failure",
    ["stale", "wrong-account", "same-family", "changes-requested", "wrong-repository", "malformed"],
)
def test_review_status_failure_exits_nonzero(
    mock_api: tuple[dict[str, str], Path], failure: str
) -> None:
    env, review = mock_api
    data = json.loads(review.read_text())
    if failure == "same-family":
        data["reviewer_family"] = "family-a"
    elif failure == "changes-requested":
        data["verdict"] = "CHANGES_REQUESTED"
    elif failure == "malformed":
        data = {"verdict": "PASS"}
    review.write_text(json.dumps(data))
    repo = "other/example" if failure == "wrong-repository" else "pb-commits-it/example"
    result = command(
        "github_controls.py", "review", repo, "7", str(review), env=env | {"MOCK_SCENARIO": failure}
    )
    assert result.returncode != 0 and result.stdout.strip() == "FAIL"


def test_rulesets_mock_applies_and_reads_back(mock_api: tuple[dict[str, str], Path]) -> None:
    env, review = mock_api
    assert (
        command("github_controls.py", "rulesets", "pb-commits-it/example", env=env).returncode == 0
    )
    for number in [1, 2]:
        rule = json.loads((review.parent / f"rule-{number}.json").read_text())
        assert rule["bypass_actors"] == [] and rule["enforcement"] == "active"
    assert (
        command(
            "github_controls.py",
            "rulesets",
            "pb-commits-it/example",
            env=env | {"MOCK_SCENARIO": "readback-mismatch"},
        ).returncode
        != 0
    )


def test_main_requires_pr_strict_checks_and_release_tags_are_locked() -> None:
    main = json.loads((ROOT / "templates/rulesets/main.json").read_text())
    types = {rule["type"]: rule for rule in main["rules"]}
    assert types["pull_request"]["parameters"]["allowed_merge_methods"] == ["merge"]
    assert "pull_request" in types and "non_fast_forward" in types and "deletion" in types
    checks = types["required_status_checks"]["parameters"]
    assert checks["strict_required_status_checks_policy"]
    assert not checks["do_not_enforce_on_create"]
    assert {c["context"] for c in checks["required_status_checks"]} == {"review/independent"}
    assert all(c.get("integration_id") != 15368 for c in checks["required_status_checks"])
    assert all("integration_id" not in c for c in checks["required_status_checks"])
    tags = json.loads((ROOT / "templates/rulesets/release-tags.json").read_text())
    assert {"creation", "update", "deletion"} <= {r["type"] for r in tags["rules"]}


def test_runtime_mismatch_is_nonzero(tmp_path: Path) -> None:
    pin = json.loads((ROOT / "toolchain/runtime.json").read_text())
    pin["sqlite"] = "0.0.0"
    path = tmp_path / "wrong-runtime.json"
    path.write_text(json.dumps(pin))
    result = command("check_runtime.py", "--pin", str(path))
    assert result.returncode != 0 and result.stdout.startswith("FAIL:") and "Fix:" in result.stdout


def test_other_check_entrypoints_fail_nonzero(tmp_path: Path) -> None:
    planted = tmp_path / ".github/workflows/ci.yml"
    planted.parent.mkdir(parents=True)
    planted.write_text(_sample_sha_pinned_workflow())
    assert command("check_workflows.py", str(tmp_path)).returncode != 0
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "fieldkit.cli",
            "name-check",
            "--denylist",
            str(tmp_path / "absent"),
        ],
        input="example",
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0 and result.stdout.strip() == "FAIL"
    assert (
        subprocess.run(
            [str(ROOT / "scripts/setup.sh"), "invalid-profile"], capture_output=True
        ).returncode
        != 0
    )
    assert (
        subprocess.run(
            [str(ROOT / "scripts/post-review-status.sh"), "pb-commits-it/example", "1", "absent"],
            env={"PATH": os.environ["PATH"], "GITHUB_ACTIONS": "true"},
            capture_output=True,
        ).returncode
        != 0
    )
    assert command("github_controls.py", "rulesets", "other/example").returncode != 0


@pytest.mark.parametrize("profile", ["python", "web-static", "fullstack"])
def test_scaffold_selects_only_relevant_locks(tmp_path: Path, profile: str) -> None:
    (tmp_path / ".git").mkdir()
    names = (["pyproject.toml", "uv.lock"] if profile != "web-static" else []) + (
        ["package.json", "package-lock.json"] if profile != "python" else []
    )
    for name in names:
        (tmp_path / name).write_text("{}\n")
    result = command("scaffold_ci.py", profile, str(tmp_path))
    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / "uv.lock").exists() == (profile != "web-static")
    assert (tmp_path / "package-lock.json").exists() == (profile != "python")
    assert not (tmp_path / ".github/workflows").exists()
    assert not (tmp_path / "scripts/ci_history.py").exists()
    assert (tmp_path / "scripts/check_workflows.py").is_file()
    assert (tmp_path / "scripts/guardrails.py").is_file()
    assert (tmp_path / "scripts/maintainer-setup.sh").is_file()

    original_checker = (tmp_path / "scripts/check_workflows.py").read_bytes()
    (tmp_path / "scripts/check_workflows.py").write_text("modified content\n")
    assert command("scaffold_ci.py", profile, str(tmp_path)).returncode != 0
    (tmp_path / "scripts/check_workflows.py").write_bytes(original_checker)

    planted = tmp_path / ".github/workflows/ci.yml"
    planted.parent.mkdir(parents=True)
    planted.write_text(_sample_sha_pinned_workflow())
    planted_res = command("scaffold_ci.py", profile, str(tmp_path))
    assert planted_res.returncode != 0
    assert planted_res.stdout.startswith("FAIL:") and "Fix:" in planted_res.stdout
    assert "hosted GitHub Actions workflow" in planted_res.stdout

    planted.unlink()
    readme_in_workflows = tmp_path / ".github/workflows/README.md"
    readme_in_workflows.write_text("not a workflow\n")
    non_yaml_res = command("scaffold_ci.py", profile, str(tmp_path))
    assert non_yaml_res.returncode != 0
    assert non_yaml_res.stdout.startswith("FAIL:") and "Fix:" in non_yaml_res.stdout
    assert "hosted GitHub Actions workflow" in non_yaml_res.stdout


def test_workflow_policy_rejects_missing_and_non_directory_root(tmp_path: Path) -> None:
    missing = tmp_path / "missing-repo"
    missing_res = command("check_workflows.py", str(missing))
    assert missing_res.returncode != 0
    assert missing_res.stdout.startswith("FAIL:") and "Fix:" in missing_res.stdout
    assert "not a directory" in missing_res.stdout

    regular_file = tmp_path / "not-a-directory.txt"
    regular_file.write_text("hello\n")
    file_res = command("check_workflows.py", str(regular_file))
    assert file_res.returncode != 0
    assert file_res.stdout.startswith("FAIL:") and "Fix:" in file_res.stdout
    assert "not a directory" in file_res.stdout


def test_workflow_policy_and_scaffold_fail_closed_on_unreadable_workflows_dir(
    tmp_path: Path,
) -> None:
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("root user bypasses chmod 000 permission checks")
    (tmp_path / ".git").mkdir()
    (tmp_path / "pyproject.toml").write_text("{}\n")
    (tmp_path / "uv.lock").write_text("{}\n")
    workflows = tmp_path / ".github/workflows"
    workflows.mkdir(parents=True)
    (workflows / "ci.yml").write_text(_sample_sha_pinned_workflow())
    workflows.chmod(0o000)
    try:
        check_res = command("check_workflows.py", str(tmp_path))
        assert check_res.returncode != 0
        assert check_res.stdout.startswith("FAIL:") and "Fix:" in check_res.stdout

        scaffold_res = command("scaffold_ci.py", "python", str(tmp_path))
        assert scaffold_res.returncode != 0
        assert scaffold_res.stdout.startswith("FAIL:") and "Fix:" in scaffold_res.stdout
    finally:
        workflows.chmod(0o755)


@pytest.mark.parametrize(
    "kind", ["workflow-file", "nested-dir-symlink", "workflows-dir", "github-dir"]
)
def test_workflow_policy_rejects_symlink_paths(tmp_path: Path, kind: str) -> None:
    if kind == "workflow-file":
        folder = tmp_path / ".github/workflows"
        folder.mkdir(parents=True)
        target = tmp_path / "workflow.json"
        target.write_text(_sample_sha_pinned_workflow())
        (folder / "ci.yml").symlink_to(target)
    elif kind == "nested-dir-symlink":
        folder = tmp_path / ".github/workflows"
        folder.mkdir(parents=True)
        actual = tmp_path / "actual-subdir"
        actual.mkdir()
        (folder / "linked-subdir").symlink_to(actual, target_is_directory=True)
    elif kind == "workflows-dir":
        (tmp_path / ".github").mkdir()
        actual = tmp_path / "actual-workflows"
        actual.mkdir()
        (tmp_path / ".github/workflows").symlink_to(actual, target_is_directory=True)
    else:
        actual = tmp_path / "actual-github"
        (actual / "workflows").mkdir(parents=True)
        (tmp_path / ".github").symlink_to(actual, target_is_directory=True)
    result = command("check_workflows.py", str(tmp_path))
    assert result.returncode != 0 and result.stdout.startswith("FAIL:") and "Fix:" in result.stdout


@pytest.mark.parametrize(
    "scenario,passes",
    [
        ("server-defaults", True),
        ("merge-method-mismatch", False),
        ("bypass-added", False),
        ("extra-rule", False),
    ],
)
def test_ruleset_readback_accepts_defaults_but_not_policy_drift(mock_api, scenario, passes):
    env, _ = mock_api
    result = command(
        "github_controls.py",
        "rulesets",
        "pb-commits-it/example",
        env=env | {"MOCK_SCENARIO": scenario},
    )
    assert (result.returncode == 0) == passes


def test_workflow_policy_accepts_an_alias_above_repository_root(tmp_path: Path) -> None:
    actual = tmp_path / "actual"
    repo = actual / "repo"
    repo.mkdir(parents=True)
    alias = tmp_path / "ancestor"
    alias.symlink_to(actual, target_is_directory=True)
    assert command("check_workflows.py", str(alias / "repo")).returncode == 0
    folder = repo / ".github/workflows"
    folder.mkdir(parents=True)
    (folder / "ci.yml").write_text(_sample_sha_pinned_workflow())
    assert command("check_workflows.py", str(alias / "repo")).returncode != 0


@pytest.mark.parametrize(
    "failure", ["missing", "empty", "wrong-model", "wrong-family", "same-builder", "duplicate-key"]
)
def test_review_policy_is_local_and_fails_before_api_calls(mock_api, failure):
    env, review = mock_api
    policy = Path(env["HOME"]) / ".config/field-deployment/review-policy.json"
    if failure == "missing":
        policy.rename(policy.with_suffix(".saved"))
    elif failure == "empty":
        policy.write_text("{}")
    elif failure == "same-builder":
        document = json.loads(review.read_text())
        document["builder_family"] = "family-b"
        review.write_text(json.dumps(document))
    elif failure == "duplicate-key":
        policy.write_text(
            '{"reviewer_family":"family-b","reviewer_model":"model-x","reviewer_model":"model-x"}'
        )
    else:
        document = json.loads(policy.read_text())
        document["reviewer_model" if failure == "wrong-model" else "reviewer_family"] = (
            "synthetic-other"
        )
        policy.write_text(json.dumps(document))
    result = command(
        "github_controls.py", "review", "pb-commits-it/example", "7", str(review), env=env
    )
    assert result.returncode != 0 and result.stdout.strip() == "FAIL"
    assert not (review.parent / "calls.jsonl").exists()


def _write_v2_policy(env: dict[str, str], reviewers: list[dict[str, object]]) -> Path:
    policy = Path(env["HOME"]) / ".config/field-deployment/review-policy.json"
    policy.write_text(json.dumps({"version": 2, "reviewers": reviewers}))
    return policy


def test_review_policy_v2_distinct_family_passes(mock_api: tuple[dict[str, str], Path]) -> None:
    env, review = mock_api
    _write_v2_policy(
        env,
        [
            {"family": "family-b", "model": "model-x"},
            {"family": "family-c", "model": "model-y"},
            {"family": "family-c", "model": "model-z"},
        ],
    )
    for builder_family, reviewer_family, reviewer_model in [
        ("family-a", "family-b", "model-x"),
        ("family-b", "family-c", "model-y"),
        ("family-b", "family-c", "model-z"),
        ("family-c", "family-b", "model-x"),
    ]:
        for name in ["calls.jsonl", "status.json"]:
            (review.parent / name).unlink(missing_ok=True)
        review.write_text(
            json.dumps(
                {
                    "schema": "field.review.v1",
                    "reviewed_sha": "a" * 40,
                    "builder_family": builder_family,
                    "reviewer_family": reviewer_family,
                    "reviewer_model": reviewer_model,
                    "verdict": "PASS",
                }
            )
        )
        result = command(
            "github_controls.py", "review", "pb-commits-it/example", "7", str(review), env=env
        )
        assert result.returncode == 0 and result.stdout.strip() == "PASS"
        status = json.loads((review.parent / "status.json").read_text())
        assert status["context"] == "review/independent"
        assert status["state"] == "success"


@pytest.mark.parametrize(
    "builder_family",
    ["family-b", "FAMILY-B", " family-b ", "family-b\u200b", "f\u0430mily-b"],
)
def test_review_policy_v2_same_family_fails(
    mock_api: tuple[dict[str, str], Path],
    monkeypatch: pytest.MonkeyPatch,
    builder_family: str,
) -> None:
    env, review = mock_api
    policy_path = _write_v2_policy(
        env,
        [
            {"family": "family-b", "model": "model-x"},
            {"family": "family-c", "model": "model-y"},
        ],
    )
    controls = load_controls()
    monkeypatch.setenv("HOME", env["HOME"])
    assert controls.review_policy() == frozenset({("family-b", "model-x"), ("family-c", "model-y")})
    assert policy_path.exists()
    document = json.loads(review.read_text())
    document["builder_family"] = builder_family
    document["reviewer_family"] = "family-b"
    document["reviewer_model"] = "model-x"
    review.write_text(json.dumps(document))
    with pytest.raises(ValueError, match="^review does not meet local policy$"):
        controls.review_status("pb-commits-it/example", 7, review)
    result = command(
        "github_controls.py", "review", "pb-commits-it/example", "7", str(review), env=env
    )
    assert result.returncode != 0 and result.stdout.strip() == "FAIL"
    assert not (review.parent / "calls.jsonl").exists()


@pytest.mark.parametrize(
    "reviewer_family,reviewer_model",
    [
        ("family-b", "model-unlisted"),
        ("family-b", "model-y"),
        ("family-d", "model-x"),
        ("FAMILY-B", "model-x"),
    ],
)
def test_review_policy_v2_unlisted_model_fails(
    mock_api: tuple[dict[str, str], Path],
    monkeypatch: pytest.MonkeyPatch,
    reviewer_family: str,
    reviewer_model: str,
) -> None:
    env, review = mock_api
    _write_v2_policy(
        env,
        [
            {"family": "family-b", "model": "model-x"},
            {"family": "family-c", "model": "model-y"},
        ],
    )
    controls = load_controls()
    monkeypatch.setenv("HOME", env["HOME"])
    assert controls.review_policy() == frozenset({("family-b", "model-x"), ("family-c", "model-y")})
    document = json.loads(review.read_text())
    document["builder_family"] = "family-a"
    document["reviewer_family"] = reviewer_family
    document["reviewer_model"] = reviewer_model
    review.write_text(json.dumps(document))
    with pytest.raises(ValueError, match="^review does not meet local policy$"):
        controls.review_status("pb-commits-it/example", 7, review)
    result = command(
        "github_controls.py", "review", "pb-commits-it/example", "7", str(review), env=env
    )
    assert result.returncode != 0 and result.stdout.strip() == "FAIL"
    assert not (review.parent / "calls.jsonl").exists()


@pytest.mark.parametrize(
    "raw_policy",
    [
        '{"version":2,"reviewers":[]}',
        '{"version":2,"reviewers":[{"family":"family-b","model":"model-x"}],"extra":1}',
        '{"version":2,"reviewers":[{"family":"family-b","model":"model-x","extra":1}]}',
        '{"version":2,"reviewers":[{"family":"family-b"}]}',
        '{"version":2,"reviewers":[{"family":"family-b","model":"model-x"},{"family":"family-b","model":"model-x"}]}',
        '{"version":2,"reviewers":[{"family":"family-b","model":"model-x"},{"family":"FAMILY-B","model":"model-x"}]}',
        '{"version":2,"reviewers":[{"family":"family-b","model":"model-x"},{"family":"FAMILY-B","model":"model-y"}]}',
        '{"version":2,"reviewers":[{"family":"family-b","family":"family-c","model":"model-x"}]}',
        '{"version":2,"version":2,"reviewers":[{"family":"family-b","model":"model-x"}]}',
        '{"version":1,"reviewers":[{"family":"family-b","model":"model-x"}]}',
        '{"version":3,"reviewers":[{"family":"family-b","model":"model-x"}]}',
        '{"version":true,"reviewers":[{"family":"family-b","model":"model-x"}]}',
        '{"version":2.0,"reviewers":[{"family":"family-b","model":"model-x"}]}',
        '{"version":"2","reviewers":[{"family":"family-b","model":"model-x"}]}',
        '{"version":2,"reviewers":[{"family":"family-b","model":"model-x"}],"reviewer_family":"family-b","reviewer_model":"model-x"}',
        '{"version":2,"reviewers":[{"family":"   ","model":"model-x"}]}',
        '{"version":2,"reviewers":[{"family":"family-b","model":" model-x"}]}',
        '{"version":2,"reviewers":[{"family":"family-b","model":"model-x\\n"}]}',
        '{"version":2,"reviewers":[{"family":"family-b\\u200b","model":"model-x"}]}',
        '{"version":2,"reviewers":[{"family":"f\\u0430mily-b","model":"model-x"}]}',
        '{"version":2,"reviewers":{"family":"family-b","model":"model-x"}}',
    ],
)
def test_review_policy_v2_malformed_fails_closed(
    mock_api: tuple[dict[str, str], Path], raw_policy: str
) -> None:
    env, review = mock_api
    controls = load_controls()
    policy_path = _write_v2_policy(env, [{"family": "family-b", "model": "model-x"}])
    baseline = command(
        "github_controls.py", "review", "pb-commits-it/example", "7", str(review), env=env
    )
    assert baseline.returncode == 0 and baseline.stdout.strip() == "PASS"
    for name in ["calls.jsonl", "status.json"]:
        (review.parent / name).unlink(missing_ok=True)
    policy_path.write_text(raw_policy)
    with pytest.raises(ValueError, match="^invalid local review policy$"):
        controls.review_policy(policy_path)
    result = command(
        "github_controls.py", "review", "pb-commits-it/example", "7", str(review), env=env
    )
    assert result.returncode != 0 and result.stdout.strip() == "FAIL"
    assert not (review.parent / "calls.jsonl").exists()


@pytest.mark.parametrize(
    "pr_arg,raw_review",
    [
        (
            "7",
            '{"schema":"field.review.v1","reviewed_sha":"'
            + "a" * 40
            + '","builder_family":"family-b","builder_family":"family-a","reviewer_family":"family-b","reviewer_model":"model-x","verdict":"PASS"}',
        ),
        (
            "7",
            '["schema","reviewed_sha","builder_family","reviewer_family","reviewer_model","verdict"]',
        ),
        (
            "07",
            None,
        ),
    ],
)
def test_review_document_and_pr_argument_fail_closed(
    mock_api: tuple[dict[str, str], Path], pr_arg: str, raw_review: str | None
) -> None:
    env, review = mock_api
    _write_v2_policy(env, [{"family": "family-b", "model": "model-x"}])
    baseline = command(
        "github_controls.py", "review", "pb-commits-it/example", "7", str(review), env=env
    )
    assert baseline.returncode == 0 and baseline.stdout.strip() == "PASS"
    for name in ["calls.jsonl", "status.json"]:
        (review.parent / name).unlink(missing_ok=True)
    if raw_review is not None:
        review.write_text(raw_review)
    result = command(
        "github_controls.py", "review", "pb-commits-it/example", pr_arg, str(review), env=env
    )
    assert result.returncode != 0 and result.stdout.strip() == "FAIL"
    assert not (review.parent / "calls.jsonl").exists()
