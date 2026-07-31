"""Safety screen candidates by reusing Clinical Intelligence Match/Compare."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding
from backend.services.intelligence.stages.match import match_workflows
from backend.services.intelligence.stages.compare import compare_workflows


def _hypothetical_regimen(
    medications: list[dict[str, Any]],
    *,
    trigger_finding: Finding,
    candidate_name: str,
) -> list[dict[str, Any]]:
    trigger_names = set()
    if trigger_finding.medication:
        trigger_names.add(str(trigger_finding.medication).lower())
    for med_name in trigger_finding.medications or []:
        trigger_names.add(str(med_name).lower())

    remaining = []
    for med in medications:
        generic = str(med.get("generic_name") or "").lower()
        if generic and generic in trigger_names:
            continue
        remaining.append(med)
    remaining.append(
        {
            "status": "found",
            "generic_name": candidate_name,
            "raw_name": candidate_name.title(),
            "related": {"IN": [candidate_name]},
        }
    )
    return remaining


def safety_screen_candidates(
    trigger_finding: Finding,
    candidates: list[dict[str, Any]],
    *,
    patient: dict[str, Any],
    medications: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    screened: list[dict[str, Any]] = []
    for candidate in candidates:
        hypothetical_regimen = _hypothetical_regimen(
            medications,
            trigger_finding=trigger_finding,
            candidate_name=str(candidate.get("normalized_name") or candidate.get("name") or ""),
        )
        match_result = match_workflows(
            patient=patient,
            medications=hypothetical_regimen,
            knowledge_bundles=[],
        )
        findings = compare_workflows(match_result)
        blocked = any(
            finding.severity in {"high", "critical", "major"}
            and finding.finding_id != trigger_finding.finding_id
            for finding in findings
        )
        screened.append({**candidate, "safety_passed": not blocked})
    return [candidate for candidate in screened if candidate.get("safety_passed")]
