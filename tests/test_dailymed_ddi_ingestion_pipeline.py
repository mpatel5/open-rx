"""Phase 1D — dual-label DailyMed DDI ingestion pipeline tests."""

from __future__ import annotations

import json

import pytest

from backend.services.knowledge.dailymed_ddi_snapshot_pipeline import build_dailymed_ddi_snapshot
from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.ingestion.dual_label_pipeline import ingest_dual_label_ddi_candidates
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
from tests.phase1d_ddi_fixtures import (
    IBUPROFEN_SETID,
    SNAPSHOT_ID,
    WARFARIN_SETID,
    fixture_object_document_fetcher,
    fixture_search_result,
    fixture_subject_document_fetcher,
    nsaid_object_codes,
    object_interactant_tokens,
    subject_interactant_tokens,
    warfarin_subject_codes,
)


@pytest.fixture
def extracted_ddi_pipeline():
    subject_document, object_document, criteria, evidence = ingest_dual_label_ddi_candidates(
        subject_ingredient="warfarin",
        subject_codes=warfarin_subject_codes(),
        object_ingredient="ibuprofen",
        object_codes=nsaid_object_codes(),
        subject_interactant_tokens=subject_interactant_tokens(),
        object_interactant_tokens=object_interactant_tokens(),
        knowledge_snapshot_id=SNAPSHOT_ID,
        subject_search_fn=fixture_search_result,
        subject_document_fetcher=fixture_subject_document_fetcher,
        object_search_fn=fixture_search_result,
        object_document_fetcher=fixture_object_document_fetcher,
    )
    return subject_document, object_document, criteria, evidence


def test_dual_label_ingestion_retrieves_both_spl_identities(extracted_ddi_pipeline):
    subject_document, object_document, criteria, _evidence = extracted_ddi_pipeline
    assert subject_document.setid == WARFARIN_SETID
    assert object_document.setid == IBUPROFEN_SETID
    assert subject_document.document_hash
    assert object_document.document_hash
    assert len(criteria) == 1


def test_ddi_candidate_is_source_extracted_not_auto_promoted(extracted_ddi_pipeline):
    subject_document, object_document, criteria, evidence = extracted_ddi_pipeline
    criterion = criteria[0]
    assert criterion["provenanceClassification"] == PROVENANCE_SOURCE_EXTRACTED
    assert criterion["lifecycleStatus"] == "extracted"
    assert criterion["criterionType"] == "drug_interaction"
    assert criterion["subjectCodes"][0]["code"] == "11289"
    assert len(criterion["objectCodes"]) == 7
    assert has_complete_source_provenance(criterion)
    assert not is_production_eligible_criterion(criterion)

    provenance = criterion["sourceProvenance"]
    assert provenance["labelSetId"] in {WARFARIN_SETID, IBUPROFEN_SETID}
    assert provenance["companionLabelSetId"] in {WARFARIN_SETID, IBUPROFEN_SETID}
    assert provenance["companionDocumentHash"]
    assert provenance["labelRole"] in {"subject", "object"}
    assert len(evidence) >= 2


def test_source_span_is_exact_substring_of_label_section(extracted_ddi_pipeline):
    subject_document, object_document, criteria, _evidence = extracted_ddi_pipeline
    criterion = criteria[0]
    provenance = criterion["sourceProvenance"]
    document = subject_document if provenance["labelRole"] == "subject" else object_document
    section_text = document.section_text(provenance["sourceSection"])
    span_ok, reason = validate_source_span_in_section(
        source_span_original=provenance["sourceSpanOriginal"],
        source_span_normalized=provenance["sourceSpanNormalized"],
        section_text=section_text,
    )
    assert span_ok, reason
    fidelity_ok, gaps = validate_source_fidelity(criterion=criterion, section_text=section_text)
    assert fidelity_ok, gaps


def test_promoted_ddi_criterion_is_production_eligible(extracted_ddi_pipeline):
    _subject_document, _object_document, criteria, evidence = extracted_ddi_pipeline
    promoted = promote_validated_criterion(
        criteria[0],
        validation_record_id="val_phase1d_warfarin_nsaid",
        clinical_reviewer="phase1d_test_reviewer",
    )
    assert promoted["lifecycleStatus"] == "active"
    assert is_production_eligible_criterion(promoted)

    with pytest.raises(ValueError, match="No production-eligible criteria"):
        build_source_extracted_snapshot(
            snapshot_id="snap_test_unpromoted_ddi",
            criteria=[criteria[0]],
            evidence=evidence,
            description="should fail",
            allow_promoted_only=True,
        )


def test_source_extracted_ddi_snapshot_builds_without_catalog(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "backend.services.knowledge.source_snapshot_builder._SNAPSHOT_ROOT",
        tmp_path,
    )
    monkeypatch.setattr(
        "backend.services.knowledge.snapshot._SNAPSHOT_ROOT",
        tmp_path,
    )

    output = build_dailymed_ddi_snapshot(
        subject_ingredient="warfarin",
        subject_codes=warfarin_subject_codes(),
        object_ingredient="ibuprofen",
        object_codes=nsaid_object_codes(),
        subject_interactant_tokens=subject_interactant_tokens(),
        object_interactant_tokens=object_interactant_tokens(),
        snapshot_id=SNAPSHOT_ID,
        description="Phase 1D dual-label DailyMed DDI proof",
        validation_record_id="val_phase1d_warfarin_nsaid",
        subject_search_fn=fixture_search_result,
        subject_document_fetcher=fixture_subject_document_fetcher,
        object_search_fn=fixture_search_result,
        object_document_fetcher=fixture_object_document_fetcher,
        mark_active=True,
    )
    manifest = json.loads((output / "manifest.json").read_text())
    assert manifest["production_eligible"] is True
    assert manifest["snapshot_kind"] == "source_extracted_production"

    snapshot = activate_knowledge_snapshot(SNAPSHOT_ID)
    assert snapshot is not None
    try:
        findings = evaluate_governed_criteria(
            patient={},
            medications=[
                {"generic_name": "warfarin", "rxcui": "11289"},
                {"generic_name": "ibuprofen", "rxcui": "5640"},
            ],
            snapshot=snapshot,
        )
        ddi = [
            item for item in findings
            if item.category == "drug_interaction"
            and item.extra.get("knowledge_snapshot_id") == SNAPSHOT_ID
        ]
        assert len(ddi) == 1
        assert ddi[0].finding_id.startswith("crit_src_")
        assert ddi[0].extra.get("drug1") == "warfarin"
        assert ddi[0].extra.get("drug2") == "ibuprofen"
    finally:
        deactivate_knowledge_snapshot()
