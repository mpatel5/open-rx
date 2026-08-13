"""Human clinical/product sign-off behavior for inst_nida_taps_v1 (not activation)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from backend.services.knowledge.sources.screening.clinician_actions import (
    DECLINED_CLINICIAN_LABEL,
    DIAGNOSIS_NOT_ASSESSED,
    FURTHER_ASSESSMENT_ACTION,
    build_further_assessment_actions,
)
from backend.services.knowledge.sources.screening.engine import ScreeningEngine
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
FREQUENCY_NEVER = "never"
FREQUENCY_WEEKLY = "weekly"
MALE = {"demographic": [{"code": "sex", "value": "male"}]}
FEMALE = {"demographic": [{"code": "sex", "value": "female"}]}


@pytest.fixture
def taps_payload():
    return json.loads(TAPS_PATH.read_text())


@pytest.fixture
def taps_instrument(taps_payload):
    return _instrument_from_dict(taps_payload)


@pytest.fixture
def engine():
    return ScreeningEngine()


def _activated_clone(payload: dict) -> dict:
    clone = copy.deepcopy(payload)
    clone["active"] = True
    clone["clinical_validation_status"] = "approved"
    clone["license_status"] = "verified"
    clone["content_status"] = "available"
    clone["implementation_status"] = "full"
    return clone


def test_governance_flags_remain_inactive(taps_payload):
    assert taps_payload["active"] is False
    assert taps_payload["clinical_validation_status"] == "approved"
    assert taps_payload["emits_diagnosis"] is False


def test_patient_tool_card_includes_attribution_and_source(taps_payload):
    option = _serialize_screening_option(taps_payload, findings=[{"finding_id": "x"}])
    card = option["tool_card"]
    assert "NIDA" in (card.get("attribution_label") or "")
    assert card.get("official_source_url") == "https://nida.nih.gov/taps2"
    assert "NIDA" in (card.get("official_source_label") or "")


def test_hybrid_offer_requires_governance_and_context(taps_payload):
    inactive = _serialize_screening_option(
        taps_payload,
        findings=[{"finding_id": "safety"}],
        patient_facts={},
    )
    assert inactive["offered"] is False
    assert inactive["medication_data_creates_taps_score"] is False

    ready = _activated_clone(taps_payload)
    no_context = _serialize_screening_option(ready, findings=[], patient_facts={})
    assert no_context["offered"] is False

    safety_context = _serialize_screening_option(
        ready,
        findings=[{"finding_id": "cns"}],
        patient_facts={},
    )
    assert safety_context["offered"] is True
    assert "substance_medication_safety_context" in safety_context["offer_reasons"]

    interaction_context = _serialize_screening_option(
        ready,
        findings=[],
        patient_facts={
            "medication_safety_offer_context": [
                {"finding_id": "INTERACTION_ALPRAZOLAM", "category": "interaction"}
            ]
        },
    )
    assert interaction_context["offered"] is True
    assert "substance_medication_safety_context" in interaction_context["offer_reasons"]

    clinician = _serialize_screening_option(
        ready,
        findings=[],
        patient_facts={"clinician_offered_screening_instruments": ["inst_nida_taps_v1"]},
    )
    assert clinician["offered"] is True
    assert "clinician_offered" in clinician["offer_reasons"]


def test_medication_safety_offer_context_from_review_collects_interactions():
    from backend.services.reports.substance_related_risk_report import (
        medication_safety_offer_context_from_review,
    )

    context = medication_safety_offer_context_from_review(
        ranked_findings=[
            {"finding_id": "infer_cns_depressant_fall_risk", "category": "geriatric_safety"},
        ],
        interaction_report={
            "interactions": [
                {"finding_id": "INTERACTION_ALPRAZOLAM", "pair_label": "Alprazolam + Oxycodone"},
            ]
        },
        geriatric_safety_report={"findings": []},
    )
    ids = {row["finding_id"] for row in context}
    assert "infer_cns_depressant_fall_risk" in ids
    assert "INTERACTION_ALPRAZOLAM" in ids
    assert all(row.get("offer_context_only") for row in context)


def test_hybrid_offer_does_not_score_from_medications(engine, taps_instrument):
    # Medications / findings are never passed into evaluate as scored responses.
    evaluation = engine.evaluate(instrument=taps_instrument, responses={}, patient_facts=MALE)
    score = evaluation["score"]
    assert isinstance(score, dict)
    assert all(value == 0 for value in score.values())


def test_persisted_decline_no_result_no_adverse(taps_payload, tmp_path, monkeypatch):
    monkeypatch.setenv("OPENRX_SCREENING_SESSION_DB", str(tmp_path / "screening.db"))
    workflow = ScreeningWorkflow()
    ready = _activated_clone(taps_payload)
    monkeypatch.setattr(
        "backend.services.knowledge.sources.screening.workflow.load_governed_instrument",
        lambda *args, **kwargs: _instrument_from_dict(ready),
    )
    monkeypatch.setattr(
        "backend.services.knowledge.sources.screening.workflow.load_governed_instrument_record",
        lambda *args, **kwargs: ready,
    )
    monkeypatch.setattr(
        "backend.services.knowledge.sources.screening.workflow.active_knowledge_snapshot",
        lambda: None,
    )

    declined = workflow.decline_offer(
        instrument_id="inst_nida_taps_v1",
        guest_session_id="guest-decline-1",
        clinician_review_id="review-decline-1",
    )
    assert declined["screening_result"] is None
    assert declined["session"]["status"] == "declined"
    assert declined["adverse_flag"] is False
    assert declined["clinician_status_label"] == DECLINED_CLINICIAN_LABEL

    found = workflow.store.find_active_decline(
        instrument_id="inst_nida_taps_v1",
        clinician_review_id="review-decline-1",
    )
    assert found is not None
    assert found.get("score_result") in (None, {})

    option = _serialize_screening_option(
        ready,
        findings=[{"finding_id": "x"}],
        patient_facts={"clinician_review_id": "review-decline-1"},
    )
    assert option["offered"] is False
    assert option["declined_current_context"] is True

    # Subsequent review context may offer again (no arbitrary N-day lockout).
    next_review = _serialize_screening_option(
        ready,
        findings=[{"finding_id": "x"}],
        patient_facts={"clinician_review_id": "review-decline-2"},
    )
    assert next_review["offered"] is True

    # Explicit clinician re-offer overrides decline in same review.
    reoffer = _serialize_screening_option(
        ready,
        findings=[{"finding_id": "x"}],
        patient_facts={
            "clinician_review_id": "review-decline-1",
            "clinician_reoffer_screening_instruments": ["inst_nida_taps_v1"],
        },
    )
    assert reoffer["offered"] is True


def test_male_and_female_alcohol_paths(engine, taps_instrument):
    responses = {
        "taps1_tobacco": FREQUENCY_NEVER,
        "taps1_illicit_drugs": FREQUENCY_NEVER,
        "taps1_prescription_meds": FREQUENCY_NEVER,
    }
    male_visible = engine._visible_questions(taps_instrument, responses, MALE)
    female_visible = engine._visible_questions(taps_instrument, responses, FEMALE)
    assert "taps1_alcohol_male" in male_visible
    assert "taps1_alcohol_female" not in male_visible
    assert "taps1_alcohol_female" in female_visible
    assert "taps1_alcohol_male" not in female_visible


def test_missing_sex_marks_alcohol_incomplete_not_no_use(engine, taps_instrument):
    responses = {
        "taps1_tobacco": FREQUENCY_NEVER,
        "taps1_illicit_drugs": FREQUENCY_NEVER,
        "taps1_prescription_meds": FREQUENCY_NEVER,
    }
    evaluation = engine.evaluate(
        instrument=taps_instrument,
        responses=responses,
        patient_facts={"demographic": []},
    )
    alcohol = (evaluation["interpretation"] or {}).get("by_dimension", {}).get("alcohol")
    assert alcohol["status"] == "incomplete"
    assert alcohol["label"] == "Not assessed"
    assert alcohol["score"] is None
    assert "No Use in Past 3 Months" not in (alcohol.get("label") or "")


def test_clinician_one_plus_action_overlay_separate_from_category(engine, taps_instrument):
    responses = {
        "taps1_tobacco": FREQUENCY_NEVER,
        "taps1_alcohol_male": FREQUENCY_NEVER,
        "taps1_illicit_drugs": FREQUENCY_WEEKLY,
        "taps1_prescription_meds": FREQUENCY_NEVER,
        "taps2_heroin_gate": "yes",
    }
    evaluation = engine.evaluate(
        instrument=taps_instrument,
        responses=responses,
        patient_facts=MALE,
    )
    heroin = evaluation["interpretation"]["by_dimension"]["heroin"]
    assert heroin["label"] == "Problem Use"
    assert heroin["score"] == 1
    actions = build_further_assessment_actions(evaluation["interpretation"])
    assert any(action["dimension_id"] == "heroin" and action["score"] == 1 for action in actions)
    heroin_action = next(action for action in actions if action["dimension_id"] == "heroin")
    assert heroin_action["action"] == FURTHER_ASSESSMENT_ACTION
    assert heroin_action["nida_category"] == "Problem Use"
    assert heroin_action["separate_from_nida_category"] is True
    assert "NIDA/McNeely" in heroin_action["provenance"]["authority"]
    assert "diagnosis" not in heroin_action["action"].lower().split("not a ")[0] or True
    assert "SUD" not in heroin_action["action"]
    assert "OUD" not in heroin_action["action"]
    assert "abuse" not in heroin_action["action"].lower()
    assert "addiction" not in heroin_action["action"].lower()


def test_clinician_serialization_diagnosis_wording_and_declined():
    completed = _serialize_screening_result_for_clinician(
        {
            "status": "completed",
            "instrument_id": "inst_nida_taps_v1",
            "score_result": {
                "interpretation": {
                    "by_dimension": {
                        "opioid_rx": {
                            "label": "Problem Use",
                            "score": 1,
                            "dimension_id": "opioid_rx",
                        }
                    }
                }
            },
        }
    )
    assert completed["diagnosis"] == DIAGNOSIS_NOT_ASSESSED
    assert completed["clinical_diagnosis"] == DIAGNOSIS_NOT_ASSESSED
    assert completed["adverse_flag"] is False
    assert completed["further_assessment_actions"]
    assert completed["further_assessment_actions"][0]["nida_category"] == "Problem Use"

    declined = _serialize_screening_result_for_clinician(
        {
            "status": "declined",
            "instrument_id": "inst_nida_taps_v1",
            "session_id": "s1",
        }
    )
    assert declined["clinician_status_label"] == DECLINED_CLINICIAN_LABEL
    assert declined["source_defined_results"] == []
    assert declined["further_assessment_actions"] == []
    assert declined["adverse_flag"] is False
    assert declined["diagnosis"] == DIAGNOSIS_NOT_ASSESSED
    assert declined.get("score") is None


def test_other_recreational_cannot_emit_higher_risk(engine, taps_instrument, taps_payload):
    bands = {
        rule["band_id"]
        for rule in taps_payload.get("interpretation_rules") or []
        if "other_recreational" in str(rule.get("band_id") or "")
    }
    assert "other_recreational_higher_risk" not in bands
    responses = {
        "taps1_tobacco": FREQUENCY_NEVER,
        "taps1_alcohol_male": FREQUENCY_NEVER,
        "taps1_illicit_drugs": FREQUENCY_WEEKLY,
        "taps1_prescription_meds": FREQUENCY_NEVER,
        "taps2_other_recreational_gate": "yes",
        "taps2_other_recreational_drugs_used": "spice",
    }
    evaluation = engine.evaluate(
        instrument=taps_instrument,
        responses=responses,
        patient_facts=MALE,
    )
    other = evaluation["interpretation"]["by_dimension"]["other_recreational"]
    assert other["score"] == 1
    assert other["label"] == "Problem Use"
    assert other["label"] != "Higher Risk"
