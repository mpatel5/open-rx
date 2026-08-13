"""Patient-to-clinician submission, directory, and Inbox integration."""

import os
import tempfile

import pytest
from fastapi.testclient import TestClient

_PATIENT_DB = os.path.join(tempfile.gettempdir(), "openrx_test_handoff_patient.db")
_CLINICIAN_DB = os.path.join(tempfile.gettempdir(), "openrx_test_handoff_clinician.db")
_REGISTRY_DB = os.path.join(tempfile.gettempdir(), "openrx_test_handoff_registry.db")
_HANDOFF_DB = os.path.join(tempfile.gettempdir(), "openrx_test_handoff_queue.db")

os.environ["OPENRX_PATIENT_AUTH_DB"] = _PATIENT_DB
os.environ["OPENRX_CLINICIAN_AUTH_DB"] = _CLINICIAN_DB
os.environ["OPENRX_CLINICIAN_REGISTRY_DB"] = _REGISTRY_DB
os.environ["OPENRX_PATIENT_HANDOFF_DB"] = _HANDOFF_DB
os.environ["OPENRX_AUTH_DEV_MODE"] = "1"

from backend.api import app  # noqa: E402
from backend.services.clinical.clinician_registry import init_clinician_registry_db  # noqa: E402
from backend.services.clinical.patient_handoff import init_patient_handoff_db  # noqa: E402
from backend.services.identity.clinician_auth import init_clinician_auth_db  # noqa: E402
from backend.services.identity.patient_auth import init_patient_auth_db  # noqa: E402
from backend.services.patient.saved_reviews import init_patient_saved_reviews_db  # noqa: E402


@pytest.fixture(autouse=True)
def _fresh_dbs(monkeypatch):
    monkeypatch.setenv("OPENRX_PATIENT_AUTH_DB", _PATIENT_DB)
    monkeypatch.setenv("OPENRX_CLINICIAN_AUTH_DB", _CLINICIAN_DB)
    monkeypatch.setenv("OPENRX_CLINICIAN_REGISTRY_DB", _REGISTRY_DB)
    monkeypatch.setenv("OPENRX_PATIENT_HANDOFF_DB", _HANDOFF_DB)
    paths = (_PATIENT_DB, _CLINICIAN_DB, _REGISTRY_DB, _HANDOFF_DB)
    for path in paths:
        if os.path.exists(path):
            os.remove(path)
    init_patient_auth_db()
    init_patient_saved_reviews_db()
    init_clinician_auth_db()
    init_clinician_registry_db()
    init_patient_handoff_db()
    yield
    for path in paths:
        if os.path.exists(path):
            os.remove(path)


@pytest.fixture
def client():
    return TestClient(app)


def _patient_headers(client, provider="apple"):
    response = client.post("/api/patient/auth/oauth/dev", json={"provider": provider})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['session_token']}"}


def _clinician_headers(client):
    response = client.post(
        "/api/clinician/auth/login",
        json={"email": "dev@openrx.local", "password": "password123"},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['session_token']}"}


def _saved_review():
    return {
        "id": "review-margaret",
        "name": "Margaret medication review",
        "sessionType": "analysis",
        "savedAt": "2026-08-10T20:00:00+00:00",
        "medCount": 4,
        "risk": "HIGH RISK",
        "intakeProfile": {
            "age": 78,
            "sex": "female",
            "medications": ["Warfarin", "Ibuprofen", "Atorvastatin", "Simvastatin"],
        },
        "report": {
            "summary": {
                "patient": {"name": "Margaret", "age": 78, "sex": "female"},
                "medication_count": 4,
                "risk": {"display": "HIGH RISK"},
                "clinical_findings": [
                    {"id": "f1", "title": "Bleeding interaction", "severity": "high"}
                ],
            },
            "result": {},
            "intakeProfile": {
                "age": 78,
                "sex": "female",
                "medications": ["Warfarin", "Ibuprofen", "Atorvastatin", "Simvastatin"],
            },
        },
    }


