from __future__ import annotations

import importlib.util
import json
from copy import deepcopy
from pathlib import Path

import pytest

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
