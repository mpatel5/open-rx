"""Patient saved review storage API."""

import json
import os
import tempfile

import pytest
from fastapi.testclient import TestClient

_PATIENT_AUTH_DB = os.path.join(tempfile.gettempdir(), "openrx_test_patient_saved_reviews.db")
os.environ["OPENRX_PATIENT_AUTH_DB"] = _PATIENT_AUTH_DB
os.environ["OPENRX_AUTH_DEV_MODE"] = "1"

from backend.api import app  # noqa: E402
from backend.services.identity.patient_auth import init_patient_auth_db  # noqa: E402
from backend.services.patient.saved_reviews import init_patient_saved_reviews_db  # noqa: E402


@pytest.fixture(autouse=True)
def _fresh_db():
    if os.path.exists(_PATIENT_AUTH_DB):
        os.remove(_PATIENT_AUTH_DB)
    init_patient_auth_db()
    init_patient_saved_reviews_db()
    yield
    if os.path.exists(_PATIENT_AUTH_DB):
        os.remove(_PATIENT_AUTH_DB)


@pytest.fixture
def client():
    return TestClient(app)


def _patient_headers(client):
    response = client.post("/api/patient/auth/oauth/dev", json={"provider": "apple"})
    assert response.status_code == 200
    token = response.json()["session_token"]
    return {"Authorization": f"Bearer {token}"}


def test_list_requires_auth(client):
    response = client.get("/api/patient/reviews")
    assert response.status_code == 401


def test_upsert_list_and_delete_saved_review(client):
    headers = _patient_headers(client)
    entry = {
        "id": "review-qa-1",
        "name": "Medication question · Vancomycin HCL",
        "sessionType": "qa",
        "savedAt": "2026-07-31T05:00:00+00:00",
        "messages": [
            {"id": "welcome", "role": "system", "text": "How can I help you today?"},
            {
                "id": "a1",
                "role": "system",
                "kind": "ask_answer",
                "text": "Take with food.",
                "evidence": [{"url": "https://example.com", "label": "MedlinePlus"}],
            },
        ],
        "qaMeta": {"medication": "Vancomycin HCL", "questionId": "side_effects"},
    }

    empty = client.get("/api/patient/reviews", headers=headers)
    assert empty.status_code == 200
    assert empty.json()["reviews"] == []

    saved = client.put(
        "/api/patient/reviews/review-qa-1",
        headers=headers,
        json={"entry": entry},
    )
    assert saved.status_code == 200
    payload = saved.json()
    assert payload["ok"] is True
    assert len(payload["reviews"]) == 1
    assert payload["reviews"][0]["name"] == entry["name"]
    assert payload["reviews"][0]["sessionType"] == "qa"

    listed = client.get("/api/patient/reviews", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["reviews"][0]["id"] == "review-qa-1"

    deleted = client.delete("/api/patient/reviews/review-qa-1", headers=headers)
    assert deleted.status_code == 200
    assert deleted.json()["reviews"] == []


def test_upsert_rejects_invalid_payload(client):
    headers = _patient_headers(client)
    response = client.put(
        "/api/patient/reviews/review-1",
        headers=headers,
        json={"entry": {"sessionType": "qa"}},
    )
    assert response.status_code == 400
