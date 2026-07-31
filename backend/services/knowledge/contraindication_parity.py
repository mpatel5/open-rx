"""Phase 1E parity comparison — legacy ACE inhibitor pregnancy vs governed criterion."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding

CONTRAINDICATION_SLICE_CRITERION_ID = "crit_ace_inhibitor_pregnancy"
ACE_TOKENS = {
    "lisinopril",
    "enalapril",
    "ramipril",
    "benazepril",
    "captopril",
    "fosinopril",
    "quinapril",
    "trandolapril",
    "perindopril",
    "moexipril",
}


def _normalized_medication(finding: Finding) -> str:
    return str(finding.medication or finding.display_name or "").lower()


def _is_legacy_ace_pregnancy_contraindication(finding: Finding) -> bool:
    if finding.category not in {"contraindication", "pregnancy"}:
        if finding.engine not in {"contraindications", "contraindication"}:
            return False
    if not any(token in _normalized_medication(finding) for token in ACE_TOKENS):
        return False
    matched = str((finding.extra or {}).get("matched_condition") or "").lower()
    rationale = str(finding.rationale or "").lower()
    recommendation = str(finding.recommendation or "").lower()
    if matched == "pregnancy" or "pregnancy" in matched:
        return True
    return "pregnancy" in rationale or "pregnancy" in recommendation


def _is_governed_ace_pregnancy(finding: Finding) -> bool:
    criterion_id = (finding.extra or {}).get("structured_criterion_id") or finding.finding_id
    return criterion_id == CONTRAINDICATION_SLICE_CRITERION_ID


def compare_ace_pregnancy_parity(
    *,
    legacy_findings: list[Finding],
    governed_findings: list[Finding],
) -> dict[str, Any]:
    """Compare legacy contraindication findings with governed ACE + pregnancy slice output."""
    legacy_matches = [item for item in legacy_findings if _is_legacy_ace_pregnancy_contraindication(item)]
    governed_matches = [item for item in governed_findings if _is_governed_ace_pregnancy(item)]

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
        "slice": "contraindication_ace_pregnancy",
        "criterion_id": CONTRAINDICATION_SLICE_CRITERION_ID,
        "legacy_fired": legacy_fired,
        "governed_fired": governed_fired,
        "parity": parity,
        "severity_match": severity_match,
        "legacy_finding_ids": [item.resolved_finding_id() for item in legacy_matches],
        "governed_finding_ids": [item.resolved_finding_id() for item in governed_matches],
        "gaps": gaps,
    }


THIAZIDE_ANURIA_CRITERION_ID = "crit_thiazide_anuria"
THIAZIDE_TOKENS = {
    "hydrochlorothiazide",
    "chlorthalidone",
    "metolazone",
    "indapamide",
    "hctz",
}


def _is_legacy_thiazide_anuria_contraindication(finding: Finding) -> bool:
    if finding.category not in {"contraindication", "pregnancy"}:
        if finding.engine not in {"contraindications", "contraindication"}:
            return False
    if not any(token in _normalized_medication(finding) for token in THIAZIDE_TOKENS):
        return False
    matched = str((finding.extra or {}).get("matched_condition") or "").lower()
    rationale = str(finding.rationale or "").lower()
    recommendation = str(finding.recommendation or "").lower()
    if matched == "anuria" or "anuria" in matched:
        return True
    return "anuria" in rationale or "anuria" in recommendation


def _is_governed_thiazide_anuria(finding: Finding) -> bool:
    criterion_id = (finding.extra or {}).get("structured_criterion_id") or finding.finding_id
    return criterion_id == THIAZIDE_ANURIA_CRITERION_ID


def compare_thiazide_anuria_parity(
    *,
    legacy_findings: list[Finding],
    governed_findings: list[Finding],
) -> dict[str, Any]:
    """Compare legacy contraindication findings with governed thiazide + anuria slice output."""
    legacy_matches = [item for item in legacy_findings if _is_legacy_thiazide_anuria_contraindication(item)]
    governed_matches = [item for item in governed_findings if _is_governed_thiazide_anuria(item)]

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
        "slice": "contraindication_thiazide_anuria",
        "criterion_id": THIAZIDE_ANURIA_CRITERION_ID,
        "legacy_fired": legacy_fired,
        "governed_fired": governed_fired,
        "parity": parity,
        "severity_match": severity_match,
        "legacy_finding_ids": [item.resolved_finding_id() for item in legacy_matches],
        "governed_finding_ids": [item.resolved_finding_id() for item in governed_matches],
        "gaps": gaps,
    }
