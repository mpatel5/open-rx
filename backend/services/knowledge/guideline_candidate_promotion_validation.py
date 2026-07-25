"""Promotion-readiness validation for reviewed guideline criterion candidates (Phase 3.1c-1)."""

from __future__ import annotations

from typing import Any

from backend.models.guideline_criterion_candidate import GuidelineCriterionCandidate
from backend.services.knowledge.guideline_criterion_validation import (
    validate_guideline_criterion_compatibility,
    validate_guideline_criterion_contract,
)
from backend.services.knowledge.provenance_policy import has_complete_source_provenance

_SUPPORTED_FACT_TYPES = frozenset(
    {"demographic", "calculator", "lab", "diagnosis", "medication", "allergy", "symptom"}
)
_SUPPORTED_OPERATORS = frozenset({"<", "<=", ">", ">=", "==", "in", "contains"})


def _expression_ambiguity_reasons(expression: dict[str, Any] | None) -> list[str]:
    if not expression:
        return ["missing_eligibility_expression"]
    reasons: list[str] = []
    kind = expression.get("kind")
    if kind in {"all", "any"}:
        children = expression.get("expressions") or []
        if not children:
            return ["empty_eligibility_expression"]
        for child in children:
            reasons.extend(_expression_ambiguity_reasons(child))
        return reasons

    if kind == "not":
        return _expression_ambiguity_reasons(expression.get("expression"))

    if kind == "presence":
        if expression.get("factType") not in _SUPPORTED_FACT_TYPES:
            reasons.append(f"unsupported_fact_type:{expression.get('factType')}")
        if not expression.get("code"):
            reasons.append("presence_missing_code")
        return reasons

    if kind == "comparison":
        fact_type = expression.get("factType")
        code = str(expression.get("code") or "")
        value = str(expression.get("value") or "")
        operator = expression.get("operator")
        if fact_type not in _SUPPORTED_FACT_TYPES:
            reasons.append(f"unsupported_fact_type:{fact_type}")
        if operator not in _SUPPORTED_OPERATORS:
            reasons.append(f"unsupported_operator:{operator}")
        if not code:
            reasons.append("comparison_missing_code")
        if fact_type == "diagnosis" and ("class" in code.lower() or "(" in code or "class" in value.lower() or "(" in value):
            reasons.append("ambiguous_diagnosis_binding")
        return reasons

    reasons.append(f"unsupported_expression_kind:{kind}")
    return reasons


def _action_ambiguity_reasons(candidate: GuidelineCriterionCandidate) -> list[str]:
    reasons: list[str] = []
    action = (candidate.recommended_action or "").strip()
    if not action:
        reasons.append("missing_recommended_action")
    if len(action) < 20:
        reasons.append("recommended_action_too_short")
    return reasons


def validate_promotion_readiness(candidate: GuidelineCriterionCandidate) -> tuple[bool, list[str]]:
    """
    Validate a reviewed candidate before promotion into an approved snapshot.

    Requires reviewed status, complete provenance, contract validity, and
    unambiguous eligibility/action fields.
    """
    gaps: list[str] = []

    if candidate.review_status != "reviewed":
        gaps.append(f"review_status_not_reviewed:{candidate.review_status}")

    drafted = candidate.drafted_criterion
    if not has_complete_source_provenance(drafted):
        gaps.append("incomplete_source_provenance")

    gap_eligible = bool(
        candidate.proposed_gap_interpretation.get("automaticGapEvaluationEligible")
    )
    if gap_eligible:
        contract_ok, contract_gaps = validate_guideline_criterion_contract(
            drafted,
            require_source_provenance=True,
        )
        if not contract_ok:
            gaps.extend(contract_gaps)
    else:
        compatibility_ok, compatibility_gaps = validate_guideline_criterion_compatibility(drafted)
        if not compatibility_ok:
            gaps.extend(compatibility_gaps)

    gaps.extend(_expression_ambiguity_reasons(drafted.get("applicability")))
    gaps.extend(_action_ambiguity_reasons(candidate))

    if gap_eligible and not (drafted.get("evaluatorDerivation") or {}).get("derivationKind"):
        gaps.append("missing_gap_derivation")

    if not candidate.validation_results.get("sourceFidelityValidated", True):
        gaps.append("source_fidelity_not_validated")

    return not gaps, gaps
