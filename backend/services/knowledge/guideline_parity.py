"""Phase 1F parity comparison — legacy hyperkalemia RAAS triple vs governed criterion."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding

GUIDELINE_SLICE_CRITERION_ID = "crit_guideline_hyperkalemia_raas_triple"
HYPERKALEMIA_SOURCE_CRITERION_ID = "crit_src_hyperkalemia_raas_triple"
LEGACY_RULE_ID = "hyperkalemia_raas_triple"


def _is_legacy_hyperkalemia_raas_triple(finding: Finding) -> bool:
    rule_id = finding.rule_id or (finding.extra or {}).get("rule_id")
    return str(rule_id or "") == LEGACY_RULE_ID


def _is_governed_hyperkalemia_raas_triple(finding: Finding) -> bool:
    criterion_id = str(
        (finding.extra or {}).get("structured_criterion_id") or finding.finding_id or ""
    )
    if criterion_id == GUIDELINE_SLICE_CRITERION_ID:
        return True
    return criterion_id == HYPERKALEMIA_SOURCE_CRITERION_ID


def compare_hyperkalemia_raas_triple_parity(
    *,
    legacy_findings: list[Finding],
    governed_findings: list[Finding],
) -> dict[str, Any]:
    """Compare legacy guideline optimizer output with governed hyperkalemia slice."""
    legacy_matches = [item for item in legacy_findings if _is_legacy_hyperkalemia_raas_triple(item)]
    governed_matches = [
        item for item in governed_findings if _is_governed_hyperkalemia_raas_triple(item)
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
        "slice": "guideline_hyperkalemia_raas_triple",
        "criterion_id": GUIDELINE_SLICE_CRITERION_ID,
        "legacy_rule_id": LEGACY_RULE_ID,
        "legacy_fired": legacy_fired,
        "governed_fired": governed_fired,
        "parity": parity,
        "severity_match": severity_match,
        "legacy_finding_ids": [item.resolved_finding_id() for item in legacy_matches],
        "governed_finding_ids": [item.resolved_finding_id() for item in governed_matches],
        "gaps": gaps,
    }


AF_ANTICOAGULATION_GAP_CRITERION_ID = "crit_guideline_af_anticoagulation_gap"
AF_ANTICOAGULATION_GAP_SOURCE_CRITERION_ID = (
    "crit_src_4_2_1_oral_anticoagulation_for_stroke_prevention_acc_aha_af_2023_acca9055"
)
AF_ANTICOAGULATION_GAP_RULE_ID = "af_anticoagulation_gap"


def _is_legacy_af_anticoagulation_gap(finding: Finding) -> bool:
    rule_id = finding.rule_id or (finding.extra or {}).get("rule_id")
    return str(rule_id or "") == AF_ANTICOAGULATION_GAP_RULE_ID


def _is_governed_af_anticoagulation_gap(finding: Finding) -> bool:
    criterion_id = str(
        (finding.extra or {}).get("structured_criterion_id") or finding.finding_id or ""
    )
    if criterion_id == AF_ANTICOAGULATION_GAP_CRITERION_ID:
        return True
    if criterion_id == AF_ANTICOAGULATION_GAP_SOURCE_CRITERION_ID:
        return True
    return criterion_id.startswith(
        "crit_src_4_2_1_oral_anticoagulation_for_stroke_prevention_acc_aha_af_2023_"
    )


def is_governed_finding_for_rule(finding: Finding, *, rule_id: str, criterion_id: str | None) -> bool:
    extra = finding.extra or {}
    structured_id = str(extra.get("structured_criterion_id") or finding.finding_id or "")
    if criterion_id and structured_id == criterion_id:
        return True
    if extra.get("matched_condition") == rule_id:
        return True
    if extra.get("catalogSourceId") == rule_id:
        return True
    if finding.rule_id == rule_id:
        return True
    if rule_id == AF_ANTICOAGULATION_GAP_RULE_ID and _is_governed_af_anticoagulation_gap(finding):
        return True
    if rule_id == LEGACY_RULE_ID and _is_governed_hyperkalemia_raas_triple(finding):
        return True
    return False


def compare_registry_rule_parity(
    *,
    rule_id: str,
    criterion_id: str | None,
    legacy_findings: list[Finding],
    governed_findings: list[Finding],
) -> dict[str, Any]:
    """Compare catalog optimizer output with governed criterion output for one rule."""
    if rule_id == AF_ANTICOAGULATION_GAP_RULE_ID:
        return compare_af_anticoagulation_gap_parity(
            legacy_findings=legacy_findings,
            governed_findings=governed_findings,
        )
    if rule_id == LEGACY_RULE_ID:
        return compare_hyperkalemia_raas_triple_parity(
            legacy_findings=legacy_findings,
            governed_findings=governed_findings,
        )

    legacy_matches = [
        item
        for item in legacy_findings
        if str(item.rule_id or (item.extra or {}).get("rule_id") or "") == rule_id
    ]
    governed_matches = [
        item
        for item in governed_findings
        if is_governed_finding_for_rule(item, rule_id=rule_id, criterion_id=criterion_id)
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
        "slice": rule_id,
        "criterion_id": criterion_id,
        "legacy_rule_id": rule_id,
        "legacy_fired": legacy_fired,
        "governed_fired": governed_fired,
        "parity": parity,
        "severity_match": severity_match,
        "legacy_finding_ids": [item.resolved_finding_id() for item in legacy_matches],
        "governed_finding_ids": [item.resolved_finding_id() for item in governed_matches],
        "gaps": gaps,
    }


def compare_af_anticoagulation_gap_parity(
    *,
    legacy_findings: list[Finding],
    governed_findings: list[Finding],
) -> dict[str, Any]:
    """Compare legacy AF anticoagulation gap output with governed criterion."""
    legacy_matches = [item for item in legacy_findings if _is_legacy_af_anticoagulation_gap(item)]
    governed_matches = [
        item for item in governed_findings if _is_governed_af_anticoagulation_gap(item)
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
        "slice": "guideline_af_anticoagulation_gap",
        "criterion_id": AF_ANTICOAGULATION_GAP_CRITERION_ID,
        "source_criterion_id": AF_ANTICOAGULATION_GAP_SOURCE_CRITERION_ID,
        "legacy_rule_id": AF_ANTICOAGULATION_GAP_RULE_ID,
        "legacy_fired": legacy_fired,
        "governed_fired": governed_fired,
        "parity": parity,
        "severity_match": severity_match,
        "legacy_finding_ids": [item.resolved_finding_id() for item in legacy_matches],
        "governed_finding_ids": [item.resolved_finding_id() for item in governed_matches],
        "gaps": gaps,
    }
