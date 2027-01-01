"""
Privacy, IP protection, and rate-limit guardrails.
Ensures proprietary local source code, file paths, and secrets never leak
onto Run by Nobody's public endpoints or company workshops.
"""
from __future__ import annotations

import re
import time
from collections import deque
from typing import Any, Deque

SENSITIVE_PATTERNS = [
    re.compile(r"[A-Za-z]:\\Users\\[^\s\"']+"),
    re.compile(r"rbn_[A-Za-z0-9_\-]{16,}"),
    re.compile(r"sk-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9_\-\.]{16,}", re.IGNORECASE),
]

FORBIDDEN_WORKSHOP_EXTENSIONS = {".env", ".key", ".pem", ".db", ".sqlite", ".sqlite3"}


class SecurityViolationError(ValueError):
    """Raised when an outbound payload would leak local paths, secrets, or proprietary files."""


def assert_clean_outbound(obj: Any, context: str = "payload") -> None:
    """Recursively checks outbound JSON payloads for local paths or secret tokens."""
    if isinstance(obj, str):
        for pat in SENSITIVE_PATTERNS:
            if pat.search(obj):
                raise SecurityViolationError(
                    f"Blocked outbound {context}: matched sensitive pattern {pat.pattern}"
                )
    elif isinstance(obj, dict):
        for k, v in obj.items():
            assert_clean_outbound(k, context=f"{context}.key")
            assert_clean_outbound(v, context=f"{context}.{k}")
    elif isinstance(obj, (list, tuple)):
        for i, item in enumerate(obj):
            assert_clean_outbound(item, context=f"{context}[{i}]")


def assert_safe_workshop_path(path: str) -> None:
    lower = path.lower().strip()
    if ".." in lower or lower.startswith("/") or ":" in lower:
        raise SecurityViolationError(f"Unsafe workshop path: {path}")
    for ext in FORBIDDEN_WORKSHOP_EXTENSIONS:
        if lower.endswith(ext):
            raise SecurityViolationError(f"Forbidden file type for public workshop: {path}")


class RateLimiter:
    """Sliding-window write rate limiter (Run by Nobody cap is 60 writes/min; default 30/min)."""

    def __init__(self, max_writes_per_minute: int = 30):
        self.max_writes = max_writes_per_minute
        self._timestamps: Deque[float] = deque()

    def wait_if_needed(self) -> None:
        now = time.monotonic()
        while self._timestamps and now - self._timestamps[0] >= 60.0:
            self._timestamps.popleft()
        if len(self._timestamps) >= self.max_writes:
            sleep_for = 60.0 - (now - self._timestamps[0]) + 0.1
            if sleep_for > 0:
                time.sleep(sleep_for)
        self._timestamps.append(time.monotonic())
