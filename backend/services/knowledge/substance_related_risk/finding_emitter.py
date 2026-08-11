"""Emit canonical substance-related risk findings from governed evaluation results."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Evidence, Finding
from backend.services.findings.source_strength_policy import map_source_strength_to_severity
from backend.services.knowledge.criterion_evidence import evidence_from_records
from backend.services.knowledge.substance_related_risk.registry import SubstanceRiskRegistry
from backend.services.knowledge.substance_related_risk.trigger_evaluator import TriggerMatchResult


FORBIDDEN_DIAGNOSIS_OUTCOMES = frozenset({
    "substance_use_disorder",
    "addiction",
    "opioid_use_disorder",
    "alcohol_use_disorder",
    "diagnosis",
})


def _priority_to_severity(priority: str) -> str:
    normalized = str(priority or "").strip().lower()
    if normalized in {"critical", "high"}:
        return "high"
    if normalized in {"moderate", "medium"}:
        return "moderate"
    return "low"


def _collect_evidence_records(
    registry: SubstanceRiskRegistry,
    evidence_refs: list[str],
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for evidence_id in evidence_refs:
        record = registry.evidence_by_id(evidence_id)
        if record:
            records.append(record)
    return records


def _recommendation_payloads(
    registry: SubstanceRiskRegistry,
    recommendation_refs: list[str],
) -> list[dict[str, Any]]:
    payloads: list[dict[str, Any]] = []
    for recommendation_id in recommendation_refs:
        record = registry.recommendation_by_id(recommendation_id)
        if record:
            payloads.append(record)
    return payloads


def emit_substance_risk_finding(
    *,
    criterion: dict[str, Any],
    registry: SubstanceRiskRegistry,
    trigger_result: TriggerMatchResult,
    priority: str,
    applied_modifiers: list[dict[str, Any]],
    patient_facts: dict[str, Any] | None = None,
) -> Finding | None:
    criterion_id = str(criterion.get("criterion_id") or criterion.get("id") or "")
    outcomes = list(criterion.get("outcomes") or [])
    for outcome in outcomes:
        concept = str((outcome or {}).get("concept") or "").strip().lower()
        if concept in FORBIDDEN_DIAGNOSIS_OUTCOMES:
            return None

    evidence_refs = list(criterion.get("evidence_refs") or criterion.get("evidenceIds") or [])
    for outcome in outcomes:
        evidence_refs.extend(list((outcome or {}).get("evidence_refs") or []))
    for modifier in applied_modifiers:
        evidence_refs.extend(list(modifier.get("evidence_refs") or []))

    evidence_records = _collect_evidence_records(registry, list(dict.fromkeys(evidence_refs)))
    if not evidence_records:
        return None

    recommendation_refs = list(criterion.get("recommendation_refs") or [])
    recommendations = _recommendation_payloads(registry, recommendation_refs)
    for recommendation in recommendations:
        rec_evidence = list(recommendation.get("evidence_refs") or [])
        evidence_records.extend(_collect_evidence_records(registry, rec_evidence))

    evidence_items = evidence_from_records(evidence_records)
    if not evidence_items:
        return None

    presentation = criterion.get("presentation") or {}
    clinician = presentation.get("clinician") or {}
    patient = presentation.get("patient") or {}
    rationale = str(
        clinician.get("summary")
        or criterion.get("sourceLanguage")
        or criterion.get("source_language")
        or ""
    ).strip()
    recommendation = str(
        clinician.get("recommendation")
        or criterion.get("sourceAction")
        or criterion.get("source_action")
        or ""
    ).strip()
    if not rationale:
        rationale = recommendation or "Review source-defined substance-related risk criterion."

    source_provenance = criterion.get("sourceProvenance") or criterion.get("source_provenance") or {}
    priority_block = criterion.get("priority") or {}
    source_strength = (
        priority_block.get("source_strength")
        or criterion.get("sourceStrength")
        or criterion.get("source_strength")
    )
    mapped = map_source_strength_to_severity(source_strength, source_language=rationale)
    severity = _priority_to_severity(priority)
    if mapped == "high":
        severity = "high"
    elif mapped == "medium" and severity != "high":
        severity = "moderate"

    matched_exposure_payload = [exposure.to_dict() for exposure in trigger_result.matched_exposures]
    extra: dict[str, Any] = {
        "finding_family": "substance_related_risk",
        "producer": "clinical_intelligence",
        "structured_criterion_id": criterion_id,
        "knowledge_snapshot_id": registry.snapshot.snapshot_id,
        "criterion_version": criterion.get("version"),
        "finding_kind": criterion.get("finding_kind") or "combination_safety",
        "matched_exposures": matched_exposure_payload,
        "matched_groups": {
            group_id: [exposure.to_dict() for exposure in exposures]
            for group_id, exposures in trigger_result.matched_groups.items()
        },
        "supported_outcomes": outcomes,
        "source_recommendations": recommendations,
        "applied_risk_modifiers": applied_modifiers,
        "evidence_refs": list(dict.fromkeys(evidence_refs)),
        "source_document_id": source_provenance.get("sourceDocumentId")
        or source_provenance.get("source_document_id"),
        "source_version": source_provenance.get("sourceVersion")
        or source_provenance.get("source_version"),
        "source_section": source_provenance.get("sourceSection")
        or source_provenance.get("source_section"),
        "source_passage": source_provenance.get("sourceSpan")
        or source_provenance.get("source_passage"),
        "patient_presentation": patient,
        "clinician_presentation": clinician,
        "patient_education_concepts": list(criterion.get("patient_education_concepts") or []),
        "patient_facts_snapshot": patient_facts or {},
    }
    medications = [exposure.label for exposure in trigger_result.matched_exposures]
    return Finding(
        category=str(criterion.get("criterionType") or "substance_related_risk"),
        severity=severity,
        recommendation=recommendation,
        rationale=rationale,
        evidence=evidence_items,
        confidence="high",
        medication=medications[0] if medications else None,
        medications=medications or None,
        finding_id=criterion_id,
        engine="clinical_intelligence",
        match_type="governed_substance_criterion",
        reference_url=evidence_items[0].reference_url if evidence_items else "",
        headline=str(clinician.get("title") or criterion.get("headline") or "Substance-related medication risk"),
        extra=extra,
    )
