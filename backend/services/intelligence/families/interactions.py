"""Interaction finding family — sole producer for all drug-drug interaction findings.

Architecture (three layers — do not collapse):

1. **Knowledge** — DailyMed/openFDA label interaction statements (``detect_interactions``)
2. **Matching** — generic ingredient-pair matcher (no drug-specific branches)
3. **Clinical interpretation** — severity, ranking, presentation via Policy Engine downstream

Match/Compare workflow slices must not assign interaction severity; this family owns
production interaction findings.
"""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding
from backend.models.finding_explanation import FindingExplanation
from backend.services.findings.adapters import adapt_interaction_report
from backend.services.clinical.interaction_detection import detect_interactions

EMPTY_INTERACTION_REPORT: dict[str, Any] = {
    "interaction_count": 0,
    "interactions": [],
    "severity": "none",
}

GOVERNED_INTERACTION_CRITERION_IDS = frozenset({
    "crit_warfarin_nsaid_bleeding",
})

NSAID_INGREDIENTS = frozenset({
    "ibuprofen",
    "naproxen",
    "ketorolac",
    "diclofenac",
    "indomethacin",
    "meloxicam",
    "celecoxib",
    "aspirin",
})


def _interaction_criterion_id(ingredients: list[str] | None) -> str | None:
    normalized = {str(item).strip().lower() for item in (ingredients or []) if item}
    if "warfarin" in normalized and normalized.intersection(NSAID_INGREDIENTS):
        return "crit_warfarin_nsaid_bleeding"
    return None


def is_interaction_family_finding(finding: Finding) -> bool:
    if finding.finding_id in GOVERNED_INTERACTION_CRITERION_IDS:
        return True
    criterion_id = (finding.extra or {}).get("structured_criterion_id")
    if criterion_id in GOVERNED_INTERACTION_CRITERION_IDS:
        return True
    if finding.category == "interaction":
        return True
    if finding.engine in {"interactions", "interaction"}:
        return True
    return False


def evaluate_interaction_findings(
    *,
    medications: list[dict[str, Any]],
) -> tuple[list[Finding], dict[str, Any]]:
    """
    Produce all interaction findings through Clinical Intelligence.

    This is the only authorized runtime producer for interaction findings.
    """
    report = detect_interactions(medications)
    entries = report.get("interactions") or []
    findings = adapt_interaction_report(report)
    enriched: list[Finding] = []
    for entry, finding in zip(entries, findings):
        extra = dict(finding.extra or {})
        ingredients = entry.get("ingredients") or []
        criterion_id = _interaction_criterion_id(ingredients)
        if criterion_id:
            finding.finding_id = criterion_id
            extra["structured_criterion_id"] = criterion_id
        explanation = FindingExplanation(
            why=finding.rationale or finding.recommendation,
            reasoning_steps=(
                "Normalize medications to ingredients",
                "Resolve Knowledge (DailyMed interaction sections)",
                "Match ingredient pairs (bidirectional label scan)",
                "Compare evidence and clinical significance",
            ),
        )
        extra.update(explanation.to_extra())
        extra["finding_family"] = "interaction"
        extra["producer"] = "clinical_intelligence"
        extra.setdefault("drug1", entry.get("drug1"))
        extra.setdefault("drug2", entry.get("drug2"))
        extra.setdefault("ingredients", ingredients)
        finding.extra = extra
        finding.engine = "clinical_intelligence"
        enriched.append(finding)
    return enriched, report


def evaluate_interaction_report(
    *,
    medications: list[dict[str, Any]],
) -> dict[str, Any]:
    """Return interaction_report dict — convenience for non-finding consumers."""
    _, report = evaluate_interaction_findings(medications=medications)
    return report
