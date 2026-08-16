"""Patient-to-clinician submission, directory, and Inbox integration."""

import os
import sqlite3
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


def _registered_patient_headers(client):
    response = client.post(
        "/api/patient/auth/register",
        json={
            "name": "Margaret Patient",
            "email": "margaret@example.com",
            "password": "secretpass",
        },
    )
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


def test_registered_patient_can_send_review_to_selected_clinician(client):
    patient_headers = _registered_patient_headers(client)
    clinician_headers = _clinician_headers(client)
    clinicians = client.get(
        "/api/patient/clinicians",
        headers=patient_headers,
    ).json()["clinicians"]
    review = _saved_review()
    assert client.put(
        f"/api/patient/reviews/{review['id']}",
        headers=patient_headers,
        json={"entry": review},
    ).status_code == 200

    sent = client.post(
        f"/api/patient/reviews/{review['id']}/submissions",
        headers=patient_headers,
        json={"clinician_id": clinicians[0]["id"], "consent": True},
    )
    assert sent.status_code == 200
    submission_id = sent.json()["submission"]["id"]
    clinician_inbox = client.get(
        "/api/clinician/inbox",
        headers=clinician_headers,
    ).json()["submissions"]
    assert clinician_inbox[0]["id"] == submission_id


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


def test_directory_deduplicates_dev_seed_when_same_npi_is_registered(client):
    patient_headers = _patient_headers(client)
    seeded = client.get(
        "/api/patient/clinicians?q=alice",
        headers=patient_headers,
    ).json()["clinicians"]
    assert len(seeded) == 1

    registered = client.post(
        "/api/clinician/auth/register",
        json={
            "email": "alice.registered@example.com",
            "password": "secretpass",
            "npi": "1000000001",
        },
    )
    assert registered.status_code == 200

    directory = client.get(
        "/api/patient/clinicians?q=alice",
        headers=patient_headers,
    )
    assert directory.status_code == 200
    clinicians = directory.json()["clinicians"]
    assert len(clinicians) == 1
    assert clinicians[0]["id"] != seeded[0]["id"]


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


def test_clinician_accepts_then_exchanges_private_messages_with_patient(client):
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
    submission = client.post(
        f"/api/patient/reviews/{review['id']}/submissions",
        headers=patient_headers,
        json={"clinician_id": clinician_id, "consent": True},
    ).json()["submission"]

    before_accept = client.post(
        f"/api/patient/submissions/{submission['id']}/messages",
        headers=patient_headers,
        json={"body": "Can you review this?"},
    )
    assert before_accept.status_code == 409

    accepted = client.post(
        f"/api/clinician/inbox/{submission['id']}/decision",
        headers=clinician_headers,
        json={"action": "accept"},
    )
    assert accepted.status_code == 200
    assert accepted.json()["submission"]["status"] == "accepted"

    clinician_message = client.post(
        f"/api/clinician/inbox/{submission['id']}/messages",
        headers=clinician_headers,
        json={"body": "Please confirm how often you take ibuprofen."},
    )
    assert clinician_message.status_code == 200
    assert clinician_message.json()["message"]["senderRole"] == "clinician"

    patient_message = client.post(
        f"/api/patient/submissions/{submission['id']}/messages",
        headers=patient_headers,
        json={"body": "About twice a week."},
    )
    assert patient_message.status_code == 200
    assert patient_message.json()["message"]["senderRole"] == "patient"

    patient_thread = client.get(
        f"/api/patient/submissions/{submission['id']}/messages",
        headers=patient_headers,
    )
    clinician_thread = client.get(
        f"/api/clinician/inbox/{submission['id']}/messages",
        headers=clinician_headers,
    )
    assert patient_thread.status_code == 200
    assert clinician_thread.status_code == 200
    assert [item["body"] for item in patient_thread.json()["messages"]] == [
        "Please confirm how often you take ibuprofen.",
        "About twice a week.",
    ]
    assert clinician_thread.json()["messages"] == patient_thread.json()["messages"]


