"""Phase 1E parity comparison — legacy warfarin + NSAID interaction vs governed criterion."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding

INTERACTION_SLICE_CRITERION_ID = "crit_warfarin_nsaid_bleeding"
WARFARIN_TOKEN = "warfarin"
NSAID_TOKENS = {
    "ibuprofen",
    "naproxen",
    "ketorolac",
    "indomethacin",
    "diclofenac",
    "meloxicam",
    "celecoxib",
}


def _pair_tokens(finding: Finding) -> set[str]:
    tokens: set[str] = set()
    for name in finding.medications or []:
        tokens.add(str(name).lower())
    extra = finding.extra or {}
    for key in ("drug1", "drug2"):
        if extra.get(key):
            tokens.add(str(extra[key]).lower())
    if finding.medication:
        tokens.add(str(finding.medication).lower())
    if finding.display_name:
        tokens.add(str(finding.display_name).lower())
    return tokens


def _is_warfarin_nsaid_pair(tokens: set[str]) -> bool:
    blob = " ".join(tokens).lower()
    if WARFARIN_TOKEN not in blob:
        return False
    return any(token in blob for token in NSAID_TOKENS)


def _is_legacy_warfarin_nsaid_interaction(finding: Finding) -> bool:
    if finding.category != "interaction" and finding.engine not in {"interactions", "interaction"}:
        return False
    if finding.severity not in {"high", "moderate"}:
        return False
    return _is_warfarin_nsaid_pair(_pair_tokens(finding))


def _is_governed_warfarin_nsaid(finding: Finding) -> bool:
    criterion_id = (finding.extra or {}).get("structured_criterion_id") or finding.finding_id
    return criterion_id == INTERACTION_SLICE_CRITERION_ID


def compare_warfarin_nsaid_parity(
    *,
    legacy_findings: list[Finding],
    governed_findings: list[Finding],
) -> dict[str, Any]:
    """Compare legacy interaction findings with governed warfarin + NSAID slice output."""
    legacy_matches = [item for item in legacy_findings if _is_legacy_warfarin_nsaid_interaction(item)]
    governed_matches = [item for item in governed_findings if _is_governed_warfarin_nsaid(item)]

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
        "slice": "interaction_warfarin_nsaid",
        "criterion_id": INTERACTION_SLICE_CRITERION_ID,
        "legacy_fired": legacy_fired,
        "governed_fired": governed_fired,
        "parity": parity,
        "severity_match": severity_match,
        "legacy_finding_ids": [item.resolved_finding_id() for item in legacy_matches],
        "governed_finding_ids": [item.resolved_finding_id() for item in governed_matches],
        "gaps": gaps,
    }
