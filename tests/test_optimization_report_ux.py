"""Report UX tests for deprescribing and guideline optimization surfacing."""

from backend.services.reports.evidence_metadata import validate_findings_catalog
from backend.services.reports.executive_summary import build_executive_summary, format_immediate_action
from backend.services.reports.formatter import build_medication_safety_summary, format_medication_safety_summary, format_prescriber_report
from backend.services.reports.optimization_safety import (
    catalog_entries_from_deprescribing_report,
    catalog_entries_from_guideline_report,
    merge_optimization_findings_catalog,
    optimization_immediate_action_refs,
    public_deprescribing_report,
)
from backend.services.reports.public_view import public_guideline_report


def _deprescribing_finding() -> dict:
    return {
        "rule_id": "beers_zolpidem_elderly",
        "rule_type": "deprescribing",
        "match_type": "deprescribing_rule",
        "action": "deprescribe",
        "severity": "moderate",
        "source": "AGS Beers Criteria",
        "reason": "Nonbenzodiazepine hypnotics increase falls in older adults.",
        "recommendation": "Taper and discontinue when possible.",
        "matched_medications": ["zolpidem"],
        "reference_url": "https://www.americangeriatrics.org/practice-center/clinical-practice/clinical-guidelines-recommendations/american-geriatrics-2023-updated-ags-beers-criteria",
        "evidence_metadata": {
            "source": "AGS Beers Criteria",
            "source_type": "guideline",
            "reference_url": "https://www.americangeriatrics.org/practice-center/clinical-practice/clinical-guidelines-recommendations/american-geriatrics-2023-updated-ags-beers-criteria",
            "citation": "Nonbenzodiazepine hypnotics increase falls in older adults.",
            "confidence": "moderate",
            "evidence_level": "guideline",
            "last_reviewed": "2026-06-27",
            "retrieved_at": "2026-06-27T00:00:00+00:00",
        },
    }


def _guideline_finding() -> dict:
    return {
        "rule_id": "hf_missing_sglt2i",
        "rule_type": "guideline_gap",
        "match_type": "guideline_optimizer_rule",
        "severity": "moderate",
        "guideline": "AHA/ACC/HFSA 2022 Heart Failure",
        "reason": "SGLT2 inhibitor is guideline-directed therapy for HFrEF when tolerated.",
        "recommendation": "Consider adding an SGLT2 inhibitor if renal function allows.",
        "matched_medications": ["lisinopril"],
        "reference_url": "https://www.heart.org/en/health-topics/heart-failure/treatment-options-for-heart-failure",
        "source": "AHA/ACC/HFSA 2022 Heart Failure",
        "evidence_metadata": {
            "source": "AHA/ACC/HFSA 2022 Heart Failure",
            "source_type": "guideline",
            "reference_url": "https://www.heart.org/en/health-topics/heart-failure/treatment-options-for-heart-failure",
            "citation": "SGLT2 inhibitor is guideline-directed therapy for HFrEF when tolerated.",
            "confidence": "moderate",
            "evidence_level": "guideline",
            "last_reviewed": "2026-06-27",
            "retrieved_at": "2026-06-27T00:00:00+00:00",
        },
    }


def test_optimization_catalog_entries_validate():
    deprescribing_report = {
        "deprescribing_finding_count": 1,
        "overall_severity": "moderate",
        "findings": [_deprescribing_finding()],
    }
    guideline_report = {
        "guideline_finding_count": 1,
        "overall_severity": "moderate",
        "findings": [_guideline_finding()],
    }
    catalog = merge_optimization_findings_catalog(
        {},
        deprescribing_report=deprescribing_report,
        guideline_report=guideline_report,
    )
    assert len(catalog) == 2
    validate_findings_catalog(catalog)
    refs = optimization_immediate_action_refs(catalog)
    assert len(refs) == 2


def test_executive_summary_counts_deprescribing_and_guidelines():
    deprescribing_report = public_deprescribing_report({
        "deprescribing_finding_count": 1,
        "overall_severity": "moderate",
        "findings": [_deprescribing_finding()],
    })
    guideline_report = public_guideline_report({
        "guideline_finding_count": 1,
        "overall_severity": "moderate",
        "findings": [_guideline_finding()],
    })
    catalog = merge_optimization_findings_catalog(
        {},
        deprescribing_report=deprescribing_report,
        guideline_report=guideline_report,
    )
    summary = build_executive_summary(
        findings_catalog=catalog,
        deprescribing_report=deprescribing_report,
        guideline_report=guideline_report,
        optimization_report={
            "overall_score": 65,
            "overall_score_display": "65 / 100",
            "medication_safety": {"risk_level": "MODERATE RISK"},
            "safety_details": {},
        },
    )
    assert summary["issue_counts"]["deprescribing"] == 1
    assert summary["issue_counts"]["guideline_optimization"] == 1
    assert summary["guideline_optimization"]["status"] == "enabled"
    assert summary["immediate_action_refs"]


def test_formatter_includes_deprescribing_and_guideline_sections():
    deprescribing_report = public_deprescribing_report({
        "deprescribing_finding_count": 1,
        "overall_severity": "moderate",
        "findings": [_deprescribing_finding()],
        "coverage_note": "Beers/STOPP-inspired checks.",
    })
    guideline_report = public_guideline_report({
        "guideline_finding_count": 1,
        "overall_severity": "moderate",
        "findings": [_guideline_finding()],
    })
    pipeline_result = {
        "findings_catalog": merge_optimization_findings_catalog(
            {},
            deprescribing_report=deprescribing_report,
            guideline_report=guideline_report,
        ),
        "deprescribing_report": deprescribing_report,
        "guideline_report": guideline_report,
        "deprescribing_finding_count": 1,
        "guideline_optimizer_finding_count": 1,
        "executive_summary": build_executive_summary(
            findings_catalog=merge_optimization_findings_catalog(
                {},
                deprescribing_report=deprescribing_report,
                guideline_report=guideline_report,
            ),
            deprescribing_report=deprescribing_report,
            guideline_report=guideline_report,
        ),
        "medication_safety_report": {"medications": []},
        "patient": {},
    }
    text = format_prescriber_report(pipeline_result, detail_level="full")
    assert "Deprescribing & Potentially Inappropriate Medications" in text
    assert "Guideline Optimization Findings" in text
    assert "zolpidem" in text
    assert "Beers" in text
    assert "SGLT2 inhibitor" in text


def test_format_immediate_action_for_optimization_findings():
    dep_entry = catalog_entries_from_deprescribing_report({
        "findings": [_deprescribing_finding()],
    })
    guide_entry = catalog_entries_from_guideline_report({
        "findings": [_guideline_finding()],
    })
    dep = next(iter(dep_entry.values()))
    guide = next(iter(guide_entry.values()))
    assert "deprescribe" in format_immediate_action("zolpidem", dep).lower()
    assert "Heart Failure" in format_immediate_action("lisinopril", guide)
