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
        {
            "status": "found",
            "generic_name": "tiotropium",
            "raw_name": "Tiotropium 18 mcg",
            "related": {"IN": ["tiotropium"]},
            "related_concepts": ["Long-Acting Muscarinic Antagonist"],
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
    assert "af_anticoagulant_antiplatelet_nsaid_triple" in rule_ids
    assert "af_anticoagulation_gap" not in rule_ids


def test_hyperkalemia_raas_triple_fires_with_elevated_k():
    conditions = ["Hypertension", "Chronic kidney disease stage 3"]
    patient = {
        "age": 71,
        "conditions": conditions,
        "labs": {"potassium": 5.2, "egfr": 34},
    }
    route_ids = {route["route_id"] for route in resolve_active_routes(conditions, patient)}
    meds = [
        {
            "status": "found",
            "generic_name": "lisinopril",
            "raw_name": "Lisinopril 10 mg",
            "related_concepts": ["ACE Inhibitor"],
        },
        {
            "status": "found",
            "generic_name": "spironolactone",
            "raw_name": "Spironolactone 25 mg",
            "related_concepts": ["Aldosterone Antagonist"],
        },
    ]
    findings = evaluate_guideline_optimizer_rules(
        meds,
        patient,
        conditions=conditions,
        active_route_ids=route_ids,
    )
    triple = next(item for item in findings if item["rule_id"] == "hyperkalemia_raas_triple")
    assert triple["severity"] == "high"
    assert "5.2" in (triple.get("rationale") or triple.get("reason") or "")


def test_hyperkalemia_raas_triple_skips_when_k_normal():
    conditions = ["Hypertension"]
    patient = {"age": 71, "conditions": conditions, "labs": {"potassium": 4.2}}
    route_ids = {route["route_id"] for route in resolve_active_routes(conditions, patient)}
    meds = [
        {
            "status": "found",
            "generic_name": "lisinopril",
            "related_concepts": ["ACE Inhibitor"],
        },
        {
            "status": "found",
            "generic_name": "spironolactone",
            "related_concepts": ["Aldosterone Antagonist"],
        },
    ]
    findings = evaluate_guideline_optimizer_rules(
        meds,
        patient,
        conditions=conditions,
        active_route_ids=route_ids,
    )
    assert "hyperkalemia_raas_triple" not in {item["rule_id"] for item in findings}


def test_copd_lama_monotherapy_gap_fires():
    conditions = ["Chronic obstructive pulmonary disease (COPD)"]
    patient = {"age": 71, "conditions": conditions}
    route_ids = {route["route_id"] for route in resolve_active_routes(conditions, patient)}
    meds = [
        {
            "status": "found",
            "generic_name": "tiotropium",
            "raw_name": "Tiotropium 18 mcg",
            "related_concepts": ["Long-Acting Muscarinic Antagonist"],
        },
    ]
    findings = evaluate_guideline_optimizer_rules(
        meds,
        patient,
        conditions=conditions,
        active_route_ids=route_ids,
    )
    assert "copd_bronchodilator_monotherapy_gap" in {item["rule_id"] for item in findings}


def test_copd_lama_monotherapy_gap_skips_with_laba():
    conditions = ["Chronic obstructive pulmonary disease (COPD)"]
    patient = {"age": 71, "conditions": conditions}
    route_ids = {route["route_id"] for route in resolve_active_routes(conditions, patient)}
    meds = [
        {
            "status": "found",
            "generic_name": "tiotropium",
            "related_concepts": ["Long-Acting Muscarinic Antagonist"],
        },
        {
            "status": "found",
            "generic_name": "formoterol",
            "related_concepts": ["Long-Acting Beta Adrenergic Agonist"],
        },
    ]
    findings = evaluate_guideline_optimizer_rules(
        meds,
        patient,
        conditions=conditions,
        active_route_ids=route_ids,
    )
    assert "copd_bronchodilator_monotherapy_gap" not in {item["rule_id"] for item in findings}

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


def test_check_guideline_adherence_uses_ci_guideline_gaps_for_optimizer_rules():
    from backend.services.intelligence.families.clinical_recommendations import evaluate_clinical_recommendations
    from backend.services.intelligence.families.guideline_gaps import evaluate_guideline_gaps_findings
    from backend.services.recommendations.apply import apply_recommendations_to_report_findings

    conditions = ["Atrial fibrillation (persistent)", "Heart failure with reduced ejection fraction"]
    patient = {
        "age": 76,
        "sex": "female",
        "conditions": conditions,
        "labs": {"egfr": 42},
        "vitals": {"systolic_bp": 142},
    }
    routes = resolve_active_routes(conditions, patient)
    findings, result = evaluate_guideline_gaps_findings(
        patient=patient,
        medications=_demo_meds(),
        active_routes=routes,
        risk_calculators={"cha2ds2_vasc": {"score": 3}},
    )
    recommendations, _ = evaluate_clinical_recommendations(
        findings=findings,
        patient=patient,
        medications=_demo_meds(),
    )
    apply_recommendations_to_report_findings(result, recommendations)
    assert result["guideline_finding_count"] > 0
    assert result["overall_severity"] in {"high", "moderate", "low"}
    triple = next(item for item in result["findings"] if item["rule_id"] == "af_triple_antithrombotic")
    assert triple.get("therapeutic_alternatives")
    assert any(
        "monotherapy" in (alt.get("alternative") or "").lower()
        or "anticoagulation alone" in (alt.get("suggestion") or "").lower()
        for alt in triple["therapeutic_alternatives"]
    )
    assert all(finding.engine == "clinical_intelligence" for finding in findings)


def test_hf_sglt2i_gap_includes_add_alternatives():
    from backend.services.intelligence.families.clinical_recommendations import evaluate_clinical_recommendations
    from backend.services.intelligence.families.guideline_gaps import evaluate_guideline_gaps_findings
    from backend.services.recommendations.apply import apply_recommendations_to_report_findings

    conditions = ["Heart failure with reduced ejection fraction"]
    patient = {"age": 76, "conditions": conditions, "labs": {"egfr": 42}}
    routes = resolve_active_routes(conditions, patient)
    findings, result = evaluate_guideline_gaps_findings(
        patient=patient,
        medications=_demo_meds(),
        active_routes=routes,
        risk_calculators={},
    )
    recommendations, _ = evaluate_clinical_recommendations(
        findings=findings,
        patient=patient,
        medications=_demo_meds(),
    )
    apply_recommendations_to_report_findings(result, recommendations)
    hf_finding = next(item for item in result["findings"] if item["rule_id"] == "hf_missing_sglt2i")
    assert any("dapagliflozin" in alt["alternative"] for alt in hf_finding["therapeutic_alternatives"])
