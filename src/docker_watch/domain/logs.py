"""Log classification rules.

Kept separate from the Docker adapter so the matching rules can be tuned and
tested without touching the engine.
"""

from __future__ import annotations

import re

# Patterns that indicate a line worth escalating. Matching is case-insensitive
# because applications are inconsistent about capitalisation.
ERROR_PATTERNS: tuple[str, ...] = (
    r"\bERROR\b",
    r"\bCRITICAL\b",
    r"\bFATAL\b",
    r"\bException\b",
    r"\bTraceback\b",
    r"\bpanic:",
    r"\bsegfault\b",
    r"\bout of memory\b",
    r"\boom[-_ ]killed\b",
)

_COMPILED = re.compile("|".join(ERROR_PATTERNS), re.IGNORECASE)

# Prefixes that mark a structured log level field, e.g. "2026-01-01T00:00:00Z ERROR".
_LEVEL_FIELD_RE = re.compile(
    r"(?i)^\s*(?:\[?[\w.-]+\]?\s+){0,3}?(?:level|lvl|severity)\s*[=:]\s*"
    r"['\"]?(?P<level>\w+)['\"]?\s*$"
)

_ERROR_LEVELS = frozenset({"error", "err", "critical", "crit", "fatal", "panic", "severe"})


def is_error_line(line: str) -> bool:
    """Return True when the line looks like an error.

    A line matches when it contains a known error keyword, or when it carries
    a structured severity field set to an error level.
    """
    if not line:
        return False

    if _COMPILED.search(line):
        return True

    level_match = _LEVEL_FIELD_RE.search(line)
    return bool(level_match and level_match.group("level").lower() in _ERROR_LEVELS)


def filter_error_lines(lines: list[str]) -> list[str]:
    """Return only the lines that look like errors, preserving order."""
    return [line for line in lines if is_error_line(line)]
