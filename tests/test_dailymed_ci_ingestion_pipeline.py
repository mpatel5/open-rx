"""Phase 1E — DailyMed contraindication ingestion pipeline tests."""

from __future__ import annotations

import json

import pytest

from backend.services.knowledge.dailymed_ci_snapshot_pipeline import build_dailymed_ci_snapshot
from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.ingestion.ci_pipeline import ingest_contraindication_spl_candidates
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
    activate_knowledge_snapshot,
    deactivate_knowledge_snapshot,
)
from backend.services.knowledge.source_snapshot_builder import build_source_extracted_snapshot
from tests.phase1e_ci_fixtures import (
    FIXTURE_DOCUMENT_HASH,
    FIXTURE_EFFECTIVE_TIME,
    FIXTURE_PUBLISHED_DATE,
    FIXTURE_RETRIEVED_AT,
    FIXTURE_SETID,
    SNAPSHOT_ID,
    ace_inhibitor_subject_codes,
    fixture_document_fetcher,
    fixture_search_result,
    pregnancy_applicability,
    pregnancy_condition_tokens,
)


@pytest.fixture
def extracted_ci_pipeline():
    document, criteria, evidence = ingest_contraindication_spl_candidates(
        ingredient_name="lisinopril",
        subject_codes=ace_inhibitor_subject_codes(),
        condition_id="pregnancy",
        condition_match_tokens=pregnancy_condition_tokens(),
        applicability=pregnancy_applicability(),
        trigger_id="pregnancy",
        knowledge_snapshot_id=SNAPSHOT_ID,
        search_fn=fixture_search_result,
        document_fetcher=fixture_document_fetcher,
    )
    return document, criteria, evidence


def test_ingestion_produces_source_extracted_ci_candidate(extracted_ci_pipeline):
    document, criteria, _evidence = extracted_ci_pipeline
    assert document.setid == FIXTURE_SETID
    assert document.document_hash == FIXTURE_DOCUMENT_HASH
    assert document.effective_time == FIXTURE_EFFECTIVE_TIME
    assert document.published_date == FIXTURE_PUBLISHED_DATE
    assert document.retrieved_at == FIXTURE_RETRIEVED_AT

    assert len(criteria) == 1
    criterion = criteria[0]
    assert criterion["provenanceClassification"] == PROVENANCE_SOURCE_EXTRACTED
    assert criterion["lifecycleStatus"] == "extracted"
    assert criterion["criterionType"] == "contraindication"
    assert criterion["matchedCondition"] == "pregnancy"
    assert criterion["triggerId"] == "pregnancy"
    assert len(criterion["subjectCodes"]) == 10
    assert has_complete_source_provenance(criterion)
    assert not is_production_eligible_criterion(criterion)


def test_source_span_is_exact_substring_of_section(extracted_ci_pipeline):
    document, criteria, _evidence = extracted_ci_pipeline
    criterion = criteria[0]
    provenance = criterion["sourceProvenance"]
    section_text = document.section_text(provenance["sourceSection"])
    span_ok, reason = validate_source_span_in_section(
        source_span_original=provenance["sourceSpanOriginal"],
        source_span_normalized=provenance["sourceSpanNormalized"],
        section_text=section_text,
    )
    assert span_ok, reason
    fidelity_ok, gaps = validate_source_fidelity(criterion=criterion, section_text=section_text)
    assert fidelity_ok, gaps


def test_promoted_ci_criterion_is_production_eligible(extracted_ci_pipeline):
    _document, criteria, evidence = extracted_ci_pipeline
    promoted = promote_validated_criterion(
        criteria[0],
        validation_record_id="val_phase1e_ace_pregnancy",
        clinical_reviewer="phase1e_test_reviewer",
    )
    assert promoted["lifecycleStatus"] == "active"
    assert is_production_eligible_criterion(promoted)

    with pytest.raises(ValueError, match="No production-eligible criteria"):
        build_source_extracted_snapshot(
            snapshot_id="snap_test_unpromoted_ci",
            criteria=[criteria[0]],
            evidence=evidence,
            description="should fail",
            allow_promoted_only=True,
        )


def test_source_extracted_ci_snapshot_evaluates_pregnancy(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "backend.services.knowledge.source_snapshot_builder._SNAPSHOT_ROOT",
        tmp_path,
    )
    monkeypatch.setattr(
        "backend.services.knowledge.snapshot._SNAPSHOT_ROOT",
        tmp_path,
    )

    output = build_dailymed_ci_snapshot(
        ingredient_name="lisinopril",
        subject_codes=ace_inhibitor_subject_codes(),
        condition_id="pregnancy",
        condition_match_tokens=pregnancy_condition_tokens(),
        applicability=pregnancy_applicability(),
        trigger_id="pregnancy",
        snapshot_id=SNAPSHOT_ID,
        description="Phase 1E DailyMed source-extracted ACE pregnancy contraindication proof",
        validation_record_id="val_phase1e_ace_pregnancy",
        search_fn=fixture_search_result,
        document_fetcher=fixture_document_fetcher,
        mark_active=True,
    )
    manifest = json.loads((output / "manifest.json").read_text())
    assert manifest["production_eligible"] is True

    snapshot = activate_knowledge_snapshot(SNAPSHOT_ID)
    assert snapshot is not None
    try:
        findings = evaluate_governed_criteria(
            patient={"pregnant": True, "age": 28},
            medications=[{
                "generic_name": "lisinopril",
                "rxcui": "29046",
            }],
            snapshot=snapshot,
        )
        ci = [
            item for item in findings
            if item.category == "contraindication"
            and item.extra.get("knowledge_snapshot_id") == SNAPSHOT_ID
        ]
        assert len(ci) == 1
        assert ci[0].finding_id.startswith("crit_src_")
        assert ci[0].extra.get("matched_condition") == "pregnancy"
        assert ci[0].severity == "high"
    finally:
        deactivate_knowledge_snapshot()
