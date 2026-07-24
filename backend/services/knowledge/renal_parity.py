"""Phase 1D parity comparison — legacy renal metformin path vs governed criterion."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding

RENAL_SLICE_CRITERION_ID = "crit_metformin_egfr30"
METFORMIN_TOKEN = "metformin"
RENAL_LEGACY_ENGINES = {"renal_dosing", "label_engine"}
RENAL_LEGACY_CATEGORIES = {"renal_dose", "renal_impairment", "contraindication"}


def _normalized_medication(finding: Finding) -> str:
    return str(finding.medication or finding.display_name or "").lower()


def _is_legacy_metformin_renal_contraindication(finding: Finding) -> bool:
    if METFORMIN_TOKEN not in _normalized_medication(finding):
        return False
    if finding.engine not in RENAL_LEGACY_ENGINES and finding.category not in RENAL_LEGACY_CATEGORIES:
        return False
    action = str((finding.extra or {}).get("action") or "").lower()
    recommendation = str(finding.recommendation or "").lower()
    if finding.severity == "high" and action in {"contraindicated", "avoid"}:
        return True
    if "contraindicated" in recommendation or "below 30" in recommendation:
        return True
    if "avoid" in recommendation and "egfr" in recommendation:
        return True
    return finding.severity == "high" and finding.category == "renal_dose"


def _is_governed_metformin_renal(finding: Finding) -> bool:
    criterion_id = (finding.extra or {}).get("structured_criterion_id") or finding.finding_id
    return criterion_id == RENAL_SLICE_CRITERION_ID


def compare_renal_metformin_parity(
    *,
    legacy_findings: list[Finding],
    governed_findings: list[Finding],
    patient: dict | None = None,
) -> dict[str, Any]:
    """
    Compare legacy renal metformin contraindication findings with governed slice output.

    Returns a report suitable for parallel-mode validation dashboards.
    """
    patient = patient or {}
    egfr = (patient.get("labs") or {}).get("egfr")

    legacy_matches = [item for item in legacy_findings if _is_legacy_metformin_renal_contraindication(item)]
    governed_matches = [item for item in governed_findings if _is_governed_metformin_renal(item)]

    legacy_fired = bool(legacy_matches)
    governed_fired = bool(governed_matches)
    parity = legacy_fired == governed_fired

    severity_match = None
    if legacy_fired and governed_fired:
        severity_match = legacy_matches[0].severity == governed_matches[0].severity
        parity = parity and bool(severity_match)

    gaps: list[str] = []
    if legacy_fired and not governed_fired:
        gaps.append("legacy_fired_without_governed_match")
    if governed_fired and not legacy_fired:
        gaps.append("governed_fired_without_legacy_match")
    if legacy_fired and governed_fired and severity_match is False:
        gaps.append("severity_mismatch")

    return {
        "slice": "renal_metformin_egfr30",
        "criterion_id": RENAL_SLICE_CRITERION_ID,
        "egfr": egfr,
        "legacy_fired": legacy_fired,
        "governed_fired": governed_fired,
        "parity": parity,
        "severity_match": severity_match,
        "legacy_finding_ids": [item.resolved_finding_id() for item in legacy_matches],
        "governed_finding_ids": [item.resolved_finding_id() for item in governed_matches],
        "gaps": gaps,
    }
