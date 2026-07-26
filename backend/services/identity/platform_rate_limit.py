"""Simple in-memory rate limiting for platform authentication endpoints."""

from __future__ import annotations

import time
from collections import defaultdict
from threading import Lock

_LOCK = Lock()
_ATTEMPTS: dict[str, list[float]] = defaultdict(list)

DEFAULT_WINDOW_SECONDS = 15 * 60
DEFAULT_MAX_ATTEMPTS = 20


class RateLimitError(Exception):
    def __init__(self, message: str = "Too many attempts. Try again later."):
        super().__init__(message)
        self.status_code = 429


def _purge_old(entries: list[float], *, now: float, window_seconds: int) -> list[float]:
    cutoff = now - window_seconds
    return [stamp for stamp in entries if stamp >= cutoff]


def check_rate_limit(
    key: str,
    *,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    window_seconds: int = DEFAULT_WINDOW_SECONDS,
) -> None:
    clean = (key or "").strip().lower()
    if not clean:
        return

    now = time.time()
    with _LOCK:
        recent = _purge_old(_ATTEMPTS[clean], now=now, window_seconds=window_seconds)
        if len(recent) >= max_attempts:
            raise RateLimitError()
        recent.append(now)
        _ATTEMPTS[clean] = recent


def reset_rate_limit(key: str) -> None:
    clean = (key or "").strip().lower()
    if not clean:
        return
    with _LOCK:
        _ATTEMPTS.pop(clean, None)
