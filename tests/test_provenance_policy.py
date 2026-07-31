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
            "labelSetId": "fixture-warfarin-interaction",
            "documentHash": "a3f5c8e91b2d4f6a7c8e9d0f1a2b3c4d5e6f7a8b9c0d1e2f3a4b5c6d7e8f9a0",
            "retrievedAt": "2026-07-24T23:59:59+00:00",
            "parserVersion": "spl_parser_v1",
            "extractorVersion": "ddi_extractor_v1",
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
