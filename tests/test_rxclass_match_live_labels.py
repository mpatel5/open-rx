"""Regression tests for RxClass matching with live RxNorm label shapes."""

from backend.services.normalization.matcher import (
    class_keyword_match,
    regimen_has_all_rxclass_groups,
)
from backend.services.evidence.condition_router import resolve_active_routes
from backend.services.optimization.guideline_optimizer_rules import evaluate_guideline_optimizer_rules


def test_ace_matches_hyphenated_rxnorm_class_label():
    classes = {"angiotensin-converting enzyme inhibitors"}
    assert class_keyword_match(classes, ["ace inhibitor"]) == "angiotensin-converting enzyme inhibitors"
    assert class_keyword_match(
        classes,
        ["angiotensin converting enzyme"],
    ) == "angiotensin-converting enzyme inhibitors"


def test_hyperkalemia_triple_fires_with_live_rxnorm_class_names():
    conditions = ["Hypertension", "Chronic kidney disease stage 3"]
    patient = {"age": 71, "conditions": conditions, "labs": {"potassium": 5.2, "egfr": 34}}
    route_ids = {route["route_id"] for route in resolve_active_routes(conditions, patient)}
    meds = [
        {
            "status": "found",
            "generic_name": "lisinopril",
            "related": {"IN": ["lisinopril"]},
            "related_concepts": ["Angiotensin-Converting Enzyme Inhibitors"],
        },
        {
            "status": "found",
            "generic_name": "spironolactone",
            "related": {"IN": ["spironolactone"]},
            "related_concepts": ["Aldosterone Antagonists"],
        },
    ]
    findings = evaluate_guideline_optimizer_rules(
        meds,
        patient,
        conditions=conditions,
        active_route_ids=route_ids,
    )
    assert "hyperkalemia_raas_triple" in {item["rule_id"] for item in findings}


def test_hyperkalemia_triple_fires_with_ingredient_only_meds():
    conditions = ["Hypertension"]
    patient = {"age": 71, "conditions": conditions, "labs": {"potassium": 5.5}}
    route_ids = {route["route_id"] for route in resolve_active_routes(conditions, patient)}
    meds = [
        {"status": "found", "generic_name": "lisinopril", "related": {"IN": ["lisinopril"]}},
        {"status": "found", "generic_name": "spironolactone", "related": {"IN": ["spironolactone"]}},
    ]
    assert regimen_has_all_rxclass_groups(
        meds,
        [
            ["ace inhibitor", "angiotensin converting enzyme"],
            ["aldosterone antagonist", "potassium-sparing diuretic"],
        ],
    )
    findings = evaluate_guideline_optimizer_rules(
        meds,
        patient,
        conditions=conditions,
        active_route_ids=route_ids,
    )
    assert "hyperkalemia_raas_triple" in {item["rule_id"] for item in findings}


def test_copd_lama_gap_fires_with_ingredient_only_tiotropium():
    conditions = ["Chronic obstructive pulmonary disease (COPD)"]
    patient = {"age": 71, "conditions": conditions}
    route_ids = {route["route_id"] for route in resolve_active_routes(conditions, patient)}
    meds = [
        {"status": "found", "generic_name": "tiotropium", "related": {"IN": ["tiotropium"]}},
        {"status": "found", "generic_name": "allopurinol", "related": {"IN": ["allopurinol"]}},
    ]
    findings = evaluate_guideline_optimizer_rules(
        meds,
        patient,
        conditions=conditions,
        active_route_ids=route_ids,
    )
    copd = next(item for item in findings if item["rule_id"] == "copd_bronchodilator_monotherapy_gap")
    assert copd["headline"] == "COPD LABA/LAMA gap"
    assert copd["matched_medications"] == ["tiotropium"]
