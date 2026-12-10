#!/usr/bin/env python3
"""Repository secret scanner.

Blocks commits that contain credentials. Combines:
  1. Known provider token patterns (Telegram bot tokens, Discord webhooks,
     GitHub tokens, AWS keys, private key headers).
  2. High-entropy strings assigned to secret-looking variable names.

Run standalone:  python scripts/scan_secrets.py [paths...]
"""

from __future__ import annotations

import math
import re
import sys
from collections.abc import Iterator
from pathlib import Path

# --- Known provider patterns -------------------------------------------------

KNOWN_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"api\.telegram\.org/bot\d{6,}:[A-Za-z0-9_-]{30,}", "Telegram bot token"),
    (r"discord(?:app)?\.com/api/webhooks/\d+/[\w-]{60,}", "Discord webhook URL"),
    (r"gh[pousr]_[A-Za-z0-9]{36,}", "GitHub token"),
    (r"github_pat_[A-Za-z0-9_]{50,}", "GitHub fine-grained token"),
    (r"AKIA[0-9A-Z]{16}", "AWS access key id"),
    (r"(?i)aws_secret_access_key\s*=\s*['\"][A-Za-z0-9/+=]{40}['\"]", "AWS secret key"),
    (r"xox[baprs]-[A-Za-z0-9-]{10,}", "Slack token"),
    (r"sk-[A-Za-z0-9]{32,}", "OpenAI-style API key"),
    (r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "Private key block"),
    (r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}", "JWT"),
)

# --- Secret-ish assignment names ---------------------------------------------

SECRET_NAME_RE = re.compile(
    r"(?i)\b(api[_-]?key|secret|token|password|passwd|pwd|webhook|credential"
    r"|bot[_-]?token|auth)\b"
)

ASSIGNMENT_RE = re.compile(
    r"""(?P<name>[A-Za-z_][A-Za-z0-9_]*)\s*[:=]\s*['"](?P<value>[^'"]{12,})['"]"""
)

# Values that are clearly placeholders, not secrets.
ALLOWED_VALUE_PATTERNS: tuple[str, ...] = (
    r"^\$",
    r"^\{",
    r"^<",
    r"^\$\{",
    r"^%",
    r"^\*+$",
    r"^x+$",
    r"^changeme$",
    r"^your[-_ ]",
    r"^replace",
    r"^example",
    r"^dummy",
    r"^placeholder",
    r"^todo",
    r"^none$",
    r"^null$",
    r"^true$",
    r"^false$",
    r"^localhost",
    r"^https?://(localhost|127\.0\.0\.1)",
    r"^dwatch",
    r"^docker_watch",
)

#: Known public example credentials used by the test-suite to prove that the
#: redaction rules work. They grant access to nothing.
#:
#: - ``AKIAIOSFODNN7EXAMPLE`` is the example key published by Amazon.
#: - The remaining values are shapes invented for the tests.
KNOWN_TEST_FIXTURES: tuple[str, ...] = (
    "AKIAIOSFODNN7EXAMPLE",
    "ghp_abcdefghijklmnopqrstuvwxyz0123456789",
    "s3cr3tvalue12345",
    "hunter2hunter2",
    "xoxb-1234567890-abcdefghijkl",
)

TEXT_EXTENSIONS = {
    ".py",
    ".toml",
    ".yml",
    ".yaml",
    ".json",
    ".md",
    ".txt",
    ".cfg",
    ".ini",
    ".sh",
    ".env",
    ".example",
    "",
}

SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    "dist",
    "build",
    ".mypy_cache",
    ".ruff_cache",
}

MIN_ENTROPY = 3.5


def shannon_entropy(value: str) -> float:
    """Return the Shannon entropy of a string in bits per character."""
    if not value:
        return 0.0
    counts: dict[str, int] = {}
    for char in value:
        counts[char] = counts.get(char, 0) + 1
    length = len(value)
    return -sum((count / length) * math.log2(count / length) for count in counts.values())


def is_placeholder(value: str) -> bool:
    """Return True when the value looks like a documented placeholder."""
    lowered = value.lower().strip()
    if not lowered:
        return True
    if value in KNOWN_TEST_FIXTURES:
        return True
    return any(re.match(pattern, lowered) for pattern in ALLOWED_VALUE_PATTERNS)


def iter_files(paths: list[Path]) -> Iterator[Path]:
    """Yield candidate text files from the given paths."""
    for path in paths:
        if path.is_file():
            yield path
            continue
        for candidate in path.rglob("*"):
            if not candidate.is_file():
                continue
            if any(part in SKIP_DIRS for part in candidate.parts):
                continue
            if candidate.suffix.lower() not in TEXT_EXTENSIONS:
                continue
            yield candidate


def scan_file(path: Path) -> list[str]:
    """Return a list of findings for one file."""
    try:
        content = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []

    findings: list[str] = []

    for pattern, label in KNOWN_PATTERNS:
        for match in re.finditer(pattern, content):
            if match.group(0) in KNOWN_TEST_FIXTURES:
                continue
            line_no = content.count("\n", 0, match.start()) + 1
            findings.append(f"{path}:{line_no}: possible {label}")

    for line_no, line in enumerate(content.splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith("#") or stripped.startswith("//"):
            continue
        for match in ASSIGNMENT_RE.finditer(line):
            name = match.group("name")
            value = match.group("value")
            if not SECRET_NAME_RE.search(name):
                continue
            if is_placeholder(value):
                continue
            if shannon_entropy(value) >= MIN_ENTROPY:
                findings.append(
                    f"{path}:{line_no}: high-entropy value assigned to secret-like name '{name}'"
                )

    return findings


def main(argv: list[str]) -> int:
    """Scan the repository and report findings."""
    targets = [Path(arg) for arg in argv[1:]] or [Path()]
    findings: list[str] = []
    for path in iter_files(targets):
        findings.extend(scan_file(path))

    if findings:
        print("Secret scan FAILED:")
        for finding in findings:
            print(f"  - {finding}")
        print(
            "\nRemove the credential, or move it to an environment variable "
            "and document it in .env.example."
        )
        return 1

    print("Secret scan passed: no credentials detected.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
