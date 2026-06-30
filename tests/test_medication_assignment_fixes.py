"""Regression tests for medication plan assignment and interaction copy bugs."""

from backend.services.reports.interaction_copy import build_interaction_item_copy
from backend.services.reports.medication_plan import (
    build_medication_optimization_plan,
    _duplicate_applies_to_med,
    _interaction_applies_to_med,
)
from backend.services.reports.safety_issues import build_medication_safety_report


def _med(name: str, display: str | None = None) -> dict:
    return {
        "status": "found",
        "generic_name": name,
        "raw_name": display or name.title(),
        "related": {"IN": [name]},
    }


def test_duplicate_statin_only_on_statin_meds():
    dup = {
        "generic1": "atorvastatin",
        "generic2": "simvastatin",
        "drug1": "Atorvastatin",
        "drug2": "Simvastatin",
        "shared_therapeutic_classes": ["statin"],
    }
    assert _duplicate_applies_to_med(_med("atorvastatin"), dup)
    assert _duplicate_applies_to_med(_med("simvastatin"), dup)
    assert not _duplicate_applies_to_med(_med("tiotropium"), dup)
    assert not _duplicate_applies_to_med(_med("spironolactone"), dup)


def test_interaction_not_assigned_to_unrelated_med():
    interaction = {
        "pair_label": "Atorvastatin + Simvastatin",
        "finding_type": "interaction",
        "_owner_display": "Atorvastatin",
    }
    assert _interaction_applies_to_med(_med("atorvastatin"), interaction)
    assert _interaction_applies_to_med(_med("simvastatin"), interaction)
    assert not _interaction_applies_to_med(_med("tiotropium"), interaction)


def test_bleeding_template_not_applied_to_glipizide_for_warfarin_pair():
    finding = {
        "finding_type": "interaction",
        "pair_label": "Warfarin + Aspirin",
        "clinical_reason": "May increase bleeding risk.",
        "recommendation": "Monitor INR.",
    }
    copy = build_interaction_item_copy(finding, "Glipizide 5 mg tablet")
    assert "bleeding" not in copy["why_it_matters"].lower() or "Review concurrent" in copy["problem"]


def test_plan_deduplicates_duplicate_statin_and_class_overview():
    med_report = build_medication_safety_report(
        None,
        None,
        interaction_report={
            "interactions": [{
                "drug1": "Atorvastatin",
                "drug2": "Simvastatin",
                "severity": "high",
                "clinical_significance": "Duplicate HMG-CoA reductase inhibitor therapy",
                "recommendation": "Discontinue one statin.",
            }],
        },
        medications=[
            _med("atorvastatin", "Atorvastatin 40 mg daily"),
            _med("simvastatin", "Simvastatin 40 mg daily"),
            _med("tiotropium", "Tiotropium 18 mcg daily"),
        ],
    )
    plan = build_medication_optimization_plan(
        med_report,
        medications=[
            _med("atorvastatin", "Atorvastatin 40 mg daily"),
            _med("simvastatin", "Simvastatin 40 mg daily"),
            _med("tiotropium", "Tiotropium 18 mcg daily"),
        ],
        duplicate_therapy_report={
            "duplicates": [{
                "generic1": "atorvastatin",
                "generic2": "simvastatin",
                "drug1": "Atorvastatin",
                "drug2": "Simvastatin",
                "shared_therapeutic_classes": ["statin"],
                "recommendation": "Discontinue one statin.",
                "clinical_effect": "Duplicate statin therapy",
            }],
        },
    )
    tiotropium_cards = [m for m in plan["medications"] if "tiotropium" in m["display_name"].lower()]
    assert not tiotropium_cards or not any(
        "simvastatin" in (item.get("problem") or "").lower()
        for card in tiotropium_cards
        for item in card.get("items") or []
    )

    simvastatin = next(m for m in plan["medications"] if "simvastatin" in m["display_name"].lower())
    duplicate_items = [
        item for item in simvastatin.get("items") or []
        if "duplicate" in (item.get("problem") or "").lower()
        or item.get("finding_type") in {"duplicate_therapy", "clinical_summary", "interaction_ref"}
        or "statin" in (item.get("problem") or "").lower()
    ]
    assert len(duplicate_items) >= 1
