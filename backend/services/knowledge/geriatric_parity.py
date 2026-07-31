"""Parity comparison — legacy geriatric safety catalog vs governed criteria."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding

LONG_ACTING_BENZODIAZEPINE_CRITERION_ID = (
    "crit_geriatric_geriatric_beers_long_acting_benzodiazepine"
)
LONG_ACTING_BENZODIAZEPINE_RULE_ID = "geriatric_beers_long_acting_benzodiazepine"


def _is_legacy_long_acting_benzodiazepine(finding: Finding) -> bool:
    rule_id = finding.rule_id or (finding.extra or {}).get("rule_id")
    return str(rule_id or "") == LONG_ACTING_BENZODIAZEPINE_RULE_ID


def _is_governed_long_acting_benzodiazepine(finding: Finding) -> bool:
    criterion_id = (finding.extra or {}).get("structured_criterion_id") or finding.finding_id
    return criterion_id == LONG_ACTING_BENZODIAZEPINE_CRITERION_ID


def compare_long_acting_benzodiazepine_parity(
    *,
    legacy_findings: list[Finding],
    governed_findings: list[Finding],
) -> dict[str, Any]:
    """Compare legacy long-acting benzodiazepine geriatric rule with governed criterion."""
    legacy_matches = [item for item in legacy_findings if _is_legacy_long_acting_benzodiazepine(item)]
    governed_matches = [
        item for item in governed_findings if _is_governed_long_acting_benzodiazepine(item)
    ]

    legacy_fired = bool(legacy_matches)
    governed_fired = bool(governed_matches)
    parity = legacy_fired == governed_fired

    severity_match = None
    if legacy_fired and governed_fired:
        severity_match = legacy_matches[0].severity == governed_matches[0].severity

    gaps: list[str] = []
    if legacy_fired and not governed_fired:
        gaps.append("legacy_fired_without_governed_match")
    if governed_fired and not legacy_fired:
        gaps.append("governed_fired_without_legacy_match")
    if legacy_fired and governed_fired and severity_match is False:
        gaps.append("severity_mismatch")

    return {
        "slice": "geriatric_long_acting_benzodiazepine",
        "criterion_id": LONG_ACTING_BENZODIAZEPINE_CRITERION_ID,
        "legacy_rule_id": LONG_ACTING_BENZODIAZEPINE_RULE_ID,
        "legacy_fired": legacy_fired,
        "governed_fired": governed_fired,
        "parity": parity,
        "severity_match": severity_match,
        "legacy_finding_ids": [item.resolved_finding_id() for item in legacy_matches],
        "governed_finding_ids": [item.resolved_finding_id() for item in governed_matches],
        "gaps": gaps,
    }