def test_open_inbox_item_cannot_be_deleted_until_declined(client):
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
    submission = client.post(
        f"/api/patient/reviews/{review['id']}/submissions",
        headers=patient_headers,
        json={"clinician_id": clinician_id, "consent": True},
    ).json()["submission"]

    blocked = client.delete(
        f"/api/clinician/inbox/{submission['id']}",
        headers=clinician_headers,
    )
    assert blocked.status_code == 409
    assert "Decline or complete" in blocked.json()["detail"]

    declined = client.post(
        f"/api/clinician/inbox/{submission['id']}/decision",
        headers=clinician_headers,
        json={"action": "decline", "note": "Please choose another clinician."},
    )
    assert declined.status_code == 200

    dismissed = client.delete(
        f"/api/clinician/inbox/{submission['id']}",
        headers=clinician_headers,
    )
    assert dismissed.status_code == 200
    assert dismissed.json()["submission"]["clinicianDismissedAt"]

    clinician_inbox = client.get("/api/clinician/inbox", headers=clinician_headers)
    assert clinician_inbox.json()["submissions"] == []

    patient_inbox = client.get("/api/patient/submissions", headers=patient_headers)
    remaining = patient_inbox.json()["submissions"][0]
    assert remaining["id"] == submission["id"]
    assert remaining["status"] == "declined"


def test_deleting_archived_patient_hides_linked_inbox_submissions(client):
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
    submission = client.post(
        f"/api/patient/reviews/{review['id']}/submissions",
        headers=patient_headers,
        json={"clinician_id": clinician_id, "consent": True},
    ).json()["submission"]
    patient_id = submission["clinicianPatientId"]

    archived = client.post(
        f"/api/clinician/patients/{patient_id}/archive",
        headers=clinician_headers,
        json={"reason": "Demo cleanup"},
    )
    assert archived.status_code == 200

    deleted = client.delete(
        f"/api/clinician/patients/{patient_id}",
        headers=clinician_headers,
    )
    assert deleted.status_code == 200

    clinician_inbox = client.get("/api/clinician/inbox", headers=clinician_headers)
    assert clinician_inbox.json()["submissions"] == []

    patient_inbox = client.get("/api/patient/submissions", headers=patient_headers)
    remaining = patient_inbox.json()["submissions"][0]
    assert remaining["id"] == submission["id"]
    assert remaining["status"] == "submitted"


def test_declined_review_can_be_sent_only_to_a_different_clinician(client):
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
    submission = client.post(
        f"/api/patient/reviews/{review['id']}/submissions",
        headers=patient_headers,
        json={"clinician_id": clinician_id, "consent": True},
    ).json()["submission"]

    declined = client.post(
        f"/api/clinician/inbox/{submission['id']}/decision",
        headers=clinician_headers,
        json={"action": "decline", "note": "Please choose another clinician."},
    )
    assert declined.status_code == 200
    assert declined.json()["submission"]["status"] == "declined"

    duplicate = client.post(
        f"/api/patient/reviews/{review['id']}/submissions",
        headers=patient_headers,
        json={"clinician_id": clinician_id, "consent": True},
    )
    assert duplicate.status_code == 409
    assert "Choose another clinician" in duplicate.json()["detail"]


