"""Test-only attach helpers — production uses Family #13 apply paths."""

from __future__ import annotations

from backend.services.recommendations.catalog import (
    drug_classes_for_medication,
    suggest_therapeutic_alternatives,
)


def attach_therapeutic_alternatives_to_finding(
    finding: dict,
    *,
    medication: str,
    display_name: str | None = None,
    medications: list[dict] | None = None,
    patient: dict | None = None,
    egfr: float | None = None,
    catalog: dict | None = None,
) -> None:
    alternatives = suggest_therapeutic_alternatives(
        finding,
        medication=medication,
        display_name=display_name,
        drug_classes=drug_classes_for_medication(medication, medications),
        patient=patient,
        egfr=egfr,
        catalog=catalog,
    )
    if alternatives:
        finding["therapeutic_alternatives"] = alternatives


def _guideline_finding_medication_labels(finding: dict) -> list[str]:
    labels = [item for item in (finding.get("matched_medications") or []) if item]
    if labels:
        return labels
    return ["current regimen"]


def attach_therapeutic_alternatives_to_guideline_finding(
    finding: dict,
    *,
    medications: list[dict] | None = None,
    patient: dict | None = None,
    egfr: float | None = None,
    catalog: dict | None = None,
) -> None:
    patient = patient or {}
    if egfr is None:
        egfr = (patient.get("labs") or {}).get("egfr")

    normalized = {
        "finding_type": finding.get("rule_type") or "guideline_optimization",
        "clinical_reason": finding.get("reason"),
        "rule_id": finding.get("rule_id"),
        "route_id": finding.get("route_id"),
    }

    suggestions: list[dict] = []
    seen: set[tuple[str | None, str]] = set()
    for label in _guideline_finding_medication_labels(finding):
        drug_classes = drug_classes_for_medication(label, medications) if label != "current regimen" else []
        for entry in suggest_therapeutic_alternatives(
            normalized,
            medication=label,
            display_name=label,
            drug_classes=drug_classes,
            patient=patient,
            egfr=egfr,
            catalog=catalog,
        ):
            key = (entry.get("alternative"), entry.get("suggestion") or "")
            if key in seen:
                continue
            seen.add(key)
            suggestions.append(entry)

    if suggestions:
        finding["therapeutic_alternatives"] = suggestions
