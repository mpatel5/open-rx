"""Clinician patient registry API and lifecycle persistence."""

import os
import tempfile

import pytest
from fastapi.testclient import TestClient

_AUTH_DB = os.path.join(tempfile.gettempdir(), "openrx_test_clinician_registry_auth.db")
_REGISTRY_DB = os.path.join(tempfile.gettempdir(), "openrx_test_clinician_registry.db")
os.environ["OPENRX_CLINICIAN_AUTH_DB"] = _AUTH_DB
os.environ["OPENRX_CLINICIAN_REGISTRY_DB"] = _REGISTRY_DB
os.environ["OPENRX_AUTH_DEV_MODE"] = "1"

from backend.api import app  # noqa: E402
from backend.services.clinical.clinician_registry import init_clinician_registry_db  # noqa: E402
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
def _fresh_dbs():
    for path in (_AUTH_DB, _REGISTRY_DB):
        if os.path.exists(path):
            os.remove(path)
    init_clinician_auth_db()
    init_clinician_registry_db()
    yield
    for path in (_AUTH_DB, _REGISTRY_DB):
        if os.path.exists(path):
            os.remove(path)


@pytest.fixture
def client():
    return TestClient(app)


def _login(client):
    response = client.post(
        "/api/clinician/auth/login",
        json={"email": "dev@openrx.local", "password": "password123"},
    )
    assert response.status_code == 200
    return response.json()["session_token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_create_patient_and_follow_up_review(client):
    token = _login(client)
    created = client.post(
        "/api/clinician/patients",
        headers=_auth(token),
        json={"display_name": "John Smith", "environment": "production"},
    )
    assert created.status_code == 200
    patient_id = created.json()["patient"]["id"]
    assert created.json()["patient"]["status"] == "active"

    review = client.post(
        f"/api/clinician/patients/{patient_id}/reviews",
        headers=_auth(token),
        json={"status": "draft"},
    )
    assert review.status_code == 200
    review_id = review.json()["review"]["id"]

    completed = client.post(
        f"/api/clinician/reviews/{review_id}/complete",
        headers=_auth(token),
        json={
            "report": {
                "summary": {
                    "patient": {"name": "John Smith"},
                    "clinical_findings": [{"id": "f1", "title": "Test"}],
                }
            }
        },
    )
    assert completed.status_code == 200
    assert completed.json()["review"]["status"] == "completed"
    assert completed.json()["review"]["readOnly"] is True

    follow_up = client.post(
        f"/api/clinician/reviews/{review_id}/follow-up",
        headers=_auth(token),
    )
    assert follow_up.status_code == 200
    new_review = follow_up.json()["review"]
    assert new_review["status"] == "draft"
    assert new_review["basedOnReviewId"] == review_id

    source = client.get(f"/api/clinician/reviews/{review_id}", headers=_auth(token))
    assert source.json()["review"]["status"] == "completed"


def test_rename_patient_display_name(client):
    token = _login(client)
    created = client.post(
        "/api/clinician/patients",
        headers=_auth(token),
        json={"display_name": "Mary Smith", "environment": "production"},
    )
    patient_id = created.json()["patient"]["id"]

    renamed = client.patch(
        f"/api/clinician/patients/{patient_id}",
        headers=_auth(token),
        json={"display_name": "Mary Smith · warfarin polypharmacy"},
    )
    assert renamed.status_code == 200
    assert renamed.json()["patient"]["displayName"] == "Mary Smith · warfarin polypharmacy"

def test_archive_restore_and_audit(client):
    token = _login(client)
    patient = client.post(
        "/api/clinician/patients",
        headers=_auth(token),
        json={"display_name": "Jane Doe"},
    ).json()["patient"]

    archived = client.post(
        f"/api/clinician/patients/{patient['id']}/archive",
        headers=_auth(token),
        json={"reason": "Transferred care"},
    )
    assert archived.status_code == 200
    assert archived.json()["patient"]["status"] == "archived"

    audit = client.get("/api/clinician/audit-events", headers=_auth(token))
    assert audit.status_code == 200
    assert any(event["action"] == "patient_archived" for event in audit.json()["events"])

    restored = client.post(
        f"/api/clinician/patients/{patient['id']}/restore",
        headers=_auth(token),
    )
    assert restored.status_code == 200
    assert restored.json()["patient"]["status"] == "active"


def test_delete_archived_patient(client):
    token = _login(client)
    patient = client.post(
        "/api/clinician/patients",
        headers=_auth(token),
        json={"display_name": "To delete", "environment": "production"},
    ).json()["patient"]

    archived = client.post(
        f"/api/clinician/patients/{patient['id']}/archive",
        headers=_auth(token),
        json={"reason": "Test patient"},
    )
    assert archived.status_code == 200

    deleted = client.delete(
        f"/api/clinician/patients/{patient['id']}",
        headers=_auth(token),
    )
    assert deleted.status_code == 200

    snapshot = client.get("/api/clinician/registry", headers=_auth(token))
    patient_ids = [item["id"] for item in snapshot.json()["patients"]]
    assert patient["id"] not in patient_ids

    audit = client.get("/api/clinician/audit-events", headers=_auth(token))
    assert any(event["action"] == "patient_deleted" for event in audit.json()["events"])


def test_delete_active_patient_rejected(client):
    token = _login(client)
    patient = client.post(
        "/api/clinician/patients",
        headers=_auth(token),
        json={"display_name": "Active patient", "environment": "production"},
    ).json()["patient"]

    deleted = client.delete(
        f"/api/clinician/patients/{patient['id']}",
        headers=_auth(token),
    )
    assert deleted.status_code == 409


def test_review_complete_and_draft_conflict_checks(client):
    token = _login(client)
    patient = client.post(
        "/api/clinician/patients",
        headers=_auth(token),
        json={"display_name": "Conflict Patient"},
    ).json()["patient"]
    review = client.post(
        f"/api/clinician/patients/{patient['id']}/reviews",
        headers=_auth(token),
        json={"status": "draft"},
    ).json()["review"]
    review_id = review["id"]
    initial_version = review["recordVersion"]

    draft = client.post(
        f"/api/clinician/reviews/{review_id}/draft",
        headers=_auth(token),
        json={"intake_step": "medications", "record_version": initial_version},
    )
    assert draft.status_code == 200
    bumped_version = draft.json()["review"]["recordVersion"]
    assert bumped_version > initial_version

    stale_complete = client.post(
        f"/api/clinician/reviews/{review_id}/complete",
        headers=_auth(token),
        json={
            "report": {"summary": {"patient": {"name": "Conflict Patient"}}},
            "record_version": initial_version,
        },
    )
    assert stale_complete.status_code == 409
    assert stale_complete.json()["detail"] == "Review record was modified by another session."

    complete = client.post(
        f"/api/clinician/reviews/{review_id}/complete",
        headers=_auth(token),
        json={
            "report": {"summary": {"patient": {"name": "Conflict Patient"}}},
            "record_version": bumped_version,
        },
    )
    assert complete.status_code == 200
    assert complete.json()["review"]["status"] == "completed"

    draft_after_complete = client.post(
        f"/api/clinician/reviews/{review_id}/draft",
        headers=_auth(token),
        json={"intake_step": "summary"},
    )
    assert draft_after_complete.status_code == 409
    assert (
        draft_after_complete.json()["detail"]
        == "Cannot modify a completed review. Create a follow-up review instead."
    )

    duplicate_complete = client.post(
        f"/api/clinician/reviews/{review_id}/complete",
        headers=_auth(token),
        json={"report": {"summary": {"patient": {"name": "Conflict Patient"}}}},
    )
    assert duplicate_complete.status_code == 409
    assert duplicate_complete.json()["detail"] == "Completed reviews are immutable."


def test_merge_patients_marks_source_merged(client):
    token = _login(client)
    source = client.post(
        "/api/clinician/patients",
        headers=_auth(token),
        json={"display_name": "John Smith"},
    ).json()["patient"]
    target = client.post(
        "/api/clinician/patients",
        headers=_auth(token),
        json={"display_name": "John A. Smith"},
    ).json()["patient"]

    merged = client.post(
        "/api/clinician/patients/merge",
        headers=_auth(token),
        json={
            "source_patient_id": source["id"],
            "target_patient_id": target["id"],
        },
    )
    assert merged.status_code == 200

    source_after = client.get(
        f"/api/clinician/patients/{source['id']}",
        headers=_auth(token),
    ).json()["patient"]
    assert source_after["status"] == "merged"
    assert source_after["mergedIntoPatientId"] == target["id"]