def test_clinician_completes_review_and_sends_note_to_patient(client):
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
    submission = client.post(
        f"/api/patient/reviews/{review['id']}/submissions",
        headers=patient_headers,
        json={"clinician_id": clinician_id, "consent": True},
    ).json()["submission"]

    not_accepted = client.post(
        f"/api/clinician/inbox/{submission['id']}/complete",
        headers=clinician_headers,
        json={"note": "Review complete."},
    )
    assert not_accepted.status_code == 409

    client.post(
        f"/api/clinician/inbox/{submission['id']}/decision",
        headers=clinician_headers,
        json={"action": "accept"},
    )
    completed = client.post(
        f"/api/clinician/inbox/{submission['id']}/complete",
        headers=clinician_headers,
        json={"note": "Please discuss ibuprofen alternatives with your prescriber."},
    )
    assert completed.status_code == 200
    assert completed.json()["submission"]["status"] == "completed"

    registry = client.get("/api/clinician/registry", headers=clinician_headers).json()
    registry_review = next(
        item for item in registry["reviews"]
        if item["id"] == submission["clinicianReviewId"]
    )
    assert registry_review["status"] == "completed"
    assert registry_review["workspace"]["clinicianNote"].startswith("Please discuss")

    patient_inbox = client.get("/api/patient/submissions", headers=patient_headers).json()
    assert patient_inbox["submissions"][0]["status"] == "completed"
    patient_thread = client.get(
        f"/api/patient/submissions/{submission['id']}/messages",
        headers=patient_headers,
    ).json()
    assert patient_thread["messages"][-1]["body"].startswith("Please discuss")
    assert completed.json()["submission"]["hasCompletionPdf"] is True
    pdf = client.get(
        f"/api/patient/submissions/{submission['id']}/completion-pdf",
        headers=patient_headers,
    )
    assert pdf.status_code == 200
    assert pdf.headers["content-type"].startswith("application/pdf")
    assert pdf.content[:4] == b"%PDF"


def test_complete_after_mission_control_save_still_delivers_patient_note(client):
    """Save case finalizes the registry review; handoff complete must still insert the note."""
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
    submission = client.post(
        f"/api/patient/reviews/{review['id']}/submissions",
        headers=patient_headers,
        json={"clinician_id": clinician_id, "consent": True},
    ).json()["submission"]
    client.post(
        f"/api/clinician/inbox/{submission['id']}/decision",
        headers=clinician_headers,
        json={"action": "accept"},
    )

    # Mission Control "Save case" completes the linked registry review first.
    precomplete = client.post(
        f"/api/clinician/reviews/{submission['clinicianReviewId']}/complete",
        headers=clinician_headers,
        json={
            "report": review.get("report") or {},
            "intake_profile": review.get("intakeProfile") or {},
            "workspace": {"source": "mission_control_save"},
        },
    )
    assert precomplete.status_code == 200
    assert precomplete.json()["review"]["status"] == "completed"

    completed = client.post(
        f"/api/clinician/inbox/{submission['id']}/complete",
        headers=clinician_headers,
        json={"note": "Follow up on the ibuprofen finding with your prescriber."},
    )
    assert completed.status_code == 200, completed.text
    assert completed.json()["submission"]["status"] == "completed"

    patient_thread = client.get(
        f"/api/patient/submissions/{submission['id']}/messages",
        headers=patient_headers,
    ).json()
    assert patient_thread["messages"][-1]["senderRole"] == "clinician"
    assert patient_thread["messages"][-1]["body"].startswith("Follow up on the ibuprofen")


def test_clinician_can_complete_from_handoff_snapshot_after_registry_reset(client):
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
    submission = client.post(
        f"/api/patient/reviews/{review['id']}/submissions",
        headers=patient_headers,
        json={"clinician_id": clinician_id, "consent": True},
    ).json()["submission"]
    client.post(
        f"/api/clinician/inbox/{submission['id']}/decision",
        headers=clinician_headers,
        json={"action": "accept"},
    )

    # Simulate a local/demo registry reset without deleting the durable handoff.
    with sqlite3.connect(_REGISTRY_DB) as conn:
        conn.execute(
            "DELETE FROM clinician_reviews WHERE id = ?",
            (submission["clinicianReviewId"],),
        )
        conn.commit()

    completed = client.post(
        f"/api/clinician/inbox/{submission['id']}/complete",
        headers=clinician_headers,
        json={"note": "Please review these findings with your care team."},
    )
    assert completed.status_code == 200
    assert completed.json()["submission"]["status"] == "completed"

    registry = client.get("/api/clinician/registry", headers=clinician_headers).json()
    restored = next(
        item for item in registry["reviews"]
        if item["id"] == submission["clinicianReviewId"]
    )
    assert restored["status"] == "completed"
    assert restored["workspace"]["clinicianNote"].startswith("Please review")
