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
# Refusals GitHub gives for controls its plan or visibility rules withhold from a private
# repository. They are tolerated only for the named controls, only while private.
LIMITED_WHILE_PRIVATE = frozenset({403, 404, 422})
CORE_SETTINGS = {
    "allow_merge_commit": True,
    "allow_squash_merge": False,
    "allow_rebase_merge": False,
    "has_wiki": False,
    "has_projects": False,
}
SECURITY_SETTINGS = {
    "security_and_analysis": {
        "secret_scanning": {"status": "enabled"},
        "secret_scanning_push_protection": {"status": "enabled"},
    },
}


class ApiError(ValueError):
    """A refused API call. Only the HTTP status is kept; response text is never surfaced."""

    def __init__(self, status: int | None) -> None:
        super().__init__("API operation failed")
        self.status = status


def gh(*args: str, body: Any = None) -> Any:
    result = subprocess.run(
        ["gh", *args],
        input=None if body is None else json.dumps(body),
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise ApiError(refusal_status(result.stdout, result.stderr))
    return json.loads(result.stdout) if result.stdout.strip() else None


def refusal_status(stdout: str, stderr: str) -> int | None:
    """The HTTP status of a refused call; None when it cannot be read exactly.

    gh usually ends its error line with "(HTTP 422)". Some refusals carry only GitHub's
    message and "(Validation Failed)", and the status is then the string field of the
    JSON error body that gh prints on stdout.
    """
    match = re.search(r"\(HTTP (\d{3})\)", stderr)
    if match:
        return int(match.group(1))
    try:
        body = json.loads(stdout)
    except ValueError:
        return None
    status = body.get("status") if isinstance(body, dict) else None
    if isinstance(status, str) and re.fullmatch(r"\d{3}", status):
        return int(status)
    return None


def tolerated(error: ValueError, private: bool) -> dict[str, Any]:
    """Return the record of a refusal tolerated while private; re-raise anything else."""
    if private and isinstance(error, ApiError) and error.status in LIMITED_WHILE_PRIVATE:
        return {"unavailable_while_private": True, "http_status": error.status}
    raise error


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


def require_repository(repo: str, private: bool, repository_id: int | None = None) -> dict:
    """Read the repository by name and require its exact name, visibility and identifier."""
    current = gh("api", f"repos/{repository(repo)}")
    if (
        not isinstance(current, dict)
        or current.get("full_name") != repo
        or current.get("private") is not private
        or (repository_id is not None and current.get("id") != repository_id)
    ):
        raise ValueError("repository name, visibility or identifier differs")
    return current


def create_private_repository(repo: str, description: str | None, evidence: Path | None) -> int:
    """Create an empty private repository once and bind later steps to its identifier."""
    repo = repository(repo)
    body: dict[str, Any] = {
        "name": repo.split("/")[1],
        "private": True,
        "auto_init": False,
        "has_wiki": False,
        "has_projects": False,
    }
    if description is not None:
        body["description"] = description
    # No retry: an existing name is refused by GitHub and stops the procedure.
    created = gh("api", "--method", "POST", "user/repos", "--input", "-", body=body)
    if (
        not isinstance(created, dict)
        or created.get("full_name") != repo
        or created.get("private") is not True
        or type(created.get("id")) is not int
    ):
        raise ValueError("created repository differs")
    save_readback(
        evidence, "repository-created.json", require_repository(repo, True, created["id"])
    )
    return created["id"]


def set_public(repo: str, repository_id: int, evidence: Path | None) -> None:
    """Switch one named private repository, identified by its identifier, to public."""
    repo = repository(repo)
    require_repository(repo, True, repository_id)
    gh("api", "--method", "PATCH", f"repos/{repo}", "--input", "-", body={"visibility": "public"})
    observed = require_repository(repo, False, repository_id)
    save_readback(evidence, "repository-public.json", observed)
    if observed.get("visibility") != "public":
        raise ValueError("repository visibility readback differs")


def _clean_identity(value: Any, error_message: str) -> str:
    if (
        not isinstance(value, str)
        or not value.strip()
        or value != value.strip()
        or not value.isascii()
        or not value.isprintable()
    ):
        raise ValueError(error_message)
    return value


def _load_strict_json(raw: bytes, error_message: str) -> Any:
    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(error_message)
            result[key] = value
        return result

    def reject_constant(_value: str) -> Any:
        raise ValueError(error_message)

    try:
        return json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=unique,
            parse_constant=reject_constant,
        )
    except (UnicodeDecodeError, ValueError, RecursionError) as error:
        raise ValueError(error_message) from error


