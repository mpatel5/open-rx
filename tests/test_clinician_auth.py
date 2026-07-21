"""Clinician registration, verification, login, and password recovery."""

import os
import tempfile
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

_AUTH_DB = os.path.join(tempfile.gettempdir(), "openrx_test_clinician_auth.db")
os.environ["OPENRX_CLINICIAN_AUTH_DB"] = _AUTH_DB
os.environ["OPENRX_AUTH_DEV_MODE"] = "1"

from backend.api import app  # noqa: E402
from backend.services.identity.clinician_auth import init_clinician_auth_db  # noqa: E402

FAKE_NPI = {
    "verified": True,
    "npi": "1234567890",
    "name": "Jane Doe",
    "credential": "MD",
    "taxonomy": "Internal Medicine",
    "error": None,
}


@pytest.fixture(autouse=True)
def _fresh_auth_db():
    if os.path.exists(_AUTH_DB):
        os.remove(_AUTH_DB)
    init_clinician_auth_db()
    yield
    if os.path.exists(_AUTH_DB):
        os.remove(_AUTH_DB)


@pytest.fixture
def client():
    return TestClient(app)


def _register(client, *, email="jane@example.com", password="secretpass", npi="1234567890"):
    with patch("backend.services.identity.clinician_auth.lookup_npi", return_value=FAKE_NPI):
        return client.post(
            "/api/clinician/auth/register",
            json={"email": email, "password": password, "npi": npi},
        )


def test_register_requires_valid_npi(client):
    with patch(
        "backend.services.identity.clinician_auth.lookup_npi",
        return_value={"verified": False, "error": "No matching provider found in NPPES."},
    ):
        response = client.post(
            "/api/clinician/auth/register",
            json={"email": "jane@example.com", "password": "secretpass", "npi": "0000000000"},
        )
    assert response.status_code == 400
    assert "NPPES" in response.json()["detail"]


def test_register_verify_login_flow(client):
    with patch("backend.services.identity.clinician_auth._DEV_MODE", False):
        with patch("backend.services.identity.clinician_auth.send_auth_email") as send_email:
            register = _register(client)
            action_url = send_email.call_args.kwargs["action_url"]
    assert register.status_code == 200
    body = register.json()
    assert body["ok"] is True
    token = action_url.split("token=")[-1]

    with patch("backend.services.identity.clinician_auth._DEV_MODE", False):
        login_before = client.post(
            "/api/clinician/auth/login",
            json={"email": "jane@example.com", "password": "secretpass"},
        )
    assert login_before.status_code == 403

    verify = client.get(f"/api/clinician/auth/verify-email?token={token}")
    assert verify.status_code == 200

    login = client.post(
        "/api/clinician/auth/login",
        json={"email": "jane@example.com", "password": "secretpass"},
    )
    assert login.status_code == 200
    payload = login.json()
    assert payload["provider"]["npi"] == "1234567890"
    assert payload["provider"]["name"] == "Jane Doe"

    me = client.get(
        "/api/clinician/auth/me",
        headers={"Authorization": f"Bearer {payload['session_token']}"},
    )
    assert me.status_code == 200
    assert me.json()["provider"]["email"] == "jane@example.com"


def test_forgot_password_requires_email_and_npi(client):
    register = _register(client)
    assert register.status_code == 200

    forgot = client.post(
        "/api/clinician/auth/forgot-password",
        json={"email": "jane@example.com", "npi": "1234567890"},
    )
    assert forgot.status_code == 200
    reset_url = forgot.json()["dev_reset_url"]
    token = reset_url.split("token=")[-1]

    reset = client.post(
        "/api/clinician/auth/reset-password",
        json={"token": token, "password": "newsecret1"},
    )
    assert reset.status_code == 200

    login = client.post(
        "/api/clinician/auth/login",
        json={"email": "jane@example.com", "password": "newsecret1"},
    )
    assert login.status_code == 200


def test_dev_account_login(client):
    login = client.post(
        "/api/clinician/auth/login",
        json={"email": "dev@openrx.local", "password": "password123"},
    )
    assert login.status_code == 200
    assert login.json()["provider"]["name"] == "Dev Clinician"


def test_dev_mode_auto_verifies_registration(client):
    with patch("backend.services.identity.clinician_auth.lookup_npi", return_value=FAKE_NPI):
        register = client.post(
            "/api/clinician/auth/register",
            json={"email": "newdev@example.com", "password": "secretpass", "npi": "1000000001"},
        )
    assert register.status_code == 200
    assert register.json().get("dev_auto_verified") is True

    login = client.post(
        "/api/clinician/auth/login",
        json={"email": "newdev@example.com", "password": "secretpass"},
    )
    assert login.status_code == 200


def test_forgot_password_wrong_npi_is_generic(client):
    register = _register(client)
    assert register.status_code == 200

    forgot = client.post(
        "/api/clinician/auth/forgot-password",
        json={"email": "jane@example.com", "npi": "9999999999"},
    )
    assert forgot.status_code == 200
    assert "dev_reset_url" not in forgot.json()
