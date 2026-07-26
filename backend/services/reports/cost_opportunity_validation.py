"""Validate cost opportunities at the canonical model boundary."""

from __future__ import annotations

from typing import Any

GUIDELINE_CATEGORIES = frozenset({
    "guideline_gap",
    "guideline_optimization",
    "guideline",
})

GUIDELINE_GAP_TEXT_MARKERS = (
    "sglt2",
    "guideline",
    "cardiorenal",
    "kdigo",
    "ada ",
    "when appropriate despite higher",
)

ECONOMIC_EVIDENCE_FIELDS = (
    "estimated_monthly_cost",
    "estimated_monthly_savings",
    "monthly_savings",
    "current_monthly_cost",
    "alternative_monthly_cost",
    "cash_price",
    "cash_price_difference",
    "price_difference",
    "formulary_tier",
    "copay_estimate",
    "coverage_status",
)


def _is_numeric(value: Any) -> bool:
    if value is None:
        return False
    try:
        float(value)
        return True
    except (TypeError, ValueError):
        return False


def has_economic_evidence(opportunity: dict[str, Any]) -> bool:
    """Cost opportunities must cite concrete economic evidence, not narrative alone."""
    for field in ECONOMIC_EVIDENCE_FIELDS:
        if _is_numeric(opportunity.get(field)):
            return True
    if opportunity.get("formulary_tier") or opportunity.get("coverage_status"):
        return True
    if opportunity.get("generic_comparison") or opportunity.get("brand_comparison"):
        return True
    if opportunity.get("pharmacy_comparison") or opportunity.get("quantity_comparison"):
        return True
    price_comparison = opportunity.get("price_comparison")
    if isinstance(price_comparison, dict) and any(
        _is_numeric(value) for value in price_comparison.values()
    ):
        return True
    if opportunity.get("url") and _is_numeric(opportunity.get("estimated_monthly_cost")):
        return True
    return False


def is_guideline_gap_opportunity(opportunity: dict[str, Any]) -> bool:
    """Guideline gaps belong in clinical findings, not cost evidence."""
    category = str(opportunity.get("category") or "").lower()
    if category in GUIDELINE_CATEGORIES or "guideline" in category:
        return True

    rule_type = str(opportunity.get("rule_type") or "").lower()
    if rule_type == "guideline_gap" or "guideline" in rule_type:
        return True

    has_guideline_identity = bool(
        opportunity.get("rule_id")
        or opportunity.get("structured_criterion_id")
        or opportunity.get("criterion_id")
    )
    if has_guideline_identity and not has_economic_evidence(opportunity):
        return True

    if opportunity.get("clinical_value") is True and not has_economic_evidence(opportunity):
        return True

    blob = " ".join(
        str(opportunity.get(key) or "")
        for key in ("issue", "rationale", "alternative", "recommendation", "current")
    ).lower()
    if any(marker in blob for marker in GUIDELINE_GAP_TEXT_MARKERS):
        if not has_economic_evidence(opportunity):
            return True
    return False


def validate_cost_opportunity(opportunity: dict[str, Any]) -> tuple[bool, str | None]:
    if not isinstance(opportunity, dict):
        return False, "invalid_opportunity"
    if is_guideline_gap_opportunity(opportunity):
        return False, "guideline_gap_cannot_be_cost_evidence"
    if not has_economic_evidence(opportunity):
        return False, "missing_economic_evidence"
    return True, None


def partition_cost_opportunities(
    opportunities: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    for opportunity in opportunities:
        valid, reason = validate_cost_opportunity(opportunity)
        entry = dict(opportunity)
        if valid:
            accepted.append(entry)
        else:
            rejected.append({**entry, "rejection_reason": reason})
    return accepted, rejected


def build_integrity_warnings(rejected: list[dict[str, Any]]) -> list[dict[str, Any]]:
    messages = {
        "guideline_gap_cannot_be_cost_evidence": (
            "A guideline/clinical gap was blocked from cost opportunities; "
            "it belongs in clinical findings."
        ),
        "missing_economic_evidence": (
            "A cost opportunity was blocked because it lacks pricing, coverage, "
            "or other economic evidence."
        ),
    }
    warnings: list[dict[str, Any]] = []
    for item in rejected:
        reason = str(item.get("rejection_reason") or "invalid_cost_opportunity")
        warnings.append({
            "code": reason,
            "message": messages.get(reason, "Invalid cost opportunity rejected at canonical boundary."),
            "medication": item.get("medication"),
            "issue": item.get("issue"),
            "clinical_value": item.get("clinical_value"),
            "rule_id": item.get("rule_id"),
            "structured_criterion_id": (
                item.get("structured_criterion_id") or item.get("criterion_id")
            ),
        })
    return warnings
