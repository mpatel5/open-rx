"""
Governed guideline criterion contract (Phase 3.1a).

Profiles ``StructuredCriterion`` payloads whose ``criterionType`` is a guideline
recommendation (``guideline_gap`` or ``guideline_optimization``). The contract
separates three concepts that must not be conflated:

1. **Clinical eligibility** — what must be true about the patient
2. **Recommended action** — what care should occur when eligible
3. **Gap interpretation** — how to detect and present a gap when the action is absent

Family #12 runtime is unchanged in 3.1a; this module defines schema, profiling,
and validation only.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from backend.models.structured_criterion import CriterionExpression, StructuredCriterion

GuidelineCriterionType = Literal["guideline_gap", "guideline_optimization", "guideline_recommendation"]
GuidelineRecommendationClass = Literal[
    "class_i",
    "class_iia",
    "class_iib",
    "class_iii",
    "strong",
    "conditional",
    "moderate",
    "weak",
]
GuidelineReviewStatus = Literal[
    "candidate",
    "reviewed",
    "approved",
    "rejected",
    "superseded",
]
GuidelineProvenanceKind = Literal[
    "source_extracted",
    "legacy_migrated",
    "manually_authored_test_only",
]

GUIDELINE_CRITERION_TYPES = frozenset(
    {"guideline_gap", "guideline_optimization", "guideline_recommendation"}
)

# Maps extraction/review pipeline states to governed review status vocabulary.
LIFECYCLE_TO_REVIEW_STATUS: dict[str, GuidelineReviewStatus] = {
    "extracted": "candidate",
    "validation_pending": "candidate",
    "technically_validated": "reviewed",
    "validated": "reviewed",
    "active": "approved",
    "rejected": "rejected",
    "superseded": "superseded",
    "retired": "superseded",
}


@dataclass
class GuidelineEligibility:
    """Clinical eligibility — patient facts that must hold before evaluation."""

    expression: CriterionExpression
    conditionKeywords: list[str] = field(default_factory=list)
    exclusions: CriterionExpression | None = None
    routeId: str | None = None
    matchedCondition: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "expression": self.expression.to_dict(),
            "conditionKeywords": self.conditionKeywords,
        }
        if self.exclusions is not None:
            payload["exclusions"] = self.exclusions.to_dict()
        if self.routeId is not None:
            payload["routeId"] = self.routeId
        if self.matchedCondition is not None:
            payload["matchedCondition"] = self.matchedCondition
        return payload


@dataclass
class GuidelineAction:
    """Recommended action — guideline-directed care when the patient is eligible."""

    sourceAction: str
    sourceLanguage: str
    recommendationClass: str | None = None
    evidenceLevel: str | None = None
    sourceActionClassification: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "sourceAction": self.sourceAction,
            "sourceLanguage": self.sourceLanguage,
        }
        if self.recommendationClass is not None:
            payload["recommendationClass"] = self.recommendationClass
        if self.evidenceLevel is not None:
            payload["evidenceLevel"] = self.evidenceLevel
        if self.sourceActionClassification is not None:
            payload["sourceActionClassification"] = self.sourceActionClassification
        return payload


@dataclass
class GuidelineGapInterpretation:
    """Gap interpretation — deterministic rule for emitting a finding."""

    derivationKind: str | None = None
    gapCondition: dict[str, Any] = field(default_factory=dict)
    pairCondition: dict[str, Any] = field(default_factory=dict)
    catalogMatchFields: dict[str, Any] = field(default_factory=dict)
    automaticGapEvaluationEligible: bool | None = None
    evaluatorPolicy: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        if self.derivationKind is not None:
            payload["derivationKind"] = self.derivationKind
        if self.gapCondition:
            payload["gapCondition"] = self.gapCondition
        if self.pairCondition:
            payload["pairCondition"] = self.pairCondition
        if self.catalogMatchFields:
            payload["catalogMatchFields"] = self.catalogMatchFields
        if self.automaticGapEvaluationEligible is not None:
            payload["automaticGapEvaluationEligible"] = self.automaticGapEvaluationEligible
        if self.evaluatorPolicy:
            payload["evaluatorPolicy"] = self.evaluatorPolicy
        return payload


@dataclass
class GuidelineSourceProvenance:
    """Source evidence anchor for a governed guideline criterion."""

    guidelineId: str | None = None
    guidelineVersion: str | None = None
    sourceSection: str | None = None
    sourcePages: list[int] = field(default_factory=list)
    sourceQuoteHash: str | None = None
    sourceSpan: str | None = None
    sourceTitle: str | None = None
    sourceOrganization: str | None = None
    effectiveDate: str | None = None
    retiredDate: str | None = None
    extractionMethod: str | None = None
    validationRecordId: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {key: value for key, value in asdict(self).items() if value not in (None, [], "")}


@dataclass
class GuidelineCriterionContract:
    """
    Governed guideline recommendation profile over ``StructuredCriterion``.

    ``criterion_id`` aliases ``StructuredCriterion.id``; other top-level fields
  profile existing snapshot JSON without requiring a separate storage format.
    """

    criterion_id: str
    knowledge_snapshot_id: str
    criterion_type: GuidelineCriterionType
    clinical_eligibility: GuidelineEligibility
    recommended_action: GuidelineAction
    gap_interpretation: GuidelineGapInterpretation
    evidence_ids: list[str]
    lifecycle_status: str
    validation_method: str
    review_status: GuidelineReviewStatus
    provenance_kind: GuidelineProvenanceKind | None = None
    source_provenance: GuidelineSourceProvenance | None = None
    effective_date: str | None = None
    retired_date: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "criterion_id": self.criterion_id,
            "knowledge_snapshot_id": self.knowledge_snapshot_id,
            "criterion_type": self.criterion_type,
            "clinical_eligibility": self.clinical_eligibility.to_dict(),
            "recommended_action": self.recommended_action.to_dict(),
            "gap_interpretation": self.gap_interpretation.to_dict(),
            "evidence_ids": self.evidence_ids,
            "lifecycle_status": self.lifecycle_status,
            "validation_method": self.validation_method,
            "review_status": self.review_status,
        }
        if self.provenance_kind is not None:
            payload["provenance_kind"] = self.provenance_kind
        if self.source_provenance is not None:
            payload["source_provenance"] = self.source_provenance.to_dict()
        if self.effective_date is not None:
            payload["effective_date"] = self.effective_date
        if self.retired_date is not None:
            payload["retired_date"] = self.retired_date
        return payload


def is_guideline_criterion(criterion: dict[str, Any]) -> bool:
    return str(criterion.get("criterionType") or "") in GUIDELINE_CRITERION_TYPES


def review_status_from_lifecycle(
    lifecycle_status: str,
    *,
    clinical_review_status: str | None = None,
) -> GuidelineReviewStatus:
    if clinical_review_status == "pending":
        return "reviewed"
    if clinical_review_status in {"approved", "rejected"}:
        return clinical_review_status  # type: ignore[return-value]
    return LIFECYCLE_TO_REVIEW_STATUS.get(lifecycle_status, "candidate")


def _catalog_gap_fields(criterion: dict[str, Any]) -> dict[str, Any]:
    catalog_fields = (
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
    )
    return {key: criterion[key] for key in catalog_fields if criterion.get(key) is not None}


def _source_provenance_profile(criterion: dict[str, Any]) -> GuidelineSourceProvenance | None:
    raw = criterion.get("sourceProvenance")
    if not isinstance(raw, dict):
        return None
    return GuidelineSourceProvenance(
        guidelineId=str(raw.get("labelSetId") or raw.get("sourceDocumentId") or "").removeprefix("guideline:") or None,
        guidelineVersion=raw.get("sourceVersion"),
        sourceSection=raw.get("sourceSection"),
        sourcePages=list(raw.get("sourcePages") or []),
        sourceQuoteHash=raw.get("criterionContentHash") or raw.get("documentHash"),
        sourceSpan=raw.get("sourceSpan"),
        sourceTitle=raw.get("sourceTitle"),
        sourceOrganization=raw.get("sourceOrganization"),
        effectiveDate=raw.get("publicationDate") or criterion.get("effectiveDate"),
        retiredDate=criterion.get("retiredDate"),
        extractionMethod=raw.get("extractionMethod"),
        validationRecordId=raw.get("validationRecordId"),
    )


def profile_guideline_criterion(criterion: dict[str, Any]) -> GuidelineCriterionContract:
    """Project a snapshot criterion dict into the governed guideline contract."""
    if not is_guideline_criterion(criterion):
        raise ValueError(f"not_a_guideline_criterion:{criterion.get('criterionType')}")

    structured = StructuredCriterion.from_dict(criterion)
    source_provenance_raw = criterion.get("sourceProvenance") or {}
    source_derived = criterion.get("sourceDerivedRecommendation") or {}
    evaluator_derivation = criterion.get("evaluatorDerivation") or {}

    exclusions_raw = criterion.get("exclusions")
    exclusions = (
        CriterionExpression.from_dict(exclusions_raw)
        if isinstance(exclusions_raw, dict)
        else None
    )

    eligibility = GuidelineEligibility(
        expression=structured.applicability,
        conditionKeywords=list(criterion.get("requiresConditionKeywords") or []),
        exclusions=exclusions,
        routeId=criterion.get("routeId"),
        matchedCondition=criterion.get("matchedCondition"),
    )

    action = GuidelineAction(
        sourceAction=structured.sourceAction,
        sourceLanguage=structured.sourceLanguage,
        recommendationClass=(
            source_provenance_raw.get("recommendationClass")
            or structured.sourceStrength
        ),
        evidenceLevel=source_provenance_raw.get("evidenceLevel"),
        sourceActionClassification=(
            source_derived.get("sourceActionClassification")
            or source_provenance_raw.get("sourceActionClassification")
        ),
    )

    catalog_fields = _catalog_gap_fields(criterion)
    gap_interpretation = GuidelineGapInterpretation(
        derivationKind=evaluator_derivation.get("derivationKind"),
        gapCondition=dict(evaluator_derivation.get("gapCondition") or {}),
        pairCondition=dict(evaluator_derivation.get("pairCondition") or {}),
        catalogMatchFields=catalog_fields,
        automaticGapEvaluationEligible=criterion.get("automaticGapEvaluationEligible"),
        evaluatorPolicy=dict(criterion.get("evaluatorPolicy") or {}),
    )

    provenance_kind = criterion.get("provenanceClassification")
    return GuidelineCriterionContract(
        criterion_id=structured.id,
        knowledge_snapshot_id=structured.knowledgeSnapshotId,
        criterion_type=criterion["criterionType"],  # type: ignore[assignment]
        clinical_eligibility=eligibility,
        recommended_action=action,
        gap_interpretation=gap_interpretation,
        evidence_ids=list(structured.evidenceIds),
        lifecycle_status=structured.lifecycleStatus,
        validation_method=structured.validationMethod,
        review_status=review_status_from_lifecycle(
            structured.lifecycleStatus,
            clinical_review_status=criterion.get("clinicalReviewStatus"),
        ),
        provenance_kind=provenance_kind,  # type: ignore[assignment]
        source_provenance=_source_provenance_profile(criterion),
        effective_date=criterion.get("effectiveDate") or source_provenance_raw.get("publicationDate"),
        retired_date=criterion.get("retiredDate"),
    )
