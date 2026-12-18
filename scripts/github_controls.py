"""Explicit-account release controls. Tests substitute the executable with a recorded API mock."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path
from typing import Any

ACCOUNT = "pb-commits-it"
CONTEXT = "review/cross-family"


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
    if (
        document["reviewer_family"] != "gemini"
        or document["reviewer_model"] != "gemini-4-carbon-high"
        or document["builder_family"] not in {"openai", "anthropic"}
    ):
        raise ValueError("review family does not meet policy")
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
            "description": "Independent review passed"
            if state == "success"
            else "Review changes requested",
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


def apply_rulesets(repo: str, directory: Path) -> None:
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
        if not ruleset_matches(observed, template):
            raise ValueError("ruleset readback differs")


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
