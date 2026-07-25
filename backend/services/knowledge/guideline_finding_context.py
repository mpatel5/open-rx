"""Guideline-gap finding context enrichment for governed evaluation."""

from __future__ import annotations

from typing import Any

from backend.models.structured_criterion import CriterionExpression
from backend.services.knowledge.expression_evaluator import evaluate_expression


def _normalize_sex(value: Any) -> str | None:
    normalized = str(value or "").strip().lower()
    if normalized in {"m", "male"}:
        return "male"
    if normalized in {"f", "female"}:
        return "female"
    return None


def qualifying_demographic_branch(
    applicability: dict[str, Any],
    patient_facts: dict[str, Any],
) -> str | None:
    """Return which sex-specific eligibility branch matched, if any."""
    expression = CriterionExpression.from_dict(applicability)
    sex_values = [
        item.get("value")
        for item in patient_facts.get("demographic") or []
        if item.get("code") == "sex"
    ]
    sex = _normalize_sex(sex_values[0]) if sex_values else None
    if sex is None:
        return None
    for branch in applicability.get("expressions") or []:
        branch_expression = CriterionExpression.from_dict(branch)
        if evaluate_expression(branch_expression, patient_facts):
            return sex
    return None


def build_guideline_gap_presentation(
    *,
    raw: dict[str, Any],
    patient_facts: dict[str, Any],
    risk_calculators: dict[str, Any] | None,
) -> dict[str, Any]:
    provenance = raw.get("sourceProvenance") or {}
    evaluator_policy = raw.get("evaluatorPolicy") or {}
    derivation = raw.get("evaluatorDerivation") or {}
    calculator_payload = (risk_calculators or {}).get("cha2ds2_vasc") or {}
    branch = qualifying_demographic_branch(raw.get("applicability") or {}, patient_facts)

    return {
        "guideline_recommendation": raw.get("sourceLanguage") or raw.get("sourceAction"),
        "patient_eligibility": {
            "qualifying_demographic_branch": branch,
            "applicability_expression": raw.get("applicability"),
        },
        "therapy_absence_derivation": derivation.get("derivationKind"),
        "clinician_review_recommendation": evaluator_policy.get("clinicianRecommendation"),
        "recommendation_class": provenance.get("recommendationClass"),
        "evidence_level": provenance.get("evidenceLevel"),
        "guideline_organization": provenance.get("sourceOrganization"),
        "guideline_version": provenance.get("sourceVersion"),
        "calculator_result": {
            "calculator_id": "cha2ds2_vasc",
            "score": calculator_payload.get("score"),
            "components": calculator_payload.get("components"),
        },
        "medication_absence_derivation": derivation.get("description"),
    }


def clinician_facing_recommendation(raw: dict[str, Any]) -> str:
    policy = raw.get("evaluatorPolicy") or {}
    return str(
        policy.get("clinicianRecommendation")
        or "Review guideline eligibility and apparent therapy absence with the clinician."
    )


def clinician_facing_rationale(raw: dict[str, Any], presentation: dict[str, Any]) -> str:
    source = presentation.get("guideline_recommendation") or raw.get("sourceLanguage") or ""
    branch = presentation.get("patient_eligibility", {}).get("qualifying_demographic_branch")
    score = (presentation.get("calculator_result") or {}).get("score")
    parts = [
        "Guideline source recommendation:",
        source,
    ]
    if branch and score is not None:
        parts.append(
            f"Patient appears eligible under the {branch} threshold branch with CHA₂DS₂-VASc {score}."
        )
    parts.append(
        "No governed match for a qualifying oral anticoagulant was identified on the medication list."
    )
    parts.append("Clinician review is required before changing therapy.")
    return " ".join(part for part in parts if part)
