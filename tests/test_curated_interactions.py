"""Tests for pharmacist-curated drug interaction catalog."""

from backend.services.safety.curated_interactions import (
    _pair_matches_entry,
    apply_curated_overlay,
    find_curated_pair,
    merge_severity,
)
from backend.services.safety.interactions import check_interactions


def test_find_warfarin_aspirin_pair():
    med_a = {"drug_classes": [], "aliases": ["Warfarin"]}
    med_b = {"drug_classes": [], "aliases": ["Aspirin"]}
    entry = find_curated_pair("warfarin", "aspirin", med_a, med_b)
    assert entry is not None
    assert entry["pair_id"] == "warfarin_aspirin_bleeding"
    assert entry["severity"] == "high"


def test_nsaid_class_matches_ibuprofen():
    med_w = {"drug_classes": ["Vitamin K Antagonist"], "aliases": ["Warfarin"]}
    med_i = {"drug_classes": ["Nonsteroidal Anti-inflammatory Drug"], "aliases": ["Ibuprofen"]}
    entry = find_curated_pair("warfarin", "ibuprofen", med_w, med_i)
    assert entry is not None
    assert entry["pair_id"] == "warfarin_nsaid_bleeding"


def test_curated_overlay_replaces_management():
    med_a = {"drug_classes": [], "aliases": ["Lisinopril"]}
    med_b = {"drug_classes": [], "aliases": ["Spironolactone"]}
    result = apply_curated_overlay(
        severity="moderate",
        risk="label risk",
        clinical_significance="generic significance",
        recommendation_steps=["Monitor"],
        evidence_summary="label evidence",
        reference_url="https://example.com",
        source="openFDA drug label API",
        ingredient_a="lisinopril",
        ingredient_b="spironolactone",
        med_a=med_a,
        med_b=med_b,
    )
    assert result["curated_pair_id"] == "ace_inhibitor_spironolactone_hyperkalemia"
    assert result["severity"] == "high"
    assert "hyperkalemia" in result["clinical_significance"].lower()
    assert "potassium" in result["recommendation_steps"][0].lower()


def test_merge_severity_prefers_higher():
    assert merge_severity("moderate", "high") == "high"
    assert merge_severity("high", "moderate") == "high"


# ── RxCUI-first matching (ingredient identity, not name strings) ─────────────

_RXCUI_ENTRY = {
    "pair_id": "test_rxcui_pair",
    "ingredient_a_keywords": ["warfarin"],
    "ingredient_b_keywords": ["aspirin"],
    "ingredient_a_rxcuis": ["11289"],
    "ingredient_b_rxcuis": ["1191"],
    "severity": "high",
}


def test_rxcui_intersection_matches_despite_unrecognized_names():
    """A misspelled/brand name still matches when ingredient RxCUIs agree."""
    med_a = {"drug_classes": [], "ingredient_rxcuis": ["11289"]}
    med_b = {"drug_classes": [], "ingredient_rxcuis": ["1191"]}
    assert _pair_matches_entry("coumadin brand", "asa product", med_a, med_b, _RXCUI_ENTRY)


def test_rxcui_matching_is_order_agnostic():
    med_a = {"drug_classes": [], "ingredient_rxcuis": ["1191"]}
    med_b = {"drug_classes": [], "ingredient_rxcuis": ["11289"]}
    assert _pair_matches_entry("asa product", "coumadin brand", med_a, med_b, _RXCUI_ENTRY)


def test_name_fallback_still_matches_unenriched_entries():
    """Entries without RxCUIs keep matching by ingredient keywords."""
    entry = {k: v for k, v in _RXCUI_ENTRY.items() if not k.endswith("_rxcuis")}
    med_a = {"drug_classes": []}
    med_b = {"drug_classes": []}
    assert _pair_matches_entry("warfarin", "aspirin", med_a, med_b, entry)


def test_rxcui_mismatch_falls_back_to_names_not_hard_fail():
    """Different RxCUIs on both sides still allow a keyword match (transition safety)."""
    med_a = {"drug_classes": [], "ingredient_rxcuis": ["999001"]}
    med_b = {"drug_classes": [], "ingredient_rxcuis": ["999002"]}
    assert _pair_matches_entry("warfarin", "aspirin", med_a, med_b, _RXCUI_ENTRY)


def test_no_match_when_neither_rxcuis_nor_names_align():
    med_a = {"drug_classes": [], "ingredient_rxcuis": ["999001"]}
    med_b = {"drug_classes": [], "ingredient_rxcuis": ["999002"]}
    assert not _pair_matches_entry("metformin", "lisinopril", med_a, med_b, _RXCUI_ENTRY)


def test_robert_chen_curated_pairs_surface():
    medications = [
        {
            "status": "found",
            "raw_name": "Warfarin 5 mg daily",
            "generic_name": "warfarin",
            "related": {"IN": ["warfarin"]},
            "related_concepts": ["Vitamin K Antagonist"],
        },
        {
            "status": "found",
            "raw_name": "Aspirin 81 mg daily",
            "generic_name": "aspirin",
            "related": {"IN": ["aspirin"]},
        },
        {
            "status": "found",
            "raw_name": "Lisinopril 10 mg daily",
            "generic_name": "lisinopril",
            "related": {"IN": ["lisinopril"]},
            "related_concepts": ["ACE Inhibitor"],
        },
        {
            "status": "found",
            "raw_name": "Spironolactone 25 mg daily",
            "generic_name": "spironolactone",
            "related": {"IN": ["spironolactone"]},
        },
    ]
    result = check_interactions(medications)
    pair_ids = {
        item.get("curated_pair_id")
        for item in result["interactions"]
        if item.get("curated_pair_id")
    }
    assert "warfarin_aspirin_bleeding" in pair_ids
    assert "ace_inhibitor_spironolactone_hyperkalemia" in pair_ids