def test_patient_submission_creates_clinician_case_and_inbox_item(client):
    patient_headers = _patient_headers(client)
    clinician_headers = _clinician_headers(client)

    directory = client.get("/api/patient/clinicians", headers=patient_headers)
    assert directory.status_code == 200
    clinicians = directory.json()["clinicians"]
    assert clinicians == [
        {
            "id": clinicians[0]["id"],
            "name": "Alice Smith",
            "credential": "MD",
            "taxonomy": "Internal Medicine",
        }
    ]
    assert "email" not in clinicians[0]
    assert "npi" not in clinicians[0]

    review = _saved_review()
    saved = client.put(
        f"/api/patient/reviews/{review['id']}",
        headers=patient_headers,
        json={"entry": review},
    )
    assert saved.status_code == 200

    submitted = client.post(
        f"/api/patient/reviews/{review['id']}/submissions",
        headers=patient_headers,
        json={"clinician_id": clinicians[0]["id"], "consent": True},
    )
    assert submitted.status_code == 200
    submission = submitted.json()["submission"]
    assert submission["patientName"] == "Margaret"
    assert submission["severity"] == "high"
    assert submission["status"] == "submitted"
    assert submission["medicationCount"] == 4

    # The patient sees the sent status in their own Inbox.
    patient_inbox = client.get("/api/patient/submissions", headers=patient_headers)
    assert patient_inbox.status_code == 200
    assert patient_inbox.json()["submissions"][0]["id"] == submission["id"]

    # The selected clinician sees the same handoff, linked to a real registry case.
    clinician_inbox = client.get("/api/clinician/inbox", headers=clinician_headers)
    assert clinician_inbox.status_code == 200
    inbox_item = clinician_inbox.json()["submissions"][0]
    assert inbox_item["clinicianReviewId"] == submission["clinicianReviewId"]

    registry = client.get("/api/clinician/registry", headers=clinician_headers)
    assert registry.status_code == 200
    registry_review = next(
        item for item in registry.json()["reviews"]
        if item["id"] == submission["clinicianReviewId"]
    )
    assert registry_review["status"] == "needs_review"
    assert registry_review["report"]["summary"]["patient"]["name"] == "Margaret"

    viewed = client.post(
        f"/api/clinician/inbox/{submission['id']}/view",
        headers=clinician_headers,
    )
    assert viewed.status_code == 200
    assert viewed.json()["submission"]["status"] == "viewed"

    patient_after = client.get("/api/patient/submissions", headers=patient_headers)
    assert patient_after.json()["submissions"][0]["status"] == "viewed"


def test_submission_requires_consent_and_owned_saved_review(client):
    patient_headers = _patient_headers(client)
    directory = client.get("/api/patient/clinicians", headers=patient_headers).json()
    clinician_id = directory["clinicians"][0]["id"]

    missing = client.post(
        "/api/patient/reviews/not-owned/submissions",
        headers=patient_headers,
        json={"clinician_id": clinician_id, "consent": True},
    )
    assert missing.status_code == 404

    review = _saved_review()
    client.put(
        f"/api/patient/reviews/{review['id']}",
        headers=patient_headers,
        json={"entry": review},
    )
    no_consent = client.post(
        f"/api/patient/reviews/{review['id']}/submissions",
        headers=patient_headers,
        json={"clinician_id": clinician_id, "consent": False},
    )
    assert no_consent.status_code == 400


def test_handoff_endpoints_require_the_correct_role(client):
    assert client.get("/api/patient/clinicians").status_code == 401
    assert client.get("/api/patient/submissions").status_code == 401
    assert client.get("/api/clinician/inbox").status_code == 401

    patient_headers = _patient_headers(client)
    clinician_headers = _clinician_headers(client)
    assert client.get("/api/clinician/inbox", headers=patient_headers).status_code == 401
    assert client.get("/api/patient/clinicians", headers=clinician_headers).status_code == 401
    assert client.get("/api/patient/submissions", headers=clinician_headers).status_code == 401


def test_directory_searches_verified_clinicians_without_exposing_private_fields(client):
    patient_headers = _patient_headers(client)

    by_name = client.get(
        "/api/patient/clinicians?q=ALICE",
        headers=patient_headers,
    )
    assert by_name.status_code == 200
    assert [item["name"] for item in by_name.json()["clinicians"]] == ["Alice Smith"]

    by_specialty = client.get(
        "/api/patient/clinicians?q=internal",
        headers=patient_headers,
    )
    assert by_specialty.status_code == 200
    clinician = by_specialty.json()["clinicians"][0]
    assert clinician["taxonomy"] == "Internal Medicine"
    assert "email" not in clinician
    assert "npi" not in clinician

    unmatched = client.get(
        "/api/patient/clinicians?q=cardiothoracic",
        headers=patient_headers,
    )
    assert unmatched.status_code == 200
    assert unmatched.json()["clinicians"] == []


