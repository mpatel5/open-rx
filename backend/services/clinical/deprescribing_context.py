"""Neutral deprescribing context normalization for Clinical Intelligence synthesis.

Normalizes regimen medications, upstream CI findings, and optional patient context.
No finding emission or clinical recommendation logic.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from backend.models.finding import Evidence, Finding
from backend.services.clinical.geriatric_context import patient_age
from backend.services.clinical.hepatic_context import child_pugh_snapshot
from backend.services.clinical.renal_function import renal_values
from backend.services.intelligence.registry import DEPRESCRIBING_CI_INPUT_FAMILIES
from backend.services.med_name_normalize import canonical_medication_key

__all__ = [
    "DeprescribingContext",
    "MedicationContext",
    "build_deprescribing_context",
    "findings_by_medication",
    "findings_for_family",
    "findings_from_duplicate_therapy_report",
    "medication_names_for_finding",
    "normalize_patient_goals",
    "resolve_finding_family",
    "supported_findings",
]

_CATEGORY_TO_FAMILY = {
    "geriatric_safety": "geriatric_safety",
    "interaction": "interaction",
    "duplicate_therapy": "duplicate_therapy",
    "contraindication": "contraindication",
    "renal_dose": "renal_dose",
    "hepatic_dose": "hepatic_dose",
    "pregnancy": "pregnancy_dose",
    "pregnancy_dose": "pregnancy_dose",
    "reproductive_safety": "reproductive_safety",
    "lactation": "lactation_guidance",
    "lactation_guidance": "lactation_guidance",
}


@dataclass(frozen=True)
class MedicationContext:
    medication_key: str
    medication_name: str


@dataclass(frozen=True)
class DeprescribingContext:
    medications: tuple[MedicationContext, ...]
    findings: tuple[Finding, ...]
    patient_goals: tuple[str, ...]
    age: int | None
    renal_context: object | None
    hepatic_context: object | None


def normalize_patient_goals(patient: dict[str, Any] | None) -> tuple[str, ...]:
    patient = patient or {}
    raw_goals = patient.get("patient_goals")
    if raw_goals is None:
        raw_goals = patient.get("goals")
    goals = raw_goals or []
    normalized = {str(goal).strip().lower() for goal in goals if str(goal).strip()}
    return tuple(sorted(normalized))


def resolve_finding_family(finding: Finding) -> str | None:
    extra_family = str((finding.extra or {}).get("finding_family") or "").strip()
    if extra_family:
        return extra_family
    category = str(finding.category or "").strip()
    if not category:
        return None
    return _CATEGORY_TO_FAMILY.get(category, category)


def findings_from_duplicate_therapy_report(report: dict[str, Any] | None) -> list[Finding]:
    findings: list[Finding] = []
    for index, entry in enumerate((report or {}).get("duplicates") or []):
        if not isinstance(entry, dict):
            continue
        medications = [
            str(name)
            for name in (entry.get("matched_medications") or entry.get("medications") or [])
            if str(name).strip()
        ]
        if not medications and entry.get("medication"):
            medications = [str(entry["medication"])]
        # Empty duplicate rows are noise — never crash finding_id generation on them.
        if not medications:
            continue
        findings.append(
            Finding(
                category="duplicate_therapy",
                severity=str(entry.get("severity") or "moderate"),
                recommendation=str(entry.get("recommendation") or "Review duplicate therapy"),
                rationale=str(entry.get("rationale") or "Duplicate therapy detected"),
                confidence=str(entry.get("confidence") or "moderate"),
                finding_id=str(
                    entry.get("finding_id")
                    or entry.get("rule_id")
                    or f"duplicate_{medications[0]}_{index}"
                ),
                medications=medications,
                evidence=[
                    Evidence(
                        source="Clinical Intelligence",
                        source_type="curated",
                        reference_url="https://dailymed.nlm.nih.gov/",
                        citation="Duplicate therapy",
                    )
                ],
                extra={
                    "finding_family": "duplicate_therapy",
                    "producer": "clinical_intelligence",
                    "matched_medications": medications,
                },
            )
        )
    return findings


def medication_names_for_finding(finding: Finding) -> tuple[str, ...]:
    names: list[str] = []
    if finding.medication:
        names.append(str(finding.medication))
    for name in finding.medications or []:
        if name:
            names.append(str(name))
    for name in (finding.extra or {}).get("matched_medications") or []:
        if name:
            names.append(str(name))
    seen: set[str] = set()
    ordered: list[str] = []
    for name in names:
        key = canonical_medication_key(name) or name.strip().lower()
        if key and key not in seen:
            seen.add(key)
            ordered.append(name)
    return tuple(ordered)


def _medication_context_from_regimen_entry(medication: dict[str, Any]) -> MedicationContext | None:
    display_name = (
        medication.get("raw_name")
        or medication.get("generic_name")
        or medication.get("display_name")
        or ""
    )
    key_source = medication.get("generic_name") or medication.get("raw_name") or display_name
    medication_key = canonical_medication_key(str(key_source))
    if not medication_key:
        return None
    return MedicationContext(
        medication_key=medication_key,
        medication_name=str(display_name or key_source),
    )


def build_deprescribing_context(
    *,
    medications: list[dict[str, Any]] | None = None,
    findings: list[Finding] | None = None,
    patient: dict[str, Any] | None = None,
    patient_goals: tuple[str, ...] | None = None,
    renal_context: object | None = None,
    hepatic_context: object | None = None,
) -> DeprescribingContext:
    patient = patient or {}
    med_contexts: list[MedicationContext] = []
    seen_keys: set[str] = set()
    for medication in medications or []:
        context = _medication_context_from_regimen_entry(medication)
        if context is None or context.medication_key in seen_keys:
            continue
        seen_keys.add(context.medication_key)
        med_contexts.append(context)

    return DeprescribingContext(
        medications=tuple(med_contexts),
        findings=tuple(findings or []),
        patient_goals=patient_goals if patient_goals is not None else normalize_patient_goals(patient),
        age=patient_age(patient),
        renal_context=renal_context if renal_context is not None else renal_values(patient),
        hepatic_context=hepatic_context if hepatic_context is not None else child_pugh_snapshot(patient),
    )


def supported_findings(context: DeprescribingContext) -> tuple[Finding, ...]:
    supported: list[Finding] = []
    for finding in context.findings:
        family = resolve_finding_family(finding)
        if family in DEPRESCRIBING_CI_INPUT_FAMILIES:
            supported.append(finding)
    return tuple(supported)


def findings_for_family(
    context: DeprescribingContext,
    finding_family: str,
) -> tuple[Finding, ...]:
    return tuple(
        finding
        for finding in supported_findings(context)
        if resolve_finding_family(finding) == finding_family
    )


def findings_by_medication(context: DeprescribingContext) -> dict[str, tuple[Finding, ...]]:
    grouped: dict[str, list[Finding]] = {}
    for finding in supported_findings(context):
        for medication_name in medication_names_for_finding(finding):
            medication_key = canonical_medication_key(medication_name)
            if not medication_key:
                continue
            bucket = grouped.setdefault(medication_key, [])
            if finding not in bucket:
                bucket.append(finding)
    return {key: tuple(findings) for key, findings in grouped.items()}
