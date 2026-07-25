"""Phase 1D — AF anticoagulation guideline ingestion pipeline tests."""

from __future__ import annotations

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
from backend.services.knowledge.snapshot import (
    _load_snapshot,
    deactivate_knowledge_snapshot,
)
from backend.services.optimization.guideline_optimizer_rules import evaluate_guideline_optimizer_rules
from tests.phase1d_guideline_fixtures import (
    EXPECTED_SOURCE_SPAN,
    SECTION_KEY,
    SNAPSHOT_ID,
    VALIDATION_RECORD_ID,
    af_corpus_path,
)

_PRODUCTION_GUIDELINE_MODULES = (
    Path(__file__).resolve().parents[1]
    / "backend"
    / "services"
    / "knowledge"
    / "ingestion"
    / "guideline_extractor.py",
    Path(__file__).resolve().parents[1]
    / "backend"
    / "services"
    / "knowledge"
    / "ingestion"
    / "guideline_pipeline.py",
    Path(__file__).resolve().parents[1]
    / "backend"
    / "services"
    / "knowledge"
    / "guideline_snapshot_pipeline.py",
)


@pytest.fixture
def guideline_snapshot_root(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "backend.services.knowledge.source_snapshot_builder._SNAPSHOT_ROOT",
        tmp_path,
    )
    monkeypatch.setattr(
        "backend.services.knowledge.snapshot._SNAPSHOT_ROOT",
        tmp_path,
    )
    monkeypatch.setattr(
        "backend.services.knowledge.combined_snapshot_builder._SNAPSHOT_ROOT",
        tmp_path,
    )
    return tmp_path


@pytest.fixture
def extracted_guideline_pipeline():
    document, criteria, evidence = ingest_guideline_document_candidates(
        corpus_path=af_corpus_path(),
        knowledge_snapshot_id=SNAPSHOT_ID,
    )
    return document, criteria, evidence


def test_ingestion_produces_source_extracted_af_gap_candidate(extracted_guideline_pipeline):
    document, criteria, _evidence = extracted_guideline_pipeline
    assert document.document_id == "acc_aha_af_2023"
    assert len(criteria) == 1
    criterion = criteria[0]
    assert criterion["provenanceClassification"] == PROVENANCE_SOURCE_EXTRACTED
    assert criterion["lifecycleStatus"] == "extracted"
    assert criterion["criterionType"] == "guideline_gap"
    assert criterion["routeId"] == "atrial_fibrillation"
    assert criterion["requiresCalculator"] == {"cha2ds2_vasc_gte": 2}
    assert criterion["absentRxclassKeywords"]
    assert has_complete_source_provenance(criterion)
    assert not is_production_eligible_criterion(criterion)


def test_exact_source_span_validation(extracted_guideline_pipeline):
    document, criteria, _evidence = extracted_guideline_pipeline
    criterion = criteria[0]
    provenance = criterion["sourceProvenance"]
    section_text = require_guideline_section(document, provenance["sourceSection"])
    assert provenance["sourceSpanOriginal"] == EXPECTED_SOURCE_SPAN
    span_ok, reason = validate_source_span_in_section(
        source_span_original=provenance["sourceSpanOriginal"],
        source_span_normalized=provenance["sourceSpanNormalized"],
        section_text=section_text,
    )
    assert span_ok, reason
    fidelity_ok, gaps = validate_source_fidelity(criterion=criterion, section_text=section_text)
    assert fidelity_ok, gaps


def test_recommendation_strength_and_evidence_level(extracted_guideline_pipeline):
    _document, criteria, evidence = extracted_guideline_pipeline
    provenance = criteria[0]["sourceProvenance"]
    assert provenance["recommendationClass"] == "class_i"
    assert provenance["evidenceLevel"] == "A"
    assert evidence[0]["recommendationClass"] == "class_i"
    assert evidence[0]["evidenceLevel"] == "A"


def test_missing_section_failure():
    document = load_governed_guideline_document(corpus_path=af_corpus_path())
    with pytest.raises(ValueError, match="Missing required guideline section"):
        require_guideline_section(document, "nonexistent_section")


def test_ambiguous_recommendation_rejected():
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
    assert candidates == []


def test_no_optimizer_catalog_access_in_production_modules():
    for path in _PRODUCTION_GUIDELINE_MODULES:
        source = path.read_text().replace("Does not read guideline_optimizer_rules.json", "")
        assert "guideline_optimizer_rules.json" not in source
        assert "evaluate_guideline_optimizer_rules" not in source
        assert "af_anticoagulation_gap" not in source


def test_no_af_specific_production_code_leaks():
    for path in _PRODUCTION_GUIDELINE_MODULES:
        source = path.read_text()
        assert "acc_aha_af_2023" not in source
        assert "af_anticoagulation_gap" not in source
        assert "crit_guideline_af" not in source


def test_guideline_version_change_alters_document_hash(tmp_path):
    document_v1 = load_governed_guideline_document(corpus_path=af_corpus_path())
    hash_v1 = document_v1.document_hash

    corpus_copy = tmp_path / "af_copy"
    corpus_copy.mkdir()
    (corpus_copy / "meta.json").write_text(
        json.dumps(
            {
                "guideline_id": "acc_aha_af_2023",
                "title": "2023 AF Guideline",
                "version": "2024",
                "organization": "ACC/AHA",
                "published_date": "2024-01-01",
                "route_id": "atrial_fibrillation",
                "topic_id": "oral_anticoagulation",
                "acquisition": {"acquired_at": "2026-07-24T20:00:00Z"},
            }
        )
    )
    (corpus_copy / "extracted.txt").write_text(
        (af_corpus_path() / "extracted.txt").read_text().replace(
            "score of 2 or greater",
            "score of 3 or greater",
            1,
        )
    )
    document_v2 = load_governed_guideline_document(corpus_path=corpus_copy)
    assert document_v2.version == "2024"
    assert document_v2.document_hash != hash_v1


