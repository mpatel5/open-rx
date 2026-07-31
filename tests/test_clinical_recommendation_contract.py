"""Tests for Family #13 canonical recommendation contract."""

from backend.models.finding import Evidence
from backend.models.recommendation_contract import (
    ClinicalRecommendation,
    RecommendationProvenance,
    validate_clinical_recommendation,
)


def test_clinical_recommendation_serializes_contract_fields():
    recommendation = ClinicalRecommendation(
        id="rec_test",
        type="alternative_consideration",
        priority="high",
        category="therapeutic_alternative",
        action="consider_alternative",
        target_medication="Lisinopril 10 mg",
        replacement_medication="labetalol",
        rationale="Consider labetalol for blood pressure control during pregnancy.",
        supporting_findings=["CONTRA_LISINOPRIL_PREGNANCY"],
        evidence=[
            Evidence(
                source="Curated therapeutic alternatives",
                source_type="curated",
                reference_url="https://example.com/alternatives",
                citation="Pregnancy ACE inhibitor swap",
            ),
        ],
        provenance=[
            RecommendationProvenance(
                producer="clinical_recommendations",
                catalog_rule_id="pregnancy_ace_inhibitor",
                finding_family="contraindication",
            ),
        ],
        confidence="moderate",
        provider_summary="Consider labetalol for blood pressure control during pregnancy.",
        legacy_alternative={
            "alternative": "labetalol",
            "suggestion": "Consider labetalol for blood pressure control during pregnancy.",
            "rule_id": "pregnancy_ace_inhibitor",
        },
    )
    payload = recommendation.to_dict()
    assert payload["targetMedication"] == "Lisinopril 10 mg"
    assert payload["replacementMedication"] == "labetalol"
    assert payload["supportingFindings"] == ["CONTRA_LISINOPRIL_PREGNANCY"]
    assert payload["provenance"][0]["producer"] == "clinical_recommendations"
    assert validate_clinical_recommendation(recommendation) == []
    assert recommendation.to_legacy_alternative()["alternative"] == "labetalol"


def test_validate_clinical_recommendation_requires_provenance():
    recommendation = ClinicalRecommendation(
        id="rec_invalid",
        type="review",
        priority="low",
        category="informational",
        action="review",
        target_medication=None,
        replacement_medication=None,
        rationale="",
        supporting_findings=[],
        provenance=[],
    )
    failures = validate_clinical_recommendation(recommendation)
    assert "rationale is required" in failures
    assert "supporting_findings must reference at least one finding" in failures
    assert "provenance is required" in failures
