"""Secret and credential detection for Persistent Memory (M8).

Provides lightweight application-level protection against accidentally storing
sensitive credentials, passwords, private keys, or API tokens into long-term memory.

Limitations:
- This is a heuristic pattern-matching safeguard, not an exhaustive cryptographic auditor.
- It detects common formats (API keys, passwords, private keys, bearer tokens, JWTs).
- It does not prevent user-described non-standard secrets without recognizable patterns.
"""

from __future__ import annotations

import re

# Compiled regex patterns for common sensitive token formats
_SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "Private Key",
        re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----", re.IGNORECASE),
    ),
    (
        "OpenAI API Key",
        re.compile(r"\bsk-[a-zA-Z0-9_\-]{20,}\b"),
    ),
    (
        "GitHub Token",
        re.compile(r"\bgh[pousr]_[a-zA-Z0-9]{20,}\b"),
    ),
    (
        "AWS Access Key",
        re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    ),
    (
        "Slack Token",
        re.compile(r"\bxox[baprs]-[0-9a-zA-Z\-]{10,}\b"),
    ),
    (
        "Bearer / Auth Token",
        re.compile(r"\bbearer\s+[a-zA-Z0-9\-._~+/]{20,}={0,2}\b", re.IGNORECASE),
    ),
    (
        "JSON Web Token (JWT)",
        re.compile(r"\bey[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
    ),
    (
        "Explicit Password Assignment",
        re.compile(r"\b(password|passwd|pwd)\s*[:=]\s*['\"]?\S{4,}['\"]?", re.IGNORECASE),
    ),
    (
        "Explicit API/Secret Key Assignment",
        re.compile(
            r"\b(api[_-]?key|secret[_-]?key|client[_-]?secret)\s*[:=]\s*['\"]?[a-zA-Z0-9_\-]{12,}['\"]?",
            re.IGNORECASE,
        ),
    ),
]


def detect_secrets(text: str) -> tuple[bool, str]:
    """Check if the provided text appears to contain sensitive secrets or credentials.

    Args:
        text: Input string to inspect.

    Returns:
        tuple[bool, str]: (is_secret_detected, description_or_reason)
    """
    if not text:
        return False, ""

    for label, pattern in _SECRET_PATTERNS:
        if pattern.search(text):
            return True, f"Text appears to contain sensitive {label}. Storing secrets in memory is prohibited."

    return False, ""
