"""Tests for ranked finding presentation pipeline."""

from backend.models.finding import Evidence, Finding
from backend.services.findings.presentation import (
    format_ranked_detailed_sections,
    immediate_action_refs,
    issue_counts_from_findings,
    ranked_finding_refs,
    ranked_priority_lines,
    severity_tier,
)
from backend.services.findings.ranking import rank_findings
from backend.services.reports.executive_summary import build_executive_summary
from backend.services.reports.formatter import format_medication_safety_summary


def _finding(
    *,
    category: str,
    severity: str,
    medication: str,
    finding_id: str,
    headline: str = "Safety concern",
) -> Finding:
    return Finding(
        finding_id=finding_id,
        category=category,
        severity=severity,
        recommendation=f"Review {medication}.",
        rationale=f"Clinical concern for {medication}.",
        evidence=[
            Evidence(
                source="DailyMed",
                source_type="label",
                reference_url="https://dailymed.nlm.nih.gov/",
                citation="See prescribing information.",
                confidence="moderate",
            ),
        ],
        confidence="moderate",
        medication=medication,
        headline=headline,
    )


def _catalog_entry(finding: Finding) -> dict:
    entry = finding.to_catalog_entry()
    entry["display_name"] = finding.medication
    return entry


def test_ranked_refs_preserve_rank_order():
    findings = rank_findings([
        _finding(
            category="contraindication",
            severity="high",
            medication="lisinopril",
            finding_id="contra_lisinopril_pregnancy",
            headline="Contraindicated",
        ),
        _finding(
            category="renal_dose",
            severity="moderate",
            medication="metformin",
            finding_id="renal_metformin_egfr_30",
            headline="Renal dose adjustment",
        ),
    ])
    refs = ranked_finding_refs(findings)
    assert refs == [finding.resolved_finding_id() for finding in findings]


def test_immediate_action_refs_include_high_and_moderate_in_rank_order():
    findings = rank_findings([
        _finding(
            category="contraindication",
            severity="high",
            medication="lisinopril",
            finding_id="contra_lisinopril_pregnancy",
            headline="Contraindicated",
        ),
        _finding(
            category="deprescribing",
            severity="low",
            medication="zolpidem",
            finding_id="deprescribing_zolpidem",
            headline="Deprescribing candidate",
        ),
        _finding(
            category="renal_dose",
            severity="moderate",
            medication="metformin",
            finding_id="renal_metformin_egfr_30",
            headline="Renal dose adjustment",
        ),
    ])
    refs = immediate_action_refs(findings)
    assert refs == [
        findings[0].resolved_finding_id(),
        findings[1].resolved_finding_id(),
    ]


def test_issue_counts_from_findings():
    findings = [
        _finding(
            category="interaction",
            severity="moderate",
            medication="warfarin",
            finding_id="interaction_warfarin_aspirin",
        ),
        _finding(
            category="allergy",
            severity="high",
            medication="penicillin",
            finding_id="allergy_penicillin",
        ),
    ]
    counts = issue_counts_from_findings(findings)
    assert counts["interactions"] == 1
    assert counts["allergy_conflicts"] == 1


def test_issue_counts_split_allergy_conflicts_and_cautions():
    conflict = _finding(
        category="allergy",
        severity="high",
        medication="sulfamethoxazole",
        finding_id="allergy_sulfa",
    )
    caution = _finding(
        category="allergy",
        severity="moderate",
        medication="furosemide",
        finding_id="caution_furosemide",
    )
    caution.extra["allergy_caution"] = True
    counts = issue_counts_from_findings([conflict, caution])
    assert counts["allergy_conflicts"] == 1
    assert counts["allergy_cautions"] == 1


def test_severity_tier_labels():
    assert severity_tier(_finding(
        category="contraindication",
        severity="high",
        medication="lisinopril",
        finding_id="contra_lisinopril",
        headline="Contraindicated",
    )) == "CRITICAL"
    assert severity_tier(_finding(
        category="renal_dose",
        severity="moderate",
        medication="metformin",
        finding_id="renal_metformin",
    )) == "MEDIUM"


def test_build_executive_summary_uses_ranked_pipeline():
    findings = rank_findings([
        _finding(
            category="contraindication",
            severity="high",
            medication="lisinopril",
            finding_id="contra_lisinopril_pregnancy",
            headline="Contraindicated",
        ),
        _finding(
            category="renal_dose",
            severity="moderate",
            medication="metformin",
            finding_id="renal_metformin_egfr_30",
            headline="Renal dose adjustment",
        ),
    ])
    catalog = {
        finding.resolved_finding_id(): _catalog_entry(finding)
        for finding in findings
    }
    summary = build_executive_summary(
        findings_catalog=catalog,
        ranked_findings=findings,
    )
    assert summary["ranked_finding_refs"] == ranked_finding_refs(findings)
    assert summary["immediate_action_refs"] == immediate_action_refs(findings)
    assert summary["ranked_priority_lines"]
    assert summary["issue_counts"]["contraindications"] == 1
    assert summary["issue_counts"]["dose_adjustments"] == 1


def test_format_medication_safety_summary_uses_ranked_sections():
    findings = rank_findings([
        _finding(
            category="pregnancy",
            severity="high",
            medication="lisinopril",
            finding_id="pregnancy_lisinopril",
            headline="Pregnancy safety",
        ),
    ])
    catalog = {
        finding.resolved_finding_id(): _catalog_entry(finding)
        for finding in findings
    }
    executive_summary = build_executive_summary(
        findings_catalog=catalog,
        ranked_findings=findings,
    )
    text = format_medication_safety_summary({
        "findings_catalog": catalog,
        "executive_summary": executive_summary,
        "ranked_findings": findings,
        "medication_safety_report": {
            "title": "Medication Safety Summary",
            "medications": [{
                "display_name": "lisinopril",
                "medication": "lisinopril",
                "findings": [{
                    "finding_type": "pregnancy",
                    "headline": "Pregnancy safety",
                    "clinical_reason": "Pregnancy",
                    "recommendation": "Avoid ACE inhibitors in pregnancy.",
                    "severity": "high",
                    "priority": "high",
                    "issue_id": findings[0].resolved_finding_id(),
                    "evidence": [{"source": "FDA label", "type": "pregnancy"}],
                    "evidence_sources": ["FDA label"],
                }],
            }],
        },
    })
    assert "Executive Summary" in text
    assert "lisinopril" in text.lower()
