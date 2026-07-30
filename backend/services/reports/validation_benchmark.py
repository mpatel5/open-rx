"""Scaffold for prospective clinical validation — no fabricated agreement rates."""

from __future__ import annotations


def build_validation_benchmark_spec() -> dict:
    """Specification for OpenRx Recommendation Agreement study (not yet measured)."""
    return {
        "title": "OpenRx Recommendation Agreement",
        "status": "not_yet_measured",
        "summary": (
            "Prospective validation comparing OpenRx recommendations to independent "
            "pharmacist and physician review across diverse polypharmacy cases."
        ),
        "planned_metrics": [
            {
                "id": "pharmacist_agreement",
                "label": "Clinical pharmacist agreement",
                "description": "Percent agreement with board-certified pharmacist recommendations",
            },
            {
                "id": "physician_agreement",
                "label": "Primary care physician agreement",
                "description": "Percent agreement with treating physician recommendations",
            },
            {
                "id": "guideline_agreement",
                "label": "Guideline agreement",
                "description": "Alignment with society guideline-directed therapy",
            },
            {
                "id": "false_positive_rate",
                "label": "Clinically significant false positives",
                "description": "Recommendations flagged as inappropriate on independent review",
            },
            {
                "id": "review_time_saved",
                "label": "Average review time saved",
                "description": "Minutes saved per case vs manual medication review",
            },
        ],
        "study_design": {
            "target_cases": 100,
            "case_types": ["polypharmacy", "CKD", "anticoagulation", "geriatric", "multimorbidity"],
            "gold_standard": "Independent pharmacist + physician blinded review",
        },
    }


def format_validation_benchmark_text(spec: dict | None) -> list[str]:
    report = spec or build_validation_benchmark_spec()
    if report.get("status") == "measured":
        return []

    lines = [
        report.get("title", "OpenRx Recommendation Agreement"),
        "=" * len(report.get("title", "OpenRx Recommendation Agreement")),
        "",
        f"Status: {report.get('status', 'not_yet_measured').replace('_', ' ').title()}",
        "",
        report.get("summary") or "",
        "",
        "Planned validation metrics (values pending prospective study):",
    ]
    for metric in report.get("planned_metrics") or []:
        lines.append(f"  • {metric.get('label')}: pending")
        if metric.get("description"):
            lines.append(f"    {metric['description']}")
    design = report.get("study_design") or {}
    if design:
        lines.append("")
        lines.append(
            f"Study design: {design.get('target_cases', 'N')} cases; "
            f"gold standard = {design.get('gold_standard', 'independent review')}"
        )
    lines.append("")
    return lines
