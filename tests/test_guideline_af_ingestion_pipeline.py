"""Phase 1D — AF anticoagulation guideline ingestion pipeline tests."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from backend.services.evidence.condition_router import resolve_active_routes
from backend.services.findings.adapters import adapt_guideline_gap_report
from backend.services.knowledge.combined_snapshot_builder import snapshot_content_hash
from backend.services.knowledge.guideline_parity import compare_af_anticoagulation_gap_parity
from backend.services.knowledge.guideline_snapshot_pipeline import build_guideline_source_snapshot
from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.ingestion.guideline_document import load_governed_guideline_document
from backend.services.knowledge.ingestion.guideline_extractor import (
    extract_guideline_candidates_from_section,
)
from backend.services.knowledge.ingestion.guideline_pipeline import ingest_guideline_document_candidates
from backend.services.knowledge.ingestion.guideline_section_selector import require_guideline_section
from backend.services.knowledge.ingestion.validation import (
    promote_validated_criterion,
    validate_source_fidelity,
    validate_source_span_in_section,
)
from backend.services.knowledge.provenance_policy import (
    PROVENANCE_SOURCE_EXTRACTED,
    has_complete_source_provenance,
    is_production_eligible_criterion,
)
from backend.services.knowledge.snapshot import _load_snapshot, deactivate_knowledge_snapshot
from backend.services.optimization.guideline_optimizer_rules import evaluate_guideline_optimizer_rules
from tests.phase1d_guideline_fixtures import (
    SECTION_KEY,
    SNAPSHOT_ID,
    VALIDATION_RECORD_ID,
    af_corpus_path,
    af_patient,
    governed_source_span,
)

_PRODUCTION_GUIDELINE_MODULES = (
    Path(__file__).resolve().parents[1] / "backend" / "services" / "knowledge" / "ingestion" / "guideline_extractor.py",
    Path(__file__).resolve().parents[1] / "backend" / "services" / "knowledge" / "ingestion" / "guideline_pipeline.py",
    Path(__file__).resolve().parents[1] / "backend" / "services" / "knowledge" / "guideline_snapshot_pipeline.py",
)
_PRODUCTION_EVALUATOR_MODULES = (
    Path(__file__).resolve().parents[1] / "backend" / "services" / "knowledge" / "expression_evaluator.py",
    Path(__file__).resolve().parents[1] / "backend" / "services" / "knowledge" / "governed_evaluator.py",
    Path(__file__).resolve().parents[1] / "backend" / "services" / "knowledge" / "medication_concept_matcher.py",
    Path(__file__).resolve().parents[1] / "backend" / "services" / "knowledge" / "ingestion" / "eligibility_expression_builder.py",
)


@pytest.fixture
def guideline_snapshot_root(tmp_path, monkeypatch):
    monkeypatch.setattr("backend.services.knowledge.source_snapshot_builder._SNAPSHOT_ROOT", tmp_path)
    monkeypatch.setattr("backend.services.knowledge.snapshot._SNAPSHOT_ROOT", tmp_path)
    monkeypatch.setattr("backend.services.knowledge.combined_snapshot_builder._SNAPSHOT_ROOT", tmp_path)
    return tmp_path


@pytest.fixture
def built_af_snapshot(guideline_snapshot_root, monkeypatch):
    monkeypatch.setenv("OPENRX_GOVERNED_PARALLEL", "1")
    build_guideline_source_snapshot(
        corpus_path=af_corpus_path(),
        snapshot_id=SNAPSHOT_ID,
        description="Phase 1D AF oral anticoagulation source-extracted slice",
        validation_record_id=VALIDATION_RECORD_ID,
        section_keys=(SECTION_KEY,),
    )
    from backend.services.knowledge.guideline_clinical_review_pipeline import (
        promote_guideline_snapshot_with_technical_validation,
    )

    promote_guideline_snapshot_with_technical_validation(
        snapshot_id=SNAPSHOT_ID,
        review_id="review_af_oral_anticoagulation_2026_07_24",
        reviewer_identity="openrx-engineering-validation@staging",
        review_date="2026-07-24",
        disposition="technically_validated_for_parallel_staging",
        reviewer_comments="Engineering validation fixture.",
        output_root=guideline_snapshot_root,
    )
    return _load_snapshot(SNAPSHOT_ID)

@pytest.fixture
def extracted_guideline_pipeline():
    document, criteria, evidence = ingest_guideline_document_candidates(
        corpus_path=af_corpus_path(),
        knowledge_snapshot_id=SNAPSHOT_ID,
    )
    return document, criteria, evidence


def _evaluate(snapshot, *, sex: str, score: int | None, medications: list[dict]):
    patient, risk_calculators = af_patient(sex=sex, score=score)
    return evaluate_governed_criteria(
        patient=patient,
        medications=medications,
        snapshot=snapshot,
        risk_calculators=risk_calculators,
    )


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_ingestion_produces_source_extracted_af_gap_candidate(extracted_guideline_pipeline):
    document, criteria, _evidence = extracted_guideline_pipeline
    assert document.document_id == "acc_aha_af_2023"
    gap = [item for item in criteria if item.get("criterionType") == "guideline_gap"]
    non_directive = [item for item in criteria if item.get("criterionType") == "guideline_recommendation"]
    assert len(gap) == 1
    assert len(non_directive) == 1
    criterion = gap[0]
    assert criterion["provenanceClassification"] == PROVENANCE_SOURCE_EXTRACTED
    assert criterion["criterionType"] == "guideline_gap"
    assert criterion["routeId"] == "atrial_fibrillation"
    assert "requiresCalculator" not in criterion
    assert "absentRxclassKeywords" not in criterion
    assert criterion["sourceDerivedRecommendation"]["eligiblePatientExpression"]["kind"] == "any"
    assert criterion["evaluatorDerivation"]["derivationKind"] == "recommended_therapy_absent"
    assert has_complete_source_provenance(criterion)


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_exact_source_span_matches_governed_document_verbatim(extracted_guideline_pipeline):
    document, criteria, _evidence = extracted_guideline_pipeline
    criterion = criteria[0]
    provenance = criterion["sourceProvenance"]
    section_text = require_guideline_section(document, provenance["sourceSection"])
    expected = governed_source_span()
    assert provenance["sourceSpanOriginal"] == expected
    assert expected in section_text
    span_ok, reason = validate_source_span_in_section(
        source_span_original=provenance["sourceSpanOriginal"],
        source_span_normalized=provenance["sourceSpanNormalized"],
        section_text=section_text,
    )
    assert span_ok, reason
    fidelity_ok, gaps = validate_source_fidelity(criterion=criterion, section_text=section_text)
    assert fidelity_ok, gaps


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_preserves_both_sex_specific_thresholds(extracted_guideline_pipeline):
    expression = extracted_guideline_pipeline[1][0]["applicability"]
    male_threshold = expression["expressions"][0]["expressions"][1]["value"]
    female_threshold = expression["expressions"][1]["expressions"][1]["value"]
    assert male_threshold == 2
    assert female_threshold == 3


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_recommendation_strength_and_evidence_level(extracted_guideline_pipeline):
    _document, criteria, evidence = extracted_guideline_pipeline
    provenance = criteria[0]["sourceProvenance"]
    assert provenance["recommendationClass"] == "class_i"
    assert provenance["evidenceLevel"] == "A"
    assert evidence[0]["evidenceLevel"] == "A"


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_missing_section_failure():
    document = load_governed_guideline_document(corpus_path=af_corpus_path())
    with pytest.raises(ValueError, match="Missing required guideline section"):
        require_guideline_section(document, "nonexistent_section")


def test_non_directive_rate_control_extracted_without_gap_derivation():
    rate_section = (
        "Beta-blockers or nondihydropyridine calcium channel blockers may be used for "
        "ventricular rate control in patients with atrial fibrillation "
        "(Class IIa; Level of Evidence B-R)"
    )
    candidates = extract_guideline_candidates_from_section(
        section_key="4_2_2_rate_control",
        section_text=rate_section,
        section_hierarchy=["4.2.2 Rate Control"],
        route_id="atrial_fibrillation",
    )
    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.criterion_type == "guideline_recommendation"
    assert candidate.automatic_gap_evaluation_eligible is False
    assert candidate.source_action_classification == "optional_or_reasonable_strategy"


def test_no_optimizer_catalog_access_in_production_modules():
    for path in _PRODUCTION_GUIDELINE_MODULES:
        source = path.read_text().replace("Does not read guideline_optimizer_rules.json", "")
        assert "guideline_optimizer_rules.json" not in source
        assert "evaluate_guideline_optimizer_rules" not in source


def test_no_af_or_threshold_specific_production_evaluator_code():
    banned = ("acc_aha_af_2023", "af_anticoagulation_gap", "cha2ds2_vasc_gte", "atrial_fibrillation")
    for path in _PRODUCTION_GUIDELINE_MODULES + _PRODUCTION_EVALUATOR_MODULES:
        source = path.read_text().lower()
        for token in banned:
            assert token not in source


@pytest.mark.parametrize(
    ("sex", "score", "should_fire"),
    [
        ("male", 1, False),
        ("male", 2, True),
        ("female", 2, False),
        ("female", 3, True),
    ],
)
@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_sex_specific_threshold_boundaries(built_af_snapshot, sex, score, should_fire):
    findings = _evaluate(
        built_af_snapshot,
        sex=sex,
        score=score,
        medications=[{"generic_name": "metoprolol", "related_concepts": ["Beta-Adrenergic Blocker"]}],
    )
    assert bool(findings) is should_fire


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_qualifying_anticoagulant_present_suppresses_gap(built_af_snapshot):
    for medications in (
        [{"generic_name": "warfarin", "rxcui": "11289"}],
        [{"generic_name": "apixaban", "raw_name": "Eliquis 5 mg", "rxcui": "1364430", "related_concepts": ["Direct Factor Xa Inhibitor"]}],
        [{"generic_name": "dabigatran", "rxcui": "1037042"}],
    ):
        findings = _evaluate(built_af_snapshot, sex="male", score=2, medications=medications)
        assert findings == []


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_unknown_sex_produces_no_finding(built_af_snapshot):
    patient = {"age": 76, "conditions": ["Atrial fibrillation (persistent)"]}
    findings = evaluate_governed_criteria(
        patient=patient,
        medications=[{"generic_name": "metoprolol"}],
        snapshot=built_af_snapshot,
        risk_calculators={"cha2ds2_vasc": {"score": 3}},
    )
    assert findings == []


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_missing_cha2ds2_vasc_produces_no_finding(built_af_snapshot):
    findings = _evaluate(
        built_af_snapshot,
        sex="female",
        score=None,
        medications=[{"generic_name": "metoprolol"}],
    )
    assert findings == []


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_terminology_version_change_alters_snapshot_hash(extracted_guideline_pipeline, guideline_snapshot_root):
    _document, criteria, evidence = extracted_guideline_pipeline
    promoted = promote_validated_criterion(
        criteria[0],
        validation_record_id=VALIDATION_RECORD_ID,
        clinical_reviewer="phase1d_test_reviewer",
    )
    from backend.services.knowledge.source_snapshot_builder import build_source_extracted_snapshot

    build_source_extracted_snapshot(
        snapshot_id="snap_test_term_hash_a",
        criteria=[promoted],
        evidence=evidence,
        description="terminology hash baseline",
    )
    hash_a = snapshot_content_hash("snap_test_term_hash_a", snapshot_root=guideline_snapshot_root)

    bumped = copy.deepcopy(promoted)
    bumped["sourceProvenance"]["terminologyMappings"][0]["terminologyVersion"] = (
        "clinical_medication_concept_terminology_audit_bump"
    )
    build_source_extracted_snapshot(
        snapshot_id="snap_test_term_hash_b",
        criteria=[bumped],
        evidence=evidence,
        description="terminology hash bumped",
    )
    hash_b = snapshot_content_hash("snap_test_term_hash_b", snapshot_root=guideline_snapshot_root)
    assert hash_a != hash_b


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_snapshot_deactivation_produces_no_findings(guideline_snapshot_root):
    build_guideline_source_snapshot(
        corpus_path=af_corpus_path(),
        snapshot_id=SNAPSHOT_ID,
        description="Phase 1D AF oral anticoagulation source-extracted slice",
        validation_record_id=VALIDATION_RECORD_ID,
        section_keys=(SECTION_KEY,),
        mark_active=True,
    )
    deactivate_knowledge_snapshot()
    assert evaluate_governed_criteria(
        patient={"age": 76, "conditions": ["Atrial fibrillation"]},
        medications=[{"generic_name": "metoprolol"}],
        snapshot=None,
        risk_calculators={"cha2ds2_vasc": {"score": 3}},
    ) == []


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_legacy_and_source_extracted_af_anticoagulation_gap_parity(built_af_snapshot):
    conditions = ["Atrial fibrillation (persistent)"]
    patient = {"age": 76, "sex": "female", "conditions": conditions}
    route_ids = {route["route_id"] for route in resolve_active_routes(conditions, patient)}
    medications = [{"generic_name": "metoprolol", "related_concepts": ["Beta-Adrenergic Blocker"]}]
    risk_calculators = {"cha2ds2_vasc": {"score": 3}}

    legacy_raw = evaluate_guideline_optimizer_rules(
        medications,
        patient,
        conditions=conditions,
        active_route_ids=route_ids,
        risk_calculators=risk_calculators,
    )
    legacy_findings = adapt_guideline_gap_report({"findings": legacy_raw})
    governed_findings = evaluate_governed_criteria(
        patient=patient,
        medications=medications,
        snapshot=built_af_snapshot,
        risk_calculators=risk_calculators,
    )
    parity = compare_af_anticoagulation_gap_parity(
        legacy_findings=legacy_findings,
        governed_findings=governed_findings,
    )
    assert parity["legacy_fired"] is False
    assert parity["governed_fired"] is True


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_terminology_mappings_include_governed_medication_concepts(extracted_guideline_pipeline):
    criterion = extracted_guideline_pipeline[1][0]
    concepts = criterion["evaluatorDerivation"]["gapCondition"]["absentQualifyingMedicationConcepts"]
    assert len(concepts) == 3
    assert all(concept.get("rxnormIngredients") for concept in concepts)
    assert all(concept.get("rxclassNames") for concept in concepts)
