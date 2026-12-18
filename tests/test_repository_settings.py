from __future__ import annotations

import importlib.util
import json
import os
from copy import deepcopy
from pathlib import Path

import pytest
from fake_github import FakeGitHub

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def controls():
    spec = importlib.util.spec_from_file_location(
        "github_controls", ROOT / "scripts/github_controls.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    "failure",
    [
        None,
        "private",
        "wrong-repo",
        "merge",
        "squash",
        "rebase",
        "wiki",
        "projects",
        "scanning",
        "protection",
        "token",
        "approve",
        "outside",
        "unsupported",
    ],
)
def test_settings_apply_exact_documented_fields_read_back_and_stop(
    controls, monkeypatch, tmp_path, failure
):
    calls = []
    stored = {}
    repo = "pb-commits-it/example"
    endpoint = f"repos/{repo}"
    expected = {
        endpoint: {
            "allow_merge_commit": True,
            "allow_squash_merge": False,
            "allow_rebase_merge": False,
            "has_wiki": False,
            "has_projects": False,
            "security_and_analysis": {
                "secret_scanning": {"status": "enabled"},
                "secret_scanning_push_protection": {"status": "enabled"},
            },
        },
        endpoint + "/actions/permissions/workflow": {
            "default_workflow_permissions": "read",
            "can_approve_pull_request_reviews": False,
        },
        endpoint + "/actions/permissions/fork-pr-contributor-approval": {
            "approval_policy": "all_external_contributors"
        },
    }

    def gh(*args, body=None):
        calls.append(args)
        if args == ("auth", "switch", "--hostname", "github.com", "--user", "pb-commits-it"):
            return None
        if args == ("api", "user"):
            return {"login": "pb-commits-it"}
        if "--method" in args:
            assert args[2] == ("PATCH" if args[3] == endpoint else "PUT")
            assert body == expected[args[3]]
            if failure == "unsupported" and args[3].endswith("fork-pr-contributor-approval"):
                raise ValueError("API operation failed")
            stored[args[3]] = deepcopy(body)
            return None
        target = args[1]
        if target not in stored:
            return {
                "private": failure == "private",
                "full_name": "wrong" if failure == "wrong-repo" else repo,
            }
        result = deepcopy(stored[target])
        fields = {
            "merge": "allow_merge_commit",
            "squash": "allow_squash_merge",
            "rebase": "allow_rebase_merge",
            "wiki": "has_wiki",
            "projects": "has_projects",
        }
        if failure in fields and target == endpoint:
            result[fields[failure]] = not result[fields[failure]]
        if failure in {"scanning", "protection"} and target == endpoint:
            field = (
                "secret_scanning" if failure == "scanning" else "secret_scanning_push_protection"
            )
            result["security_and_analysis"][field]["status"] = "disabled"
        if target.endswith("/workflow"):
            if failure == "token":
                result["default_workflow_permissions"] = "write"
            if failure == "approve":
                result["can_approve_pull_request_reviews"] = True
        if failure == "outside" and target.endswith("fork-pr-contributor-approval"):
            result["approval_policy"] = "first_time_contributors"
        return result

    monkeypatch.setattr(controls, "gh", gh)
    if failure:
        with pytest.raises(ValueError):
            controls.apply_settings(repo, tmp_path)
        # Each operation is attempted once; a mismatch or API failure never retries.
        targets = [c[3] for c in calls if "--method" in c]
        assert len(targets) == len(set(targets))
        if failure in {"private", "wrong-repo"}:
            assert targets == []
    else:
        controls.apply_settings(repo, tmp_path)
        assert list(stored) == list(expected)
        assert len(list(tmp_path.glob("settings-*.json"))) == 3
        for target, wanted in expected.items():
            index = next(i for i, c in enumerate(calls) if "--method" in c and c[3] == target)
            assert calls[index + 1] == ("api", target)
            assert wanted in [json.loads(p.read_text()) for p in tmp_path.glob("*.json")]


def test_api_refusal_keeps_only_the_http_status(controls, monkeypatch, tmp_path):
    executable = tmp_path / "gh"
    executable.write_text(
        "#!/bin/sh\n"
        'echo \'{"message":"response text that must stay local"}\'\n'
        "echo 'gh: Validation Failed (HTTP 422)' >&2\n"
        "exit 1\n"
    )
    executable.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    with pytest.raises(controls.ApiError) as refused:
        controls.gh("api", "repos/pb-commits-it/example")
    assert refused.value.status == 422
    assert str(refused.value) == "API operation failed"
    executable.write_text("#!/bin/sh\necho 'connection failed' >&2\nexit 1\n")
    with pytest.raises(controls.ApiError) as failed:
        controls.gh("api", "repos/pb-commits-it/example")
    assert failed.value.status is None