def test_build_inactive_guideline_snapshot(guideline_snapshot_root):
    output = build_guideline_source_snapshot(
        corpus_path=af_corpus_path(),
        snapshot_id=SNAPSHOT_ID,
        description="Phase 1D AF oral anticoagulation source-extracted slice",
        validation_record_id=VALIDATION_RECORD_ID,
        clinical_reviewer="phase1d_test_reviewer",
        section_keys=(SECTION_KEY,),
        mark_active=False,
    )
    manifest = json.loads((output / "manifest.json").read_text())
    assert manifest["active"] is False
    assert manifest["production_eligible"] is True
    assert manifest["criterion_count"] == 1


def test_governed_af_gap_fires_without_anticoagulant(guideline_snapshot_root):
    build_guideline_source_snapshot(
        corpus_path=af_corpus_path(),
        snapshot_id=SNAPSHOT_ID,
        description="Phase 1D AF oral anticoagulation source-extracted slice",
        validation_record_id=VALIDATION_RECORD_ID,
        section_keys=(SECTION_KEY,),
    )
    snapshot = _load_snapshot(SNAPSHOT_ID)
    assert snapshot is not None
    try:
        findings = evaluate_governed_criteria(
            patient={"age": 76, "sex": "female", "conditions": ["Atrial fibrillation (persistent)"]},
            medications=[{"generic_name": "metoprolol", "related_concepts": ["Beta-Adrenergic Blocker"]}],
            snapshot=snapshot,
            risk_calculators={"cha2ds2_vasc": {"score": 3}},
        )
        assert len(findings) == 1
        assert findings[0].category == "guideline_gap"
    finally:
        deactivate_knowledge_snapshot()


def test_insufficient_patient_data_skips_finding(guideline_snapshot_root):
    build_guideline_source_snapshot(
        corpus_path=af_corpus_path(),
        snapshot_id=SNAPSHOT_ID,
        description="Phase 1D AF oral anticoagulation source-extracted slice",
        validation_record_id=VALIDATION_RECORD_ID,
        section_keys=(SECTION_KEY,),
    )
    snapshot = _load_snapshot(SNAPSHOT_ID)
    assert snapshot is not None
    try:
        findings = evaluate_governed_criteria(
            patient={"age": 76, "sex": "female", "conditions": ["Atrial fibrillation (persistent)"]},
            medications=[{"generic_name": "metoprolol"}],
            snapshot=snapshot,
            risk_calculators={},
        )
        assert findings == []
    finally:
        deactivate_knowledge_snapshot()


def test_snapshot_deactivation_produces_no_findings(guideline_snapshot_root):
    build_guideline_source_snapshot(
        corpus_path=af_corpus_path(),
        snapshot_id=SNAPSHOT_ID,
        description="Phase 1D AF oral anticoagulation source-extracted slice",
        validation_record_id=VALIDATION_RECORD_ID,
        section_keys=(SECTION_KEY,),
        mark_active=True,
    )
    snapshot = _load_snapshot(SNAPSHOT_ID)
    assert snapshot is not None
    deactivate_knowledge_snapshot()
    assert evaluate_governed_criteria(
        patient={"age": 76, "conditions": ["Atrial fibrillation"]},
        medications=[{"generic_name": "metoprolol"}],
        snapshot=None,
        risk_calculators={"cha2ds2_vasc": {"score": 3}},
    ) == []


def test_legacy_and_source_extracted_af_anticoagulation_gap_parity(guideline_snapshot_root):
    build_guideline_source_snapshot(
        corpus_path=af_corpus_path(),
        snapshot_id=SNAPSHOT_ID,
        description="Phase 1D AF oral anticoagulation source-extracted slice",
        validation_record_id=VALIDATION_RECORD_ID,
        section_keys=(SECTION_KEY,),
    )
    snapshot = _load_snapshot(SNAPSHOT_ID)
    assert snapshot is not None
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
        snapshot=snapshot,
        risk_calculators=risk_calculators,
    )
    parity = compare_af_anticoagulation_gap_parity(
        legacy_findings=legacy_findings,
        governed_findings=governed_findings,
    )
    assert parity["legacy_fired"] is True
    assert parity["governed_fired"] is True
    assert parity["parity"] is True


def test_terminology_mappings_present_on_criterion(extracted_guideline_pipeline):
    _document, criteria, _evidence = extracted_guideline_pipeline
    mappings = criteria[0]["sourceProvenance"]["terminologyMappings"]
    assert any(item.get("conceptId") == "atrial_fibrillation" for item in mappings)
    assert any(item.get("absentRxclassKeyword") for item in mappings)


def test_promoted_criterion_is_production_eligible(extracted_guideline_pipeline, guideline_snapshot_root):
    _document, criteria, evidence = extracted_guideline_pipeline
    promoted = promote_validated_criterion(
        criteria[0],
        validation_record_id=VALIDATION_RECORD_ID,
        clinical_reviewer="phase1d_test_reviewer",
    )
    assert is_production_eligible_criterion(promoted)
    from backend.services.knowledge.source_snapshot_builder import build_source_extracted_snapshot

    build_source_extracted_snapshot(
        snapshot_id="snap_test_guideline_promoted",
        criteria=[promoted],
        evidence=evidence,
        description="promoted guideline test",
    )
