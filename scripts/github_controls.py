"""Explicit-account release controls. Tests substitute the executable with a recorded API mock."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path
from typing import Any

ACCOUNT = "pb-commits-it"
CONTEXT = "review/independent"


def gh(*args: str, body: Any = None) -> Any:
    result = subprocess.run(
        ["gh", *args],
        input=None if body is None else json.dumps(body),
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise ValueError("API operation failed")
    return json.loads(result.stdout) if result.stdout.strip() else None


def account() -> None:
    # Select the named account; never inspect, print or store its token.
    gh("auth", "switch", "--hostname", "github.com", "--user", ACCOUNT)
    user = gh("api", "user")
    if user.get("login") != ACCOUNT:
        raise ValueError("wrong GitHub account")


def repository(value: str) -> str:
    if not re.fullmatch(r"pb-commits-it/[A-Za-z0-9_.-]+", value):
        raise ValueError("repository owner must be explicit")
    return value


def review_policy() -> dict[str, str]:
    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("invalid local review policy")
            result[key] = value
        return result

    path = Path.home() / ".config/field-deployment/review-policy.json"
    policy = json.loads(path.read_bytes(), object_pairs_hook=unique)
    if (
        not isinstance(policy, dict)
        or set(policy) != {"reviewer_family", "reviewer_model"}
        or any(not isinstance(value, str) or not value.strip() for value in policy.values())
    ):
        raise ValueError("invalid local review policy")
    return policy


def review_status(repo: str, number: int, review: Path) -> None:
    repo = repository(repo)
    if number <= 0:
        raise ValueError("invalid pull request")
    document = json.loads(review.read_text())
    required = {
        "schema",
        "reviewed_sha",
        "builder_family",
        "reviewer_family",
        "reviewer_model",
        "verdict",
    }
    if set(document) != required or document["schema"] != "field.review.v1":
        raise ValueError("invalid review document")
    if not re.fullmatch(r"[0-9a-f]{40}", document["reviewed_sha"]):
        raise ValueError("invalid reviewed commit")
    policy = review_policy()
    if (
        document["reviewer_family"] != policy["reviewer_family"]
        or document["reviewer_model"] != policy["reviewer_model"]
        or not isinstance(document["builder_family"], str)
        or not document["builder_family"].strip()
        or document["builder_family"] == document["reviewer_family"]
    ):
        raise ValueError("review does not meet local policy")
    if document["verdict"] not in {"PASS", "CHANGES_REQUESTED"}:
        raise ValueError("unknown verdict")
    account()
    pr = gh("api", f"repos/{repo}/pulls/{number}")
    if (
        pr.get("state") != "open"
        or pr["head"]["sha"] != document["reviewed_sha"]
        or pr["base"]["repo"]["full_name"] != repo
    ):
        raise ValueError("review is stale or for another repository")
    state = "success" if document["verdict"] == "PASS" else "failure"
    result = gh(
        "api",
        "--method",
        "POST",
        f"repos/{repo}/statuses/{pr['head']['sha']}",
        "--input",
        "-",
        body={
            "state": state,
            "context": CONTEXT,
            "description": f"Independent review {document['verdict']} on {document['reviewed_sha'][:7]}",
        },
    )
    if result.get("context") != CONTEXT or result.get("state") != state:
        raise ValueError("status was not confirmed")
    if state != "success":
        raise ValueError("review did not pass")


def includes(actual: object, expected: object) -> bool:
    """Allow server-added dictionary defaults; lists keep the requested membership."""
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(
            key in actual and includes(actual[key], value) for key, value in expected.items()
        )
    if isinstance(expected, list):
        return (
            isinstance(actual, list)
            and len(actual) == len(expected)
            and all(sum(includes(observed, item) for observed in actual) == 1 for item in expected)
        )
    return type(actual) is type(expected) and actual == expected


def ruleset_matches(actual: dict, expected: dict) -> bool:
    return (
        actual.get("bypass_actors") == []
        and actual.get("enforcement") == "active"
        and sorted(item.get("type", "") for item in actual.get("rules", []))
        == sorted(item["type"] for item in expected["rules"])
        and includes(actual, expected)
    )


def apply_rulesets(repo: str, directory: Path, evidence: Path | None = None) -> None:
    repo = repository(repo)
    templates = [
        json.loads((directory / name).read_text()) for name in ["main.json", "release-tags.json"]
    ]
    for template in templates:
        if template["enforcement"] != "active" or template["bypass_actors"]:
            raise ValueError("ruleset must enforce without bypass")
    account()
    endpoint = f"repos/{repo}/rulesets"
    existing = gh("api", endpoint + "?per_page=100")
    if len(existing) == 100:
        raise ValueError("ruleset pagination requires explicit handling")
    for template in templates:
        matches = [item for item in existing if item["name"] == template["name"]]
        if len(matches) > 1:
            raise ValueError("duplicate ruleset names")
        target = endpoint + (f"/{matches[0]['id']}" if matches else "")
        result = gh(
            "api", "--method", "PUT" if matches else "POST", target, "--input", "-", body=template
        )
        observed = gh("api", endpoint + f"/{result['id']}")
        save_readback(evidence, f"ruleset-{template['target']}.json", observed)
        if not ruleset_matches(observed, template):
            raise ValueError("ruleset readback differs")


def save_readback(directory: Path | None, name: str, observed: Any) -> None:
    if directory is not None:
        directory.mkdir(parents=True, exist_ok=True)
        with (directory / name).open("x") as stream:
            stream.write(json.dumps(observed, indent=2) + "\n")


def apply_settings(repo: str, evidence: Path | None = None) -> None:
    """Public-repository controls from the documented repository and Actions REST APIs."""
    repo = repository(repo)
    account()
    endpoint = f"repos/{repo}"
    current = gh("api", endpoint)
    if current.get("private") is not False or current.get("full_name") != repo:
        raise ValueError("settings require the named public repository")
    settings = {
        "allow_merge_commit": True,
        "allow_squash_merge": False,
        "allow_rebase_merge": False,
        "has_wiki": False,
        "has_projects": False,
        "security_and_analysis": {
            "secret_scanning": {"status": "enabled"},
            "secret_scanning_push_protection": {"status": "enabled"},
        },
    }
    controls = [
        ("PATCH", endpoint, settings, "settings-repository.json"),
        (
            "PUT",
            endpoint + "/actions/permissions/workflow",
            {
                "default_workflow_permissions": "read",
                "can_approve_pull_request_reviews": False,
            },
            "settings-workflow.json",
        ),
        (
            "PUT",
            endpoint + "/actions/permissions/fork-pr-contributor-approval",
            {
                "approval_policy": "all_external_contributors",
            },
            "settings-fork-approval.json",
        ),
    ]
    for method, target, expected, filename in controls:
        try:
            gh("api", "--method", method, target, "--input", "-", body=expected)
            observed = gh("api", target)
        except ValueError:
            raise ValueError(f"repository settings API failed: {filename}") from None
        save_readback(evidence, filename, observed)
        if not includes(observed, expected):
            raise ValueError(f"repository settings readback differs: {filename}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=["review", "rulesets"])
    parser.add_argument("repo")
    parser.add_argument("arguments", nargs="*")
    args = parser.parse_args()
    try:
        if args.operation == "review":
            if len(args.arguments) != 2:
                raise ValueError("expected PR number and review JSON")
            review_status(args.repo, int(args.arguments[0]), Path(args.arguments[1]))
        else:
            if args.arguments:
                raise ValueError("unexpected arguments")
            apply_rulesets(args.repo, Path(__file__).resolve().parents[1] / "templates/rulesets")
        print("PASS")
        return 0
    except (OSError, ValueError, KeyError, TypeError):
        print("FAIL")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
