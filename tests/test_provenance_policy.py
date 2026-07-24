"""Tests for source-first provenance policy."""

from backend.services.knowledge.provenance_policy import (
    PROVENANCE_LEGACY_MIGRATED,
    PROVENANCE_SOURCE_EXTRACTED,
    has_complete_source_provenance,
    is_production_eligible_criterion,
    stamp_legacy_catalog_criterion,
    stamp_proof_slice_criterion,
    stamp_source_extracted_criterion,
    uses_compatibility_bridge,
)


def test_legacy_catalog_stamp_marks_non_authoritative_bridge():
    criterion = stamp_legacy_catalog_criterion({"id": "crit_test", "legacyRuleGates": {}})
    assert criterion["provenanceClassification"] == PROVENANCE_LEGACY_MIGRATED
    assert criterion["sourceAuthoritative"] is False
    assert criterion["compatibilityBridge"] is True
    assert uses_compatibility_bridge(criterion)


def test_source_extracted_requires_complete_provenance():
    criterion = stamp_source_extracted_criterion(
        {"id": "crit_test", "lifecycleStatus": "active"},
        source_provenance={
            "sourceDocumentId": "dailymed:setid:abc",
            "sourceVersion": "2026-07-20",
            "sourceSection": "Drug Interactions",
            "sourceSpan": "Warfarin and NSAIDs increase bleeding risk.",
            "extractionMethod": "dailymed_parser_v1",
            "validationRecordId": "val_001",
            "knowledgeSnapshotId": "snap_prod_v1",
        },
    )
    assert criterion["provenanceClassification"] == PROVENANCE_SOURCE_EXTRACTED
    assert criterion["compatibilityBridge"] is False
    assert "legacyRuleGates" not in criterion
    assert is_production_eligible_criterion(criterion)


def test_legacy_migrated_is_not_production_eligible():
    criterion = stamp_legacy_catalog_criterion({"id": "crit_test", "lifecycleStatus": "active"})
    assert not is_production_eligible_criterion(criterion)
    assert not has_complete_source_provenance(criterion)


def test_proof_slice_stamp_is_not_production_eligible():
    criterion = stamp_proof_slice_criterion({"id": "crit_test", "lifecycleStatus": "active"})
    assert not is_production_eligible_criterion(criterion)
