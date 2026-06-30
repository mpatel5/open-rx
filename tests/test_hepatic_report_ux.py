"""Report UX tests for Child-Pugh hepatic dose surfacing."""

from backend.services.dosing.adjustments import build_dose_adjustment_report
from backend.services.dosing.calculators import calculate_child_pugh
from backend.services.reports.executive_summary import build_executive_summary
from backend.services.reports.formatter import format_medication_safety_summary, format_prescriber_report
from backend.services.reports.hepatic_dosing import (
    catalog_entries_from_hepatic_report,
    hepatic_dose_count,
    hepatic_immediate_action_refs,
)
from backend.services.reports.public_view import public_dose_adjustment_report
from tests.med_fixtures import test_med as _med


def test_child_pugh_hepatic_catalog_and_public_report():
    patient = {
        "conditions": ["cirrhosis"],
        "labs": {
            "bilirubin": 2.5,
            "albumin": 3.0,
            "inr": 1.8,
            "ascites_grade": "mild",
            "encephalopathy_grade": "none",
        },
    }
    meds = [_med("Oxycodone 5 mg tablet", "oxycodone")]
    dose_report = build_dose_adjustment_report(meds, patient)
    assert hepatic_dose_count(dose_report) >= 1

    cp = calculate_child_pugh(patient)
    assert cp and cp["class"] == "B"

    catalog = catalog_entries_from_hepatic_report(dose_report)
    assert catalog
    refs = hepatic_immediate_action_refs(catalog)
    assert refs

    public_dose = public_dose_adjustment_report(dose_report)
    assert public_dose["hepatic"]["hepatic_dose_count"] >= 1
    assert public_dose["hepatic"]["child_pugh"]["class"] == "B"

    summary = build_executive_summary(
        findings_catalog=catalog,
        dose_adjustment_report=public_dose,
        optimization_report={
            "overall_score": 60,
            "overall_score_display": "60 / 100",
            "medication_safety": {"risk_level": "MODERATE RISK"},
            "safety_details": {},
        },
    )
    assert summary["issue_counts"]["hepatic_dose"] >= 1
    assert refs[0] in summary["immediate_action_refs"]

    text = format_prescriber_report({
        "patient": patient,
        "dose_adjustment_report": public_dose,
        "hepatic_dose_count": public_dose["hepatic"]["hepatic_dose_count"],
        "executive_summary": summary,
        "findings_catalog": catalog,
        "medication_safety_report": {"medications": []},
    }, detail_level="full")
    assert "Hepatic Dose Adjustments (Child-Pugh)" in text
    assert "Child-Pugh score" in text
