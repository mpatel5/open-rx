"""Tests for canonical cost-opportunity validation."""

from backend.services.reports.cost_opportunity_validation import (
    has_economic_evidence,
    is_guideline_gap_opportunity,
    partition_cost_opportunities,
    validate_cost_opportunity,
)


def test_guideline_gap_cannot_be_cost_evidence():
    opportunity = {
        "category": "guideline_gap",
        "issue": "Missing SGLT2 inhibitor for diabetic kidney disease",
        "clinical_value": True,
    }
    valid, reason = validate_cost_opportunity(opportunity)
    assert valid is False
    assert reason == "guideline_gap_cannot_be_cost_evidence"


def test_clinical_value_without_economic_evidence_is_rejected():
    opportunity = {
        "issue": "Low acquisition cost but higher hypoglycemia risk",
        "clinical_value": True,
        "estimated_savings_note": "Higher-cost alternative may be justified clinically",
    }
    valid, reason = validate_cost_opportunity(opportunity)
    assert valid is False
    assert reason == "guideline_gap_cannot_be_cost_evidence"


def test_cost_opportunity_requires_economic_evidence():
    opportunity = {
        "issue": "Verify lowest-cost PPI option",
        "rationale": "Generic PPIs are widely available.",
        "estimated_savings_note": "Confirm indication duration.",
    }
    valid, reason = validate_cost_opportunity(opportunity)
    assert valid is False
    assert reason == "missing_economic_evidence"


def test_cash_price_difference_passes_validation():
    opportunity = {
        "issue": "Brand priced higher than generic",
        "estimated_monthly_savings": 18.5,
        "clinical_value": False,
    }
    valid, reason = validate_cost_opportunity(opportunity)
    assert valid is True
    assert reason is None
    assert has_economic_evidence(opportunity) is True


def test_rule_id_without_economic_evidence_is_guideline_gap():
    opportunity = {
        "rule_id": "diabetes_ckd_sglt2i_gap",
        "issue": "Missing SGLT2 inhibitor for diabetic kidney disease",
    }
    assert is_guideline_gap_opportunity(opportunity) is True


def test_partition_cost_opportunities_separates_guideline_and_cash():
    opportunities = [
        {
            "issue": "Missing SGLT2 inhibitor for diabetic kidney disease",
            "clinical_value": True,
            "rule_id": "diabetes_ckd_sglt2i_gap",
        },
        {
            "issue": "Brand priced higher than generic",
            "estimated_monthly_savings": 12.0,
        },
        {
            "issue": "Verify lowest-cost PPI option",
            "estimated_monthly_cost": 4.5,
        },
    ]
    accepted, rejected = partition_cost_opportunities(opportunities)
    assert len(accepted) == 2
    assert len(rejected) == 1
    assert rejected[0]["rejection_reason"] == "guideline_gap_cannot_be_cost_evidence"
