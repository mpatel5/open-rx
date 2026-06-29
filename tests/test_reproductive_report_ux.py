"""Report UX tests for pregnancy/lactation safety surfacing."""

from backend.services.reports.executive_summary import build_executive_summary, format_immediate_action
from backend.services.reports.formatter import build_medication_safety_summary, format_medication_safety_summary
from backend.services.reports.public_view import public_lactation_report, public_pregnancy_report
from backend.services.reports.reproductive_safety import (
    catalog_entries_from_lactation_report,
    merge_reproductive_findings_catalog,
    reproductive_immediate_action_refs,
)


def _lactation_finding(medication: str = "lithium") -> dict:
    return {
        "medication": medication,
        "raw_name": "Lithium 300 mg capsule",
        "matched_condition": "breastfeeding",
        "severity": "moderate",
        "source": "Drugs and Lactation Database (LactMed®)",
        "rule_id": "lactmed_lithium",
        "recommendation": "Monitor infant for toxicity while breastfeeding.",
        "match_type": "lactmed_record",
        "reference_url": "https://www.ncbi.nlm.nih.gov/books/NBK501153/",
        "lactmed": {"alternate_drugs": ["Divalproex"]},
        "therapeutic_alternatives": [{
            "alternative": "Divalproex",
            "suggestion": "LactMed lists Divalproex as an alternate drug to consider while breastfeeding.",
        }],
    }


def _pregnancy_finding(medication: str = "lisinopril") -> dict:
    return {
        "medication": medication,
        "raw_name": "Lisinopril 10 mg tablet",
        "matched_condition": "pregnancy",
        "severity": "high",
        "source": "MotherToBaby",
        "rule_id": "mothertobaby_lisinopril",
        "recommendation": "ACE inhibitors are contraindicated in pregnancy.",
        "match_type": "mothertobaby_record",
        "reference_url": "https://mothertobaby.org/fact-sheets/lisinopril-pregnancy/",
    }


def test_reproductive_catalog_entries_and_immediate_actions():
    lactation_report = {
        "lactation_finding_count": 1,
        "overall_severity": "moderate",
        "findings": [_lactation_finding()],
    }
    pregnancy_report = {
        "pregnancy_dose_finding_count": 1,
        "overall_severity": "high",
        "findings": [_pregnancy_finding()],
    }
    catalog = merge_reproductive_findings_catalog(
        {},
        lactation_report=lactation_report,
        pregnancy_report=pregnancy_report,
    )
    assert len(catalog) == 2
    refs = reproductive_immediate_action_refs(catalog)
    assert len(refs) == 2

    summary = build_executive_summary(
        findings_catalog=catalog,
        lactation_report=public_lactation_report(lactation_report),
        pregnancy_report=public_pregnancy_report(pregnancy_report),
        optimization_report={
            "overall_score": 70,
            "overall_score_display": "70 / 100",
            "medication_safety": {"risk_level": "MODERATE RISK"},
            "safety_details": {},
        },
    )
    assert summary["issue_counts"]["lactation_safety"] == 1
    assert summary["issue_counts"]["pregnancy_safety"] == 1
    assert refs[0] in summary["immediate_action_refs"]
    assert refs[1] in summary["immediate_action_refs"]


def test_public_reproductive_reports_use_excerpts():
    lactation = public_lactation_report({
        "lactation_finding_count": 1,
        "overall_severity": "moderate",
        "findings": [_lactation_finding()],
        "patient_triggers_evaluated": ["breastfeeding"],
    })
    pregnancy = public_pregnancy_report({
        "pregnancy_dose_finding_count": 1,
        "overall_severity": "high",
        "findings": [_pregnancy_finding()],
        "patient_triggers_evaluated": ["pregnancy"],
        "pregnancy_trimester": 2,
    })
    assert lactation["lactation_safety_count"] == 1
    assert pregnancy["pregnancy_safety_count"] == 1
    assert lactation["findings"][0]["recommendation_excerpt"]
    assert pregnancy["findings"][0]["recommendation_excerpt"]


def test_formatter_renders_pregnancy_lactation_section():
    lactation_report = public_lactation_report({
        "lactation_finding_count": 1,
        "overall_severity": "moderate",
        "findings": [_lactation_finding()],
    })
    pregnancy_report = public_pregnancy_report({
        "pregnancy_dose_finding_count": 1,
        "overall_severity": "high",
        "findings": [_pregnancy_finding()],
        "pregnancy_trimester": 2,
    })
    catalog = merge_reproductive_findings_catalog(
        {},
        lactation_report=lactation_report,
        pregnancy_report=pregnancy_report,
    )
    pipeline_result = {
        "patient": {"breastfeeding": True, "pregnant": True, "pregnancy_trimester": 2},
        "lactation_report": lactation_report,
        "pregnancy_report": pregnancy_report,
        "lactation_safety_count": 1,
        "pregnancy_safety_count": 1,
        "findings_catalog": catalog,
        "executive_summary": build_executive_summary(
            findings_catalog=catalog,
            lactation_report=lactation_report,
            pregnancy_report=pregnancy_report,
            optimization_report={
                "overall_score": 55,
                "overall_score_display": "55 / 100",
                "medication_safety": {"risk_level": "HIGH RISK"},
                "safety_details": {},
            },
        ),
        "medication_safety_report": {"medications": []},
    }
    text = format_medication_safety_summary(pipeline_result)
    assert "Pregnancy & Lactation Safety" in text
    assert "Lactation findings (1)" in text
    assert "Pregnancy findings (1)" in text
    assert "Lactation Safety Findings: 1" in text
    assert "Pregnancy Safety Findings: 1" in text

    lactation_entry = catalog_entries_from_lactation_report(lactation_report)[next(iter(catalog_entries_from_lactation_report(lactation_report)))]
    action = format_immediate_action(
        lactation_entry["display_name"],
        lactation_entry,
    )
    assert "breastfeeding" in action.lower()
