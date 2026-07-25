"""Validation and review governance for guideline criterion candidates (Phase 3.1b)."""

from __future__ import annotations

from typing import Any

from backend.models.guideline_criterion_candidate import (
    EXTRACTION_REVIEW_STATUSES,
    GuidelineCriterionCandidate,
    assert_extraction_review_status,
    transition_candidate_review_status,
)
from backend.services.knowledge.guideline_criterion_validation import (
    validate_guideline_criterion_compatibility,
    validate_guideline_criterion_contract,
)


def validate_candidate_contract(candidate: GuidelineCriterionCandidate) -> dict[str, Any]:
    """
    Validate the drafted criterion against the Phase 3.1a contract.

    Gap-eligible candidates use the strict contract; others use compatibility mode
    and record missing gap interpretation explicitly.
    """
    drafted = candidate.drafted_criterion
    gap_eligible = bool(
        candidate.proposed_gap_interpretation.get("automaticGapEvaluationEligible")
    )
    if gap_eligible:
        contract_ok, gaps = validate_guideline_criterion_contract(
            drafted,
            require_source_provenance=True,
        )
        validation_level = "contract"
    else:
        contract_ok, gaps = validate_guideline_criterion_compatibility(drafted)
        validation_level = "compatibility"
        if not candidate.proposed_gap_interpretation.get("derivationKind"):
            gaps = [*gaps, "gap_interpretation_not_applicable"]

    return {
        "contractValid": contract_ok,
        "validationLevel": validation_level,
        "gaps": gaps,
        "reviewStatus": candidate.review_status,
    }


def validate_candidate_artifact(candidate: GuidelineCriterionCandidate) -> GuidelineCriterionCandidate:
    """Attach contract validation results without changing review status."""
    results = dict(candidate.validation_results)
    results.update(validate_candidate_contract(candidate))
    payload = candidate.to_dict()
    payload["validation_results"] = results
    return GuidelineCriterionCandidate.from_dict(payload)


def mark_candidate_reviewed(candidate: GuidelineCriterionCandidate) -> GuidelineCriterionCandidate:
    return transition_candidate_review_status(candidate, "reviewed")


def mark_candidate_rejected(candidate: GuidelineCriterionCandidate) -> GuidelineCriterionCandidate:
    return transition_candidate_review_status(candidate, "rejected")


def assert_extraction_cannot_approve(candidate: GuidelineCriterionCandidate) -> None:
    assert_extraction_review_status(candidate.review_status)


def allowed_extraction_review_statuses() -> frozenset[str]:
    return EXTRACTION_REVIEW_STATUSES
