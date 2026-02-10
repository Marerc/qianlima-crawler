from __future__ import annotations

import re

SENSITIVE_PATTERNS = [
    re.compile(r"(Admin-Token=)[^;\s]+", re.IGNORECASE),
    re.compile(r"(token=)[^;\s]+", re.IGNORECASE),
    re.compile(r"(cookie=)[^;\s]+", re.IGNORECASE),
]


def sanitize_text(value: str) -> str:
    text = str(value or "")
    for pattern in SENSITIVE_PATTERNS:
        text = pattern.sub(r"\1***", text)
    return text
