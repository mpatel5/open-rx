"""
OpenRx Module: Executive Summary

HARDCODED
----------
• format_immediate_action() phrasing templates
• Issue-count labels and pill-burden display shape

DYNAMIC
-------
• Resolves finding_refs from findings_catalog at render time

NOT ENABLED
-----------
• Guideline optimization block (status: not_enabled — society bundles not loaded)
"""

from __future__ import annotations

from backend.services.reports.finding_catalog import high_priority_finding_refs
from backend.services.reports.safety_issues import build_medication_safety_report

PRIORITY_RANK = {"none": 0, "low": 1, "moderate": 2, "high": 3, "needs_review": 1}


def format_immediate_action(display_name: str, finding: dict) -> str:
    headline = finding.get("headline") or "Safety concern"
    reason = (finding.get("clinical_reason") or finding.get("reason") or "").strip()
    finding_type = finding.get("finding_type") or ""

    med = display_name
    reason_lower = reason.lower()

    if finding_type == "allergy_conflict":
        if reason:
            return f"Review {med} due to {reason_lower}"
        return f"Review {med} (allergy conflict)"

    if headline == "Contraindicated":
        if "pregnancy" in reason_lower:
            return f"Avoid {med} in pregnancy"
        if reason:
            return f"Avoid {med} ({reason})"
        return f"Avoid {med}"

    if finding_type == "renal_impairment" or headline == "Renal dose adjustment":
        if reason:
            return f"Adjust or avoid {med} ({reason})"
        return f"Review renal dosing for {med}"

    if finding_type == "interaction":
        partner = reason.replace("Interacts with ", "").strip() if reason else "another medication"
        if finding.get("pair_label"):
            return f"Review {finding['pair_label']} interaction"
        return f"Review {med} interaction with {partner}"

    if reason:
        return f"{headline}: {med} ({reason})"
    return f"{headline}: {med}"


def build_executive_summary(
    *,
    medication_safety_report: dict | None = None,
    findings_catalog: dict | None = None,
    contraindication_report: dict | None = None,
    dose_adjustment_report: dict | None = None,
    allergy_report: dict | None = None,
    interaction_report: dict | None = None,
    optimization_report: dict | None = None,
    pill_burden_report: dict | None = None,
    medications: list[dict] | None = None,
) -> dict:
    catalog = findings_catalog or {}
    if not catalog and medication_safety_report:
        from backend.services.reports.finding_catalog import build_findings_catalog

        catalog = build_findings_catalog(medication_safety_report)

    if not catalog:
        med_report = build_medication_safety_report(
            contraindication_report,
            dose_adjustment_report,
            allergy_report,
            interaction_report,
            medications=medications,
        )
        from backend.services.reports.finding_catalog import build_findings_catalog

        catalog = build_findings_catalog(med_report)

    optimization = optimization_report or {}
    pill_burden = pill_burden_report or {}
    safety = optimization.get("medication_safety") or {}
    safety_details = optimization.get("safety_details") or {}

    score = optimization.get("overall_score")
    score_display = optimization.get("overall_score_display")
    if score is not None and not score_display:
        score_display = f"{score:g} / 100"

    immediate_action_refs = high_priority_finding_refs(catalog)

    schedule = pill_burden.get("daily_schedule") or {}
    pill_total = pill_burden.get("tablets_per_day")
    if pill_total is None:
        pill_total = pill_burden.get("current_daily_pill_estimate")

    overall_risk = (safety.get("risk_level") or "UNKNOWN").replace(" RISK", "")

    return {
        "title": "Executive Summary",
        "optimization_score_title": optimization.get(
            "score_title", "Medication Optimization Score",
        ),
        "optimization_score": score,
        "optimization_score_display": score_display,
        "score_category": optimization.get("score_category"),
        "overall_risk": overall_risk,
        "overall_risk_label": safety.get("risk_level"),
        "immediate_action_refs": immediate_action_refs,
        "issue_counts": {
            "interactions": safety_details.get("interaction_count", 0),
            "contraindications": safety_details.get("contraindication_count", 0),
            "allergy_conflicts": safety_details.get("allergy_conflicts", 0),
            "dose_adjustments": safety_details.get("renal_dosing_issues", 0),
        },
        "guideline_optimization": {
            "status": "not_enabled",
            "message": (
                "Society guideline bundles (ADA, ACC/AHA, KDIGO, GOLD, GINA, IDSA, "
                "AHA HF, atrial fibrillation) are not loaded in this build."
            ),
            "planned_capabilities": [
                "Compare current regimen to guideline-directed therapy",
                "Identify missing drug classes (e.g. SGLT2 inhibitor in diabetes + CKD)",
                "Surface heart failure GDMT gaps (ACE/ARB, beta blocker, MRA, SGLT2i)",
            ],
            "example_finding_ref": "GUIDELINE_GAP_EXAMPLE",
        },
        "pill_burden": {
            "tablets_per_day": pill_total,
            "display": (
                f"{int(pill_total)} tablets/day"
                if pill_total is not None
                else None
            ),
            "daily_schedule": schedule,
        },
        "coverage_note": (
            "Executive summary stores finding_refs only. "
            "Resolve actions from findings_catalog."
        ),
    }
