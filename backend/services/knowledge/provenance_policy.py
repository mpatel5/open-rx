"""Source-first provenance policy for governed StructuredCriterion records."""

from __future__ import annotations

from typing import Any, Literal

CriterionProvenanceClassification = Literal[
    "source_extracted",
    "legacy_migrated",
    "manually_authored_test_only",
]

PROVENANCE_SOURCE_EXTRACTED: CriterionProvenanceClassification = "source_extracted"
PROVENANCE_LEGACY_MIGRATED: CriterionProvenanceClassification = "legacy_migrated"
PROVENANCE_MANUAL_TEST: CriterionProvenanceClassification = "manually_authored_test_only"

COMPATIBILITY_BRIDGE_FIELDS = (
    "legacyRuleGates",
    "catalogMatchRule",
)

SOURCE_PROVENANCE_REQUIRED_KEYS = (
    "sourceDocumentId",
    "sourceVersion",
    "sourceSection",
    "sourceSpan",
    "extractionMethod",
    "validationRecordId",
    "knowledgeSnapshotId",
)

SOURCE_PROVENANCE_DOCUMENT_IDENTITY_KEYS = (
    "labelSetId",
    "documentHash",
    "retrievedAt",
    "parserVersion",
    "extractorVersion",
)


def stamp_legacy_catalog_criterion(criterion: dict[str, Any]) -> dict[str, Any]:
    """Mark a catalog-imported criterion as transitional bridge content."""
    criterion["provenanceClassification"] = PROVENANCE_LEGACY_MIGRATED
    criterion["sourceAuthoritative"] = False
    criterion["compatibilityBridge"] = True
    return criterion


def stamp_proof_slice_criterion(criterion: dict[str, Any]) -> dict[str, Any]:
    """Mark a hand-authored vertical-slice criterion as non-production test content."""
    criterion["provenanceClassification"] = PROVENANCE_MANUAL_TEST
    criterion["sourceAuthoritative"] = False
    criterion["compatibilityBridge"] = True
    return criterion


def stamp_source_extracted_criterion(
    criterion: dict[str, Any],
    *,
    source_provenance: dict[str, Any],
) -> dict[str, Any]:
    """Mark a criterion as production-eligible source-derived knowledge."""
    criterion["provenanceClassification"] = PROVENANCE_SOURCE_EXTRACTED
    criterion["sourceAuthoritative"] = True
    criterion["compatibilityBridge"] = False
    criterion.pop("legacyRuleGates", None)
    criterion.pop("catalogMatchRule", None)
    criterion["sourceProvenance"] = source_provenance
    return criterion


def has_complete_source_provenance(criterion: dict[str, Any]) -> bool:
    """True when all source-first acceptance fields are present."""
    record = criterion.get("sourceProvenance") or {}
    required = SOURCE_PROVENANCE_REQUIRED_KEYS + SOURCE_PROVENANCE_DOCUMENT_IDENTITY_KEYS
    return all(record.get(key) for key in required)


def is_production_eligible_criterion(criterion: dict[str, Any]) -> bool:
    """
    Production snapshots may only include source_extracted criteria with
    complete provenance and active lifecycle status.
    """
    if criterion.get("provenanceClassification") != PROVENANCE_SOURCE_EXTRACTED:
        return False
    if criterion.get("lifecycleStatus") != "active":
        return False
    if criterion.get("compatibilityBridge"):
        return False
    return has_complete_source_provenance(criterion)


def uses_compatibility_bridge(criterion: dict[str, Any]) -> bool:
    """True when criterion still depends on legacy delegation fields."""
    if criterion.get("compatibilityBridge"):
        return True
    return any(criterion.get(field) for field in COMPATIBILITY_BRIDGE_FIELDS)


def provenance_classification(criterion: dict[str, Any]) -> str:
    return str(criterion.get("provenanceClassification") or "unknown")
