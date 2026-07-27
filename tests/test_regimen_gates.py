"""Tests for governed regimen gate evaluation."""

import pytest

from backend.services.knowledge.regimen_gates import criterion_regimen_gates_match


def _warfarin_med():
    return {
        "status": "found",
        "generic_name": "warfarin",
        "related_concepts": ["Vitamin K Antagonist"],
    }


def _ibuprofen_med():
    return {
        "status": "found",
        "generic_name": "ibuprofen",
        "related_concepts": ["Nonsteroidal Anti-inflammatory Drug"],
    }


def test_rxclass_group_gate_matches_anticoagulant_plus_nsaid():
    raw = {
        "routeId": "atrial_fibrillation",
        "requiresAllRxclassGroups": [
            ["vitamin k antagonist", "direct factor xa inhibitor", "direct thrombin inhibitor"],
            ["nonsteroidal anti-inflammatory"],
        ],
    }
    patient = {"conditions": ["Atrial fibrillation"]}
    medications = [_warfarin_med(), _ibuprofen_med()]
    assert criterion_regimen_gates_match(raw, patient=patient, medications=medications) is True


def test_absent_rxclass_gate_fires_when_sglt2_missing():
    raw = {
        "routeId": "heart_failure",
        "absentRxclassKeywords": ["sglt2 inhibitor", "sodium-glucose cotransporter 2"],
        "absentIngredients": ["empagliflozin", "dapagliflozin"],
    }
    patient = {"conditions": ["Heart failure with reduced ejection fraction"]}
    medications = [
        {
            "status": "found",
            "generic_name": "carvedilol",
            "related_concepts": ["Beta-Adrenergic Blocker"],
        },
    ]
    assert criterion_regimen_gates_match(raw, patient=patient, medications=medications) is True


def test_calculator_gate_blocks_low_cha2ds2_vasc_score():
    raw = {
        "routeId": "atrial_fibrillation",
        "requiresCalculator": {"cha2ds2_vasc_gte": 2},
        "absentRxclassKeywords": ["vitamin k antagonist"],
    }
    patient = {"conditions": ["Atrial fibrillation"]}
    medications = [{"status": "found", "generic_name": "metoprolol"}]
    assert criterion_regimen_gates_match(
        raw,
        patient=patient,
        medications=medications,
        risk_calculators={"cha2ds2_vasc": {"score": 1}},
    ) is False


def test_calculator_gate_allows_af_anticoagulation_gap():
    raw = {
        "routeId": "atrial_fibrillation",
        "requiresCalculator": {"cha2ds2_vasc_gte": 2},
        "absentRxclassKeywords": [
            "vitamin k antagonist",
            "direct factor xa inhibitor",
            "direct thrombin inhibitor",
        ],
    }
    patient = {"conditions": ["Atrial fibrillation"], "age": 76, "sex": "female"}
    medications = [
        {
            "status": "found",
            "generic_name": "metoprolol",
            "related_concepts": ["Beta-Adrenergic Blocker"],
        },
    ]
    assert criterion_regimen_gates_match(
        raw,
        patient=patient,
        medications=medications,
        risk_calculators={"cha2ds2_vasc": {"score": 3}},
    ) is True


def test_absent_rxclass_gate_skips_when_drug_present():
    raw = {
        "routeId": "heart_failure",
        "absentRxclassKeywords": ["sglt2 inhibitor"],
        "absentIngredients": ["empagliflozin"],
    }
    patient = {"conditions": ["Heart failure"]}
    medications = [
        {
            "status": "found",
            "generic_name": "empagliflozin",
            "related_concepts": ["SGLT2 Inhibitor"],
        },
    ]
    assert criterion_regimen_gates_match(raw, patient=patient, medications=medications) is False


def test_legacy_deprescribing_gate_delegates_to_catalog_matcher():
    raw = {
        "criterionType": "deprescribing",
        "legacyRuleGates": {
            "rule_id": "beers_benzodiazepine_elderly",
            "requires_age_gte": 65,
            "rxclass_keywords": ["benzodiazepine"],
            "severity": "high",
            "action": "deprescribe",
        },
    }
    patient = {"age": 72}
    medications = [{"status": "found", "generic_name": "lorazepam", "related_concepts": ["Benzodiazepine"]}]
    assert criterion_regimen_gates_match(raw, patient=patient, medications=medications) is True


def test_legacy_deprescribing_gate_skips_younger_patients():
    raw = {
        "criterionType": "deprescribing",
        "legacyRuleGates": {
            "rule_id": "beers_benzodiazepine_elderly",
            "requires_age_gte": 65,
            "rxclass_keywords": ["benzodiazepine"],
            "severity": "high",
            "action": "deprescribe",
        },
    }
    patient = {"age": 45}
    medications = [{"status": "found", "generic_name": "lorazepam", "related_concepts": ["Benzodiazepine"]}]
    assert criterion_regimen_gates_match(raw, patient=patient, medications=medications) is False


def test_catalog_trigger_rule_matches_rxclass_lactation_rule():
    raw = {
        "catalogMatchRule": {
            "rule_id": "ace_inhibitor_lactation",
            "rxclass_keywords": ["ace inhibitor"],
        },
    }
    medications = [
        {
            "status": "found",
            "generic_name": "lisinopril",
            "related_concepts": ["ACE Inhibitor"],
        },
    ]
    from backend.services.knowledge.regimen_gates import catalog_trigger_rule_match

    matched, names = catalog_trigger_rule_match(raw, medications=medications)
    assert matched is True
    assert names == ["lisinopril"]