def test_duplicate_submission_reuses_one_case_and_one_queue_item(client):
    patient_headers = _patient_headers(client)
    clinician_headers = _clinician_headers(client)
    clinician_id = client.get(
        "/api/patient/clinicians",
        headers=patient_headers,
    ).json()["clinicians"][0]["id"]
    review = _saved_review()
    client.put(
        f"/api/patient/reviews/{review['id']}",
        headers=patient_headers,
        json={"entry": review},
    )

    payload = {"clinician_id": clinician_id, "consent": True}
    first = client.post(
        f"/api/patient/reviews/{review['id']}/submissions",
        headers=patient_headers,
        json=payload,
    )
    second = client.post(
        f"/api/patient/reviews/{review['id']}/submissions",
        headers=patient_headers,
        json=payload,
    )
    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json()["submission"]["id"] == first.json()["submission"]["id"]

    inbox = client.get("/api/clinician/inbox", headers=clinician_headers).json()
    assert len(inbox["submissions"]) == 1
    registry = client.get("/api/clinician/registry", headers=clinician_headers).json()
    matching_reviews = [
        item for item in registry["reviews"]
        if item.get("workspace", {}).get("patientReviewId") == review["id"]
    ]
    assert len(matching_reviews) == 1


def test_patient_cannot_submit_another_patients_saved_review(client):
    owner_headers = _patient_headers(client, "apple")
    other_headers = _patient_headers(client, "google")
    review = _saved_review()
    saved = client.put(
        f"/api/patient/reviews/{review['id']}",
        headers=owner_headers,
        json={"entry": review},
    )
    assert saved.status_code == 200
    clinician_id = client.get(
        "/api/patient/clinicians",
        headers=other_headers,
    ).json()["clinicians"][0]["id"]

    response = client.post(
        f"/api/patient/reviews/{review['id']}/submissions",
        headers=other_headers,
        json={"clinician_id": clinician_id, "consent": True},
    )
    assert response.status_code == 404


def test_submission_rejects_unknown_clinician(client):
    patient_headers = _patient_headers(client)
    review = _saved_review()
    client.put(
        f"/api/patient/reviews/{review['id']}",
        headers=patient_headers,
        json={"entry": review},
    )

    response = client.post(
        f"/api/patient/reviews/{review['id']}/submissions",
        headers=patient_headers,
        json={"clinician_id": 999999, "consent": True},
    )
    assert response.status_code == 404


def test_submission_messaging_round_trip_and_authorization(client):
    patient_headers = _patient_headers(client)
    clinician_headers = _clinician_headers(client)
    clinician_id = client.get(
        "/api/patient/clinicians",
        headers=patient_headers,
    ).json()["clinicians"][0]["id"]
    review = _saved_review()
    client.put(
        f"/api/patient/reviews/{review['id']}",
        headers=patient_headers,
        json={"entry": review},
    )
    submitted = client.post(
        f"/api/patient/reviews/{review['id']}/submissions",
        headers=patient_headers,
        json={"clinician_id": clinician_id, "consent": True},
    )
    assert submitted.status_code == 200
    submission_id = submitted.json()["submission"]["id"]

    patient_post = client.post(
        f"/api/patient/submissions/{submission_id}/messages",
        headers=patient_headers,
        json={"body": "Can you review the oxycodone finding with me?"},
    )
    assert patient_post.status_code == 200
    assert patient_post.json()["message"]["senderRole"] == "patient"

    clinician_list = client.get(
        f"/api/clinician/inbox/{submission_id}/messages",
        headers=clinician_headers,
    )
    assert clinician_list.status_code == 200
    assert len(clinician_list.json()["messages"]) == 1

    clinician_reply = client.post(
        f"/api/clinician/inbox/{submission_id}/messages",
        headers=clinician_headers,
        json={"body": "Yes — let's review the safety concern together."},
    )
    assert clinician_reply.status_code == 200
    assert clinician_reply.json()["message"]["senderRole"] == "clinician"

    patient_list = client.get(
        f"/api/patient/submissions/{submission_id}/messages",
        headers=patient_headers,
    )
    assert patient_list.status_code == 200
    assert len(patient_list.json()["messages"]) == 2

    other_patient = _patient_headers(client, "google")
    denied = client.get(
        f"/api/patient/submissions/{submission_id}/messages",
        headers=other_patient,
    )
    assert denied.status_code == 404
