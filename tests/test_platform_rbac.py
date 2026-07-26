"""Role-based access control for platform authentication and Knowledge Management APIs."""

import os
import tempfile

import pytest
from fastapi.testclient import TestClient

_PLATFORM_AUTH_DB = os.path.join(tempfile.gettempdir(), "openrx_test_platform_rbac.db")
os.environ["OPENRX_PLATFORM_AUTH_DB"] = _PLATFORM_AUTH_DB
os.environ["OPENRX_AUTH_DEV_MODE"] = "1"
os.environ["OPENRX_DEV_PLATFORM_EMAIL"] = "platform@openrx.local"
os.environ["OPENRX_DEV_PLATFORM_PASSWORD"] = "password123"

from backend.api import app  # noqa: E402
from backend.services.identity.platform_auth import (  # noqa: E402
    account_id_for_email,
    assign_role,
    create_verified_account,
    init_platform_auth_db,
)
from backend.services.identity.platform_rbac import (  # noqa: E402
    PERM_KM_ACTIVATE,
    PERM_KM_REVIEW,
    PERM_KM_VIEW,
    can_access_knowledge,
    has_permission,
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
    return {"X-CSRF-Token": response.json()["csrf_token"]}


def _login(client, email, password):
    headers = _load_csrf(client)
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
        headers=headers,
    )
    assert response.status_code == 200
    return response


def test_patient_role_denied_knowledge_access():
    assert can_access_knowledge(["patient"]) is False
    assert has_permission(["patient"], PERM_KM_VIEW) is False


def test_clinician_role_alone_denied_knowledge_access():
    assert can_access_knowledge(["clinician"]) is False


def test_viewer_can_read_but_not_mutate():
    assert has_permission(["knowledge_viewer"], PERM_KM_VIEW) is True
    assert has_permission(["knowledge_viewer"], PERM_KM_REVIEW) is False
    assert has_permission(["knowledge_viewer"], PERM_KM_ACTIVATE) is False


def test_editor_can_review_but_not_activate(client):
    create_verified_account(email="editor@example.com", password="secretpass")
    assign_role(account_id_for_email("editor@example.com"), "knowledge_editor")
    _login(client, "editor@example.com", "secretpass")

    assert client.get("/api/knowledge/dashboard").status_code == 200
    assert client.post(
        "/api/knowledge/snapshots/activate",
        json={"snapshot_id": "x"},
        headers=_load_csrf(client),
    ).status_code == 403


def test_admin_can_activate(client):
    create_verified_account(email="admin@example.com", password="secretpass")
    assign_role(account_id_for_email("admin@example.com"), "knowledge_admin")
    _login(client, "admin@example.com", "secretpass")

    response = client.post(
        "/api/knowledge/snapshots/activate",
        json={"snapshot_id": "snap_does_not_exist"},
        headers=_load_csrf(client),
    )
    assert response.status_code == 404


def test_unauthenticated_knowledge_request_rejected(client):
    assert client.get("/api/knowledge/dashboard").status_code == 401


def test_clinician_bearer_token_denied_knowledge_api(client):
    from unittest.mock import patch

    from backend.services.identity.clinician_auth import init_clinician_auth_db

    clinician_db = os.path.join(tempfile.gettempdir(), "openrx_test_rbac_clinician.db")
    if os.path.exists(clinician_db):
        os.remove(clinician_db)
    os.environ["OPENRX_CLINICIAN_AUTH_DB"] = clinician_db
    init_clinician_auth_db()

    fake_npi = {
        "verified": True,
        "npi": "1234567890",
        "name": "Jane Doe",
        "credential": "MD",
        "taxonomy": "Internal Medicine",
        "error": None,
    }
    with patch("backend.services.identity.clinician_auth.lookup_npi", return_value=fake_npi):
        register = client.post(
            "/api/clinician/auth/register",
            json={"email": "clinician@example.com", "password": "secretpass", "npi": "1234567890"},
        )
    assert register.status_code == 200
    login = client.post(
        "/api/clinician/auth/login",
        json={"email": "clinician@example.com", "password": "secretpass"},
    )
    token = login.json()["session_token"]
    response = client.get(
        "/api/knowledge/dashboard",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 401


def test_patient_role_blocks_knowledge_even_with_viewer_role():
    assert can_access_knowledge(["patient", "knowledge_viewer"]) is False
    assert has_permission(["patient", "knowledge_viewer"], PERM_KM_VIEW) is False