def review_policy(path: Path | None = None) -> frozenset[tuple[str, str]]:
    target = Path.home() / ".config/field-deployment/review-policy.json" if path is None else path
    policy = _load_strict_json(target.read_bytes(), "invalid local review policy")
    if not isinstance(policy, dict):
        raise ValueError("invalid local review policy")
    keys = set(policy)
    if keys == {"reviewer_family", "reviewer_model"}:
        if any(not isinstance(value, str) or not value.strip() for value in policy.values()):
            raise ValueError("invalid local review policy")
        return frozenset({(policy["reviewer_family"], policy["reviewer_model"])})
    if keys == {"version", "reviewers"}:
        if type(policy["version"]) is not int or policy["version"] != 2:
            raise ValueError("invalid local review policy")
        reviewers = policy["reviewers"]
        if not isinstance(reviewers, list) or not reviewers:
            raise ValueError("invalid local review policy")
        allowed: set[tuple[str, str]] = set()
        seen_folded: set[tuple[str, str]] = set()
        family_casing: dict[str, str] = {}
        for entry in reviewers:
            if not isinstance(entry, dict) or set(entry) != {"family", "model"}:
                raise ValueError("invalid local review policy")
            family = _clean_identity(entry["family"], "invalid local review policy")
            model = _clean_identity(entry["model"], "invalid local review policy")
            folded_family = family.casefold()
            if family_casing.setdefault(folded_family, family) != family:
                raise ValueError("invalid local review policy")
            folded_pair = (folded_family, model.casefold())
            if folded_pair in seen_folded:
                raise ValueError("invalid local review policy")
            seen_folded.add(folded_pair)
            allowed.add((family, model))
        return frozenset(allowed)
    raise ValueError("invalid local review policy")


def review_status(repo: str, number: int, review: Path) -> None:
    repo = repository(repo)
    if type(number) is not int or number <= 0:
        raise ValueError("invalid pull request")
    document = _load_strict_json(review.read_bytes(), "invalid review document")
    required = {
        "schema",
        "reviewed_sha",
        "builder_family",
        "reviewer_family",
        "reviewer_model",
        "verdict",
    }
    if (
        not isinstance(document, dict)
        or set(document) != required
        or any(not isinstance(value, str) for value in document.values())
        or document["schema"] != "field.review.v1"
    ):
        raise ValueError("invalid review document")
    if not re.fullmatch(r"[0-9a-f]{40}\Z", document["reviewed_sha"]):
        raise ValueError("invalid reviewed commit")
    allowed = review_policy()
    builder_family = _clean_identity(
        document["builder_family"], "review does not meet local policy"
    )
    reviewer_family = _clean_identity(
        document["reviewer_family"], "review does not meet local policy"
    )
    reviewer_model = _clean_identity(
        document["reviewer_model"], "review does not meet local policy"
    )
    if (
        reviewer_family,
        reviewer_model,
    ) not in allowed or builder_family.casefold() == reviewer_family.casefold():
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


def apply_rulesets(
    repo: str, directory: Path, evidence: Path | None = None, private: bool = False
) -> dict[str, int | None]:
    """Apply and read back both rulesets; return each target's ruleset identifier.

    In private mode the repository must read back as private, and a plan refusal leaves
    that target recorded as unavailable (None). A ruleset that is configured must still
    read back exactly. Public mode tolerates nothing.
    """
    repo = repository(repo)
    templates = [
        json.loads((directory / name).read_text()) for name in ["main.json", "release-tags.json"]
    ]
    for template in templates:
        if template["enforcement"] != "active" or template["bypass_actors"]:
            raise ValueError("ruleset must enforce without bypass")
    account()
    if private:
        require_repository(repo, True)
    endpoint = f"repos/{repo}/rulesets"
    applied: dict[str, int | None] = {}
    try:
        existing = gh("api", endpoint + "?per_page=100")
    except ValueError as error:
        record = tolerated(error, private)
        for template in templates:
            save_readback(evidence, f"ruleset-{template['target']}.json", record)
            applied[template["target"]] = None
        return applied
    if len(existing) == 100:
        raise ValueError("ruleset pagination requires explicit handling")
    for template in templates:
        matches = [item for item in existing if item["name"] == template["name"]]
        if len(matches) > 1:
            raise ValueError("duplicate ruleset names")
        target = endpoint + (f"/{matches[0]['id']}" if matches else "")
        try:
            result = gh(
                "api",
                "--method",
                "PUT" if matches else "POST",
                target,
                "--input",
                "-",
                body=template,
            )
        except ValueError as error:
            save_readback(evidence, f"ruleset-{template['target']}.json", tolerated(error, private))
            applied[template["target"]] = None
            continue
        observed = gh("api", endpoint + f"/{result['id']}")
        save_readback(evidence, f"ruleset-{template['target']}.json", observed)
        if not ruleset_matches(observed, template):
            raise ValueError("ruleset readback differs")
        applied[template["target"]] = result["id"]
    return applied


