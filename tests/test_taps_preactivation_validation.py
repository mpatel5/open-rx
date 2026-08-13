"""Staging/snapshot alignment + context isolation + clinician offer + E2E staging validation.

Does not activate TAPS. Uses staging snapshot / activated clones in tests only.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.services.knowledge.sources.screening.clinician_actions import (
    DECLINED_CLINICIAN_LABEL,
    DIAGNOSIS_NOT_ASSESSED,
    build_further_assessment_actions,
)
from backend.services.knowledge.sources.screening.engine import ScreeningEngine
from backend.services.knowledge.sources.screening.eligibility import assess_instrument_availability
from backend.services.knowledge.sources.screening.registry import _instrument_from_dict
from backend.services.knowledge.sources.screening.workflow import ScreeningWorkflow
from backend.services.knowledge.snapshot import _load_snapshot
from backend.services.reports.substance_related_risk_report import (
    _serialize_screening_option,
    _serialize_screening_result_for_clinician,
    build_parallel_staging_section,
)

REPO = Path(__file__).resolve().parents[1]
V3 = REPO / "data/knowledge_snapshots/snapshots/snap_2026_08_substance_evidence_v3"
SNAP_INSTR = V3 / "screening_instruments/inst_nida_taps_v1.json"
STAGING_ADMISSION = REPO / "knowledge/screening_instruments/staging/inst_nida_taps_v1_admission.json"
FREQUENCY_NEVER = "never"
FREQUENCY_WEEKLY = "weekly"
MALE = {"demographic": [{"code": "sex", "value": "male"}]}


@pytest.fixture
def taps_payload():
    return json.loads(SNAP_INSTR.read_text())


@pytest.fixture
def activated(taps_payload):
    clone = copy.deepcopy(taps_payload)
    clone["active"] = True
    clone["clinical_validation_status"] = "approved"
    clone["license_status"] = "verified"
    clone["content_status"] = "available"
    clone["implementation_status"] = "full"
    return clone


@pytest.fixture
def workflow_env(tmp_path, monkeypatch, activated):
    monkeypatch.setenv("OPENRX_SCREENING_SESSION_DB", str(tmp_path / "screening.db"))
    monkeypatch.setattr(
        "backend.services.knowledge.sources.screening.workflow.load_governed_instrument",
        lambda *a, **k: _instrument_from_dict(activated),
    )
    monkeypatch.setattr(
        "backend.services.knowledge.sources.screening.workflow.load_governed_instrument_record",
        lambda *a, **k: activated,
    )
    monkeypatch.setattr(
        "backend.services.knowledge.sources.screening.workflow.active_knowledge_snapshot",
        lambda: None,
    )
    return ScreeningWorkflow()


def test_staging_admission_matches_snapshot_other_recreational_bands():
    snap = json.loads(SNAP_INSTR.read_text())
    stag = json.loads(STAGING_ADMISSION.read_text())
    assert snap["active"] is False
    assert snap["clinical_validation_status"] == "approved"
    assert snap["emits_diagnosis"] is False
    assert stag["active"] is False
    assert stag["clinical_validation_status"] == "approved"

    def or_bands(payload):
        return sorted(
            rule["band_id"]
            for rule in (payload.get("interpretation_rules") or [])
            if "other_recreational" in str(rule.get("band_id") or "")
        )

    assert or_bands(snap) == or_bands(stag)
    assert "other_recreational_higher_risk" not in or_bands(snap)
    assert set(or_bands(snap)) == {
        "other_recreational_no_use",
        "other_recreational_problem_use",
    }
    for payload in (snap, stag):
        dims = (payload.get("scoring_rules") or {}).get("dimensions") or []
        other = next(d for d in dims if d.get("dimension_id") == "other_recreational")
        assert len(other.get("items") or []) == 1


def test_inactive_production_start_unavailable(taps_payload):
    availability = assess_instrument_availability(taps_payload, snapshot=None)
    assert availability["available"] is False
    assert "instrument_inactive" in availability["blockers"]


def test_context_isolation_patient_and_review(workflow_env):
    wf = workflow_env
    a = wf.decline_offer(
        instrument_id="inst_nida_taps_v1",
        clinician_review_id="review-A",
        patient_id="patient-A",
    )
    b = wf.decline_offer(
        instrument_id="inst_nida_taps_v1",
        clinician_review_id="review-B",
        patient_id="patient-B",
    )
    assert a["screening_result"] is None
    assert b["screening_result"] is None
    found_a = wf.store.find_active_decline(
        instrument_id="inst_nida_taps_v1",
        clinician_review_id="review-A",
    )
    found_b = wf.store.find_active_decline(
        instrument_id="inst_nida_taps_v1",
        clinician_review_id="review-B",
    )
    assert found_a["patient_id"] == "patient-A"
    assert found_b["patient_id"] == "patient-B"
    assert found_a["session_id"] != found_b["session_id"]
    # Cross-review must not match
    assert (
        wf.store.find_active_decline(
            instrument_id="inst_nida_taps_v1",
            clinician_review_id="review-Z",
        )
        is None
    )


def test_guest_fallback_persists_with_guest_session_id(workflow_env):
    wf = workflow_env
    declined = wf.decline_offer(
        instrument_id="inst_nida_taps_v1",
        guest_session_id="guest-durable-1",
    )
    assert declined["screening_result"] is None
    assert declined["adverse_flag"] is False
    found = wf.store.find_active_decline(
        instrument_id="inst_nida_taps_v1",
        guest_session_id="guest-durable-1",
    )
    assert found is not None
    ready = copy.deepcopy(json.loads(SNAP_INSTR.read_text()))
    ready["active"] = True
    ready["clinical_validation_status"] = "approved"
    option = _serialize_screening_option(
        ready,
        findings=[{"finding_id": "x"}],
        patient_facts={"guest_session_id": "guest-durable-1"},
    )
    assert option["declined_current_context"] is True
    assert option["offered"] is False


def test_clinician_offer_and_reoffer_preserves_decline_history(workflow_env):
    wf = workflow_env
    declined = wf.decline_offer(
        instrument_id="inst_nida_taps_v1",
        clinician_review_id="review-offer-1",
        patient_id="patient-1",
    )
    assert declined["clinician_status_label"] == DECLINED_CLINICIAN_LABEL
    offered = wf.clinician_offer(
        instrument_id="inst_nida_taps_v1",
        offer_kind="reoffer",
        clinician_review_id="review-offer-1",
        patient_id="patient-1",
        actor={"actor_id": "clin-1", "actor_role": "clinician", "actor_display_name": "Dr Test"},
    )
    assert offered["screening_result"] is None
    assert offered["medication_data_creates_taps_score"] is False
    ctx = offered["offer_context"]
    assert ctx["offer_kind"] == "reoffer"
    assert ctx["offered_at"]
    assert ctx["actor"]["actor_id"] == "clin-1"
    # Decline history remains
    assert (
        wf.store.find_active_decline(
            instrument_id="inst_nida_taps_v1",
            clinician_review_id="review-offer-1",
        )
        is not None
    )
    ready = copy.deepcopy(json.loads(SNAP_INSTR.read_text()))
    ready["active"] = True
    ready["clinical_validation_status"] = "approved"
    option = _serialize_screening_option(
        ready,
        findings=[],
        patient_facts={"clinician_review_id": "review-offer-1", "patient_id": "patient-1"},
    )
    assert option["offered"] is True  # reoffer supersedes decline for eligibility


def test_completed_session_joins_clinician_review(workflow_env, activated):
    wf = workflow_env
    started = wf.start_session(
        instrument_id="inst_nida_taps_v1",
        clinician_review_id="review-complete-1",
        patient_id="patient-complete-1",
        consent_or_acknowledgment=True,
        patient_facts=MALE,
    )
    responses = {
        "taps1_tobacco": FREQUENCY_NEVER,
        "taps1_alcohol_male": FREQUENCY_NEVER,
        "taps1_illicit_drugs": FREQUENCY_NEVER,
        "taps1_prescription_meds": FREQUENCY_NEVER,
    }
    for qid, value in responses.items():
        wf.submit_response(
            session_id=started["session"]["session_id"],
            owner_token=started["owner_token"],
            question_id=qid,
            response=value,
        )
    completed = wf.complete_session(
        session_id=started["session"]["session_id"],
        owner_token=started["owner_token"],
        final_confirmation=True,
    )
    assert completed["screening_result"] is not None
    assert completed["screening_result"]["display_as_diagnosis"] is False
    listed = wf.store.list_for_clinician_review("review-complete-1", include_responses=True)
    assert any(row["session_id"] == started["session"]["session_id"] for row in listed)
    assert all(row.get("clinician_review_id") == "review-complete-1" for row in listed)


def test_unauthorized_clinician_offer_rejected(monkeypatch):
    from backend.api import app

    client = TestClient(app)
    response = client.post(
        "/api/screening/offers/clinician",
        json={
            "instrument_id": "inst_nida_taps_v1",
            "offer_kind": "initial_offer",
            "clinician_review_id": "review-x",
        },
    )
    assert response.status_code == 401


def test_e2e_scoring_incomplete_alcohol_and_further_assessment(activated):
    engine = ScreeningEngine()
    instrument = _instrument_from_dict(activated)
    # refused sex -> alcohol incomplete
    evaluation = engine.evaluate(
        instrument=instrument,
        responses={
            "taps1_tobacco": FREQUENCY_NEVER,
            "taps1_illicit_drugs": FREQUENCY_NEVER,
            "taps1_prescription_meds": FREQUENCY_NEVER,
        },
        patient_facts={"demographic": []},
    )
    alcohol = evaluation["interpretation"]["by_dimension"]["alcohol"]
    assert alcohol["status"] == "incomplete"
    assert alcohol["label"] == "Not assessed"
    # heroin problem use -> clinician action overlay separate
    evaluation2 = engine.evaluate(
        instrument=instrument,
        responses={
            "taps1_tobacco": FREQUENCY_NEVER,
            "taps1_alcohol_male": FREQUENCY_NEVER,
            "taps1_illicit_drugs": FREQUENCY_WEEKLY,
            "taps1_prescription_meds": FREQUENCY_NEVER,
            "taps2_heroin_gate": "yes",
        },
        patient_facts=MALE,
    )
    assert evaluation2["emits_diagnosis"] is False
    actions = build_further_assessment_actions(evaluation2["interpretation"])
    assert any(a["dimension_id"] == "heroin" and a["separate_from_nida_category"] for a in actions)
    # other recreational cannot be Higher Risk
    evaluation3 = engine.evaluate(
        instrument=instrument,
        responses={
            "taps1_tobacco": FREQUENCY_NEVER,
            "taps1_alcohol_male": FREQUENCY_NEVER,
            "taps1_illicit_drugs": FREQUENCY_WEEKLY,
            "taps1_prescription_meds": FREQUENCY_NEVER,
            "taps2_other_recreational_gate": "yes",
            "taps2_other_recreational_drugs_used": "spice",
        },
        patient_facts=MALE,
    )
    other = evaluation3["interpretation"]["by_dimension"]["other_recreational"]
    assert other["label"] == "Problem Use"
    assert other["score"] == 1


def test_parallel_staging_does_not_emit_runtime(monkeypatch):
    monkeypatch.setenv("OPENRX_SUBSTANCE_PARALLEL_STAGING", "1")
    monkeypatch.setenv("OPENRX_SUBSTANCE_STAGING_SNAPSHOT", "snap_2026_08_substance_evidence_v3")
    snapshot = _load_snapshot("snap_2026_08_substance_evidence_v3")
    staging = build_parallel_staging_section(
        snapshot=snapshot,
        patient={"age": 72},
        medications=[
            {"rxcui": "1049621", "name": "oxycodone"},
            {"rxcui": "203229", "name": "alprazolam"},
        ],
    )
    assert staging.get("runtime_emitted") is False
    assert staging.get("snapshot_id") == "snap_2026_08_substance_evidence_v3"


def test_declined_serialization_no_false_positive():
    declined = _serialize_screening_result_for_clinician(
        {"status": "declined", "instrument_id": "inst_nida_taps_v1", "session_id": "s1"}
    )
    assert declined["clinician_status_label"] == DECLINED_CLINICIAN_LABEL
    assert declined["source_defined_results"] == []
    assert declined["further_assessment_actions"] == []
    assert declined["adverse_flag"] is False
    assert declined["diagnosis"] == DIAGNOSIS_NOT_ASSESSED
    assert declined.get("score") is None


def test_e2e_offer_start_gate_score_decline_reoffer_complete(workflow_env, activated):
    """Full staging workflow: offer → start → TAPS-1/2 → score → decline history → reoffer → complete."""
    wf = workflow_env
    review_id = "review-e2e-taps-1"
    patient_id = "patient-e2e-taps-1"

    offered = wf.clinician_offer(
        instrument_id="inst_nida_taps_v1",
        offer_kind="initial_offer",
        clinician_review_id=review_id,
        patient_id=patient_id,
        actor={"actor_id": "clin-e2e", "actor_role": "clinician", "actor_display_name": "Dr E2E"},
    )
    assert offered["screening_result"] is None
    assert offered["medication_data_creates_taps_score"] is False

    # Patient decline → clinician declined label, no score/diagnosis
    declined = wf.decline_offer(
        instrument_id="inst_nida_taps_v1",
        clinician_review_id=review_id,
        patient_id=patient_id,
    )
    assert declined["screening_result"] is None
    assert declined["clinician_status_label"] == DECLINED_CLINICIAN_LABEL
    assert declined["adverse_flag"] is False
    clin_declined = _serialize_screening_result_for_clinician(declined["session"])
    assert clin_declined["clinician_status_label"] == DECLINED_CLINICIAN_LABEL
    assert clin_declined["diagnosis"] == DIAGNOSIS_NOT_ASSESSED
    assert clin_declined.get("score") is None

    # Re-offer; original decline row remains
    reoffered = wf.clinician_offer(
        instrument_id="inst_nida_taps_v1",
        offer_kind="reoffer",
        clinician_review_id=review_id,
        patient_id=patient_id,
        actor={"actor_id": "clin-e2e", "actor_role": "clinician"},
    )
    assert reoffered["offer_kind"] == "reoffer"
    assert (
        wf.store.find_active_decline(
            instrument_id="inst_nida_taps_v1",
            clinician_review_id=review_id,
        )
        is not None
    )

    # Second session completes with male sex pre-screen facts → TAPS-1 → gates → heroin follow-ups → score
    started = wf.start_session(
        instrument_id="inst_nida_taps_v1",
        clinician_review_id=review_id,
        patient_id=patient_id,
        consent_or_acknowledgment=True,
        patient_facts=MALE,
        offer_context=reoffered.get("offer_context"),
    )
    session_id = started["session"]["session_id"]
    token = started["owner_token"]
    first_ids = {item["question_id"] for item in started["next"]["items"]}
    assert "taps1_alcohol_male" in first_ids or any("alcohol" in q for q in first_ids)

    answers = [
        ("taps1_tobacco", FREQUENCY_NEVER),
        ("taps1_alcohol_male", FREQUENCY_NEVER),
        ("taps1_illicit_drugs", FREQUENCY_WEEKLY),
        ("taps1_prescription_meds", FREQUENCY_NEVER),
        ("taps2_marijuana_gate", "no"),
        ("taps2_cocaine_meth_gate", "no"),
        ("taps2_heroin_gate", "yes"),
        ("taps2_other_recreational_gate", "no"),
        ("taps2_heroin_failed_control", "no"),
        ("taps2_heroin_concern", "no"),
    ]
    for qid, value in answers:
        wf.submit_response(
            session_id=session_id,
            owner_token=token,
            question_id=qid,
            response=value,
        )

    completed = wf.complete_session(
        session_id=session_id,
        owner_token=token,
        final_confirmation=True,
    )
    result = completed["screening_result"]
    assert result is not None
    assert result.get("display_as_diagnosis") is False
    interpretation = (result.get("interpretation") or {})
    assert interpretation.get("by_dimension")
    heroin = interpretation["by_dimension"]["heroin"]
    assert heroin["score"] >= 1
    assert heroin["label"] == "Problem Use"
    actions = build_further_assessment_actions(interpretation)
    assert any(
        a["dimension_id"] == "heroin" and a.get("separate_from_nida_category") for a in actions
    )

    clin = _serialize_screening_result_for_clinician(
        {
            **completed["session"],
            "score_result": completed["session"].get("score_result")
            or {"interpretation": interpretation},
            "interpretation": interpretation,
        }
    )
    assert clin["diagnosis"] == DIAGNOSIS_NOT_ASSESSED
    assert clin["display_as_diagnosis"] is False
    assert clin.get("adverse_flag") is False or any(
        d.get("score", 0) >= 1 for d in (clin.get("dimension_results") or [])
    )

    history = wf.store.list_for_clinician_review(review_id)
    statuses = {row.get("status") for row in history}
    assert "declined" in statuses
    assert "completed" in statuses

    # Medications never create TAPS score / positive screen
    option = _serialize_screening_option(
        activated,
        findings=[{"finding_id": "med_safety", "headline": "CNS stack"}],
        patient_facts={"clinician_review_id": review_id, "patient_id": patient_id},
    )
    assert option["medication_data_creates_taps_score"] is False


def test_inactive_production_api_start_returns_403(monkeypatch, taps_payload):
    from backend.api import app
    from backend.services.knowledge.sources.screening import workflow as wfmod

    monkeypatch.setattr(wfmod, "load_governed_instrument", lambda *a, **k: _instrument_from_dict(taps_payload))
    monkeypatch.setattr(wfmod, "load_governed_instrument_record", lambda *a, **k: taps_payload)
    monkeypatch.setattr(wfmod, "active_knowledge_snapshot", lambda: None)
    client = TestClient(app)
    response = client.post(
        "/api/screening/sessions",
        json={
            "instrument_id": "inst_nida_taps_v1",
            "consent_or_acknowledgment": True,
            "patient_facts": MALE,
        },
    )
    assert response.status_code == 403
    assert response.json()["detail"] in {"instrument_unavailable", "instrument_inactive"}


def test_active_json_points_at_combined_production():
    active = json.loads((REPO / "data/knowledge_snapshots/active.json").read_text())
    assert active["active_snapshot_id"] == "snap_2026_08_guideline_taps_combined_v1"
    assert active["active_policy_snapshot_id"] == "clinical_policy_v1"
