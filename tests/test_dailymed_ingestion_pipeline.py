"""Phase 1C — DailyMed SPL ingestion pipeline end-to-end tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.services.knowledge.dailymed_snapshot_pipeline import build_dailymed_source_snapshot
from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.ingestion.pipeline import ingest_medication_spl_candidates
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
from tests.phase1c_dailymed_fixtures import (
    FIXTURE_DOCUMENT_HASH,
    FIXTURE_EFFECTIVE_TIME,
    FIXTURE_PUBLISHED_DATE,
    FIXTURE_RETRIEVED_AT,
    FIXTURE_SETID,
    SNAPSHOT_ID,
    fixture_document_fetcher,
    fixture_search_result,
    fixture_subject_codes,
)


@pytest.fixture
def extracted_metformin_pipeline():
    document, criteria, evidence = ingest_medication_spl_candidates(
        ingredient_name="metformin",
        subject_codes=fixture_subject_codes(),
        knowledge_snapshot_id=SNAPSHOT_ID,
        search_fn=fixture_search_result,
        document_fetcher=fixture_document_fetcher,
    )
    return document, criteria, evidence


def test_ingestion_produces_source_extracted_candidates(extracted_metformin_pipeline):
    document, criteria, _evidence = extracted_metformin_pipeline
    assert document.setid == FIXTURE_SETID
    assert document.document_hash == FIXTURE_DOCUMENT_HASH
    assert document.effective_time == FIXTURE_EFFECTIVE_TIME
    assert document.published_date == FIXTURE_PUBLISHED_DATE
    assert document.retrieved_at == FIXTURE_RETRIEVED_AT

    contraindications = [
        item for item in criteria if item.get("criterionType") == "renal_contraindication"
    ]
    assert len(contraindications) == 1
    criterion = contraindications[0]
    assert criterion["provenanceClassification"] == PROVENANCE_SOURCE_EXTRACTED
    assert criterion["lifecycleStatus"] == "extracted"
    assert criterion["compatibilityBridge"] is False
    assert "legacyRuleGates" not in criterion
    assert "catalogMatchRule" not in criterion

    applicability = criterion["applicability"]
    assert applicability["factType"] == "lab"
    assert applicability["code"] == "egfr"
    assert applicability["operator"] == "<"
    assert applicability["value"] == 30
    assert applicability["unit"] == "mL/min/1.73m2"

    provenance = criterion["sourceProvenance"]
    assert provenance["labelSetId"] == FIXTURE_SETID
    assert provenance["documentHash"] == FIXTURE_DOCUMENT_HASH
    assert provenance["knowledgeSnapshotId"] == SNAPSHOT_ID
    assert provenance["parserVersion"]
    assert provenance["extractorVersion"]
    assert provenance["sourceSpanOriginal"]
    assert provenance["sourceSpanNormalized"]
    assert has_complete_source_provenance(criterion)
    assert not is_production_eligible_criterion(criterion)


def test_source_span_is_exact_substring_of_section(extracted_metformin_pipeline):
    document, criteria, _evidence = extracted_metformin_pipeline
    criterion = next(
        item for item in criteria if item.get("criterionType") == "renal_contraindication"
    )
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


def test_candidates_are_not_auto_promoted(extracted_metformin_pipeline):
    _document, criteria, _evidence = extracted_metformin_pipeline
    for criterion in criteria:
        assert criterion["lifecycleStatus"] == "extracted"
        assert criterion["validationMethod"] == "pending_source_validation"
        assert (criterion.get("sourceProvenance") or {}).get("validationRecordId") == "pending"


def test_promoted_criterion_is_production_eligible(extracted_metformin_pipeline):
    _document, criteria, evidence = extracted_metformin_pipeline
    criterion = next(
        item for item in criteria if item.get("criterionType") == "renal_contraindication"
    )
    promoted = promote_validated_criterion(
        criterion,
        validation_record_id="val_phase1c_metformin_renal",
        clinical_reviewer="phase1c_test_reviewer",
    )
    assert promoted["lifecycleStatus"] == "active"
    assert is_production_eligible_criterion(promoted)

    with pytest.raises(ValueError, match="No production-eligible criteria"):
        build_source_extracted_snapshot(
            snapshot_id="snap_test_unpromoted",
            criteria=[criterion],
            evidence=evidence,
            description="should fail",
            output_root=Path("/tmp/should-not-write"),
            allow_promoted_only=True,
        )


def test_source_extracted_snapshot_builds_without_reference_json(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "backend.services.knowledge.source_snapshot_builder._SNAPSHOT_ROOT",
        tmp_path,
    )
    monkeypatch.setattr(
        "backend.services.knowledge.snapshot._SNAPSHOT_ROOT",
        tmp_path,
    )

    output = build_dailymed_source_snapshot(
        ingredient_name="metformin",
        subject_codes=fixture_subject_codes(),
        snapshot_id=SNAPSHOT_ID,
        description="Phase 1C DailyMed source-extracted renal contraindication proof",
        validation_record_id="val_phase1c_metformin_renal",
        search_fn=fixture_search_result,
        document_fetcher=fixture_document_fetcher,
        mark_active=True,
    )
    assert output.exists()
    manifest = json.loads((output / "manifest.json").read_text())
    assert manifest["production_eligible"] is True
    assert manifest["snapshot_kind"] == "source_extracted_production"
    assert manifest["active"] is True

    criteria_files = list((output / "criteria").glob("*.json"))
    assert criteria_files
    for path in criteria_files:
        payload = json.loads(path.read_text())
        assert payload["provenanceClassification"] == PROVENANCE_SOURCE_EXTRACTED
        assert is_production_eligible_criterion(payload)

    snapshot = activate_knowledge_snapshot(SNAPSHOT_ID)
    assert snapshot is not None
    try:
        findings = evaluate_governed_criteria(
            patient={"labs": {"egfr": 24}},
            medications=[{"generic_name": "metformin", "rxcui": "6809"}],
            snapshot=snapshot,
        )
        renal = [
            item for item in findings
            if item.category == "renal_contraindication"
            and item.extra.get("knowledge_snapshot_id") == SNAPSHOT_ID
        ]
        assert len(renal) == 1
    finally:
        deactivate_knowledge_snapshot()


def test_governed_evaluator_source_extracted_only_mode(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "backend.services.knowledge.source_snapshot_builder._SNAPSHOT_ROOT",
        tmp_path,
    )
    build_dailymed_source_snapshot(
        ingredient_name="metformin",
        subject_codes=fixture_subject_codes(),
        snapshot_id=SNAPSHOT_ID,
        description="source_extracted_only gate",
        validation_record_id="val_phase1c_only_mode",
        search_fn=fixture_search_result,
        document_fetcher=fixture_document_fetcher,
        output_root=tmp_path / "snapshots" / SNAPSHOT_ID,
        mark_active=True,
    )
    from backend.services.knowledge import snapshot as snapshot_module

    monkeypatch.setattr(snapshot_module, "_SNAPSHOT_ROOT", tmp_path)
    snapshot = snapshot_module._load_snapshot(SNAPSHOT_ID)
    assert snapshot is not None

    monkeypatch.setenv("OPENRX_GOVERNED_SOURCE_EXTRACTED_ONLY", "1")
    findings = evaluate_governed_criteria(
        patient={"labs": {"egfr": 22}},
        medications=[{"generic_name": "metformin", "rxcui": "6809"}],
        snapshot=snapshot,
    )
    renal = [item for item in findings if item.category == "renal_contraindication"]
    assert len(renal) == 1
