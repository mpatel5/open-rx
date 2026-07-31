"""Family #13 canonical clinical recommendation contract."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any, Literal

from backend.models.finding import Evidence

RecommendationPriority = Literal["high", "moderate", "low"]
RecommendationCategory = Literal[
    "therapeutic_alternative",
    "dose_adjustment",
    "discontinuation",
    "monitoring",
    "guideline_optimization",
    "informational",
]
RecommendationAction = Literal[
    "consider_alternative",
    "avoid",
    "discontinue",
    "deescalate",
    "initiate",
    "monitor",
    "review",
]
RecommendationType = Literal[
    "alternative_consideration",
    "dose_review",
    "discontinue_consideration",
    "monitor",
    "review",
    "informational",
]
RecommendationConfidence = Literal["high", "moderate", "low"]


def _normalize_token(value: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (value or "").strip().lower()).strip("_")


def stable_recommendation_id(
    *,
    supporting_finding_id: str,
    target_medication: str | None,
    replacement_medication: str | None,
    action: str,
) -> str:
    digest = hashlib.sha256(
        "|".join(
            [
                supporting_finding_id,
                _normalize_token(target_medication),
                _normalize_token(replacement_medication),
                _normalize_token(action),
            ],
        ).encode(),
    ).hexdigest()[:16]
    return f"rec_{digest}"


@dataclass
class RecommendationProvenance:
    producer: str
    catalog_rule_id: str | None = None
    finding_family: str | None = None
    engine: str = "clinical_intelligence"

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "producer": self.producer,
            "engine": self.engine,
        }
        if self.catalog_rule_id:
            payload["catalog_rule_id"] = self.catalog_rule_id
        if self.finding_family:
            payload["finding_family"] = self.finding_family
        return payload


@dataclass
class ClinicalRecommendation:
    """Canonical Family #13 recommendation emitted by the Clinical Recommendation engine."""

    id: str
    type: RecommendationType
    priority: RecommendationPriority
    category: RecommendationCategory
    action: RecommendationAction
    target_medication: str | None
    replacement_medication: str | None
    rationale: str
    supporting_findings: list[str] = field(default_factory=list)
    evidence: list[Evidence] = field(default_factory=list)
    provenance: list[RecommendationProvenance] = field(default_factory=list)
    confidence: RecommendationConfidence = "moderate"
    estimated_benefit: str | None = None
    estimated_risk: str | None = None
    cost_impact: dict[str, Any] | None = None
    patient_facing_summary: str | None = None
    provider_summary: str | None = None
    legacy_alternative: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": self.id,
            "type": self.type,
            "priority": self.priority,
            "category": self.category,
            "action": self.action,
            "targetMedication": self.target_medication,
            "replacementMedication": self.replacement_medication,
            "rationale": self.rationale,
            "supportingFindings": list(self.supporting_findings),
            "evidence": [item.to_dict() for item in self.evidence],
            "provenance": [item.to_dict() for item in self.provenance],
            "confidence": self.confidence,
        }
        if self.estimated_benefit:
            payload["estimatedBenefit"] = self.estimated_benefit
        if self.estimated_risk:
            payload["estimatedRisk"] = self.estimated_risk
        if self.cost_impact:
            payload["costImpact"] = self.cost_impact
        if self.patient_facing_summary:
            payload["patientFacingSummary"] = self.patient_facing_summary
        if self.provider_summary:
            payload["providerSummary"] = self.provider_summary
        if self.legacy_alternative:
            payload["legacyAlternative"] = self.legacy_alternative
        return payload

    def to_legacy_alternative(self) -> dict[str, Any]:
        if self.legacy_alternative:
            return dict(self.legacy_alternative)
        entry = {
            "alternative": self.replacement_medication,
            "suggestion": self.provider_summary or self.rationale,
        }
        if self.estimated_risk:
            entry["caution"] = self.estimated_risk
        for key in ("context", "reference_url", "starting_dose", "suggested_dose", "monitoring", "frequency", "rule_id"):
            if self.legacy_alternative.get(key):
                entry[key] = self.legacy_alternative[key]
        return entry

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> ClinicalRecommendation:
        evidence = [
            Evidence(
                source=item.get("source") or "",
                source_type=item.get("source_type") or "curated",
                reference_url=item.get("reference_url") or "",
                citation=item.get("citation"),
                evidence_excerpt=item.get("evidence_excerpt"),
                retrieved_at=item.get("retrieved_at"),
                last_updated=item.get("last_updated"),
                confidence=item.get("confidence") or "unknown",
                section=item.get("section"),
                role=item.get("role"),
                document_title=item.get("document_title"),
            )
            for item in payload.get("evidence") or []
        ]
        provenance = [
            RecommendationProvenance(
                producer=item.get("producer") or "clinical_intelligence",
                catalog_rule_id=item.get("catalog_rule_id"),
                finding_family=item.get("finding_family"),
                engine=item.get("engine") or "clinical_intelligence",
            )
            for item in payload.get("provenance") or []
        ]
        return cls(
            id=str(payload.get("id") or ""),
            type=payload.get("type") or "alternative_consideration",
            priority=payload.get("priority") or "moderate",
            category=payload.get("category") or "therapeutic_alternative",
            action=payload.get("action") or "consider_alternative",
            target_medication=payload.get("targetMedication") or payload.get("target_medication"),
            replacement_medication=payload.get("replacementMedication") or payload.get("replacement_medication"),
            rationale=str(payload.get("rationale") or ""),
            supporting_findings=list(payload.get("supportingFindings") or payload.get("supporting_findings") or []),
            evidence=evidence,
            provenance=provenance,
            confidence=payload.get("confidence") or "moderate",
            estimated_benefit=payload.get("estimatedBenefit") or payload.get("estimated_benefit"),
            estimated_risk=payload.get("estimatedRisk") or payload.get("estimated_risk"),
            cost_impact=payload.get("costImpact") or payload.get("cost_impact"),
            patient_facing_summary=payload.get("patientFacingSummary") or payload.get("patient_facing_summary"),
            provider_summary=payload.get("providerSummary") or payload.get("provider_summary"),
            legacy_alternative=dict(payload.get("legacyAlternative") or payload.get("legacy_alternative") or {}),
        )


def validate_clinical_recommendation(recommendation: ClinicalRecommendation) -> list[str]:
    errors: list[str] = []
    if not recommendation.id:
        errors.append("id is required")
    if not recommendation.rationale:
        errors.append("rationale is required")
    if not recommendation.supporting_findings:
        errors.append("supporting_findings must reference at least one finding")
    if not recommendation.provenance:
        errors.append("provenance is required")
    if recommendation.category == "therapeutic_alternative" and not recommendation.replacement_medication:
        if not recommendation.provider_summary and not recommendation.legacy_alternative.get("suggestion"):
            errors.append("therapeutic_alternative requires replacement or provider summary")
    return errors
