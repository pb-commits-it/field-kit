#!/usr/bin/env python3
"""Install only the chosen CI profile, preserving repository-owned files and lockfiles."""

import argparse
import shutil
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("profile", choices=["python", "web-static", "fullstack"])
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    try:
        target = args.target.resolve()
        if not (target / ".git").exists():
            raise ValueError(
                f"'{target}' is not a Git repository. "
                "Fix: run 'git init -b main' in the target directory first."
            )
        required = (
            ["pyproject.toml", "uv.lock"]
            if args.profile == "python"
            else ["package.json", "package-lock.json"]
            if args.profile == "web-static"
            else ["pyproject.toml", "uv.lock", "package.json", "package-lock.json"]
        )
        missing = [name for name in required if not (target / name).is_file()]
        if missing:
            raise ValueError(
                f"required ecosystem files missing for '{args.profile}': {', '.join(missing)}. "
                "Fix: create the project manifests and lockfiles before scaffolding CI."
            )
        if (
            args.profile == "python"
            and (target / "package-lock.json").exists()
            or args.profile == "web-static"
            and (target / "uv.lock").exists()
        ):
            raise ValueError(
                f"irrelevant ecosystem lockfile present for profile '{args.profile}'. "
                "Fix: use profile 'fullstack' or remove the unused ecosystem lockfile."
            )
        pairs = [(root / f"templates/ci/{args.profile}.yml", target / ".github/workflows/ci.yml")]
        names = [
            "scripts/check_workflows.py",
            "scripts/guardrails.py",
            "scripts/ci_history.py",
            "scripts/install_gitleaks.py",
            "scripts/maintainer-setup.sh",
            "toolchain/gitleaks.json",
            "python/fieldkit/name_check.py",
            "python/fieldkit/local_checks.py",
            "python/fieldkit/binaries.py",
            "python/fieldkit/schemas/binaries.v1.json",
            "scripts/setup-guardrail-tools.sh",
            "toolchain/font-requirements.txt",
            "host-guard.example.toml",
        ]
        if args.profile != "web-static":
            names += [
                "scripts/setup.sh",
                "scripts/check_runtime.py",
                "scripts/install-guardrails.sh",
                "scripts/install_guardrails.py",
                "toolchain/runtime.json",
                "toolchain/runtime-3.13.json",
                "toolchain/python-downloads.json",
                ".python-version",
                ".githooks/pre-commit",
                ".githooks/commit-msg",
                ".githooks/pre-push",
            ]
        if args.profile != "python":
            names += [".node-version"]
        pairs += [(root / name, target / name) for name in names]
        pairs.append(
            (
                root / f"templates/ci/release-{args.profile}.yml",
                target / ".github/workflows/release.yml",
            )
        )
        pairs.append(
            (
                root / "release/trusted-clearance-keys.json",
                target / "release/trusted-clearance-keys.json",
            )
        )
        if args.profile == "web-static":
            pairs.append(
                (root / "scripts/verify-clearance.mjs", target / "scripts/verify-clearance.mjs")
            )
        for source, destination in pairs:
            if destination.exists() and destination.read_bytes() != source.read_bytes():
                rel = destination.relative_to(target)
                raise ValueError(
                    f"existing file '{rel}' differs from kit template. "
                    "Fix: reconcile or upgrade differing files before running scaffold_ci.py."
                )
        for source, destination in pairs:
            if not destination.exists():
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, destination)
        print("PASS")
        return 0
    except (OSError, ValueError) as error:
        msg = str(error)
        if "Fix:" not in msg:
            msg = f"{msg}. Fix: verify target directory permissions and required lockfiles."
        print(f"FAIL: {msg}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
