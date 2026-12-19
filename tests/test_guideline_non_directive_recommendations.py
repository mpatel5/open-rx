"""Tests for non-directive guideline recommendation handling."""

from __future__ import annotations

import pytest

from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.ingestion.guideline_extractor import (
    extract_guideline_candidates_from_section,
)
from backend.services.knowledge.ingestion.guideline_pipeline import ingest_guideline_document_candidates
from backend.services.knowledge.ingestion.source_action_classification import classify_source_action
from tests.phase1d_guideline_fixtures import SNAPSHOT_ID, af_corpus_path, af_patient


RATE_CONTROL_SECTION = "4_2_2_rate_control"
RATE_CONTROL_SPAN = (
    "Beta-blockers or nondihydropyridine calcium channel blockers may be used for ventricular "
    "rate control in patients with atrial fibrillation (Class IIa; Level of Evidence B-R)."
)
ANTICOAG_SPAN_PREFIX = "For patients with atrial fibrillation and a CHA2DS2-VASc score"


@pytest.mark.parametrize(
    ("text", "expected_classification"),
    [
        ("Therapy may be used in eligible patients (Class IIa; Level of Evidence B-R).", "optional_or_reasonable_strategy"),
        ("Therapy is reasonable for eligible patients (Class IIa; Level of Evidence B-R).", "optional_or_reasonable_strategy"),
        ("Therapy can be considered for eligible patients (Class IIa; Level of Evidence B-R).", "optional_or_reasonable_strategy"),
        (
            "Oral anticoagulation is recommended to reduce stroke risk (Class I; Level of Evidence A).",
            "mandatory_treatment_requirement",
        ),
        (
            "Screening should be performed annually (Class I; Level of Evidence A).",
            "mandatory_treatment_requirement",
        ),
    ],
)
def test_source_action_classification_distinguishes_permissive_and_mandatory(text, expected_classification):
    result = classify_source_action(text)
    assert result["sourceActionClassification"] == expected_classification


def test_rate_control_section_extracts_non_directive_recommendation_without_gap_derivation():
    candidates = extract_guideline_candidates_from_section(
        section_key=RATE_CONTROL_SECTION,
        section_text=f"## 4.2.2 Rate Control\n\n{RATE_CONTROL_SPAN}",
        section_hierarchy=["4.2.2 Rate Control"],
        route_id="atrial_fibrillation",
    )
    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.source_action_classification == "optional_or_reasonable_strategy"
    assert candidate.criterion_type == "guideline_recommendation"
    assert candidate.automatic_gap_evaluation_eligible is False
    assert candidate.recommendation_class == "class_iia"
    assert candidate.evidence_level == "B-R"
    assert "may_be_used" in candidate.permissive_language


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_mandatory_anticoagulation_remains_gap_eligible_when_prerequisites_present():
    candidates = extract_guideline_candidates_from_section(
        section_key="4_2_1_oral_anticoagulation_for_stroke_prevention",
        section_text=af_corpus_path().joinpath("extracted.txt").read_text(),
        section_hierarchy=["4.2.1 Oral Anticoagulation for Stroke Prevention"],
        route_id="atrial_fibrillation",
    )
    gap_candidates = [item for item in candidates if item.automatic_gap_evaluation_eligible]
    assert len(gap_candidates) == 1
    assert gap_candidates[0].source_action_classification == "mandatory_treatment_requirement"
    assert gap_candidates[0].criterion_type == "guideline_gap"


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_full_document_ingestion_includes_non_directive_rate_control_record():
    _document, criteria, _evidence = ingest_guideline_document_candidates(
        corpus_path=af_corpus_path(),
        knowledge_snapshot_id=SNAPSHOT_ID,
    )
    gap = [item for item in criteria if item.get("criterionType") == "guideline_gap"]
    non_directive = [item for item in criteria if item.get("criterionType") == "guideline_recommendation"]
    assert len(gap) == 1
    assert len(non_directive) == 1
    rate_control = non_directive[0]
    assert rate_control["automaticGapEvaluationEligible"] is False
    assert "evaluatorDerivation" not in rate_control
    assert rate_control["sourceDerivedRecommendation"]["sourceActionClassification"] == (
        "optional_or_reasonable_strategy"
    )
    assert rate_control["reviewRequired"] is True


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_non_directive_recommendation_does_not_emit_gap_finding(built_af_snapshot_with_rate_control):
    patient, risk_calculators = af_patient(sex="male", score=1)
    findings = evaluate_governed_criteria(
        patient=patient,
        medications=[{"generic_name": "metoprolol"}],
        snapshot=built_af_snapshot_with_rate_control,
        risk_calculators=risk_calculators,
    )
    assert findings == []


@pytest.fixture
def guideline_snapshot_root(tmp_path, monkeypatch):
    monkeypatch.setattr("backend.services.knowledge.source_snapshot_builder._SNAPSHOT_ROOT", tmp_path)
    monkeypatch.setattr("backend.services.knowledge.snapshot._SNAPSHOT_ROOT", tmp_path)
    monkeypatch.setattr("backend.services.knowledge.combined_snapshot_builder._SNAPSHOT_ROOT", tmp_path)
    return tmp_path


@pytest.fixture
def built_af_snapshot_with_rate_control(guideline_snapshot_root, monkeypatch):
    from backend.services.knowledge.guideline_snapshot_pipeline import build_guideline_source_snapshot
    from backend.services.knowledge.snapshot import _load_snapshot
    from tests.phase1d_guideline_fixtures import VALIDATION_RECORD_ID

    monkeypatch.setenv("OPENRX_GOVERNED_PARALLEL", "1")
    build_guideline_source_snapshot(
        corpus_path=af_corpus_path(),
        snapshot_id="snap_test_af_with_rate_control",
        description="AF snapshot with non-directive rate-control proof record",
        validation_record_id=VALIDATION_RECORD_ID,
        section_keys=None,
    )
    return _load_snapshot("snap_test_af_with_rate_control")
