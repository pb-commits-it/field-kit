"""Test-only negative fault-control harness and AST audit against production fault switches.

Security verifiers, policy engines, and request handlers must never accept test-only boolean or
mode switches (such as `allow_alg_none`, `drop_spend_cap`, or `fault_control`) in production code.
Instead, negative fault controls construct adversarial inputs or wrap upstream components inside
`tests/` and verify that the unmodified production gate refuses them.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

FORBIDDEN_SWITCH_RE = re.compile(
    r"^(?:"
    r"fault_(?:control|mode|inject\w*|switch\w*|id)"
    r"|inject_fault\w*"
    r"|mutant(?:_id|_mode|_switch|s)?"
    r"|allow_alg_none"
    r"|drop_(?:spend_)?cap\w*"
    r"|bypass_(?:auth\w*|acl\w*|gate\w*|policy\w*|check\w*|cap\w*)"
    r"|disable_(?:auth\w*|acl\w*|gate\w*|policy\w*|leak_gate\w*|check\w*)"
    r"|skip_(?:auth\w*|acl\w*|gate\w*|policy\w*|sig\w*|verify\w*|check\w*)"
    r"|unsafe_test_\w*"
    r")\Z",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class FaultCase:
    """One negative fault-control probe executed from the test suite against production code."""

    name: str
    run: Callable[[], object]
    expect_exception: type[BaseException] = Exception
    expect_match: str | None = None


def run_fault_suite(cases: Sequence[FaultCase]) -> dict[str, int]:
    """Run every FaultCase and raise AssertionError if any fault fails to trigger a refusal."""
    if not cases:
        raise ValueError("fault suite requires at least one FaultCase")
    passed = 0
    for case in cases:
        try:
            result = case.run()
        except case.expect_exception as exc:
            if case.expect_match is not None and not re.search(case.expect_match, str(exc)):
                raise AssertionError(
                    f"FaultCase {case.name!r} raised {type(exc).__name__}({exc!r}), "
                    f"which did not match {case.expect_match!r}"
                ) from exc
            passed += 1
            continue
        raise AssertionError(
            f"FaultCase {case.name!r} escaped without raising {case.expect_exception.__name__} "
            f"(returned {result!r})"
        )
    return {"passed": passed, "failed": 0}


def _iter_python_files(roots: Iterable[Path]) -> list[Path]:
    files: list[Path] = []
    for root in roots:
        resolved = root.resolve()
        if resolved.is_file() and resolved.suffix == ".py":
            files.append(resolved)
        elif resolved.is_dir():
            for candidate in sorted(resolved.rglob("*.py")):
                if "__pycache__" not in candidate.parts:
                    files.append(candidate)
    return files


def audit_production_switches(paths: Iterable[Path]) -> list[str]:
    """Scan production Python modules for test-only fault/mutant/bypass parameters and fields."""
    violations: list[str] = []
    for py_file in _iter_python_files(paths):
        if py_file.name == "fault_harness.py":
            continue
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                all_args = [
                    *node.args.posonlyargs,
                    *node.args.args,
                    *node.args.kwonlyargs,
                ]
                for arg in all_args:
                    if FORBIDDEN_SWITCH_RE.match(arg.arg):
                        violations.append(
                            f"{py_file}:{arg.lineno}:parameter '{arg.arg}' in {node.name}()"
                        )
            elif isinstance(node, ast.ClassDef):
                for item in node.body:
                    if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                        field_name = item.target.id
                        if FORBIDDEN_SWITCH_RE.match(field_name):
                            violations.append(
                                f"{py_file}:{item.lineno}:field '{field_name}' on {node.name}"
                            )
    return violations
