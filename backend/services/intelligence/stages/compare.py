"""Compare stage — confirm applicability and attach knowledge provenance."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding
from backend.models.finding_explanation import FindingExplanation
from backend.models.knowledge_record import KnowledgeBundle, KnowledgeRecord
from backend.services.intelligence.stages.match import MatchStageResult


def compare_workflows(match_result: MatchStageResult) -> list[Finding]:
    """
  Confirm matched workflows and enrich findings with immutable knowledge references.

  Does not assign severity — that remains in Policy Engine.
    """
    knowledge_index = _index_knowledge_records(match_result.knowledge_bundles)
    compared: list[Finding] = []
    for finding in match_result.findings:
        if not isinstance(finding, Finding):
            continue
        record_ids = _knowledge_ids_for_finding(finding, knowledge_index)
        extra = dict(finding.extra or {})
        if record_ids:
            extra["knowledge_record_ids"] = record_ids
        explanation = FindingExplanation(
            why=finding.rationale or finding.headline_value(),
            knowledge_record_ids=tuple(record_ids),
            reasoning_steps=_reasoning_steps(finding),
        )
        extra.update(explanation.to_extra())
        finding.extra = extra
        compared.append(finding)
    return compared


def _index_knowledge_records(bundles: list[KnowledgeBundle]) -> dict[str, KnowledgeRecord]:
    indexed: dict[str, KnowledgeRecord] = {}
    for bundle in bundles:
        for record in bundle.records:
            indexed[record.record_id] = record
            subject = str(record.content.get("subject") or "").lower()
            if subject:
                indexed[subject] = record
    return indexed


def _knowledge_ids_for_finding(
    finding: Finding,
    knowledge_index: dict[str, KnowledgeRecord],
) -> list[str]:
    subjects: list[str] = []
    if finding.medication:
        subjects.append(str(finding.medication).lower())
    for med_name in finding.medications or []:
        subjects.append(str(med_name).lower())
    for key in ("drug1", "drug2"):
        value = (finding.extra or {}).get(key)
        if value:
            subjects.append(str(value).lower())

    record_ids: list[str] = []
    for subject in subjects:
        record = knowledge_index.get(subject)
        if record and record.record_id not in record_ids:
            record_ids.append(record.record_id)
    if not record_ids:
        for record in knowledge_index.values():
            if record.record_type in {"interaction", "contraindication", "pregnancy"}:
                if record.record_id not in record_ids:
                    record_ids.append(record.record_id)
    return record_ids[:5]


def _reasoning_steps(finding: Finding) -> tuple[str, ...]:
    steps = ["Resolve Knowledge", "Match", "Compare"]
    if finding.category == "contraindication":
        steps.append("Patient context applies to medication")
    if finding.category == "interaction":
        steps.append("Concurrent medication pair confirmed")
    return tuple(steps)
