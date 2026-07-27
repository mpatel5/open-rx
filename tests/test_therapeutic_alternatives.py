"""Evidence-backed therapeutic alternatives — static catalog disabled."""

from backend.models.finding import Evidence, Finding
from backend.services.evidence.lactmed import lactmed_alternatives_as_suggestions
from backend.services.recommendations.catalog import (
    is_evidence_backed_alternative,
    suggest_therapeutic_alternatives,
)
from backend.services.recommendations.producer import produce_recommendations_for_finding
from backend.services.recommendations.standalone import apply_family13_to_safety_report
from backend.services.reports.safety_issues import build_medication_safety_report


def _build_with_recommendations(*args, **kwargs):
    report = build_medication_safety_report(*args, **kwargs)
    apply_family13_to_safety_report(
        report,
        medications=kwargs.get("medications"),
        patient=kwargs.get("patient"),
    )
    return report


def test_static_catalog_does_not_suggest_swaps():
    alts = suggest_therapeutic_alternatives(
        {"finding_type": "pregnancy", "clinical_reason": "Pregnancy"},
        medication="lisinopril",
        display_name="Lisinopril",
        drug_classes=["ACE Inhibitor"],
        patient={"pregnant": True, "age": 32, "sex": "female"},
    )
    assert alts == []


def test_pregnancy_ace_inhibitor_has_no_catalog_labetalol():
    report = _build_with_recommendations(
        {
            "contraindications": [{
                "medication": "lisinopril",
                "raw_name": "Lisinopril 10 mg tablet",
                "matched_condition": "pregnancy",
                "trigger_display": "Pregnancy",
                "severity": "high",
                "recommendation": "Contraindicated during pregnancy.",
                "evidence": [{
                    "source": "FDA DailyMed",
                    "type": "label_contraindication",
                    "reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=test",
                }],
            }],
        },
        {"renal": {"adjustments": []}},
        medications=[{
            "status": "found",
            "generic_name": "lisinopril",
            "raw_name": "Lisinopril 10 mg tablet",
            "related": {"IN": ["lisinopril"]},
            "related_concepts": ["ACE Inhibitor"],
        }],
        patient={"pregnant": True, "age": 32, "sex": "female"},
    )
    finding = report["medications"][0]["findings"][0]
    assert not finding.get("therapeutic_alternatives")


def test_lactmed_preattached_alternative_is_evidence_backed():
    lactmed = {
        "reference_url": "https://www.ncbi.nlm.nih.gov/books/NBK501922/",
        "alternate_drugs": ["acetaminophen"],
    }
    entry = lactmed_alternatives_as_suggestions(lactmed)[0]
    assert is_evidence_backed_alternative(entry)

    finding = Finding(
        category="lactation",
        severity="high",
        recommendation="Avoid while breastfeeding.",
        rationale="breastfeeding",
        confidence="high",
        evidence=[
            Evidence(
                source="LactMed",
                source_type="retrieved",
                reference_url=lactmed["reference_url"],
                confidence="high",
            ),
        ],
        medication="codeine",
        therapeutic_alternatives=[entry],
    )
    recommendations = produce_recommendations_for_finding(
        finding,
        medications=[{"status": "found", "generic_name": "codeine", "raw_name": "Codeine"}],
        patient={"breastfeeding": True},
        preattached=[entry],
    )
    assert recommendations
    assert recommendations[0].replacement_medication == "acetaminophen"


def test_catalog_rule_without_url_is_not_evidence_backed():
    assert not is_evidence_backed_alternative({
        "alternative": "labetalol",
        "suggestion": "First-line oral agent for chronic hypertension in pregnancy.",
        "context": "pregnancy_hypertension",
    })
