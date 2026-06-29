"""Tests for curated guideline optimizer rules."""

from backend.services.evidence.condition_router import resolve_active_routes
from backend.services.optimization.guideline_optimizer_rules import evaluate_guideline_optimizer_rules


def _warfarin_med(*, related_concepts: list[str] | None = None) -> dict:
    return {
        "status": "found",
        "generic_name": "warfarin",
        "raw_name": "Warfarin 5 mg",
        "related": {"IN": ["warfarin"]},
        "related_concepts": related_concepts or ["Vitamin K Epoxide Reductase Inhibitors"],
    }


def _demo_meds() -> list[dict]:
    return [
        {
            "status": "found",
            "generic_name": "warfarin",
            "raw_name": "Warfarin 5 mg",
            "related": {"IN": ["warfarin"]},
            "related_concepts": ["Vitamin K Antagonist"],
        },
        {
            "status": "found",
            "generic_name": "clopidogrel",
            "raw_name": "Clopidogrel 75 mg",
            "related": {"IN": ["clopidogrel"]},
            "related_concepts": ["Platelet Aggregation Inhibitor"],
        },
        {
            "status": "found",
            "generic_name": "aspirin",
            "raw_name": "Aspirin 81 mg",
            "related": {"IN": ["aspirin"]},
            "related_concepts": ["Platelet Aggregation Inhibitor"],
        },
        {
            "status": "found",
            "generic_name": "ibuprofen",
            "raw_name": "Ibuprofen 400 mg",
            "related": {"IN": ["ibuprofen"]},
            "related_concepts": ["Nonsteroidal Anti-inflammatory Drug"],
        },
        {
            "status": "found",
            "generic_name": "carvedilol",
            "raw_name": "Carvedilol 6.25 mg",
            "related": {"IN": ["carvedilol"]},
            "related_concepts": ["Beta-Adrenergic Blocker"],
        },
        {
            "status": "found",
            "generic_name": "lisinopril",
            "raw_name": "Lisinopril 20 mg",
            "related": {"IN": ["lisinopril"]},
            "related_concepts": ["ACE Inhibitor"],
        },
        {
            "status": "found",
            "generic_name": "spironolactone",
            "raw_name": "Spironolactone 25 mg",
            "related": {"IN": ["spironolactone"]},
            "related_concepts": ["Aldosterone Antagonist"],
        },
        {
            "status": "found",
            "generic_name": "metformin",
            "raw_name": "Metformin 1000 mg",
            "related": {"IN": ["metformin"]},
        },
    ]


def test_af_triple_antithrombotic_rule_fires():
    conditions = ["Atrial fibrillation (persistent)", "Heart failure with reduced ejection fraction"]
    patient = {"age": 76, "sex": "female", "conditions": conditions, "labs": {"egfr": 42}}
    routes = resolve_active_routes(conditions, patient)
    route_ids = {route["route_id"] for route in routes}

    findings = evaluate_guideline_optimizer_rules(
        _demo_meds(),
        patient,
        conditions=conditions,
        active_route_ids=route_ids,
        risk_calculators={"cha2ds2_vasc": {"score": 5}, "has_bled": {"score": 2}},
    )
    rule_ids = {item["rule_id"] for item in findings}
    assert "af_triple_antithrombotic" in rule_ids
    assert "af_anticoagulation_gap" not in rule_ids


def test_af_anticoagulation_gap_does_not_fire_with_rxnorm_warfarin_class():
    conditions = ["Atrial fibrillation (persistent)"]
    patient = {"age": 76, "sex": "female", "conditions": conditions}
    route_ids = {route["route_id"] for route in resolve_active_routes(conditions, patient)}

    findings = evaluate_guideline_optimizer_rules(
        [_warfarin_med()],
        patient,
        conditions=conditions,
        active_route_ids=route_ids,
        risk_calculators={"cha2ds2_vasc": {"score": 5}},
    )
    rule_ids = {item["rule_id"] for item in findings}
    assert "af_anticoagulation_gap" not in rule_ids


def test_af_triple_antithrombotic_fires_with_rxnorm_warfarin_class():
    conditions = ["Atrial fibrillation (persistent)"]
    patient = {"age": 76, "sex": "female", "conditions": conditions}
    route_ids = {route["route_id"] for route in resolve_active_routes(conditions, patient)}
    meds = [
        _warfarin_med(),
        {
            "status": "found",
            "generic_name": "clopidogrel",
            "raw_name": "Clopidogrel 75 mg",
            "related": {"IN": ["clopidogrel"]},
            "related_concepts": ["Platelet Aggregation Inhibitor"],
        },
        {
            "status": "found",
            "generic_name": "aspirin",
            "raw_name": "Aspirin 81 mg",
            "related": {"IN": ["aspirin"]},
            "related_concepts": ["Platelet Aggregation Inhibitor"],
        },
    ]

    findings = evaluate_guideline_optimizer_rules(
        meds,
        patient,
        conditions=conditions,
        active_route_ids=route_ids,
        risk_calculators={"cha2ds2_vasc": {"score": 5}, "has_bled": {"score": 2}},
    )
    rule_ids = {item["rule_id"] for item in findings}
    assert "af_triple_antithrombotic" in rule_ids
    assert "af_anticoagulation_gap" not in rule_ids


def test_hf_and_diabetes_ckd_sglt2i_gaps_fire():
    conditions = [
        "Heart failure with reduced ejection fraction",
        "Type 2 diabetes mellitus",
        "Chronic kidney disease stage 3",
    ]
    patient = {"age": 76, "conditions": conditions, "labs": {"egfr": 42}}
    route_ids = {route["route_id"] for route in resolve_active_routes(conditions, patient)}

    findings = evaluate_guideline_optimizer_rules(
        _demo_meds(),
        patient,
        conditions=conditions,
        active_route_ids=route_ids,
    )
    rule_ids = {item["rule_id"] for item in findings}
    assert "hf_missing_sglt2i" in rule_ids
    assert "diabetes_ckd_sglt2i_gap" in rule_ids


def test_check_guideline_adherence_includes_optimizer_findings():
    from backend.services.optimization.guidelines import check_guideline_adherence

    conditions = ["Atrial fibrillation (persistent)", "Heart failure with reduced ejection fraction"]
    patient = {
        "age": 76,
        "sex": "female",
        "conditions": conditions,
        "labs": {"egfr": 42},
        "vitals": {"systolic_bp": 142},
    }
    result = check_guideline_adherence(_demo_meds(), patient)
    assert result["guideline_finding_count"] > 0
    assert result["overall_severity"] in {"high", "moderate", "low"}
    triple = next(item for item in result["findings"] if item["rule_id"] == "af_triple_antithrombotic")
    assert triple.get("therapeutic_alternatives")
    assert any(
        "monotherapy" in (alt.get("alternative") or "").lower()
        or "anticoagulation alone" in (alt.get("suggestion") or "").lower()
        for alt in triple["therapeutic_alternatives"]
    )


def test_hf_sglt2i_gap_includes_add_alternatives():
    from backend.services.optimization.guidelines import check_guideline_adherence

    conditions = ["Heart failure with reduced ejection fraction"]
    patient = {"age": 76, "conditions": conditions, "labs": {"egfr": 42}}
    result = check_guideline_adherence(_demo_meds(), patient)
    hf_finding = next(item for item in result["findings"] if item["rule_id"] == "hf_missing_sglt2i")
    assert any("dapagliflozin" in alt["alternative"] for alt in hf_finding["therapeutic_alternatives"])
