"""Global token-bucket style rate limit for RxNorm HTTP calls."""

from __future__ import annotations

import threading
import time

_lock = threading.Lock()
_last_request_at = 0.0


def wait_for_rxnorm_slot(interval_seconds: float) -> None:
    """Sleep only when needed so concurrent workers share one polite interval."""
    global _last_request_at

    if interval_seconds <= 0:
        return

    with _lock:
        now = time.monotonic()
        wait = interval_seconds - (now - _last_request_at)
        if wait > 0:
            time.sleep(wait)
        _last_request_at = time.monotonic()
