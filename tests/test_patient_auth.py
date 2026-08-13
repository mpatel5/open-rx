"""Patient OAuth sign-in and session management."""

import os
import tempfile
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

_PATIENT_AUTH_DB = os.path.join(tempfile.gettempdir(), "openrx_test_patient_auth.db")
os.environ["OPENRX_PATIENT_AUTH_DB"] = _PATIENT_AUTH_DB
os.environ["OPENRX_AUTH_DEV_MODE"] = "1"
os.environ["OPENRX_DEV_PATIENT_EMAIL"] = "dev@openrx.local"
os.environ["OPENRX_DEV_PATIENT_PASSWORD"] = "password123"
os.environ.pop("OPENRX_GOOGLE_CLIENT_ID", None)
os.environ.pop("OPENRX_APPLE_CLIENT_ID", None)

from backend.api import app  # noqa: E402
from backend.services.identity.patient_auth import init_patient_auth_db  # noqa: E402


@pytest.fixture(autouse=True)
def _fresh_patient_auth_db(monkeypatch):
    monkeypatch.setenv("OPENRX_PATIENT_AUTH_DB", _PATIENT_AUTH_DB)
    if os.path.exists(_PATIENT_AUTH_DB):
        os.remove(_PATIENT_AUTH_DB)
    init_patient_auth_db()
    yield
    if os.path.exists(_PATIENT_AUTH_DB):
        os.remove(_PATIENT_AUTH_DB)


@pytest.fixture
def client():
    return TestClient(app)


def test_oauth_config_exposes_dev_mode(client):
    response = client.get("/api/patient/auth/oauth-config")
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["dev_oauth"] is True
    assert payload["google_enabled"] is True
    assert payload["apple_enabled"] is True
    assert payload["dev_account"]["email"] == "dev@openrx.local"
    assert payload["dev_account"]["password"] == "password123"


def test_dev_patient_oauth_creates_session(client):
    response = client.post("/api/patient/auth/oauth/dev", json={"provider": "patient"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["method"] == "patient"
    assert payload["patient"]["email"] == "dev@openrx.local"
    assert payload["session_token"]


def test_email_registration_creates_account_and_session(client):
    response = client.post(
        "/api/patient/auth/register",
        json={
            "name": "Pat Example",
            "email": "pat@example.com",
            "password": "secretpass",
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["method"] == "email"
    assert payload["patient"]["name"] == "Pat Example"
    assert payload["patient"]["email"] == "pat@example.com"
    assert payload["session_token"]

    me = client.get(
        "/api/patient/auth/me",
        headers={"Authorization": f"Bearer {payload['session_token']}"},
    )
    assert me.status_code == 200
    assert me.json()["patient"]["email"] == "pat@example.com"


def test_email_login_and_duplicate_registration(client):
    account = {
        "name": "Pat Example",
        "email": "pat@example.com",
        "password": "secretpass",
    }
    assert client.post("/api/patient/auth/register", json=account).status_code == 200

    duplicate = client.post("/api/patient/auth/register", json=account)
    assert duplicate.status_code == 409

    wrong_password = client.post(
        "/api/patient/auth/login",
        json={"email": account["email"], "password": "wrong-password"},
    )
    assert wrong_password.status_code == 401

    login = client.post(
        "/api/patient/auth/login",
        json={"email": account["email"], "password": account["password"]},
    )
    assert login.status_code == 200
    assert login.json()["session_token"]


def test_dev_google_oauth_creates_session(client):
    response = client.post("/api/patient/auth/oauth/dev", json={"provider": "google"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["method"] == "google"
    assert payload["session_token"]
    assert payload["patient"]["email"] == "dev-google@openrx.local"

    me = client.get(
        "/api/patient/auth/me",
        headers={"Authorization": f"Bearer {payload['session_token']}"},
    )
    assert me.status_code == 200
    assert me.json()["patient"]["email"] == "dev-google@openrx.local"


def test_dev_apple_oauth_reuses_account(client):
    first = client.post("/api/patient/auth/oauth/dev", json={"provider": "apple"})
    second = client.post("/api/patient/auth/oauth/dev", json={"provider": "apple"})
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["patient"]["email"] == second.json()["patient"]["email"]


@patch("backend.services.identity.patient_auth.verify_google_id_token")
def test_google_oauth_login_with_verified_token(mock_verify, client):
    os.environ["OPENRX_GOOGLE_CLIENT_ID"] = "google-client-id"
    mock_verify.return_value = {
        "email": "patient@example.com",
        "subject": "google-subject-1",
        "name": "Pat Example",
    }
    try:
        response = client.post(
            "/api/patient/auth/oauth",
            json={
                "provider": "google",
                "id_token": "fake-google-token",
            },
        )
    finally:
        os.environ.pop("OPENRX_GOOGLE_CLIENT_ID", None)

    assert response.status_code == 200
    payload = response.json()
    assert payload["patient"]["email"] == "patient@example.com"
    assert payload["method"] == "google"


def test_patient_logout_clears_session(client):
    login = client.post("/api/patient/auth/oauth/dev", json={"provider": "google"})
    token = login.json()["session_token"]

    logout = client.post(
        "/api/patient/auth/logout",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert logout.status_code == 200

    me = client.get(
        "/api/patient/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me.status_code == 401
