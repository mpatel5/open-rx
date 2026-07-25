"""Tests for recommendation governance surfaces (Phase 3.4)."""

from backend.models.finding import Evidence
from backend.models.recommendation_contract import ClinicalRecommendation, RecommendationProvenance
from backend.services.recommendations.governance import (
    build_governed_recommendations_report,
    serialize_recommendation_for_surface,
)


def _sample_recommendation() -> ClinicalRecommendation:
    return ClinicalRecommendation(
        id="rec_gov_test",
        type="alternative_consideration",
        priority="high",
        category="therapeutic_alternative",
        action="consider_alternative",
        target_medication="Lisinopril",
        replacement_medication="labetalol",
        rationale="Consider labetalol for blood pressure control during pregnancy.",
        supporting_findings=["CONTRA_LISINOPRIL_PREGNANCY"],
        evidence=[
            Evidence(
                source="Curated therapeutic alternatives",
                source_type="curated",
                reference_url="https://example.com",
                citation="Pregnancy ACE swap",
            ),
        ],
        provenance=[
            RecommendationProvenance(
                producer="clinical_recommendations",
                catalog_rule_id="pregnancy_ace_inhibitor",
            ),
        ],
        confidence="high",
        estimated_benefit="Safer blood pressure control in pregnancy",
        estimated_risk="Monitor blood pressure after switch",
        patient_facing_summary="Your care team may suggest labetalol for blood pressure control during pregnancy.",
        provider_summary="Consider labetalol for blood pressure control during pregnancy.",
    )


def test_serialize_provider_and_patient_surfaces_differ():
    recommendation = _sample_recommendation()
    provider = serialize_recommendation_for_surface(recommendation, surface="provider")
    patient = serialize_recommendation_for_surface(recommendation, surface="patient")
    assert provider["summary"] != patient["summary"] or provider["governance"]["surfaces"]
    assert provider["governance"]["confidence"] == "high"
    assert patient["summary"].startswith("Your care team")


def test_governed_report_includes_all_surfaces():
    report = build_governed_recommendations_report([_sample_recommendation()])
    assert report["recommendation_count"] == 1
    assert len(report["provider"]) == 1
    assert len(report["patient"]) == 1
    assert report["fhir"][0]["resourceType"] == "ClinicalRecommendation"