def main_rules_reported(
    repo: str, ruleset_id: int | None, template: dict, evidence: Path | None, private: bool
) -> bool:
    """Record whether GitHub reports every main ruleset rule as applying to main.

    Private mode only records the answer, because the merge preflight checks the required
    contexts itself while the plan may not enforce rulesets. Public mode requires it.
    """
    repo = repository(repo)
    if ruleset_id is None:
        if not private:
            raise ValueError("main ruleset is not reported for main")
        save_readback(evidence, "rules-main.json", {"main_ruleset_configured": False})
        return False
    try:
        rules = gh("api", f"repos/{repo}/rules/branches/main?per_page=100")
    except ValueError as error:
        save_readback(evidence, "rules-main.json", tolerated(error, private))
        return False
    if not isinstance(rules, list) or len(rules) >= 100:
        raise ValueError("branch rules response is incomplete")
    save_readback(evidence, "rules-main.json", rules)
    reported = {
        rule.get("type")
        for rule in rules
        if isinstance(rule, dict) and rule.get("ruleset_id") == ruleset_id
    }
    complete = {rule["type"] for rule in template["rules"]} <= reported
    if not complete and not private:
        raise ValueError("main ruleset is not reported for main")
    return complete


def save_readback(directory: Path | None, name: str, observed: Any) -> None:
    if directory is not None:
        directory.mkdir(parents=True, exist_ok=True)
        with (directory / name).open("x") as stream:
            stream.write(json.dumps(observed, indent=2) + "\n")


def apply_settings(
    repo: str, evidence: Path | None = None, private: bool = False
) -> dict[str, str]:
    """Repository controls from the documented repository and Actions REST APIs.

    Public mode applies every control in one pass and tolerates nothing. Private mode
    applies the same values; secret scanning, push protection and fork approval may be
    withheld by GitHub while private, so they are recorded as unavailable rather than
    silently skipped. Every other control must read back exactly in both modes.
    """
    repo = repository(repo)
    account()
    endpoint = f"repos/{repo}"
    current = gh("api", endpoint)
    if current.get("private") is not private or current.get("full_name") != repo:
        raise ValueError("settings require the named repository with the expected visibility")
    workflow = (
        "PUT",
        endpoint + "/actions/permissions/workflow",
        {
            "default_workflow_permissions": "read",
            "can_approve_pull_request_reviews": False,
        },
        "settings-workflow.json",
        False,
    )
    fork_approval = (
        "PUT",
        endpoint + "/actions/permissions/fork-pr-contributor-approval",
        {
            "approval_policy": "all_external_contributors",
        },
        "settings-fork-approval.json",
        True,
    )
    if private:
        repository_controls = [
            ("PATCH", endpoint, CORE_SETTINGS, "settings-repository.json", False),
            ("PATCH", endpoint, SECURITY_SETTINGS, "settings-security.json", True),
        ]
    else:
        repository_controls = [
            (
                "PATCH",
                endpoint,
                CORE_SETTINGS | SECURITY_SETTINGS,
                "settings-repository.json",
                False,
            )
        ]
    results: dict[str, str] = {}
    for method, target, expected, filename, limited in [
        *repository_controls,
        workflow,
        fork_approval,
    ]:
        try:
            gh("api", "--method", method, target, "--input", "-", body=expected)
            observed = gh("api", target)
        except ValueError as error:
            if not limited:
                raise ValueError(f"repository settings API failed: {filename}") from None
            try:
                record = tolerated(error, private)
            except ValueError:
                raise ValueError(f"repository settings API failed: {filename}") from None
            save_readback(evidence, filename, record)
            results[filename] = "unavailable_while_private"
            continue
        save_readback(evidence, filename, observed)
        if includes(observed, expected):
            results[filename] = "applied"
        elif limited and private:
            results[filename] = "unavailable_while_private"
        else:
            raise ValueError(f"repository settings readback differs: {filename}")
    return results


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=["review", "rulesets"])
    parser.add_argument("repo")
    parser.add_argument("arguments", nargs="*")
    args = parser.parse_args()
    try:
        if args.operation == "review":
            if len(args.arguments) != 2 or not re.fullmatch(r"[1-9][0-9]*\Z", args.arguments[0]):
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
