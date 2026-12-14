"""Security helpers.

Central place for anything that must not leak: tokens, webhook URLs and
arbitrary payloads that may embed credentials.
"""

from __future__ import annotations

import re

REDACTED = "[REDACTED]"

# Matches the credential portion of the most common secret carriers.
_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(api\.telegram\.org/bot)(\d{6,}:[A-Za-z0-9_-]{20,})"), r"\1" + REDACTED),
    # A bare Telegram token: a numeric bot id, a colon, then the secret.
    (re.compile(r"\b(\d{6,}):([A-Za-z0-9_-]{20,})\b"), r"\1:" + REDACTED),
    (
        re.compile(r"(discord(?:app)?\.com/api/webhooks/\d+/)([\w-]{20,})"),
        r"\1" + REDACTED,
    ),
    # A bare Discord webhook secret.
    (re.compile(r"(discord(?:app)?\.com/api/webhooks/\d+/)([^\s\"']+)"), r"\1" + REDACTED),
    (re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{20,})\b"), REDACTED),
    (re.compile(r"\b(AKIA[0-9A-Z]{16})\b"), REDACTED),
    (re.compile(r"(?i)\b(xox[baprs]-[A-Za-z0-9-]{10,})\b"), REDACTED),
    # Key/value assignments such as `token="..."` or `api_key: ...`.
    #
    # The label, the separator and the optional quotes are three separate
    # groups so that the closing quote of a quoted value is never captured as
    # part of the value. Folding them into one group leaves the quote inside
    # the redacted span, which breaks the value out of the replacement.
    (re.compile(r"(?i)(token)([\"']?\s*[:=]\s*[\"']?)([^\"'\s,&}\]]+)"), r"\1\2" + REDACTED),
    (re.compile(r"(?i)(api[_-]?key)([\"']?\s*[:=]\s*[\"']?)([^\"'\s,&}\]]+)"), r"\1\2" + REDACTED),
    (re.compile(r"(?i)(password)([\"']?\s*[:=]\s*[\"']?)([^\"'\s,&}\]]+)"), r"\1\2" + REDACTED),
    (re.compile(r"(?i)(secret)([\"']?\s*[:=]\s*[\"']?)([^\"'\s,&}\]]+)"), r"\1\2" + REDACTED),
)


def redact(text: str) -> str:
    """Remove credential-looking substrings from a message."""
    if not text:
        return text

    result = text
    for pattern, replacement in _PATTERNS:
        result = pattern.sub(replacement, result)
    return result


def mask_secret(value: str, keep_prefix: int = 4, keep_suffix: int = 2) -> str:
    """Mask a secret so it can be shown without disclosing it."""
    if not value:
        return ""
    if len(value) <= keep_prefix + keep_suffix:
        return "*" * len(value)
    return f"{value[:keep_prefix]}...{value[-keep_suffix:]}"
