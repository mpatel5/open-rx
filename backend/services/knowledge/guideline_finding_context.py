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


def build_guideline_pair_presentation(
    *,
    raw: dict[str, Any],
    subject_medications: list[str],
    object_medications: list[str],
    reconciliation: dict[str, Any],
) -> dict[str, Any]:
    provenance = raw.get("sourceProvenance") or {}
    derivation = raw.get("evaluatorDerivation") or {}
    semantics = derivation.get("clinicalActionSemantics") or {}
    return {
        "guideline_recommendation": raw.get("sourceLanguage") or raw.get("sourceAction"),
        "source_context_spans": provenance.get("sourceContextSpans")
        or (raw.get("sourceDerivedRecommendation") or {}).get("sourceContextSpans")
        or [],
        "medication_pair_applicability": {
            "subject_medications": subject_medications,
            "object_medications": object_medications,
        },
        "pair_exposure_derivation": derivation.get("derivationKind"),
        "clinical_action_semantics": semantics,
        "clinician_review_recommendation": (raw.get("evaluatorPolicy") or {}).get(
            "clinicianRecommendation"
        ),
        "recommendation_class": provenance.get("recommendationClass"),
        "evidence_level": provenance.get("evidenceLevel"),
        "guideline_organization": provenance.get("sourceOrganization"),
        "guideline_version": provenance.get("sourceVersion"),
        "evidence_reconciliation": reconciliation,
    }


def pair_clinician_facing_recommendation(raw: dict[str, Any]) -> str:
    policy = raw.get("evaluatorPolicy") or {}
    return str(
        policy.get("clinicianRecommendation")
        or "Review concurrent medication exposure against the source guideline with the clinician."
    )


def pair_clinician_facing_rationale(raw: dict[str, Any], presentation: dict[str, Any]) -> str:
    source = presentation.get("guideline_recommendation") or raw.get("sourceLanguage") or ""
    subject = presentation.get("medication_pair_applicability", {}).get("subject_medications") or []
    obj = presentation.get("medication_pair_applicability", {}).get("object_medications") or []
    semantics = presentation.get("clinical_action_semantics") or {}
    parts = [
        "Guideline source recommendation:",
        source,
    ]
    if subject and obj:
        parts.append(
            f"Concurrent exposure detected ({', '.join(subject)} with {', '.join(obj)})."
        )
    if semantics.get("doesNotImply"):
        parts.append(
            "This finding does not imply "
            + " or ".join(str(item) for item in semantics["doesNotImply"])
            + "."
        )
    parts.append("Individualized clinician review is required before changing therapy.")
    return " ".join(part for part in parts if part)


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
