"""Command line checks return nonzero for every invalid input."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .clearance import verify_release
from .common import InvalidArtifact
from .name_check import DEFAULT_DENYLIST, check_text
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
    release.add_argument("--trusted-keys", type=Path, required=True)
    name = commands.add_parser("name-check")
    name.add_argument("--denylist", type=Path, default=DEFAULT_DENYLIST)
    args = parser.parse_args(argv)
    try:
        if args.command == "recorded":
            verify(args.manifest, args.release)
        elif args.command == "clearance":
            verify_release(args.manifest, args.trusted_keys)
        elif not check_text(sys.stdin.read(), args.denylist):
            raise InvalidArtifact("name check failed")
        print("PASS")
        return 0
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        # No exception text: an invalid public artifact can itself contain private material.
        print("FAIL")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
