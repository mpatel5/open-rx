"""Audit tests for condition terminology normalization boundaries."""

from __future__ import annotations

import copy

import pytest

from backend.services.knowledge.combined_snapshot_builder import snapshot_content_hash
from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.ingestion import condition_terminology
from backend.services.knowledge.ingestion.condition_terminology import (
    CLINICAL_CONDITION_TERMINOLOGY_VERSION,
    normalize_source_token,
    terminology_version,
)
from backend.services.knowledge.ingestion.patient_fact_binding import bind_concept_to_patient_facts
from backend.services.knowledge.ingestion.guideline_candidate_builder import (
    guideline_candidate_to_structured_criterion,
)
from backend.services.knowledge.ingestion.guideline_document import load_governed_guideline_document
from backend.services.knowledge.ingestion.guideline_extractor import extract_guideline_candidates_from_document
from tests.phase1d_guideline_fixtures import SNAPSHOT_ID, af_corpus_path


@pytest.fixture
def guideline_snapshot_root(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "backend.services.knowledge.source_snapshot_builder._SNAPSHOT_ROOT",
        tmp_path,
    )
    monkeypatch.setattr(
        "backend.services.knowledge.combined_snapshot_builder._SNAPSHOT_ROOT",
        tmp_path,
    )
    return tmp_path


def test_terminology_only_normalizes_source_tokens():
    concept = normalize_source_token("pregnant")
    assert concept is not None
    assert concept["concept_id"] == "pregnancy"
    assert concept["terminology_version"] == CLINICAL_CONDITION_TERMINOLOGY_VERSION
    assert "applicability" not in concept
    assert "requiresCalculator" not in concept


def test_terminology_does_not_embed_clinical_thresholds_or_actions():
    for concept_id in ("pregnancy", "anuria", "renal_impairment", "atrial_fibrillation"):
        concept = normalize_source_token(concept_id.replace("_", " "))
        assert concept is not None
        payload = copy.deepcopy(concept)
        assert "severity" not in payload
        assert "clinicalAction" not in payload
        assert "sourceAction" not in payload
        assert "requiresCalculator" not in payload


def test_terminology_mappings_cannot_independently_create_clinical_finding():
    concept = normalize_source_token("atrial fibrillation")
    assert concept is not None
    binding = bind_concept_to_patient_facts(concept["concept_id"])
    assert binding is not None
    findings = evaluate_governed_criteria(
        patient={"age": 76, "conditions": ["Atrial fibrillation (persistent)"]},
        medications=[{"generic_name": "metoprolol"}],
        snapshot=None,
        risk_calculators={"cha2ds2_vasc": {"score": 3}},
    )
    assert findings == []


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_terminology_version_change_changes_criterion_provenance(tmp_path, monkeypatch):
    document = load_governed_guideline_document(corpus_path=af_corpus_path())
    candidate = extract_guideline_candidates_from_document(document)[0]
    criterion, _evidence = guideline_candidate_to_structured_criterion(
        document=document,
        candidate=candidate,
        knowledge_snapshot_id=SNAPSHOT_ID,
    )
    original_version = criterion["sourceProvenance"]["terminologyMappings"][0]["terminologyVersion"]

    monkeypatch.setattr(
        condition_terminology,
        "CLINICAL_CONDITION_TERMINOLOGY_VERSION",
        "clinical_condition_terminology_audit_bump",
    )
    bumped_concept = normalize_source_token("atrial fibrillation")
    assert bumped_concept["terminology_version"] == "clinical_condition_terminology_audit_bump"
    bumped_candidate = extract_guideline_candidates_from_document(document)[0]
    bumped_criterion, _evidence = guideline_candidate_to_structured_criterion(
        document=document,
        candidate=bumped_candidate,
        knowledge_snapshot_id=SNAPSHOT_ID,
    )
    bumped_version = bumped_criterion["sourceProvenance"]["terminologyMappings"][0]["terminologyVersion"]
    assert bumped_version != original_version
    assert terminology_version() == "clinical_condition_terminology_audit_bump"


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_terminology_version_change_changes_snapshot_content_hash(guideline_snapshot_root):
    from backend.services.knowledge.source_snapshot_builder import build_source_extracted_snapshot
    from backend.services.knowledge.ingestion.validation import promote_validated_criterion

    document = load_governed_guideline_document(corpus_path=af_corpus_path())
    candidate = extract_guideline_candidates_from_document(document)[0]
    criterion, evidence = guideline_candidate_to_structured_criterion(
        document=document,
        candidate=candidate,
        knowledge_snapshot_id="snap_test_term_hash_a",
    )
    promoted = promote_validated_criterion(
        criterion,
        validation_record_id="val_term_hash",
        clinical_reviewer="terminology_audit",
    )
    build_source_extracted_snapshot(
        snapshot_id="snap_test_term_hash_a",
        criteria=[promoted],
        evidence=[evidence],
        description="terminology hash baseline",
        source_label="terminology audit",
    )
    hash_a = snapshot_content_hash("snap_test_term_hash_a", snapshot_root=guideline_snapshot_root)

    bumped = copy.deepcopy(promoted)
    bumped["sourceProvenance"]["terminologyMappings"][0]["terminologyVersion"] = (
        "clinical_condition_terminology_audit_bump"
    )
    build_source_extracted_snapshot(
        snapshot_id="snap_test_term_hash_b",
        criteria=[bumped],
        evidence=[evidence],
        description="terminology hash bumped",
        source_label="terminology audit",
    )
    hash_b = snapshot_content_hash("snap_test_term_hash_b", snapshot_root=guideline_snapshot_root)
    assert hash_a != hash_b
