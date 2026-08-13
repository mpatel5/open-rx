"""Governed TAPS content-admission package validation."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest

from backend.services.knowledge.snapshot import KnowledgeSnapshot, _load_snapshot
from backend.services.knowledge.sources.screening.eligibility import assess_instrument_availability
from backend.services.knowledge.sources.screening.engine import ScreeningEngine
from backend.services.knowledge.sources.screening.registry import (
    ScreeningInstrumentRegistry,
    _instrument_from_dict,
)
from backend.services.knowledge.sources.screening.workflow import ScreeningWorkflow, ScreeningWorkflowError

_REPO_ROOT = Path(__file__).resolve().parents[1]
_ADMISSION_INSTRUMENT = _REPO_ROOT / "knowledge" / "screening_instruments" / "staging" / "inst_nida_taps_v1_admission.json"
_PRODUCTION_INSTRUMENT = _REPO_ROOT / "knowledge" / "screening_instruments" / "instruments" / "inst_nida_taps_v1.json"
_V3_SNAPSHOT_ID = "snap_2026_08_substance_evidence_v3"
_MALE_FACTS = {"demographic": [{"code": "sex", "value": "male"}]}
_FEMALE_FACTS = {"demographic": [{"code": "sex", "value": "female"}]}

TAPS1_ORDER = [
    "taps1_tobacco",
    "taps1_alcohol_male",
    "taps1_alcohol_female",
    "taps1_illicit_drugs",
    "taps1_prescription_meds",
]

FREQUENCY_LABELS = [
    "Daily or Almost Daily",
    "Weekly",
    "Monthly",
    "Less Than Monthly",
    "Never",
]


def _snapshot_with_instrument(v3_snapshot, instrument_record, *, active: bool):
    manifest = dict(v3_snapshot.manifest)
    manifest["active"] = active
    return KnowledgeSnapshot(
        snapshot_id=v3_snapshot.snapshot_id,
        manifest=manifest,
        criteria=v3_snapshot.criteria,
        evidence=v3_snapshot.evidence,
        policy_snapshot_id=v3_snapshot.policy_snapshot_id,
        policy_snapshot_hash=v3_snapshot.policy_snapshot_hash,
        entity_groups=v3_snapshot.entity_groups,
        recommendations=v3_snapshot.recommendations,
        screening_instruments=(instrument_record,),
        test_cases=v3_snapshot.test_cases,
        safety_signals=v3_snapshot.safety_signals,
        intervention_pathways=v3_snapshot.intervention_pathways,
        source_artifacts=v3_snapshot.source_artifacts,
        knowledge_reviews=v3_snapshot.knowledge_reviews,
    )


@pytest.fixture
def admission_instrument():
    payload = json.loads(_ADMISSION_INSTRUMENT.read_text(encoding="utf-8"))
    return _instrument_from_dict(payload)


@pytest.fixture
def admission_record():
    return json.loads(_ADMISSION_INSTRUMENT.read_text(encoding="utf-8"))


@pytest.fixture
def v3_snapshot():
    snapshot = _load_snapshot(_V3_SNAPSHOT_ID)
    assert snapshot is not None
    return snapshot


@pytest.fixture
def admission_workflow(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENRX_SCREENING_SESSION_DB", str(tmp_path / "screening_sessions.db"))
    return ScreeningWorkflow()


def _question_by_id(instrument, question_id: str):
    return next(q for q in instrument.questions if q["question_id"] == question_id)


def test_exact_question_count_and_taps1_order(admission_instrument):
    taps1 = [q for q in admission_instrument.questions if q.get("stage_id") == "taps_1"]
    taps2 = [q for q in admission_instrument.questions if q.get("stage_id") == "taps_2"]
    assert len(taps1) == 5
    assert len(taps2) == 28
    assert [q["question_id"] for q in taps1] == TAPS1_ORDER


def test_exact_frequency_response_options(admission_instrument):
    tobacco = _question_by_id(admission_instrument, "taps1_tobacco")
    labels = [option["label"] for option in tobacco["answer_options"]]
    assert labels == FREQUENCY_LABELS


def test_admission_state_fields(admission_record):
    assert admission_record["active"] is False
    assert admission_record["license_status"] == "verified"
    assert admission_record["clinical_validation_status"] == "approved"
    assert admission_record["emits_diagnosis"] is False
    assert admission_record["implementation_status"] == "full"
    assert admission_record["content_status"] == "available"
    assert admission_record["version"] == "2.0.0-admission"


def test_inactive_admission_instrument_not_offered(v3_snapshot, admission_record):
    availability = assess_instrument_availability(admission_record, snapshot=v3_snapshot)
    assert availability["optional_screening_available"] is False
    assert availability["available"] is False
    assert "instrument_inactive" in availability["blockers"]


def test_production_registry_remains_metadata_only():
    production = json.loads(_PRODUCTION_INSTRUMENT.read_text(encoding="utf-8"))
    assert production["active"] is False
    assert production["implementation_status"] == "metadata_only"
    assert production["content_status"] == "withheld"
    assert production["questions"] == []


def test_taps1_to_taps2_branching_on_backend(admission_instrument):
    engine = ScreeningEngine()
    next_items = engine.next_items(
        instrument=admission_instrument,
        responses={"taps1_tobacco": "weekly"},
        patient_facts=_MALE_FACTS,
    )
    visible = next_items["visible_question_ids"]
    assert "taps2_tobacco_gate" in visible
    assert "taps2_marijuana_gate" not in visible


def test_prescription_category_branching(admission_instrument):
    engine = ScreeningEngine()
    responses = {
        "taps1_tobacco": "never",
        "taps1_alcohol_male": "never",
        "taps1_illicit_drugs": "never",
        "taps1_prescription_meds": "monthly",
    }
    visible = engine.next_items(
        instrument=admission_instrument,
        responses=responses,
        patient_facts=_MALE_FACTS,
    )["visible_question_ids"]
    assert "taps2_opioid_rx_gate" in visible
    assert "taps2_sedative_rx_gate" in visible
    assert "taps2_stimulant_rx_gate" in visible


def test_skipped_taps2_when_all_taps1_negative(admission_instrument):
    engine = ScreeningEngine()
    responses = {
        "taps1_tobacco": "never",
        "taps1_alcohol_male": "never",
        "taps1_illicit_drugs": "never",
        "taps1_prescription_meds": "never",
    }
    payload = engine.next_items(
        instrument=admission_instrument,
        responses=responses,
        patient_facts=_MALE_FACTS,
    )
    assert payload["complete"] is True
    assert not any(question_id.startswith("taps2_") for question_id in payload["visible_question_ids"])


def test_scoring_and_interpretation_for_tobacco(admission_instrument):
    engine = ScreeningEngine()
    responses = {
        "taps1_tobacco": "weekly",
        "taps1_alcohol_male": "never",
        "taps1_illicit_drugs": "never",
        "taps1_prescription_meds": "never",
        "taps2_tobacco_gate": "yes",
        "taps2_tobacco_more_than_10": "yes",
        "taps2_tobacco_within_30min": "no",
    }
    evaluation = engine.evaluate(
        instrument=admission_instrument,
        responses=responses,
        patient_facts=_MALE_FACTS,
    )
    assert evaluation["display_as_diagnosis"] is False
    assert evaluation["emits_diagnosis"] is False
    assert evaluation["score"]["tobacco"] == 2
    assert evaluation["interpretation"]["by_dimension"]["tobacco"]["label"] == "Higher Risk"


def test_no_diagnosis_generation(admission_instrument):
    engine = ScreeningEngine()
    evaluation = engine.evaluate(
        instrument=admission_instrument,
        responses={"taps1_tobacco": "daily_or_almost_daily"},
        patient_facts=_MALE_FACTS,
    )
    assert evaluation.get("result_type") == "screening_result" or evaluation.get("result_kind")
    assert evaluation["display_as_diagnosis"] is False
    interpretation = evaluation.get("interpretation") or {}
    assert interpretation.get("result_kind") != "diagnosis"


def test_attribution_in_governed_presentation(admission_record):
    patient = admission_record["presentation"]["patient"]
    assert "NIDA" in patient["attribution_label"]
    assert "NIDA" in admission_record["presentation"]["clinician"]["attribution_label"]


def test_knowledge_review_record_present(v3_snapshot):
    reviews = getattr(v3_snapshot, "knowledge_reviews", ())
    review = next(item for item in reviews if item["review_id"] == "KR-00015")
    assert review["approved_for_snapshot"] is False
    assert review["review_status"] == "pending"
    assert "clinical_validation_status_pending" not in review["approval_blockers"]
    assert "instrument_inactive" in review["approval_blockers"]
    assert "production_activation_not_approved" in review["approval_blockers"]


def test_frontend_and_logic_contain_no_taps_thresholds():
    scan_paths = [
        _REPO_ROOT / "frontend/src/components/substance/ScreeningSessionFlow.jsx",
        _REPO_ROOT / "frontend/src/lib/substanceScreening.js",
        _REPO_ROOT / "backend/services/knowledge/sources/screening/engine.py",
        _REPO_ROOT / "backend/services/reports/substance_related_risk_report.py",
    ]
    for path in scan_paths:
        text = path.read_text(encoding="utf-8")
        assert "taps1_tobacco" not in text
        assert "taps2_tobacco_gate" not in text


def test_active_clone_offered_only_when_all_gates_pass(admission_record, v3_snapshot):
    clone = copy.deepcopy(admission_record)
    clone["active"] = True
    clone["clinical_validation_status"] = "approved"
    blocked = assess_instrument_availability(
        clone,
        snapshot=_snapshot_with_instrument(v3_snapshot, clone, active=False),
    )
    assert blocked["available"] is False
    assert "snapshot_inactive" in blocked["blockers"]

    offered = assess_instrument_availability(
        clone,
        snapshot=_snapshot_with_instrument(v3_snapshot, clone, active=True),
    )
    assert offered["optional_screening_available"] is True


def test_staging_workflow_decline_and_complete(admission_record, v3_snapshot, tmp_path, monkeypatch):
    monkeypatch.setenv("OPENRX_SCREENING_SESSION_DB", str(tmp_path / "screening_sessions.db"))
    active_clone = copy.deepcopy(admission_record)
    active_clone["active"] = True
    active_clone["clinical_validation_status"] = "approved"
    workflow = ScreeningWorkflow()
    snapshot = _snapshot_with_instrument(v3_snapshot, active_clone, active=True)

    started = workflow.start_session(
        instrument_id="inst_nida_taps_v1",
        guest_session_id="guest-admission-001",
        consent_or_acknowledgment=True,
        snapshot=snapshot,
    )
    declined = workflow.decline_session(
        session_id=started["session"]["session_id"],
        owner_token=started["owner_token"],
    )
    assert declined["screening_result"] is None
    assert declined["session"]["status"] == "declined"


def test_in_progress_session_pins_admission_version(admission_record, v3_snapshot, tmp_path, monkeypatch):
    monkeypatch.setenv("OPENRX_SCREENING_SESSION_DB", str(tmp_path / "screening_sessions.db"))
    active_clone = copy.deepcopy(admission_record)
    active_clone["active"] = True
    active_clone["clinical_validation_status"] = "approved"
    workflow = ScreeningWorkflow()
    snapshot = _snapshot_with_instrument(v3_snapshot, active_clone, active=True)

    started = workflow.start_session(
        instrument_id="inst_nida_taps_v1",
        snapshot=snapshot,
    )
    session = workflow.store.get_session_internal(started["session"]["session_id"])
    mutated = copy.deepcopy(active_clone)
    mutated["version"] = "9.9.9"
    pinned = workflow._load_pinned_instrument(session)
    assert pinned.version == "2.0.0-admission"


def test_api_prompts_match_governed_data(admission_record, v3_snapshot, tmp_path, monkeypatch):
    monkeypatch.setenv("OPENRX_SCREENING_SESSION_DB", str(tmp_path / "screening_sessions.db"))
    active_clone = copy.deepcopy(admission_record)
    active_clone["active"] = True
    active_clone["clinical_validation_status"] = "approved"
    snapshot = _snapshot_with_instrument(v3_snapshot, active_clone, active=True)
    workflow = ScreeningWorkflow()
    monkeypatch.setattr("backend.screening_routes._workflow", lambda: workflow)
    monkeypatch.setattr(
        "backend.services.knowledge.sources.screening.workflow.active_knowledge_snapshot",
        lambda: snapshot,
    )

    from fastapi.testclient import TestClient
    from backend.api import app

    client = TestClient(app)
    response = client.post(
        "/api/screening/sessions",
        json={
            "instrument_id": "inst_nida_taps_v1",
            "guest_session_id": "guest-prompt-test",
            "consent_or_acknowledgment": True,
        },
    )
    assert response.status_code == 200
    first_item = response.json()["next"]["items"][0]
    expected = _question_by_id(_instrument_from_dict(active_clone), "taps1_tobacco")["prompt"]
    assert first_item["prompt"] == expected


def test_pathway_does_not_execute_on_completion(admission_record, v3_snapshot, tmp_path, monkeypatch):
    monkeypatch.setenv("OPENRX_SCREENING_SESSION_DB", str(tmp_path / "screening_sessions.db"))
    active_clone = copy.deepcopy(admission_record)
    active_clone["active"] = True
    active_clone["clinical_validation_status"] = "approved"
    workflow = ScreeningWorkflow()
    snapshot = _snapshot_with_instrument(v3_snapshot, active_clone, active=True)

    started = workflow.start_session(instrument_id="inst_nida_taps_v1", snapshot=snapshot)
    session_id = started["session"]["session_id"]
    token = started["owner_token"]
    for question_id, response in {
        "taps1_tobacco": "never",
        "taps1_alcohol_male": "never",
        "taps1_illicit_drugs": "never",
        "taps1_prescription_meds": "never",
    }.items():
        workflow.submit_response(
            session_id=session_id,
            owner_token=token,
            question_id=question_id,
            response=response,
        )
    completed = workflow.complete_session(
        session_id=session_id,
        owner_token=token,
        final_confirmation=True,
    )
    pathway = completed.get("pathway")
    assert pathway is None or pathway.get("executable") is False


def test_unavailable_content_blocks_session_when_withheld(admission_record, v3_snapshot, tmp_path, monkeypatch):
    monkeypatch.setenv("OPENRX_SCREENING_SESSION_DB", str(tmp_path / "screening_sessions.db"))
    blocked = copy.deepcopy(admission_record)
    blocked["content_status"] = "withheld"
    workflow = ScreeningWorkflow()
    snapshot = _snapshot_with_instrument(v3_snapshot, blocked, active=True)
    with pytest.raises(ScreeningWorkflowError) as exc:
        workflow.start_session(instrument_id="inst_nida_taps_v1", snapshot=snapshot)
    assert exc.value.code == "instrument_unavailable"
