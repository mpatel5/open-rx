"""
CMS / Medicaid formulary tier lookup (MVP stub).

Full state Medicaid preferred drug lists require state-specific files or APIs.
This module defines the interface and returns structured placeholders until
formulary data is loaded.
"""

from __future__ import annotations

from backend.services.optimization.costplus_loader import normalize_name


def lookup_medicaid_tier(
    generic_name: str,
    insurance: dict | None = None,
) -> dict:
    """
    Return formulary tier information when available.

    MVP: documents insurance context and returns tier unknown with guidance.
    """
    insurance = insurance or {}
    state = (insurance.get("state") or "").upper()
    plan = (insurance.get("company") or insurance.get("plan_type") or "").lower()

    return {
        "generic_name": generic_name,
        "normalized_name": normalize_name(generic_name),
        "insurance_state": state or None,
        "insurance_plan": plan or None,
        "tier": None,
        "prior_authorization_required": None,
        "status": "not_loaded",
        "note": (
            "CMS/Medicaid formulary tiers are not loaded in MVP. "
            "Integrate state PDL files or CMS Medicare Part D data for tier-aware cost scoring."
        ),
        "source": "OpenRx CMS formulary stub",
    }


def build_formulary_report(medications: list[dict], insurance: dict | None = None) -> dict:
    items = []
    for med in medications:
        if med.get("status") != "found":
            continue
        generic = med.get("generic_name") or med.get("raw_name")
        items.append(lookup_medicaid_tier(generic, insurance))

    return {
        "formulary_tier_count": 0,
        "medications_checked": len(items),
        "items": items,
        "coverage_note": "Formulary tier integration pending; Cost Plus pricing used for cost layer.",
    }
