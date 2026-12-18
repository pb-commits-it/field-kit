"""Deterministic public JSON and confined artifact paths."""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path, PurePosixPath
from typing import Any


class InvalidArtifact(ValueError):
    """The public artifact did not satisfy its contract."""


def canonical(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in items:
        if key in result:
            raise InvalidArtifact("duplicate JSON key")
        result[key] = value
    return result


def read_json(data: bytes) -> Any:
    def constant(_: str) -> Any:
        raise InvalidArtifact("non-finite JSON")

    return json.loads(data, object_pairs_hook=_pairs, parse_constant=constant)


def safe_path(root: Path, relative: str) -> Path:
    path = PurePosixPath(relative)
    if not relative or path.is_absolute() or "\\" in relative or "%" in relative or ":" in relative:
        raise InvalidArtifact("invalid relative path")
    if any(part in ("", ".", "..") for part in relative.split("/")):
        raise InvalidArtifact("invalid path segment")
    target = root
    for segment in path.parts:
        target = target / segment
        if target.is_symlink():
            raise InvalidArtifact("symlink in artifact path")
    if not target.resolve().is_relative_to(root.resolve()):
        raise InvalidArtifact("artifact escapes bundle")
    return target


_PRIVATE_KEYS = {
    "environment",
    "env",
    "launch_env",
    "credentials",
    "password",
    "secret",
    "api_key",
    "access_token",
    "authorization",
    "endpoint",
    "endpoint_url",
    "host_path",
    "private_path",
    "local_path",
    "raw_run_root",
}


def reject_private(value: Any) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            normalized = re.sub(r"[^a-z0-9]", "", str(key).casefold())
            if normalized in {re.sub(r"[^a-z0-9]", "", k) for k in _PRIVATE_KEYS}:
                raise InvalidArtifact("private field")
            reject_private(child)
    elif isinstance(value, list):
        for child in value:
            reject_private(child)
    elif isinstance(value, str):
        if re.search(r"(?:/Users/|/home/|file://|[A-Z]:\\Users\\)", value):
            raise InvalidArtifact("private location")
    elif isinstance(value, float) and not math.isfinite(value):
        raise InvalidArtifact("non-finite number")


def references(value: Any) -> set[str]:
    result: set[str] = set()
    if isinstance(value, dict):
        if "file" in value:
            if set(value) != {"file"} or not isinstance(value["file"], str):
                raise InvalidArtifact("malformed file reference")
            result.add(value["file"])
        else:
            for child in value.values():
                result.update(references(child))
    elif isinstance(value, list):
        for child in value:
            result.update(references(child))
    return result


def reject_oracle(value: Any) -> None:
    """Keep structured scoring answers outside model-visible input."""
    if isinstance(value, dict):
        for key, child in value.items():
            if re.sub(r"[^a-z]", "", str(key).casefold()) in {
                "gold",
                "oracle",
                "expectedstate",
                "expectedaction",
                "allowedaction",
                "answerkey",
            }:
                raise InvalidArtifact("scoring answer in inference input")
            reject_oracle(child)
    elif isinstance(value, list):
        for child in value:
            reject_oracle(child)