def test_api_refusal_status_comes_from_the_error_body_when_stderr_has_no_code(
    controls, monkeypatch, tmp_path
):
    # gh writes some refusals as "gh: <message> (Validation Failed)" with no HTTP code;
    # the status is then only in the JSON error body it prints on stdout.
    executable = tmp_path / "gh"
    executable.write_text(
        "#!/bin/sh\n"
        'echo \'{"message":"Validation Failed","errors":["response text that must stay local"],'
        '"documentation_url":"https://docs.github.com/rest","status":"422"}\'\n'
        "echo 'gh: response text that must stay local (Validation Failed)' >&2\n"
        "exit 1\n"
    )
    executable.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    with pytest.raises(controls.ApiError) as refused:
        controls.gh("api", "repos/pb-commits-it/example")
    assert refused.value.status == 422
    assert str(refused.value) == "API operation failed"
    # A malformed or missing body status stays unknown, so nothing is tolerated.
    for body in ['{"status":"4220"}', '{"status":422}', "not json", '["422"]']:
        executable.write_text(
            f"#!/bin/sh\necho '{body}'\necho 'gh: failed (Validation Failed)' >&2\nexit 1\n"
        )
        with pytest.raises(controls.ApiError) as unknown:
            controls.gh("api", "repos/pb-commits-it/example")
        assert unknown.value.status is None


def test_private_fork_approval_refusal_without_stderr_code_is_recorded(
    controls, monkeypatch, tmp_path
):
    """The shape GitHub returned for a new private repository: fork approval refused."""
    api = FakeGitHub(controls)
    original = api.__call__
    real_gh = controls.gh

    def gh(*args, body=None):
        if "--method" in args and args[3].endswith("fork-pr-contributor-approval"):
            return real_gh("api", "--method", "PUT", args[3])
        return original(*args, body=body)

    executable = tmp_path / "bin/gh"
    executable.parent.mkdir()
    executable.write_text(
        "#!/bin/sh\n"
        'echo \'{"message":"Validation Failed","status":"422"}\'\n'
        "echo 'gh: Fork PR approval is not allowed for private repositories. (Validation Failed)' >&2\n"
        "exit 1\n"
    )
    executable.chmod(0o755)
    monkeypatch.setenv("PATH", f"{executable.parent}:{os.environ['PATH']}")
    monkeypatch.setattr(controls, "gh", gh)
    results = controls.apply_settings(api.repo, tmp_path / "evidence", private=True)
    assert results["settings-fork-approval.json"] == "unavailable_while_private"
    saved = json.loads((tmp_path / "evidence/settings-fork-approval.json").read_text())
    assert saved == {"unavailable_while_private": True, "http_status": 422}


@pytest.mark.parametrize(
    "scenario",
    [
        "withheld",
        "all-available",
        "security-ignored",
        "public-repository",
        "core-drift",
        "token-drift",
        "workflow-refused",
        "security-server-error",
        "public-mode-refusal",
    ],
)
def test_private_settings_record_withheld_controls_and_stop_on_anything_else(
    controls, monkeypatch, tmp_path, scenario
):
    api = FakeGitHub(controls, private=scenario != "public-repository")
    repo, endpoint = api.repo, api.endpoint
    original = api.__call__

    def gh(*args, body=None):
        if "--method" in args and scenario == "all-available":
            # A plan that supports every control while private.
            if args[3] == endpoint and "security_and_analysis" in body:
                api.stored.setdefault(endpoint, {}).update(deepcopy(body))
                return None
            if args[3].endswith("fork-pr-contributor-approval"):
                api.stored[args[3]] = deepcopy(body)
                return None
        if "--method" in args and scenario == "security-ignored":
            if args[3] == endpoint and "security_and_analysis" in body:
                return None
        if "--method" in args and scenario == "workflow-refused" and args[3].endswith("/workflow"):
            raise controls.ApiError(403)
        if "--method" in args and scenario == "security-server-error":
            if args[3] == endpoint and "security_and_analysis" in body:
                raise controls.ApiError(500)
        result = original(*args, body=body)
        if "--method" not in args and len(args) == 2:
            if scenario == "core-drift" and args[1] == endpoint:
                result["allow_squash_merge"] = True
            if scenario == "token-drift" and args[1].endswith("/workflow"):
                result["default_workflow_permissions"] = "write"
        return result

    monkeypatch.setattr(controls, "gh", gh)
    if scenario == "public-mode-refusal":
        api.repository["private"] = False
        api.refuse[endpoint] = 422
        with pytest.raises(ValueError):
            controls.apply_settings(repo, tmp_path)
        return
    if scenario in {
        "public-repository",
        "core-drift",
        "token-drift",
        "workflow-refused",
        "security-server-error",
    }:
        with pytest.raises(ValueError):
            controls.apply_settings(repo, tmp_path, private=True)
        if scenario == "public-repository":
            assert api.writes == []
        return
    results = controls.apply_settings(repo, tmp_path, private=True)
    saved = {p.name: json.loads(p.read_text()) for p in tmp_path.glob("settings-*.json")}
    assert set(saved) == {
        "settings-repository.json",
        "settings-security.json",
        "settings-workflow.json",
        "settings-fork-approval.json",
    }
    assert results["settings-repository.json"] == "applied"
    assert results["settings-workflow.json"] == "applied"
    assert saved["settings-repository.json"]["allow_squash_merge"] is False
    assert saved["settings-workflow.json"]["default_workflow_permissions"] == "read"
    if scenario == "all-available":
        assert set(results.values()) == {"applied"}
    else:
        assert results["settings-security.json"] == "unavailable_while_private"
    if scenario == "withheld":
        assert results["settings-fork-approval.json"] == "unavailable_while_private"
        assert saved["settings-security.json"] == {
            "unavailable_while_private": True,
            "http_status": 422,
        }
    # Visibility is never changed by applying settings.
    assert api.visibility_changes == []
    assert api.repository["private"] is True


