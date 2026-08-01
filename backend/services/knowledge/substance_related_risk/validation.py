"""Validate governed substance_related_risk snapshot artifacts."""

from __future__ import annotations

from typing import Any

from backend.services.knowledge.snapshot import KnowledgeSnapshot
from backend.services.knowledge.substance_related_risk.registry import SUBSTANCE_RISK_FAMILY
from backend.services.knowledge.substance_related_risk.terminology_registry import TerminologyRegistry

FORBIDDEN_SCREENING_DIAGNOSIS_FIELDS = frozenset({
    "diagnosis",
    "substance_use_disorder",
    "addiction",
})


def validate_substance_risk_snapshot(snapshot: KnowledgeSnapshot) -> tuple[bool, list[str]]:
    errors: list[str] = []
    entity_group_ids = {
        str(record.get("entity_group_id") or record.get("id") or "")
        for record in snapshot.entity_groups
    }
    recommendation_ids = {
        str(record.get("recommendation_id") or record.get("id") or "")
        for record in snapshot.recommendations
    }
    evidence_ids = {str(record.get("id") or "") for record in snapshot.evidence}
    terminology_registry = TerminologyRegistry.from_snapshot_records(snapshot.entity_groups)

    for group in snapshot.entity_groups:
        group_id = str(group.get("entity_group_id") or group.get("id") or "")
        if not group_id:
            errors.append("entity_group_missing_id")
            continue
        if not terminology_registry.resolve_group(group_id):
            errors.append(f"entity_group_unresolvable:{group_id}")
        if not (group.get("members") or []):
            errors.append(f"entity_group_missing_members:{group_id}")
        if group.get("terminology_binding") is not None:
            binding = group.get("terminology_binding") or {}
            if not str(binding.get("terminology_source_id") or "").strip():
                errors.append(f"entity_group_missing_terminology_binding:{group_id}")
            if not str(binding.get("terminology_source_version") or "").strip():
                errors.append(f"entity_group_missing_terminology_version:{group_id}")
            if not (group.get("resolved_members") or []):
                errors.append(f"entity_group_missing_resolved_members:{group_id}")

    for criterion in snapshot.criteria:
        if str(criterion.get("family") or "") != SUBSTANCE_RISK_FAMILY:
            continue
        criterion_id = str(criterion.get("criterion_id") or criterion.get("id") or "")
        evidence_refs = list(criterion.get("evidence_refs") or criterion.get("evidenceIds") or [])
        if not evidence_refs:
            errors.append(f"criterion_missing_evidence:{criterion_id}")
        for evidence_id in evidence_refs:
            if evidence_id not in evidence_ids:
                errors.append(f"criterion_unknown_evidence:{criterion_id}:{evidence_id}")

        for outcome in criterion.get("outcomes") or []:
            outcome_concept = str((outcome or {}).get("concept") or "")
            outcome_evidence = list((outcome or {}).get("evidence_refs") or [])
            if not outcome_evidence:
                errors.append(f"outcome_missing_evidence:{criterion_id}:{outcome_concept}")
            for evidence_id in outcome_evidence:
                if evidence_id not in evidence_ids:
                    errors.append(f"outcome_unknown_evidence:{criterion_id}:{evidence_id}")

        priority_block = criterion.get("priority") or {}
        for evidence_id in priority_block.get("evidence_refs") or []:
            if evidence_id not in evidence_ids:
                errors.append(f"priority_unknown_evidence:{criterion_id}:{evidence_id}")

        for recommendation_id in criterion.get("recommendation_refs") or []:
            if recommendation_id not in recommendation_ids:
                errors.append(f"criterion_unknown_recommendation:{criterion_id}:{recommendation_id}")

        trigger_expression = criterion.get("trigger_expression") or {}
        for clause in _iter_entity_group_clauses(trigger_expression):
            group_ref = str(clause.get("entity_group_ref") or "")
            if group_ref and group_ref not in entity_group_ids:
                errors.append(f"criterion_unknown_entity_group:{criterion_id}:{group_ref}")

    for recommendation in snapshot.recommendations:
        recommendation_id = str(recommendation.get("recommendation_id") or recommendation.get("id") or "")
        evidence_refs = list(recommendation.get("evidence_refs") or [])
        if not evidence_refs:
            errors.append(f"recommendation_missing_evidence:{recommendation_id}")
        for evidence_id in evidence_refs:
            if evidence_id not in evidence_ids:
                errors.append(f"recommendation_unknown_evidence:{recommendation_id}:{evidence_id}")

    for instrument in snapshot.screening_instruments:
        instrument_id = str(instrument.get("instrument_id") or instrument.get("id") or "")
        if instrument.get("emits_diagnosis") is True:
            errors.append(f"screening_emits_diagnosis:{instrument_id}")
        for forbidden in FORBIDDEN_SCREENING_DIAGNOSIS_FIELDS:
            if forbidden in instrument:
                errors.append(f"screening_diagnosis_field:{instrument_id}:{forbidden}")

    return not errors, errors


def _iter_entity_group_clauses(node: dict[str, Any] | list[Any] | None) -> list[dict[str, Any]]:
    if isinstance(node, list):
        clauses: list[dict[str, Any]] = []
        for item in node:
            clauses.extend(_iter_entity_group_clauses(item))
        return clauses
    if not isinstance(node, dict):
        return []
    if "entity_group_ref" in node:
        return [node]
    clauses: list[dict[str, Any]] = []
    for key in ("all", "any"):
        for child in node.get(key) or []:
            clauses.extend(_iter_entity_group_clauses(child))
    return clauses
