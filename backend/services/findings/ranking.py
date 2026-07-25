"""Global finding ranking for prioritized clinical output."""

from __future__ import annotations

from backend.models.finding import Finding, SEVERITY_RANK

CATEGORY_RANK = {
    "contraindication": 100,
    "pregnancy": 95,
    "lactation": 90,
    "allergy": 88,
    "interaction": 85,
    "renal_dose": 80,
    "pregnancy_dose": 79,
    "hepatic_dose": 78,
    "guideline_gap": 60,
    "guideline_optimization": 55,
    "deprescribing": 50,
    "geriatric_safety": 52,
}


def rank_findings(findings: list[Finding]) -> list[Finding]:
    return sorted(
        findings,
        key=lambda finding: (
            SEVERITY_RANK.get(finding.severity, 0),
            CATEGORY_RANK.get(finding.category, 0),
            finding.resolved_finding_id(),
        ),
        reverse=True,
    )
