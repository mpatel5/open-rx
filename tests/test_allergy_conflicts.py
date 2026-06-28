"""Allergy conflict detection — label- and guideline-referenced (offline)."""

from unittest.mock import patch

import pytest

from backend.data.allergy_cross_reactivity import load_cross_reactivity_rules
from backend.pipeline.allergy_conflicts import (
    _build_allergy_profile,
    _find_allergy_sentence,
    _scan_label_sections,
    check_allergy_conflicts,
)


CEPHALEXIN_LABEL = {
    "contraindications": [
        "Hypersensitivity to cephalexin or other beta-lactam antibiotics (penicillins and cephalosporins)."
    ],
    "warnings": [],
    "boxed_warning": [],
    "hypersensitivity": [],
    "_reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=test-cephalexin",
}

PENICILLIN_RULE = next(
    r for r in load_cross_reactivity_rules() if r["rule_id"] == "ismp_penicillin_cephalosporin"
)


def test_cross_reactivity_rules_have_no_drug_lists():
    for rule in load_cross_reactivity_rules():
        assert "avoid_ingredients" not in rule
        assert rule.get("rxclass_keywords") or rule.get("label_search_phrases")


def test_find_allergy_sentence_in_label_excerpt():
    text = (
        "Hypersensitivity to cephalexin or other beta-lactam antibiotics "
        "(penicillins and cephalosporins)."
    )
    hit = _find_allergy_sentence(text, ["penicillin", "beta-lactam"])
    assert hit is not None
    assert "penicillin" in hit.lower()


def test_scan_label_sections_uses_fda_excerpt():
    profile = _build_allergy_profile("Penicillin")
    med = {
        "status": "found",
        "generic_name": "cephalexin",
        "raw_name": "Keflex",
        "rxcui": "123",
    }
    hit = _scan_label_sections(profile, CEPHALEXIN_LABEL, med, rule=PENICILLIN_RULE)
    assert hit is not None
    assert hit["match_type"] == "dailymed_label"
    assert hit["label_excerpt"]
    assert "penicillin" in hit["label_excerpt"].lower()


@patch("backend.pipeline.allergy_conflicts._get_label_sections_for_med")
def test_penicillin_allergy_cephalexin_via_label(mock_sections):
    mock_sections.return_value = CEPHALEXIN_LABEL
    meds = [{
        "status": "found",
        "generic_name": "cephalexin",
        "raw_name": "Keflex",
        "rxcui": "197381",
        "related": {"IN": ["cephalexin"]},
        "related_concepts": ["Cephalosporin Antibacterial"],
    }]
    result = check_allergy_conflicts(meds, ["Penicillin"])
    assert result["allergy_conflict_count"] >= 1
    types = {c["match_type"] for c in result["conflicts"]}
    assert types & {"guideline_label", "guideline_rxclass", "dailymed_label"}


@patch("backend.pipeline.allergy_conflicts._get_label_sections_for_med")
@patch("backend.pipeline.interactions._get_openfda_label_sections")
def test_direct_ingredient_match(mock_openfda, mock_sections):
    mock_sections.return_value = {}
    mock_openfda.return_value = {}
    meds = [{
        "status": "found",
        "generic_name": "amoxicillin",
        "raw_name": "Amoxil",
        "rxcui": "723",
        "related": {"IN": ["amoxicillin"]},
        "related_concepts": ["Penicillin Antibacterial"],
    }]
    with patch(
        "backend.pipeline.allergy_conflicts._expand_allergy_via_rxnorm",
        return_value=({"amoxicillin"}, {"penicillin antibacterial"}),
    ):
        result = check_allergy_conflicts(meds, ["Amoxicillin"])
    assert result["allergy_conflict_count"] >= 1
    assert any(c["match_type"] == "ingredient" for c in result["conflicts"])


def test_no_allergies_returns_empty():
    result = check_allergy_conflicts([{"status": "found", "generic_name": "aspirin"}], [])
    assert result["allergy_conflict_count"] == 0
