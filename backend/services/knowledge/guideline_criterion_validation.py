"""Validation for governed guideline criterion contracts (Phase 3.1a)."""

from __future__ import annotations

from typing import Any

from backend.models.guideline_criterion import (
    GUIDELINE_CRITERION_TYPES,
    GuidelineCriterionContract,
    is_guideline_criterion,
    profile_guideline_criterion,
)
from backend.models.structured_criterion import StructuredCriterion
from backend.services.knowledge.provenance_policy import (
    PROVENANCE_LEGACY_MIGRATED,
    PROVENANCE_SOURCE_EXTRACTED,
    has_complete_source_provenance,
)

_CATALOG_GAP_FIELD_NAMES = (
    "catalogSource",
    "catalogSourceId",
    "absentRxclassKeywords",
    "absentIngredients",
    "requiresAllRxclassGroups",
    "requiresConditionKeywords",
    "requiresLabs",
    "requiresVitals",
    "requiresCalculator",
    "requiresMultipleAntiplatelet",
    "maxAntihypertensiveAgents",
    "evaluatorDerivation",
    "automaticGapEvaluationEligible",
    "automaticPairEvaluationEligible",
)


def validate_structured_criterion_base(criterion: dict[str, Any]) -> tuple[bool, str | None]:
    try:
        StructuredCriterion.from_dict(criterion)
    except Exception as exc:  # noqa: BLE001
        return False, f"structured_criterion_invalid:{exc}"
    return True, None


def _has_gap_interpretation(criterion: dict[str, Any], contract: GuidelineCriterionContract) -> bool:
    gap = contract.gap_interpretation
    if gap.derivationKind:
        return True
    if gap.gapCondition or gap.pairCondition:
        return True
    if gap.catalogMatchFields:
        return True
    if gap.automaticGapEvaluationEligible:
        return True
    return any(criterion.get(field) for field in _CATALOG_GAP_FIELD_NAMES)


def validate_guideline_criterion_contract(
    criterion: dict[str, Any],
    *,
    require_source_provenance: bool = False,
) -> tuple[bool, list[str]]:
    """
    Validate a guideline criterion against the Phase 3.1a contract.

    ``require_source_provenance`` is True for source-extracted promotion gates;
    legacy catalog bridge criteria may omit complete provenance.
    """
    gaps: list[str] = []

    if not is_guideline_criterion(criterion):
        gaps.append("invalid_criterion_type")
        return False, gaps

    ok, reason = validate_structured_criterion_base(criterion)
    if not ok and reason:
        gaps.append(reason)

    if not str(criterion.get("id") or "").strip():
        gaps.append("missing_criterion_id")
    if not str(criterion.get("knowledgeSnapshotId") or "").strip():
        gaps.append("missing_knowledge_snapshot_id")
    if not criterion.get("sourceAction"):
        gaps.append("missing_recommended_action")
    if not criterion.get("sourceLanguage"):
        gaps.append("missing_source_language")
    if not criterion.get("evidenceIds"):
        gaps.append("missing_evidence_ids")

    try:
        contract = profile_guideline_criterion(criterion)
    except Exception as exc:  # noqa: BLE001
        gaps.append(f"profile_failed:{exc}")
        return False, gaps

    if contract.clinical_eligibility.expression is None:
        gaps.append("missing_clinical_eligibility_expression")

    if not _has_gap_interpretation(criterion, contract):
        gaps.append("missing_gap_interpretation")

    provenance_kind = criterion.get("provenanceClassification")
    if provenance_kind == PROVENANCE_SOURCE_EXTRACTED:
        if not has_complete_source_provenance(criterion):
            gaps.append("incomplete_source_provenance")
        if require_source_provenance and not contract.source_provenance:
            gaps.append("missing_source_provenance_profile")
        if require_source_provenance and not contract.source_provenance.sourceSection:
            gaps.append("missing_source_section")
    elif provenance_kind == PROVENANCE_LEGACY_MIGRATED:
        if not contract.gap_interpretation.catalogMatchFields and not _has_gap_interpretation(
            criterion, contract
        ):
            gaps.append("legacy_missing_catalog_gap_fields")
    elif provenance_kind is None:
        gaps.append("missing_provenance_classification")

    return not gaps, gaps


def validate_guideline_criterion_compatibility(criterion: dict[str, Any]) -> tuple[bool, list[str]]:
    """
  Lenient validation for existing snapshot criteria.

  Ensures base ``StructuredCriterion`` parsing and guideline type without
  requiring source-first provenance completeness.
    """
    if not is_guideline_criterion(criterion):
        return False, ["invalid_criterion_type"]

    gaps: list[str] = []
    ok, reason = validate_structured_criterion_base(criterion)
    if not ok and reason:
        gaps.append(reason)

    if not criterion.get("id"):
        gaps.append("missing_criterion_id")
    if not criterion.get("sourceAction"):
        gaps.append("missing_recommended_action")

    try:
        profile_guideline_criterion(criterion)
    except Exception as exc:  # noqa: BLE001
        gaps.append(f"profile_failed:{exc}")

    return not gaps, gaps


def guideline_criterion_type(criterion: dict[str, Any]) -> str | None:
    value = criterion.get("criterionType")
    if value in GUIDELINE_CRITERION_TYPES:
        return value
    return None
