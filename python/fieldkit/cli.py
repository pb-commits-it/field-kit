"""Command line checks return nonzero for every invalid input."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from .binaries import BinaryFailure
from .clearance import RECEIPT, issue, publication_paths, verify_release
from .common import InvalidArtifact, canonical
from .fault_harness import audit_production_switches
from .name_check import DEFAULT_DENYLIST, check_candidate, check_text
from .readme_lint import lint_project_readme
from .recorded import verify


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="field-kit")
    commands = parser.add_subparsers(dest="command", required=True)
    recorded = commands.add_parser("recorded").add_subparsers(dest="operation", required=True)
    check = recorded.add_parser("verify")
    check.add_argument("manifest", type=Path)
    check.add_argument("--release", type=Path)
    clearance = commands.add_parser("clearance").add_subparsers(dest="operation", required=True)
    release = clearance.add_parser("verify")
    release.add_argument("manifest", type=Path)
    release.add_argument("--tag", required=True)
    release.add_argument("--trusted-keys", type=Path, required=True)
    issuer = clearance.add_parser("issue")
    issuer.add_argument("--candidate", required=True)
    issuer.add_argument("--root", type=Path, required=True)
    issuer.add_argument("--release-id", required=True)
    issuer.add_argument("--key", type=Path, required=True)
    issuer.add_argument("--key-id", required=True)
    issuer.add_argument("--denylist", type=Path, default=DEFAULT_DENYLIST)
    issuer.add_argument("--out", type=Path, required=True)
    name = commands.add_parser("name-check")
    name.add_argument("--denylist", type=Path, default=DEFAULT_DENYLIST)
    name.add_argument("--mode", choices=["content", "candidate"], default="content")
    fault_audit = commands.add_parser("fault-audit")
    fault_audit.add_argument("paths", nargs="+", type=Path)
    readme_cmd = commands.add_parser("readme-lint")
    readme_cmd.add_argument("readme", type=Path)
    readme_cmd.add_argument("--extra-terms", type=Path, default=None)
    args = parser.parse_args(argv)
    try:
        if args.command == "recorded":
            bundle = verify(args.manifest, args.release)
            print("PASS " + bundle.manifest["schema"])
            return 0
        elif args.command == "clearance":
            if args.operation == "verify":
                verify_release(args.manifest, args.trusted_keys, args.tag)
            else:
                if args.out.absolute() != args.root.absolute() / RECEIPT:
                    raise InvalidArtifact("receipt cannot clear itself")
                receipt = issue(
                    args.candidate,
                    args.root,
                    publication_paths(args.root),
                    args.key,
                    args.key_id,
                    args.denylist,
                    release_id=args.release_id,
                )
                with args.out.open("xb") as stream:
                    stream.write(canonical(receipt))
        elif args.command == "fault-audit":
            violations = audit_production_switches(args.paths)
            if violations:
                for item in violations:
                    print(
                        f"FAIL: {item}. Fix: move fault/mutant injection into tests/ "
                        "using fieldkit.fault_harness."
                    )
                return 1
            print("PASS")
            return 0
        elif args.command == "readme-lint":
            issues = lint_project_readme(
                args.readme.read_text(encoding="utf-8"), extra_terms=args.extra_terms
            )
            if issues:
                for item in issues:
                    print(
                        f"FAIL: {item}. Fix: follow templates/README.project.md "
                        "and remove internal programme jargon."
                    )
                return 1
            print("PASS")
            return 0
        else:
            text = sys.stdin.read()
            verdict = (
                check_candidate(text, args.denylist)
                if args.mode == "candidate"
                else "pass"
                if check_text(text, args.denylist)
                else "fail"
            )
            print(verdict.upper())
            return 0 if verdict == "pass" else 1
        print("PASS")
        return 0
    except BinaryFailure as error:
        print(f"FAIL {error.path}: {error.reason}")
        return 1
    except (OSError, ValueError, TypeError, KeyError, RecursionError, subprocess.SubprocessError):
        # No exception text: an invalid public artifact can itself contain private material.
        print("FAIL")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
