"""Family #13 recommendation producer — evidence-backed alternatives from findings."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding
from backend.models.recommendation_contract import (
    ClinicalRecommendation,
    RecommendationProvenance,
    stable_recommendation_id,
)
from backend.services.recommendations.catalog import (
    drug_classes_for_medication,
    is_evidence_backed_alternative,
    suggest_therapeutic_alternatives,
)


def _patient_summary_from_suggestion(text: str | None) -> str | None:
    if not text:
        return None
    simplified = text.replace("Consider ", "Your care team may suggest ").strip()
    if not simplified.endswith("."):
        simplified = f"{simplified}."
    return simplified


def _finding_family(finding: Finding) -> str:
    extra = finding.extra or {}
    return str(extra.get("finding_family") or finding.category or "")


def _priority_from_severity(severity: str | None) -> str:
    if severity in {"critical", "major", "high"}:
        return "high"
    if severity in {"moderate", "needs_review"}:
        return "moderate"
    return "low"


def _action_from_finding(finding: Finding) -> str:
    category = finding.category or ""
    if category in {"guideline_optimization", "guideline_gap"}:
        return "deescalate" if "triple" in (finding.rule_id or "") else "consider_alternative"
    if category in {"contraindication", "pregnancy", "lactation"}:
        return "avoid"
    if category == "renal_dose":
        return "consider_alternative"
    return "review"


def _category_from_finding(finding: Finding) -> str:
    if finding.category in {"guideline_gap", "guideline_optimization"}:
        return "guideline_optimization"
    if finding.category in {"renal_dose", "hepatic_dose", "pregnancy_dose"}:
        return "dose_adjustment"
    return "therapeutic_alternative"


def _medication_labels_for_finding(finding_dict: dict[str, Any]) -> list[tuple[str, str]]:
    finding_type = finding_dict.get("finding_type") or finding_dict.get("rule_type") or ""
    if finding_type in {"guideline_gap", "guideline_optimization"}:
        labels = [item for item in (finding_dict.get("matched_medications") or []) if item]
        if labels:
            return [(label, label) for label in labels]
        return [("current regimen", "current regimen")]

    medication = finding_dict.get("medication") or finding_dict.get("display_name") or ""
    display = finding_dict.get("display_name") or finding_dict.get("raw_name") or medication
    if medication:
        return [(medication, display)]
    return []


def _recommendation_from_legacy_entry(
    *,
    finding: Finding,
    finding_dict: dict[str, Any],
    medication: str,
    display_name: str,
    entry: dict[str, Any],
) -> ClinicalRecommendation:
    finding_id = finding.resolved_finding_id()
    replacement = entry.get("alternative")
    provider_summary = entry.get("suggestion") or entry.get("alternative") or ""
    action = _action_from_finding(finding)
    rec_id = stable_recommendation_id(
        supporting_finding_id=finding_id,
        target_medication=display_name,
        replacement_medication=replacement,
        action=action,
    )
    return ClinicalRecommendation(
        id=rec_id,
        type="alternative_consideration",
        priority=_priority_from_severity(finding.severity),
        category=_category_from_finding(finding),
        action=action,
        target_medication=display_name,
        replacement_medication=replacement,
        rationale=provider_summary or finding.recommendation or finding.rationale,
        supporting_findings=[finding_id],
        evidence=list(finding.evidence),
        provenance=[
            RecommendationProvenance(
                producer="clinical_recommendations",
                catalog_rule_id=entry.get("rule_id"),
                finding_family=_finding_family(finding),
            ),
        ],
        confidence="moderate",
        estimated_risk=entry.get("caution"),
        estimated_benefit=entry.get("context") or entry.get("estimated_benefit"),
        cost_impact=entry.get("cost_impact"),
        patient_facing_summary=_patient_summary_from_suggestion(provider_summary),
        provider_summary=provider_summary,
        legacy_alternative={**entry, "rule_id": entry.get("rule_id")},
    )


def produce_recommendations_for_finding(
    finding: Finding,
    *,
    medications: list[dict[str, Any]] | None = None,
    patient: dict[str, Any] | None = None,
    egfr: float | None = None,
    catalog: dict[str, Any] | None = None,
    preattached: list[dict[str, Any]] | None = None,
) -> list[ClinicalRecommendation]:
    patient = patient or {}
    if egfr is None:
        egfr = (patient.get("labs") or {}).get("egfr")

    finding_dict = finding.to_catalog_entry()
    recommendations: list[ClinicalRecommendation] = []
    seen: set[tuple[str | None, str]] = set()

    for medication, display_name in _medication_labels_for_finding(finding_dict):
        drug_classes = (
            drug_classes_for_medication(medication, medications)
            if medication != "current regimen"
            else []
        )
        for entry in suggest_therapeutic_alternatives(
            finding_dict,
            medication=medication,
            display_name=display_name,
            drug_classes=drug_classes,
            patient=patient,
            egfr=egfr,
            catalog=catalog,
        ):
            key = (entry.get("alternative"), entry.get("suggestion") or "")
            if not entry.get("suggestion") or key in seen:
                continue
            seen.add(key)
            recommendations.append(
                _recommendation_from_legacy_entry(
                    finding=finding,
                    finding_dict=finding_dict,
                    medication=medication,
                    display_name=display_name,
                    entry=entry,
                ),
            )

    for entry in preattached or []:
        if not is_evidence_backed_alternative(entry):
            continue
        key = (entry.get("alternative"), entry.get("suggestion") or "")
        if key in seen:
            continue
        seen.add(key)
        recommendations.append(
            _recommendation_from_legacy_entry(
                finding=finding,
                finding_dict=finding_dict,
                medication=finding.medication or "",
                display_name=finding.display_name or finding.medication or "",
                entry=entry,
            ),
        )

    return recommendations


def produce_clinical_recommendations(
    findings: list[Finding],
    *,
    medications: list[dict[str, Any]] | None = None,
    patient: dict[str, Any] | None = None,
    lactation_report: dict[str, Any] | None = None,
) -> list[ClinicalRecommendation]:
    """Produce canonical recommendations from upstream CI findings."""
    patient = patient or {}
    recommendations: list[ClinicalRecommendation] = []
    seen_ids: set[str] = set()

    lactation_preattached: dict[str, list[dict[str, Any]]] = {}
    for item in (lactation_report or {}).get("findings") or []:
        finding_id = item.get("finding_id") or item.get("issue_id")
        alts = list(item.get("therapeutic_alternatives") or [])
        if finding_id and alts:
            lactation_preattached[finding_id] = alts

    for finding in findings:
        preattached = list(finding.therapeutic_alternatives or [])
        finding_id = finding.resolved_finding_id()
        if finding_id in lactation_preattached:
            preattached = [*preattached, *lactation_preattached[finding_id]]

        for recommendation in produce_recommendations_for_finding(
            finding,
            medications=medications,
            patient=patient,
            preattached=preattached or None,
        ):
            if recommendation.id in seen_ids:
                continue
            seen_ids.add(recommendation.id)
            recommendations.append(recommendation)

    return recommendations
