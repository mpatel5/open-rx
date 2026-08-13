"""HTTP-only cookie session helpers for unified platform authentication."""

from __future__ import annotations

import os

from fastapi import Request, Response

SESSION_COOKIE_NAME = "openrx_session"
SESSION_TTL_SECONDS = 60 * 60 * 24 * 30


def session_cookie_secure() -> bool:
    if os.environ.get("OPENRX_SESSION_SECURE", "").strip().lower() in {"1", "true", "yes"}:
        return True
    return os.environ.get("OPENRX_AUTH_DEV_MODE", "1") != "1"


def session_cookie_flags(*, secure: bool | None = None) -> dict[str, str | bool | int]:
    use_secure = session_cookie_secure() if secure is None else secure
    # Vercel (frontend) → Render (API) is cross-site. Browsers only send the
    # session cookie on credentialed fetch when SameSite=None; Secure is required
    # for None. Local http://localhost keeps Lax (None is rejected without Secure).
    return {
        "httponly": True,
        "secure": use_secure,
        "samesite": "none" if use_secure else "lax",
        "max_age": SESSION_TTL_SECONDS,
        "path": "/",
    }


def read_session_token(request: Request) -> str | None:
    value = request.cookies.get(SESSION_COOKIE_NAME)
    return value.strip() if value else None


def set_session_cookie(response: Response, session_token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE_NAME,
        session_token,
        **session_cookie_flags(),
    )


def clear_session_cookie(response: Response) -> None:
    secure = session_cookie_secure()
    response.delete_cookie(
        SESSION_COOKIE_NAME,
        path="/",
        secure=secure,
        samesite="none" if secure else "lax",
    )


def read_csrf_token(request: Request) -> str | None:
    from backend.services.identity.platform_csrf import CSRF_COOKIE_NAME

    value = request.cookies.get(CSRF_COOKIE_NAME)
    return value.strip() if value else None
