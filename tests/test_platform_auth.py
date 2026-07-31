"""Unified platform authentication with cookie-backed sessions."""

import os
import tempfile
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

_PLATFORM_AUTH_DB = os.path.join(tempfile.gettempdir(), "openrx_test_platform_auth.db")
os.environ["OPENRX_PLATFORM_AUTH_DB"] = _PLATFORM_AUTH_DB
os.environ["OPENRX_AUTH_DEV_MODE"] = "1"
os.environ["OPENRX_DEV_PLATFORM_EMAIL"] = "platform@openrx.local"
os.environ["OPENRX_DEV_PLATFORM_PASSWORD"] = "password123"
os.environ.pop("OPENRX_GOOGLE_CLIENT_ID", None)
os.environ.pop("OPENRX_MICROSOFT_CLIENT_ID", None)

from backend.api import app  # noqa: E402
from backend.services.identity.platform_auth import (  # noqa: E402
    create_verified_account,
    init_platform_auth_db,
)


@pytest.fixture(autouse=True)
def _fresh_platform_auth_db():
    if os.path.exists(_PLATFORM_AUTH_DB):
        os.remove(_PLATFORM_AUTH_DB)
    init_platform_auth_db()
    yield
    if os.path.exists(_PLATFORM_AUTH_DB):
        os.remove(_PLATFORM_AUTH_DB)


@pytest.fixture
def client():
    return TestClient(app)


def _load_csrf(client):
    response = client.get("/api/auth/oauth-config")
    assert response.status_code == 200
    payload = response.json()
    return {"X-CSRF-Token": payload["csrf_token"]}


def test_oauth_config_exposes_providers(client):
    response = client.get("/api/auth/oauth-config")
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["google_enabled"] is True
    assert payload["microsoft_enabled"] is True
    assert payload["dev_oauth"] is True
    assert payload["csrf_token"]
    assert "openrx_csrf" in response.cookies


def test_oauth_config_reuses_csrf_cookie(client):
    first = client.get("/api/auth/oauth-config")
    assert first.status_code == 200
    token1 = first.json()["csrf_token"]

    second = client.get("/api/auth/oauth-config")
    assert second.status_code == 200
    assert second.json()["csrf_token"] == token1


