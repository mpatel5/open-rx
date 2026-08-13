"""Cross-origin session cookie flags for Vercel → Render deploys."""

from backend.services.identity.platform_csrf import csrf_cookie_flags
from backend.services.identity.platform_sessions import session_cookie_flags


def test_secure_session_cookies_use_samesite_none():
    flags = session_cookie_flags(secure=True)
    assert flags["secure"] is True
    assert flags["samesite"] == "none"
    assert flags["httponly"] is True


def test_insecure_local_session_cookies_use_samesite_lax():
    flags = session_cookie_flags(secure=False)
    assert flags["secure"] is False
    assert flags["samesite"] == "lax"


def test_csrf_cookie_flags_match_session_policy():
    assert csrf_cookie_flags(secure=True)["samesite"] == "none"
    assert csrf_cookie_flags(secure=False)["samesite"] == "lax"
