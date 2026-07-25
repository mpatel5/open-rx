"""Recommendation governance — surface-specific serialization for API and reports."""

from __future__ import annotations

from typing import Any, Literal

from backend.models.recommendation_contract import ClinicalRecommendation

RecommendationSurface = Literal["provider", "patient", "api", "fhir"]
RECOMMENDATION_SURFACES: tuple[RecommendationSurface, ...] = (
    "provider",
    "patient",
    "api",
    "fhir",
)


def recommendation_governance_metadata(recommendation: ClinicalRecommendation) -> dict[str, Any]:
    return {
        "confidence": recommendation.confidence,
        "priority": recommendation.priority,
        "type": recommendation.type,
        "category": recommendation.category,
        "action": recommendation.action,
        "supportingFindings": list(recommendation.supporting_findings),
        "provenance": [item.to_dict() for item in recommendation.provenance],
        "estimatedBenefit": recommendation.estimated_benefit,
        "estimatedRisk": recommendation.estimated_risk,
        "costImpact": recommendation.cost_impact,
        "surfaces": list(RECOMMENDATION_SURFACES),
    }


def serialize_recommendation_for_surface(
    recommendation: ClinicalRecommendation,
    *,
    surface: RecommendationSurface,
) -> dict[str, Any]:
    base = recommendation.to_dict()
    base["governance"] = recommendation_governance_metadata(recommendation)
    if surface == "provider":
        base["summary"] = recommendation.provider_summary or recommendation.rationale
        base["detail"] = recommendation.rationale
    elif surface == "patient":
        base["summary"] = (
            recommendation.patient_facing_summary
            or recommendation.provider_summary
            or recommendation.rationale
        )
        base["detail"] = base["summary"]
    elif surface == "fhir":
        base["resourceType"] = "ClinicalRecommendation"
        base["status"] = "active"
        base["intent"] = recommendation.action
        base["summary"] = recommendation.provider_summary or recommendation.rationale
    else:
        base["summary"] = recommendation.rationale
    return base


def build_governed_recommendations_report(
    recommendations: list[ClinicalRecommendation],
) -> dict[str, Any]:
    return {
        "recommendation_count": len(recommendations),
        "provider": [
            serialize_recommendation_for_surface(item, surface="provider")
            for item in recommendations
        ],
        "patient": [
            serialize_recommendation_for_surface(item, surface="patient")
            for item in recommendations
        ],
        "api": [
            serialize_recommendation_for_surface(item, surface="api")
            for item in recommendations
        ],
        "fhir": [
            serialize_recommendation_for_surface(item, surface="fhir")
            for item in recommendations
        ],
    }
