"""Match stage — determine which knowledge/criteria apply to the patient."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from backend.models.knowledge_record import KnowledgeBundle
from backend.models.structured_criterion import StructuredCriterion
from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.snapshot import KnowledgeSnapshot, active_knowledge_snapshot


GENERIC_WORKFLOW_CRITERION_IDS = frozenset({
    "crit_ace_inhibitor_pregnancy",
    "crit_warfarin_nsaid_bleeding",
})


@dataclass
class MatchedCriterion:
    criterion_id: str
    criterion: StructuredCriterion | None = None
    matched_medications: list[dict[str, Any]] = field(default_factory=list)
    patient_context: dict[str, Any] = field(default_factory=dict)


@dataclass
class MatchStageResult:
    matched: list[MatchedCriterion]
    findings: list[Any]
    knowledge_bundles: list[KnowledgeBundle] = field(default_factory=list)


def match_workflows(
    *,
    patient: dict[str, Any],
    medications: list[dict[str, Any]],
    knowledge_bundles: list[KnowledgeBundle],
    risk_calculators: dict[str, Any] | None = None,
    snapshot: KnowledgeSnapshot | None = None,
) -> MatchStageResult:
    """
    Evaluate governed criteria for generic pipeline workflows.

    Wraps governed_evaluator and scopes to Slice 2 criterion ids.
    """
    snapshot = snapshot or active_knowledge_snapshot()
    findings = evaluate_governed_criteria(
        patient=patient,
        medications=medications,
        snapshot=snapshot,
        risk_calculators=risk_calculators,
    )
    workflow_findings = [
        finding
        for finding in findings
        if finding.finding_id in GENERIC_WORKFLOW_CRITERION_IDS
    ]
    criteria_by_id = {
        raw.get("id"): raw
        for raw in (snapshot.criteria if snapshot else [])
        if isinstance(raw, dict)
    }
    matched: list[MatchedCriterion] = []
    for finding in workflow_findings:
        criterion_id = finding.finding_id or ""
        raw = criteria_by_id.get(criterion_id) or {}
        criterion = StructuredCriterion.from_dict(raw) if raw else None
        matched.append(
            MatchedCriterion(
                criterion_id=criterion_id,
                criterion=criterion,
                matched_medications=_medications_for_finding(finding, medications),
                patient_context=dict(patient or {}),
            )
        )
    return MatchStageResult(
        matched=matched,
        findings=workflow_findings,
        knowledge_bundles=knowledge_bundles,
    )


def _medications_for_finding(finding: Any, medications: list[dict[str, Any]]) -> list[dict[str, Any]]:
    names = set()
    if finding.medication:
        names.add(str(finding.medication).lower())
    for med_name in finding.medications or []:
        names.add(str(med_name).lower())
    for key in ("drug1", "drug2"):
        value = (finding.extra or {}).get(key)
        if value:
            names.add(str(value).lower())
    matched: list[dict[str, Any]] = []
    for med in medications:
        generic = str(med.get("generic_name") or "").lower()
        raw = str(med.get("raw_name") or "").lower()
        if generic in names or any(name in raw for name in names):
            matched.append(med)
    return matched