def test_dev_oauth_creates_session_cookie(client):
    headers = _load_csrf(client)
    response = client.post(
        "/api/auth/oauth/dev",
        json={"provider": "google"},
        headers=headers,
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["user"]["email"] == "dev-google@openrx.local"
    assert "session_token" not in payload
    assert "openrx_session" in response.cookies

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["email"] == "dev-google@openrx.local"


@patch("backend.services.identity.platform_auth.verify_google_id_token")
def test_google_oauth_creates_session_cookie(mock_verify, client):
    os.environ["OPENRX_GOOGLE_CLIENT_ID"] = "google-client-id"
    mock_verify.return_value = {
        "email": "user@example.com",
        "subject": "google-subject-1",
        "name": "Google User",
    }
    try:
        headers = _load_csrf(client)
        response = client.post(
            "/api/auth/oauth",
            json={"provider": "google", "id_token": "fake-google-token"},
            headers=headers,
        )
    finally:
        os.environ.pop("OPENRX_GOOGLE_CLIENT_ID", None)

    assert response.status_code == 200
    assert response.json()["method"] == "google"
    assert "openrx_session" in response.cookies
    assert client.get("/api/auth/me").status_code == 200


@patch("backend.services.identity.platform_auth.verify_microsoft_id_token")
def test_microsoft_oauth_creates_session_cookie(mock_verify, client):
    os.environ["OPENRX_MICROSOFT_CLIENT_ID"] = "microsoft-client-id"
    mock_verify.return_value = {
        "email": "user@example.com",
        "subject": "microsoft-subject-1",
        "name": "Microsoft User",
    }
    try:
        headers = _load_csrf(client)
        response = client.post(
            "/api/auth/oauth",
            json={"provider": "microsoft", "id_token": "fake-microsoft-token"},
            headers=headers,
        )
    finally:
        os.environ.pop("OPENRX_MICROSOFT_CLIENT_ID", None)

    assert response.status_code == 200
    assert response.json()["method"] == "microsoft"
    assert "openrx_session" in response.cookies


def test_email_login_with_verified_account(client):
    create_verified_account(
        email="verified@example.com",
        password="secretpass",
        display_name="Verified User",
    )
    headers = _load_csrf(client)
    response = client.post(
        "/api/auth/login",
        json={"email": "verified@example.com", "password": "secretpass"},
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json()["user"]["email"] == "verified@example.com"
    assert "openrx_session" in response.cookies


def test_email_login_requires_verification(client):
    with patch("backend.services.identity.platform_auth.send_auth_email"):
        created = create_verified_account(
            email="pending@example.com",
            password="secretpass",
            send_verification=True,
        )
    assert created["verified"] is False

    headers = _load_csrf(client)
    response = client.post(
        "/api/auth/login",
        json={"email": "pending@example.com", "password": "secretpass"},
        headers=headers,
    )
    assert response.status_code == 403

    token = created["dev_verify_url"].split("token=")[-1]
    verify = client.get(f"/api/auth/verify-email?token={token}")
    assert verify.status_code == 200

    headers = _load_csrf(client)
    login = client.post(
        "/api/auth/login",
        json={"email": "pending@example.com", "password": "secretpass"},
        headers=headers,
    )
    assert login.status_code == 200


def test_forgot_and_reset_password(client):
    create_verified_account(email="reset@example.com", password="oldsecret1")
    headers = _load_csrf(client)
    login = client.post(
        "/api/auth/login",
        json={"email": "reset@example.com", "password": "oldsecret1"},
        headers=headers,
    )
    assert login.status_code == 200

    with patch("backend.services.identity.platform_auth.send_auth_email") as send_email:
        forgot = client.post(
            "/api/auth/forgot-password",
            json={"email": "reset@example.com"},
            headers=_load_csrf(client),
        )
        reset_url = forgot.json()["dev_reset_url"]
    assert forgot.status_code == 200
    token = reset_url.split("token=")[-1]

    reset = client.post(
        "/api/auth/reset-password",
        json={"token": token, "password": "newsecret1"},
        headers=_load_csrf(client),
    )
    assert reset.status_code == 200

    me = client.get("/api/auth/me")
    assert me.status_code == 401

    headers = _load_csrf(client)
    login = client.post(
        "/api/auth/login",
        json={"email": "reset@example.com", "password": "newsecret1"},
        headers=headers,
    )
    assert login.status_code == 200


def test_logout_clears_session(client):
    headers = _load_csrf(client)
    client.post("/api/auth/oauth/dev", json={"provider": "google"}, headers=headers)
    assert client.get("/api/auth/me").status_code == 200

    logout = client.post("/api/auth/logout", headers=_load_csrf(client))
    assert logout.status_code == 200
    assert client.get("/api/auth/me").status_code == 401


def test_expired_session_rejected(client):
    headers = _load_csrf(client)
    login = client.post("/api/auth/oauth/dev", json={"provider": "google"}, headers=headers)
    assert login.status_code == 200
    session_cookie = client.cookies.get("openrx_session")
    assert session_cookie

    import sqlite3
    from backend.services.identity.platform_auth import _db_path, _hash_token

    expired = (datetime.now(timezone.utc) - timedelta(hours=1)).replace(microsecond=0).isoformat()
    with sqlite3.connect(str(_db_path())) as conn:
        conn.execute(
            "UPDATE platform_sessions SET expires_at = ? WHERE token_hash = ?",
            (expired, _hash_token(session_cookie)),
        )
        conn.commit()

    assert client.get("/api/auth/me").status_code == 401


def test_invalid_session_rejected(client):
    client.cookies.set("openrx_session", "not-a-real-session")
    assert client.get("/api/auth/me").status_code == 401


def test_csrf_required_on_mutations(client):
    response = client.post(
        "/api/auth/login",
        json={"email": "platform@openrx.local", "password": "password123"},
    )
    assert response.status_code == 403


def test_rate_limit_login(client):
    create_verified_account(email="ratelimit@example.com", password="secretpass")
    for _ in range(20):
        client.post(
            "/api/auth/login",
            json={"email": "ratelimit@example.com", "password": "wrong-password"},
            headers=_load_csrf(client),
        )
    response = client.post(
        "/api/auth/login",
        json={"email": "ratelimit@example.com", "password": "wrong-password"},
        headers=_load_csrf(client),
    )
    assert response.status_code == 429


def test_dev_platform_password_login(client):
    headers = _load_csrf(client)
    response = client.post(
        "/api/auth/login",
        json={"email": "platform@openrx.local", "password": "password123"},
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json()["user"]["email"] == "platform@openrx.local"
