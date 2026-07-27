"""Tests for retired guideline optimizer catalog — governed/RAG only at runtime."""

from backend.reference_db import load_guideline_optimizer_rules_catalog
from backend.services.optimization.guideline_optimizer_rules import evaluate_guideline_optimizer_rules


def test_guideline_optimizer_catalog_retired():
    catalog = load_guideline_optimizer_rules_catalog()
    assert catalog.get("rules") == []


def test_evaluate_guideline_optimizer_rules_returns_empty_without_catalog():
    meds = [{
        "status": "found",
        "generic_name": "warfarin",
        "raw_name": "Warfarin 5 mg",
        "related": {"IN": ["warfarin"]},
        "related_concepts": ["Vitamin K Antagonist"],
    }]
    findings = evaluate_guideline_optimizer_rules(
        meds,
        {"labs": {"potassium": 5.8}},
        conditions=["Atrial fibrillation"],
        active_route_ids={"atrial_fibrillation"},
    )
    assert findings == []
