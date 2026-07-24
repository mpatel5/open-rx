"""Parity comparison — legacy clinical dose overrides vs governed criteria."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding

ZOLPIDEM_GERIATRIC_MAX_CRITERION_ID = "crit_dose_override_zolpidem_geriatric_max"
ZOLPIDEM_GERIATRIC_MAX_RULE_ID = "zolpidem_geriatric_max"


def _is_governed_zolpidem_geriatric_max(finding: Finding) -> bool:
    criterion_id = (finding.extra or {}).get("structured_criterion_id") or finding.finding_id
    return criterion_id == ZOLPIDEM_GERIATRIC_MAX_CRITERION_ID


def compare_zolpidem_geriatric_max_parity(
    *,
    legacy_adjustments: list[dict],
    governed_findings: list[Finding],
) -> dict[str, Any]:
    """Compare legacy zolpidem geriatric max dose override with governed criterion."""
    legacy_matches = [
        item for item in legacy_adjustments if item.get("rule_id") == ZOLPIDEM_GERIATRIC_MAX_RULE_ID
    ]
    governed_matches = [item for item in governed_findings if _is_governed_zolpidem_geriatric_max(item)]

    legacy_fired = bool(legacy_matches)
    governed_fired = bool(governed_matches)
    parity = legacy_fired == governed_fired

    severity_match = None
    if legacy_fired and governed_fired:
        severity_match = legacy_matches[0].get("severity") == governed_matches[0].severity

    gaps: list[str] = []
    if legacy_fired and not governed_fired:
        gaps.append("legacy_fired_without_governed_match")
    if governed_fired and not legacy_fired:
        gaps.append("governed_fired_without_legacy_match")
    if legacy_fired and governed_fired and severity_match is False:
        gaps.append("severity_mismatch")

    return {
        "slice": "dose_override_zolpidem_geriatric_max",
        "criterion_id": ZOLPIDEM_GERIATRIC_MAX_CRITERION_ID,
        "legacy_rule_id": ZOLPIDEM_GERIATRIC_MAX_RULE_ID,
        "legacy_fired": legacy_fired,
        "governed_fired": governed_fired,
        "parity": parity,
        "severity_match": severity_match,
        "legacy_finding_ids": [str(item.get("rule_id")) for item in legacy_matches],
        "governed_finding_ids": [item.resolved_finding_id() for item in governed_matches],
        "gaps": gaps,
    }
