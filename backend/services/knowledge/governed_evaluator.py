"""Evaluate active StructuredCriterion records against coded patient facts."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Evidence, Finding
from backend.models.structured_criterion import StructuredCriterion
from backend.services.findings.source_strength_policy import map_source_strength_to_severity
from backend.services.knowledge.expression_evaluator import evaluate_expression
from backend.services.knowledge.snapshot import KnowledgeSnapshot, active_knowledge_snapshot


def _patient_facts_from_context(patient: dict | None, medications: list[dict] | None) -> dict[str, Any]:
    patient = patient or {}
    facts: dict[str, Any] = {
        "lab": [],
        "medication": [],
        "diagnosis": [],
        "allergy": [],
        "demographic": [],
    }
    labs = patient.get("labs") or {}
    for key, value in labs.items():
        if value is not None:
            facts["lab"].append({"code": key, "value": value, "display": key})
    for med in medications or []:
        if not isinstance(med, dict):
            continue
        generic = med.get("generic_name") or med.get("raw_name")
        if generic:
            facts["medication"].append({
                "code": med.get("rxcui") or generic,
                "value": generic,
                "display": med.get("raw_name") or generic,
            })
    for condition in patient.get("conditions") or []:
        facts["diagnosis"].append({"code": condition, "value": condition, "display": condition})
    for allergy in patient.get("allergies") or []:
        facts["allergy"].append({"code": allergy, "value": allergy, "display": allergy})
    if patient.get("age") is not None:
        facts["demographic"].append({"code": "age", "value": patient["age"], "display": "Age"})
    if patient.get("sex"):
        facts["demographic"].append({"code": "sex", "value": patient["sex"], "display": "Sex"})
    return facts


def _medication_matches_subject(medications: list[dict], criterion: StructuredCriterion) -> list[dict]:
    if not criterion.subjectCodes:
        return list(medications or [])
    subject_codes = {code.code for code in criterion.subjectCodes}
    subject_names = {code.display.lower() for code in criterion.subjectCodes}
    matched: list[dict] = []
    for med in medications or []:
        if not isinstance(med, dict):
            continue
        rxcui = str(med.get("rxcui") or "")
        generic = str(med.get("generic_name") or "").lower()
        raw = str(med.get("raw_name") or "").lower()
        if rxcui in subject_codes or generic in subject_names or any(name in raw for name in subject_names):
            matched.append(med)
    return matched


def evaluate_governed_criteria(
    *,
    patient: dict | None,
    medications: list[dict] | None,
    snapshot: KnowledgeSnapshot | None = None,
) -> list[Finding]:
    """
    Evaluate only ``active`` criteria from the active knowledge snapshot.

    Returns an empty list when no snapshot is active (invariant 8).
    """
    snapshot = snapshot or active_knowledge_snapshot()
    if snapshot is None:
        return []

    patient_facts = _patient_facts_from_context(patient, medications)
    findings: list[Finding] = []
    for raw in snapshot.criteria:
        if raw.get("lifecycleStatus") != "active":
            continue
        criterion = StructuredCriterion.from_dict(raw)
        if criterion.knowledgeSnapshotId != snapshot.snapshot_id:
            continue
        if not evaluate_expression(criterion.applicability, patient_facts):
            continue
        matched_meds = _medication_matches_subject(medications or [], criterion)
        medication = None
        if matched_meds:
            medication = matched_meds[0].get("generic_name") or matched_meds[0].get("raw_name")
        severity = map_source_strength_to_severity(
            criterion.sourceStrength,
            source_language=criterion.sourceLanguage,
        )
        if severity is None:
            continue
        if severity == "high":
            sev = "high"
        elif severity == "medium":
            sev = "moderate"
        else:
            sev = "low"
        findings.append(Finding(
            category=criterion.criterionType,
            severity=sev,
            recommendation=criterion.sourceAction,
            rationale=criterion.sourceLanguage,
            evidence=[Evidence(
                source="Governed knowledge snapshot",
                source_type="label",
                reference_url="",
                citation=criterion.sourceLanguage,
            )],
            confidence="high",
            medication=medication,
            finding_id=criterion.id,
            engine="governed_criteria",
            match_type="structured_criterion",
            extra={"structured_criterion_id": criterion.id, "knowledge_snapshot_id": snapshot.snapshot_id},
        ))
    return findings
