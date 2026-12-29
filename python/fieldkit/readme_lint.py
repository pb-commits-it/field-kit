"""Linter for public project README structure and internal-jargon bans."""

from __future__ import annotations

import re
from pathlib import Path

from .name_check import check_text

BANNED_JARGON_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("ADR 010 reference", re.compile(r"(?i)\bADR[\s-]*0?10\b")),
    ("lettered Client A-E label", re.compile(r"(?i)\bClient\s+[A-E]\b")),
    ("lettered Engagement A-E label", re.compile(r"(?i)\bEngagement\s+[A-E]\b")),
    ("numbered Project N reference", re.compile(r"(?i)\bProjects?\s+#?\d+\b")),
    ("build Slice N reference", re.compile(r"(?i)\bSlices?\s+\d+(?:\.\d+)?\b")),
    ("internal gate code", re.compile(r"\bG-[A-Z]{3,}\b")),
)

_IMAGE_SLOT_RE = re.compile(r"!\[[^\]]+\]\([^)]+\)")
_HEADING_LIMITS_RE = re.compile(r"(?im)^##+\s+Limits\b")
_HEADING_QUICKSTART_RE = re.compile(
    r"(?im)^##+\s+(?:Quickstart|Quick\s+checks|Getting\s+started)\b"
)
_HEADING_PREREQ_RE = re.compile(r"(?im)^(?:##+|###+|\*\*)\s*Prerequisites\b")
_UNFILLED_PLACEHOLDER_RE = re.compile(r"<(?:repo-slug|Fictional Company Name|seed-id)>")


def lint_project_readme(text: str, *, extra_terms: Path | None = None) -> list[str]:
    """Return a list of hygiene violations in a consumer project's README.md."""
    if extra_terms is not None and not check_text("", extra_terms):
        raise ValueError("external README lint policy unavailable")

    errors: list[str] = []

    if _UNFILLED_PLACEHOLDER_RE.search(text):
        errors.append("unfilled_placeholder: replace template <...> placeholders before publishing")

    if "Demo · fictional client" not in text:
        errors.append("demo_label: missing 'Demo · fictional client' notice near the top")

    if not _IMAGE_SLOT_RE.search(text):
        errors.append("screenshot: include at least one UI screenshot or diagram (![alt](path))")

    if not _HEADING_QUICKSTART_RE.search(text):
        errors.append("quickstart_section: include a '## Quickstart' section")

    if not _HEADING_PREREQ_RE.search(text):
        errors.append("prerequisites_section: list tool version Prerequisites")

    if not _HEADING_LIMITS_RE.search(text):
        errors.append("limits_section: include an honest '## Limits' section")

    line_matched_external = False
    for lineno, line in enumerate(text.splitlines(), 1):
        for label, pattern in BANNED_JARGON_PATTERNS:
            if pattern.search(line):
                errors.append(f"internal_jargon:{lineno}: found {label}")
        if extra_terms is not None and not check_text(line, extra_terms):
            line_matched_external = True
            errors.append(f"internal_jargon:{lineno}: matched external policy term")

    if (
        extra_terms is not None
        and not line_matched_external
        and not check_text(" ".join(text.split()), extra_terms)
    ):
        errors.append("internal_jargon:0: matched external policy term")

    return errors
