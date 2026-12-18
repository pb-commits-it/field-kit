"""Functional labels for synthetic examples and authenticated recording views."""

from __future__ import annotations

from typing import Literal


def labels(
    kind: Literal["synthetic", "visitor", "model", "ci", "ingestion"] = "synthetic",
    *,
    evidence: bool = False,
    example: bool = False,
) -> list[str]:
    result = ["Demo · fictional client"]
    if kind == "visitor":
        return result + ["Visitor-supplied text · processed temporarily"]
    result.append("Synthetic data")
    if kind in {"model", "ci", "ingestion"}:
        noun = {"model": "model run", "ci": "CI run", "ingestion": "ingestion run"}[kind]
        result.append(("Example " if example else "Recorded " if evidence else "Planned ") + noun)
    elif kind != "synthetic":
        raise ValueError("unknown label kind")
    return result
