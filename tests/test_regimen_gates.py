"""Tests for governed regimen gate evaluation."""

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
