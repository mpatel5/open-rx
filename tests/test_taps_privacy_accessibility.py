"""Privacy + accessibility readiness tests for TAPS screening workflow."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.services.knowledge.sources.screening.registry import _instrument_from_dict
from backend.services.knowledge.sources.screening.workflow import ScreeningWorkflow
from backend.services.reports.substance_related_risk_report import (
    _serialize_screening_option,
    _serialize_screening_result_for_clinician,
)

REPO = Path(__file__).resolve().parents[1]
TAPS_PATH = (
    REPO
    / "data/knowledge_snapshots/snapshots/snap_2026_08_substance_evidence_v3/screening_instruments/inst_nida_taps_v1.json"
)
STAGING_PATH = REPO / "knowledge/screening_instruments/staging/inst_nida_taps_v1_admission.json"
PRIVACY_EVIDENCE = (
    REPO
    / "data/knowledge_snapshots/snapshots/snap_2026_08_substance_evidence_v3/clinical_review_packets/taps_privacy_review_evidence_v1.json"
)
A11Y_EVIDENCE = (
    REPO
    / "data/knowledge_snapshots/snapshots/snap_2026_08_substance_evidence_v3/clinical_review_packets/taps_accessibility_review_evidence_v1.json"
)


@pytest.fixture
def taps_payload():
    return json.loads(TAPS_PATH.read_text())


def _activated(payload: dict) -> dict:
    clone = copy.deepcopy(payload)
    clone["active"] = True
    clone["clinical_validation_status"] = "approved"
    clone["license_status"] = "verified"
    clone["content_status"] = "available"
    clone["implementation_status"] = "full"
    return clone


def test_staging_matches_snapshot_other_recreational_bands():
    snap = json.loads(TAPS_PATH.read_text())
    stag = json.loads(STAGING_PATH.read_text())
    snap_bands = sorted(
        r["band_id"]
        for r in snap.get("interpretation_rules") or []
        if "other_recreational" in str(r.get("band_id") or "")
    )
    stag_bands = sorted(
        r["band_id"]
        for r in stag.get("interpretation_rules") or []
        if "other_recreational" in str(r.get("band_id") or "")
    )
    assert snap_bands == stag_bands
    assert "other_recreational_higher_risk" not in snap_bands
    assert "other_recreational_higher_risk" not in stag_bands
    assert "other_recreational_problem_use" in stag_bands
    assert "other_recreational_no_use" in stag_bands


def test_governance_unchanged(taps_payload):
    assert taps_payload["active"] is False
    assert taps_payload["clinical_validation_status"] == "approved"
    assert taps_payload["emits_diagnosis"] is False
    manifest = json.loads(
        (
            REPO
            / "data/knowledge_snapshots/snapshots/snap_2026_08_substance_evidence_v3/manifest.json"
        ).read_text()
    )
    assert manifest.get("production_eligible") is False


def test_patient_isolation_and_token_required(taps_payload, tmp_path, monkeypatch):
    monkeypatch.setenv("OPENRX_SCREENING_SESSION_DB", str(tmp_path / "privacy.db"))
    ready = _activated(taps_payload)
    monkeypatch.setattr(
        "backend.services.knowledge.sources.screening.workflow.load_governed_instrument",
        lambda *a, **k: _instrument_from_dict(ready),
    )
    monkeypatch.setattr(
        "backend.services.knowledge.sources.screening.workflow.load_governed_instrument_record",
        lambda *a, **k: ready,
    )
    monkeypatch.setattr(
        "backend.services.knowledge.sources.screening.workflow.active_knowledge_snapshot",
        lambda: None,
    )
    workflow = ScreeningWorkflow()
    started_a = workflow.start_session(
        instrument_id="inst_nida_taps_v1",
        patient_id="patient-a",
        clinician_review_id="review-a",
        consent_or_acknowledgment=True,
        patient_facts={"demographic": [{"code": "sex", "value": "male"}]},
    )
    started_b = workflow.start_session(
        instrument_id="inst_nida_taps_v1",
        patient_id="patient-b",
        clinician_review_id="review-b",
        consent_or_acknowledgment=True,
        patient_facts={"demographic": [{"code": "sex", "value": "female"}]},
    )
    leaked = workflow.store.get_session(
        started_a["session"]["session_id"],
        patient_id="patient-b",
        include_responses=True,
    )
    assert leaked is None
    ok = workflow.store.get_session(
        started_a["session"]["session_id"],
        owner_token=started_a["owner_token"],
        include_responses=True,
    )
    assert ok is not None
    assert ok["patient_id"] == "patient-a"
    assert started_b["session"]["clinician_review_id"] == "review-b"


def test_review_isolation_for_results_and_declines(taps_payload, tmp_path, monkeypatch):
    monkeypatch.setenv("OPENRX_SCREENING_SESSION_DB", str(tmp_path / "privacy2.db"))
    ready = _activated(taps_payload)
    monkeypatch.setattr(
        "backend.services.knowledge.sources.screening.workflow.load_governed_instrument",
        lambda *a, **k: _instrument_from_dict(ready),
    )
    monkeypatch.setattr(
        "backend.services.knowledge.sources.screening.workflow.active_knowledge_snapshot",
        lambda: None,
    )
    workflow = ScreeningWorkflow()
    workflow.decline_offer(
        instrument_id="inst_nida_taps_v1",
        clinician_review_id="review-a",
        guest_session_id="guest-a",
    )
    decline_b = workflow.store.find_active_decline(
        instrument_id="inst_nida_taps_v1",
        clinician_review_id="review-b",
    )
    assert decline_b is None
    decline_a = workflow.store.find_active_decline(
        instrument_id="inst_nida_taps_v1",
        clinician_review_id="review-a",
    )
    assert decline_a is not None
    listed = workflow.store.list_for_clinician_review("review-a")
    assert all(row.get("clinician_review_id") == "review-a" for row in listed)
    serialized = _serialize_screening_result_for_clinician(decline_a)
    assert serialized.get("score") is None
    assert serialized["clinician_status_label"] == "Screening declined — no result."
    assert serialized["adverse_flag"] is False
    assert serialized["diagnosis"] == "Not assessed by TAPS"


def test_clinician_offer_requires_auth():
    from backend.api import app

    client = TestClient(app)
    response = client.post(
        "/api/screening/offers/clinician",
        json={
            "instrument_id": "inst_nida_taps_v1",
            "offer_kind": "initial_offer",
            "clinician_review_id": "review-1",
        },
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "clinician_auth_required"


def test_clinician_offer_requires_context(monkeypatch):
    from backend.api import app
    from backend import screening_routes

    monkeypatch.setattr(
        screening_routes,
        "_require_clinician",
        lambda authorization: {"id": "clin-1", "email": "c@example.com", "name": "Dr C"},
    )
    monkeypatch.setattr(
        screening_routes,
        "_assert_clinician_offer_authorization",
        lambda *a, **k: None,
    )
    client = TestClient(app)
    response = client.post(
        "/api/screening/offers/clinician",
        json={"instrument_id": "inst_nida_taps_v1", "offer_kind": "initial_offer"},
        headers={"Authorization": "Bearer fake"},
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "screening_context_required"


def test_clinician_offer_forbids_foreign_registry_patient(monkeypatch):
    from backend.api import app
    from backend import screening_routes
    from backend.services.clinical.clinician_registry import RegistryError

    monkeypatch.setattr(
        screening_routes,
        "_require_clinician",
        lambda authorization: {"id": 1, "email": "c@example.com", "name": "Dr C"},
    )

    def _boom(*_a, **_k):
        raise RegistryError("Patient not found.", status_code=404)

    monkeypatch.setattr(
        "backend.services.clinical.clinician_registry.get_patient",
        _boom,
    )
    client = TestClient(app)
    response = client.post(
        "/api/screening/offers/clinician",
        json={
            "instrument_id": "inst_nida_taps_v1",
            "offer_kind": "initial_offer",
            "patient_id": "patient-not-yours",
        },
        headers={"Authorization": "Bearer fake"},
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "clinician_offer_forbidden"


def test_decline_bare_review_id_rejected():
    from backend.api import app

    client = TestClient(app)
    response = client.post(
        "/api/screening/offers/decline",
        json={
            "instrument_id": "inst_nida_taps_v1",
            "clinician_review_id": "review-only",
        },
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "screening_decline_context_required"


def test_decline_no_false_positive_and_offer_history_preserved(taps_payload, tmp_path, monkeypatch):
    monkeypatch.setenv("OPENRX_SCREENING_SESSION_DB", str(tmp_path / "privacy3.db"))
    ready = _activated(taps_payload)
    monkeypatch.setattr(
        "backend.services.knowledge.sources.screening.workflow.load_governed_instrument",
        lambda *a, **k: _instrument_from_dict(ready),
    )
    monkeypatch.setattr(
        "backend.services.knowledge.sources.screening.workflow.active_knowledge_snapshot",
        lambda: None,
    )
    workflow = ScreeningWorkflow()
    offer = workflow.clinician_offer(
        instrument_id="inst_nida_taps_v1",
        offer_kind="initial_offer",
        clinician_review_id="review-1",
        actor={"actor_id": "clin-1", "actor_role": "clinician"},
    )
    assert offer["screening_result"] is None
    assert offer["offer_context"]["offer_kind"] == "initial_offer"
    assert offer["offer_context"]["offered_at"]
    declined = workflow.decline_offer(
        instrument_id="inst_nida_taps_v1",
        clinician_review_id="review-1",
        guest_session_id="guest-1",
    )
    assert declined["screening_result"] is None
    assert declined["adverse_flag"] is False
    reoffer = workflow.clinician_offer(
        instrument_id="inst_nida_taps_v1",
        offer_kind="reoffer",
        clinician_review_id="review-1",
        actor={"actor_id": "clin-1", "actor_role": "clinician"},
    )
    assert reoffer["offer_kind"] == "reoffer"
    rows = workflow.store.list_for_clinician_review(
        "review-1", statuses=frozenset({"declined", "offered"})
    )
    statuses = {row.get("status") for row in rows}
    assert "declined" in statuses
    assert "offered" in statuses
    option_after_reoffer = _serialize_screening_option(
        ready,
        findings=[{"finding_id": "x"}],
        patient_facts={"clinician_review_id": "review-1", "guest_session_id": "guest-1"},
    )
    assert option_after_reoffer["offered"] is True
    assert option_after_reoffer["medication_data_creates_taps_score"] is False


def test_privacy_evidence_does_not_claim_pass_while_gaps_remain():
    privacy = json.loads(PRIVACY_EVIDENCE.read_text())
    a11y = json.loads(A11Y_EVIDENCE.read_text())
    assert privacy["status"].startswith("NOT_PASS")
    assert privacy["remaining_blockers"]
    assert "AUTOMATED_PASS" in a11y["status"]
    assert a11y["manual_checks_remaining"]


def test_frontend_accessibility_markers_present():
    flow = (
        REPO / "frontend/src/components/substance/ScreeningSessionFlow.jsx"
    ).read_text(encoding="utf-8")
    offer = (
        REPO / "frontend/src/components/substance/PatientSubstanceRelatedRiskSection.jsx"
    ).read_text(encoding="utf-8")
    clinician = (
        REPO / "frontend/src/components/substance/ClinicianSubstanceScreeningPanel.jsx"
    ).read_text(encoding="utf-8")
    assert 'role="dialog"' in flow
    assert "aria-modal" in flow
    assert "aria-labelledby" in flow
    assert 'role="alert"' in flow
    assert "Escape" in flow
    assert "aria-label" in offer
    assert "Offer TAPS" in clinician
    assert "Re-offer TAPS" in clinician
    assert "aria-expanded" in clinician
    assert "Prefer not to say" in flow
    assert "Exit without submitting" in flow