@pytest.mark.parametrize(
    "scenario",
    ["configured", "refused", "listing-refused", "drift", "public-repository", "server-error"],
)
def test_private_rulesets_record_refusals_but_never_accept_drift(
    controls, monkeypatch, tmp_path, scenario
):
    api = FakeGitHub(controls, private=scenario != "public-repository")
    original = api.__call__

    def gh(*args, body=None):
        if scenario == "listing-refused" and args[-1].endswith("/rulesets?per_page=100"):
            raise controls.ApiError(403)
        if "--method" in args and scenario == "refused":
            raise controls.ApiError(403)
        if "--method" in args and scenario == "server-error":
            raise controls.ApiError(502)
        result = original(*args, body=body)
        if scenario == "drift" and "/rulesets/" in args[-1] and "--method" not in args:
            result["bypass_actors"] = [{"actor_id": 1, "actor_type": "Integration"}]
        return result

    monkeypatch.setattr(controls, "gh", gh)
    directory = ROOT / "templates/rulesets"
    if scenario in {"drift", "public-repository", "server-error"}:
        with pytest.raises(ValueError):
            controls.apply_rulesets(api.repo, directory, tmp_path, private=True)
        return
    applied = controls.apply_rulesets(api.repo, directory, tmp_path, private=True)
    saved = {p.name: json.loads(p.read_text()) for p in tmp_path.glob("ruleset-*.json")}
    assert set(saved) == {"ruleset-branch.json", "ruleset-tag.json"}
    if scenario == "configured":
        assert applied == {"branch": 1, "tag": 2}
        assert saved["ruleset-branch.json"]["enforcement"] == "active"
    else:
        assert applied == {"branch": None, "tag": None}
        assert all(value["http_status"] == 403 for value in saved.values())
    # The same refusal in public mode is a failure.
    if scenario == "refused":
        api.repository["private"] = False
        with pytest.raises(ValueError):
            controls.apply_rulesets(api.repo, directory, None)


@pytest.mark.parametrize(
    "private,response,expected",
    [
        (True, "complete", True),
        (True, "empty", False),
        (True, "refused", False),
        (True, "no-ruleset", False),
        (False, "complete", True),
        (False, "empty", None),
        (False, "other-ruleset", None),
        (False, "refused", None),
        (False, "no-ruleset", None),
    ],
)
def test_main_rules_are_recorded_while_private_and_required_once_public(
    controls, monkeypatch, tmp_path, private, response, expected
):
    template = json.loads((ROOT / "templates/rulesets/main.json").read_text())

    def gh(*args, body=None):
        assert args == ("api", "repos/pb-commits-it/example/rules/branches/main?per_page=100")
        if response == "refused":
            raise controls.ApiError(403)
        if response == "empty":
            return []
        number = 8 if response == "other-ruleset" else 7
        return [{"type": rule["type"], "ruleset_id": number} for rule in template["rules"]]

    monkeypatch.setattr(controls, "gh", gh)
    ruleset_id = None if response == "no-ruleset" else 7
    if expected is None:
        with pytest.raises(ValueError):
            controls.main_rules_reported(
                "pb-commits-it/example", ruleset_id, template, tmp_path, private
            )
    else:
        assert (
            controls.main_rules_reported(
                "pb-commits-it/example", ruleset_id, template, tmp_path, private
            )
            is expected
        )
        assert (tmp_path / "rules-main.json").is_file()
