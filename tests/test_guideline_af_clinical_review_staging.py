"""Clinical review, calculator contract, and parallel staging tests."""

from __future__ import annotations

import json
import os

import pytest

from backend.services.knowledge.calculator_data_contract import get_calculator_data_contract
from backend.services.knowledge.clinical_review import (
    build_clinical_review_record,
    criterion_content_hash,
)
from backend.services.knowledge.combined_snapshot_builder import snapshot_content_hash
from backend.services.knowledge.guideline_clinical_review_pipeline import (
    promote_guideline_snapshot_with_technical_validation,
)
from backend.services.knowledge.guideline_parallel_staging import (
    AF_CRITERION_ID,
    ensure_parallel_staging_env,
    run_parallel_staging_report,
)
from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.snapshot import active_knowledge_snapshot
from tests.phase1d_guideline_fixtures import SNAPSHOT_ID, af_corpus_path


REVIEW_ID = "review_af_oral_anticoagulation_2026_07_24"
REVIEWER_IDENTITY = "openrx-engineering-validation@staging"


@pytest.fixture
def staging_env(monkeypatch):
    monkeypatch.setenv("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", SNAPSHOT_ID)
    monkeypatch.setenv("OPENRX_GOVERNED_PARALLEL", "1")
    monkeypatch.delenv("OPENRX_REQUIRE_GOVERNED_KNOWLEDGE", raising=False)
    active_knowledge_snapshot.cache_clear()
    yield
    monkeypatch.delenv("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", raising=False)
    monkeypatch.delenv("OPENRX_GOVERNED_PARALLEL", raising=False)
    active_knowledge_snapshot.cache_clear()


def test_cha2ds2_vasc_contract_uses_patient_sex_field():
    contract = get_calculator_data_contract("cha2ds2_vasc")
    assert contract is not None
    assert contract["sex_category_field"] == "patient.sex"
    assert contract["sex_component_config"]["required_sex"] == "female"
    assert contract["eligibility_expression_binding"]["code"] == "sex"


def test_technical_validation_record_contains_required_fields():
    criterion_path = (
        af_corpus_path().parents[3]
        / "knowledge_snapshots"
        / "snapshots"
        / SNAPSHOT_ID
        / "criteria"
        / f"{AF_CRITERION_ID}.json"
    )
    criterion = json.loads(criterion_path.read_text())
    record = build_clinical_review_record(
        review_id=REVIEW_ID,
        reviewer_identity=REVIEWER_IDENTITY,
        review_date="2026-07-24",
        disposition="technically_validated_for_parallel_staging",
        reviewer_comments=(
            "Source span, sex-specific thresholds, and governed medication concepts validated "
            "by engineering review. Clinical pharmacist review pending."
        ),
        criterion=criterion,
        snapshot_id=SNAPSHOT_ID,
    )
    assert record["review_disposition"] == "technically_validated_for_parallel_staging"
    assert record["reviewer_type"] == "engineering_validation"
    assert record["validation_method"] == "automated_and_engineering_review"
    assert record["clinical_review_status"] == "pending"
    assert record["exact_source_span"]
    assert record["extracted_applicability_expression"]["kind"] == "any"
    assert len(record["medication_concepts"]) == 3
    assert record["evaluator_derivation"]["derivationKind"] == "recommended_therapy_absent"
    assert record["recommendation_class"] == "class_i"
    assert record["evidence_level"] == "A"
    assert record["criterion_content_hash"] == criterion_content_hash(criterion)
    assert record["snapshot_content_hash"]


def test_parallel_staging_cases_execute(staging_env):
    report = run_parallel_staging_report()
    assert report.case_count == 12
    assert all(case["passed"] for case in report.cases)
    documented = {item["case_id"]: item["category"] for item in report.disagreements}
    assert documented["female_score_2_untreated"] == "legacy_false_positive"
    assert documented["unknown_sex_score_3"] == "patient-data deficiency"
    assert "female_missing_score" not in documented


def test_governed_finding_includes_review_metadata(staging_env):
    snapshot = active_knowledge_snapshot()
    findings = evaluate_governed_criteria(
        patient={"age": 76, "sex": "male", "conditions": ["Atrial fibrillation (persistent)"]},
        medications=[{"generic_name": "metoprolol"}],
        snapshot=snapshot,
        risk_calculators={"cha2ds2_vasc": {"score": 2}},
    )
    assert len(findings) == 1
    finding = findings[0]
    extra = finding.extra or {}
    assert extra.get("structured_criterion_id") == AF_CRITERION_ID
    assert extra.get("knowledge_snapshot_id") == SNAPSHOT_ID
    assert extra.get("recommendation_class") == "class_i"
    assert extra.get("evidence_level") == "A"
    assert extra.get("guideline_organization")
    assert extra.get("guideline_version") == "2023"
    assert extra.get("calculator_result", {}).get("score") == 2
    assert extra.get("patient_eligibility", {}).get("qualifying_demographic_branch") == "male"
    assert extra.get("therapy_absence_derivation") == "recommended_therapy_absent"
    assert "Clinician review is required" in finding.rationale
    assert finding.recommendation != finding.extra.get("guideline_recommendation")


def test_promote_snapshot_with_technical_validation(tmp_path):
    source = (
        af_corpus_path().parents[3]
        / "knowledge_snapshots"
        / "snapshots"
        / SNAPSHOT_ID
    )
    target = tmp_path / "snapshots" / SNAPSHOT_ID
    target.parent.mkdir(parents=True)
    import shutil

    shutil.copytree(source, target)
    promote_guideline_snapshot_with_technical_validation(
        snapshot_id=SNAPSHOT_ID,
        review_id=REVIEW_ID,
        reviewer_identity=REVIEWER_IDENTITY,
        review_date="2026-07-24",
        disposition="technically_validated_for_parallel_staging",
        reviewer_comments="Engineering staging sign-off; clinical review pending.",
        output_root=tmp_path,
    )
    criterion = json.loads((target / "criteria" / f"{AF_CRITERION_ID}.json").read_text())
    assert criterion["clinicalReviewRecordId"] == REVIEW_ID
    assert criterion["lifecycleStatus"] == "technically_validated"
    assert criterion["validationMethod"] == "automated_and_engineering_review"
    assert criterion["clinicalReviewStatus"] == "pending"
    assert (target / "reviews" / f"{REVIEW_ID}.json").exists()
    manifest = json.loads((target / "manifest.json").read_text())
    assert manifest["clinical_review_status"] == "pending"
    assert manifest["technical_validation_status"] == "technically_validated_for_parallel_staging"
