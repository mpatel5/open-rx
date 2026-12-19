"""AF anticoagulant-NSAID source-extracted guideline pair slice tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.services.evidence.condition_router import resolve_active_routes
from backend.services.findings.adapters import adapt_guideline_gap_report
from backend.services.knowledge.combined_snapshot_builder import snapshot_content_hash
from backend.services.knowledge.evidence_reconciliation import (
    RECONCILIATION_BOTH_ALIGNED,
    RECONCILIATION_GUIDELINE_ONLY,
    RECONCILIATION_INSUFFICIENT,
    reconcile_guideline_and_dailymed_evidence,
)
from backend.services.knowledge.guideline_clinical_review_pipeline import (
    promote_guideline_snapshot_with_technical_validation,
)
from backend.services.knowledge.guideline_snapshot_pipeline import build_guideline_source_snapshot
from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.ingestion.guideline_pipeline import ingest_guideline_document_candidates
from backend.services.knowledge.ingestion.source_action_classification import classify_source_action
from backend.services.knowledge.provenance_policy import PROVENANCE_SOURCE_EXTRACTED
from backend.services.knowledge.snapshot import _load_snapshot, active_knowledge_snapshot, deactivate_knowledge_snapshot
from backend.services.optimization.guideline_optimizer_rules import evaluate_guideline_optimizer_rules
from tests.phase1e_guideline_pair_fixtures import (
    DAILYMED_CRITERION_ID,
    REVIEW_ID,
    SECTION_KEY,
    SNAPSHOT_ID,
    VALIDATION_RECORD_ID,
    af_corpus_path,
    af_patient,
    governed_primary_source_span,
)

_PRODUCTION_MODULES = (
    Path(__file__).resolve().parents[1] / "backend/services/knowledge/ingestion/guideline_pair_extractor.py",
    Path(__file__).resolve().parents[1] / "backend/services/knowledge/governed_evaluator.py",
    Path(__file__).resolve().parents[1] / "backend/services/knowledge/medication_pair_matcher.py",
)
_BANNED_BRANCH_TOKENS = (
    "af_anticoagulant_nsaid",
    "acc_aha_af_2023",
    "warfarin_nsaid",
    "6_1_2_bleeding_risk",
)


@pytest.fixture
def guideline_snapshot_root(tmp_path, monkeypatch):
    monkeypatch.setattr("backend.services.knowledge.source_snapshot_builder._SNAPSHOT_ROOT", tmp_path)
    monkeypatch.setattr("backend.services.knowledge.snapshot._SNAPSHOT_ROOT", tmp_path)
    monkeypatch.setattr("backend.services.knowledge.combined_snapshot_builder._SNAPSHOT_ROOT", tmp_path)
    return tmp_path


@pytest.fixture
def built_pair_snapshot(guideline_snapshot_root, monkeypatch):
    monkeypatch.setenv("OPENRX_GOVERNED_PARALLEL", "1")
    build_guideline_source_snapshot(
        corpus_path=af_corpus_path(),
        snapshot_id=SNAPSHOT_ID,
        description="AF bleeding-risk anticoagulant-NSAID source-extracted pair slice",
        validation_record_id=VALIDATION_RECORD_ID,
        section_keys=(SECTION_KEY,),
        include_pair_candidates=True,
        related_dailymed_criterion_ids=[DAILYMED_CRITERION_ID],
    )
    promote_guideline_snapshot_with_technical_validation(
        snapshot_id=SNAPSHOT_ID,
        review_id=REVIEW_ID,
        reviewer_identity="openrx-engineering-validation@staging",
        review_date="2026-07-24",
        disposition="technically_validated_for_parallel_staging",
        reviewer_comments="Engineering validation for AF bleeding-risk pair slice; clinical review pending.",
        output_root=guideline_snapshot_root,
    )
    return _load_snapshot(SNAPSHOT_ID)


def _evaluate(snapshot, medications: list[dict], *, patient: dict | None = None):
    return evaluate_governed_criteria(
        patient=patient or af_patient(),
        medications=medications,
        snapshot=snapshot,
    )


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_primary_source_span_matches_governed_document():
    span = governed_primary_source_span()
    assert "should be evaluated" in span
    assert "drugs that increase bleeding risk" in span
    assert classify_source_action(span)["sourceActionClassification"] == "mandatory_evaluation_requirement"


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_ingestion_builds_pair_criterion_not_gap():
    _document, criteria, evidence = ingest_guideline_document_candidates(
        corpus_path=af_corpus_path(),
        knowledge_snapshot_id=SNAPSHOT_ID,
        section_keys=(SECTION_KEY,),
        include_pair_candidates=True,
        related_dailymed_criterion_ids=[DAILYMED_CRITERION_ID],
    )
    assert len(criteria) == 1
    criterion = criteria[0]
    assert criterion["criterionType"] == "guideline_medication_pair"
    assert criterion["provenanceClassification"] == PROVENANCE_SOURCE_EXTRACTED
    assert criterion["automaticGapEvaluationEligible"] is False
    assert criterion["evaluatorDerivation"]["derivationKind"] == "concurrent_exposure_requires_review"
    assert "contraindicated" in criterion["evaluatorDerivation"]["clinicalActionSemantics"]["doesNotImply"]
    assert len(evidence) >= 4


@pytest.mark.parametrize(
    ("medications", "should_fire"),
    [
        ([{"generic_name": "warfarin", "rxcui": "11289"}, {"generic_name": "ibuprofen", "rxcui": "5640"}], True),
        ([{"generic_name": "apixaban", "rxcui": "1364430", "raw_name": "Eliquis 5 mg"}, {"generic_name": "naproxen", "rxcui": "7258", "raw_name": "Aleve"}], True),
        ([{"generic_name": "warfarin", "rxcui": "11289"}], False),
        ([{"generic_name": "ibuprofen", "rxcui": "5640"}], False),
        ([{"generic_name": "metoprolol"}], False),
        ([{"generic_name": "apixaban", "rxcui": "1364430", "raw_name": "Eliquis 5 mg + aspirin 81 mg"}], False),
        ([{"generic_name": "warfarin", "raw_name": "Coumadin 5 mg", "rxcui": "11289"}, {"generic_name": "ibuprofen", "raw_name": "Advil 200 mg", "rxcui": "5640"}], True),
        ([{"generic_name": "rivaroxaban", "rxcui": "1114195"}, {"generic_name": "meloxicam", "rxcui": "41493"}], True),
        ([{"generic_name": "warfarin", "rxcui": "11289"}, {"generic_name": "ibuprofen", "rxcui": "5640"}, {"generic_name": "naproxen", "rxcui": "7258"}], True),
        ([{"generic_name": "warfarin", "status": "not_found", "raw_name": "Coumadin"}], False),
    ],
)
@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_pair_exposure_cases(built_pair_snapshot, medications, should_fire):
    findings = _evaluate(built_pair_snapshot, medications)
    assert bool(findings) is should_fire
    if findings:
        extra = findings[0].extra or {}
        assert extra.get("pair_exposure_derivation") == "concurrent_exposure_requires_review"
        assert extra.get("evidence_reconciliation", {}).get("reconciliationStatus") in {
            RECONCILIATION_BOTH_ALIGNED,
            RECONCILIATION_GUIDELINE_ONLY,
        }
        assert "contraindicated" in (extra.get("clinical_action_semantics", {}).get("doesNotImply") or [])
        assert findings[0].severity in {"low", "moderate"}
        assert "Individualized clinician review is required" in findings[0].rationale


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_finding_includes_multiple_evidence_records(built_pair_snapshot):
    findings = _evaluate(
        built_pair_snapshot,
        [{"generic_name": "warfarin", "rxcui": "11289"}, {"generic_name": "ibuprofen", "rxcui": "5640"}],
    )
    assert len(findings) == 1
    assert len(findings[0].evidence) >= 2


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_evidence_reconciliation_results():
    guideline = {"excerpt": governed_primary_source_span()}
    dailymed = [{"id": "ev_dailymed", "excerpt": "Concomitant use of drugs that affect hemostasis, including NSAIDs such as ibuprofen, increases the risk of bleeding in patients receiving warfarin."}]
    aligned = reconcile_guideline_and_dailymed_evidence(
        guideline_record=guideline,
        dailymed_records=dailymed,
        guideline_semantics=["requires_evaluation"],
    )
    assert aligned["reconciliationStatus"] == RECONCILIATION_BOTH_ALIGNED
    assert reconcile_guideline_and_dailymed_evidence(
        guideline_record=guideline,
        dailymed_records=[],
        guideline_semantics=["requires_evaluation"],
    )["reconciliationStatus"] == RECONCILIATION_GUIDELINE_ONLY
    assert reconcile_guideline_and_dailymed_evidence(
        guideline_record=None,
        dailymed_records=[],
    )["reconciliationStatus"] == RECONCILIATION_INSUFFICIENT


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_legacy_oracle_differs_without_being_authoritative(built_pair_snapshot):
    patient = af_patient()
    medications = [
        {
            "status": "found",
            "generic_name": "warfarin",
            "rxcui": "11289",
            "related_concepts": ["Vitamin K Antagonist"],
        },
        {
            "status": "found",
            "generic_name": "ibuprofen",
            "rxcui": "5640",
            "related_concepts": ["Nonsteroidal Anti-inflammatory Drug"],
        },
    ]
    route_ids = {route["route_id"] for route in resolve_active_routes(patient["conditions"], patient)}
    legacy_raw = evaluate_guideline_optimizer_rules(
        medications,
        patient,
        conditions=patient["conditions"],
        active_route_ids=route_ids,
    )
    legacy_findings = adapt_guideline_gap_report({"findings": legacy_raw})
    governed_findings = _evaluate(built_pair_snapshot, medications, patient=patient)
    assert governed_findings
    legacy_ids = {item.rule_id for item in legacy_findings}
    assert legacy_ids == set()
    governed = governed_findings[0]
    assert governed.extra.get("clinical_action_semantics", {}).get("doesNotImply")
    assert governed.recommendation != "Avoid chronic NSAID use with anticoagulation when possible"


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_snapshot_deactivation_produces_no_findings(guideline_snapshot_root, monkeypatch):
    monkeypatch.setenv("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", SNAPSHOT_ID)
    monkeypatch.setenv("OPENRX_GOVERNED_PARALLEL", "1")
    active_knowledge_snapshot.cache_clear()
    build_guideline_source_snapshot(
        corpus_path=af_corpus_path(),
        snapshot_id=SNAPSHOT_ID,
        description="AF bleeding-risk pair slice",
        validation_record_id=VALIDATION_RECORD_ID,
        section_keys=(SECTION_KEY,),
        include_pair_candidates=True,
        related_dailymed_criterion_ids=[DAILYMED_CRITERION_ID],
        mark_active=True,
    )
    promote_guideline_snapshot_with_technical_validation(
        snapshot_id=SNAPSHOT_ID,
        review_id=REVIEW_ID,
        reviewer_identity="openrx-engineering-validation@staging",
        review_date="2026-07-24",
        disposition="technically_validated_for_parallel_staging",
        reviewer_comments="Engineering validation for deactivation test.",
        output_root=guideline_snapshot_root,
    )
    try:
        snapshot = active_knowledge_snapshot()
        assert snapshot is not None
        findings = _evaluate(
            snapshot,
            [
                {"status": "found", "generic_name": "warfarin", "rxcui": "11289"},
                {"status": "found", "generic_name": "ibuprofen", "rxcui": "5640"},
            ],
        )
        assert findings
        deactivate_knowledge_snapshot()
        monkeypatch.delenv("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", raising=False)
        active_knowledge_snapshot.cache_clear()
        assert evaluate_governed_criteria(
            patient=af_patient(),
            medications=[
                {"status": "found", "generic_name": "warfarin", "rxcui": "11289"},
                {"status": "found", "generic_name": "ibuprofen", "rxcui": "5640"},
            ],
            snapshot=None,
        ) == []
    finally:
        monkeypatch.delenv("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", raising=False)
        deactivate_knowledge_snapshot()


def test_no_legacy_catalog_access_in_production_modules():
    for path in _PRODUCTION_MODULES:
        source = path.read_text()
        assert "guideline_optimizer_rules.json" not in source
        assert "evaluate_guideline_optimizer_rules" not in source


def test_no_disease_specific_evaluator_branches():
    for path in _PRODUCTION_MODULES:
        lowered = path.read_text().lower()
        for token in _BANNED_BRANCH_TOKENS:
            assert token not in lowered


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_review_provenance_is_engineering_only(built_pair_snapshot):
    criterion = built_pair_snapshot.criteria[0]
    assert criterion["validationMethod"] == "automated_and_engineering_review"
    assert criterion["clinicalReviewStatus"] == "pending"
    assert criterion["lifecycleStatus"] == "technically_validated"


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_snapshot_hash_is_stable_after_rebuild(guideline_snapshot_root):
    build_guideline_source_snapshot(
        corpus_path=af_corpus_path(),
        snapshot_id="snap_test_pair_hash",
        description="hash test",
        validation_record_id=VALIDATION_RECORD_ID,
        section_keys=(SECTION_KEY,),
        include_pair_candidates=True,
        related_dailymed_criterion_ids=[DAILYMED_CRITERION_ID],
    )
    first = snapshot_content_hash("snap_test_pair_hash", snapshot_root=guideline_snapshot_root)
    build_guideline_source_snapshot(
        corpus_path=af_corpus_path(),
        snapshot_id="snap_test_pair_hash",
        description="hash test",
        validation_record_id=VALIDATION_RECORD_ID,
        section_keys=(SECTION_KEY,),
        include_pair_candidates=True,
        related_dailymed_criterion_ids=[DAILYMED_CRITERION_ID],
    )
    second = snapshot_content_hash("snap_test_pair_hash", snapshot_root=guideline_snapshot_root)
    assert first == second
