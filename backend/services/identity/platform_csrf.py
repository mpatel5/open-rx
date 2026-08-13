"""CSRF protection for cookie-based platform authentication."""

from __future__ import annotations

import hashlib
import secrets

CSRF_COOKIE_NAME = "openrx_csrf"
CSRF_HEADER_NAME = "X-CSRF-Token"


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def csrf_cookie_flags(*, secure: bool) -> dict[str, str | bool | int]:
    # Match session cookies: cross-origin SPA needs SameSite=None + Secure.
    return {
        "httponly": False,
        "secure": secure,
        "samesite": "none" if secure else "lax",
        "max_age": 60 * 60 * 24,
        "path": "/",
    }


def validate_csrf(*, cookie_value: str | None, header_value: str | None) -> bool:
    cookie = (cookie_value or "").strip()
    header = (header_value or "").strip()
    if not cookie or not header:
        return False
    return secrets.compare_digest(cookie, header)
