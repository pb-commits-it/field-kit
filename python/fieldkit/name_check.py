"""Local confidential resemblance check. No private input leaves this module."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

POLICY_VERSION = "field.name-policy.v1"
DEFAULT_DENYLIST = Path.home() / ".config/field-deployment/denylist.txt"
_SUFFIXES = {"inc", "incorporated", "llc", "ltd", "limited", "corp", "corporation", "plc"}


def _words(text: str) -> list[str]:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    return [w for w in re.findall(r"[^\W_]+", plain) if w not in _SUFFIXES]


def _distance(left: str, right: str) -> int:
    row = list(range(len(right) + 1))
    for i, a in enumerate(left, 1):
        new = [i]
        for j, b in enumerate(right, 1):
            new.append(min(new[-1] + 1, row[j] + 1, row[j - 1] + (a != b)))
        row = new
    return row[-1]


def _phonetic(word: str) -> str:
    groups = {
        c: str(i)
        for i, letters in enumerate(("bfpv", "cgjkqsxz", "dt", "l", "mn", "r"), 1)
        for c in letters
    }
    if not word:
        return ""
    codes = [groups.get(c, "0") for c in word]
    tail = [code for i, code in enumerate(codes[1:], 1) if code != codes[i - 1] and code != "0"]
    return (word[0] + "".join(tail) + "000")[:4]


def check_text(text: str, denylist: Path = DEFAULT_DENYLIST) -> bool:
    """Return only a decision; unreadable/empty policies and ambiguous matches fail."""
    try:
        entries = [
            _words(line)
            for line in denylist.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
        if not entries or any(not entry for entry in entries):
            return False
        words = _words(text)
        compact = "".join(words)
        for entry in entries:
            target = "".join(entry)
            if target in compact:
                return False
            # Compare phrase-sized windows, including punctuation/spacing normalization.
            width = len(entry)
            for size in {width, max(1, width - 1), width + 1}:
                for offset in range(len(words) - size + 1):
                    candidate = "".join(words[offset : offset + size])
                    tolerance = 2 if len(target) >= 9 else 1 if len(target) >= 5 else 0
                    if abs(len(candidate) - len(target)) <= tolerance:
                        if _distance(candidate, target) <= tolerance:
                            return False
                        if len(target) >= 5 and _phonetic(candidate) == _phonetic(target):
                            return False
            if any(word in words for word in entry if len(word) >= 4):
                return False
        return True
    except (OSError, UnicodeError, ValueError):
        return False


def check_bytes(data: bytes, denylist: Path = DEFAULT_DENYLIST) -> bool:
    """Text scans accept UTF-8 only; binary publication requires a reviewed text projection."""
    try:
        return check_text(data.decode("utf-8"), denylist)
    except UnicodeError:
        return False
