"""Interactions must come from DailyMed/openFDA labels — not curated catalog triggers."""

from __future__ import annotations

from backend.services.knowledge.interaction_catalog import (
    apply_curated_overlay,
    find_curated_only_pairs,
    find_curated_pair,
)
from backend.services.clinical.interaction_detection import detect_interactions


def _source_blob(item: dict) -> str:
    return " ".join(
        [
            str(item.get("source") or ""),
            str(item.get("risk") or ""),
            *[
                str(ev.get("source") or "")
                for ev in (item.get("evidence") or [])
                if isinstance(ev, dict)
            ],
            str((item.get("evidence_metadata") or {}).get("source") or ""),
        ]
    ).lower()


def test_apply_curated_overlay_is_noop():
    med_a = {"drug_classes": [], "aliases": ["Methotrexate"]}
    med_b = {"drug_classes": [], "aliases": ["Bactrim"]}
    result = apply_curated_overlay(
        severity="needs_review",
        risk="label risk",
        clinical_significance="generic",
        recommendation_steps=["Monitor"],
        evidence_summary="label evidence",
        reference_url="https://dailymed.nlm.nih.gov/",
        source="FDA DailyMed",
        ingredient_a="methotrexate",
        ingredient_b="trimethoprim",
        med_a=med_a,
        med_b=med_b,
    )
    assert result["curated_pair_id"] is None
    assert result["severity"] == "needs_review"
    assert result["clinical_significance"] == "generic"
    assert result["recommendation_steps"] == ["Monitor"]
    assert "pharmacist" not in (result.get("source") or "").lower()
    assert "lexicomp" not in (result.get("source") or "").lower()


def test_find_curated_only_pairs_disabled():
    ingredient_to_med = {
        "methotrexate": {"raw_name": "Methotrexate", "drug_classes": []},
        "trimethoprim": {"raw_name": "Bactrim", "drug_classes": []},
    }
    assert find_curated_only_pairs(ingredient_to_med) == []


def test_mtx_bactrim_fires_from_dailymed_label_not_curated():
    medications = [
        {
            "status": "found",
            "raw_name": "Methotrexate 15 mg weekly",
            "generic_name": "methotrexate",
            "related": {"IN": ["methotrexate"]},
        },
        {
            "status": "found",
            "raw_name": "Bactrim DS",
            "generic_name": "sulfamethoxazole",
            "related": {"IN": ["sulfamethoxazole", "trimethoprim"]},
        },
    ]
    result = detect_interactions(medications)
    mtx_hits = [
        item
        for item in result["interactions"]
        if "methotrexate" in " ".join(item.get("ingredients") or []).lower()
        and any(
            token in " ".join(item.get("ingredients") or []).lower()
            for token in ("trimethoprim", "sulfamethoxazole")
        )
    ]
    assert mtx_hits, "Expected MTX × TMP-SMX via DailyMed label scan"
    for hit in mtx_hits:
        assert not hit.get("curated_pair_id")
        blob = _source_blob(hit)
        assert "pharmacist" not in blob
        assert "lexicomp" not in blob
        assert "curated" not in blob
        assert "dailymed" in blob or "fda" in blob
        evidence = hit.get("evidence") or []
        assert evidence, "Label-path findings must carry FDA section evidence"


def test_detect_interactions_never_emits_pharmacist_curated_or_lexicomp():
    medications = [
        {
            "status": "found",
            "raw_name": "Warfarin 5 mg daily",
            "generic_name": "warfarin",
            "related": {"IN": ["warfarin"]},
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
        },
        {
            "status": "found",
            "raw_name": "Spironolactone 25 mg daily",
            "generic_name": "spironolactone",
            "related": {"IN": ["spironolactone"]},
        },
    ]
    result = detect_interactions(medications)
    assert not any(item.get("curated_pair_id") for item in result["interactions"])
    for item in result["interactions"]:
        blob = _source_blob(item)
        assert "pharmacist" not in blob
        assert "lexicomp" not in blob
        assert "curated interaction" not in blob


def test_offline_catalog_helper_still_resolves_known_pair():
    """Catalog file may remain for desk validation; it must not drive findings."""
    med_a = {"drug_classes": [], "aliases": ["Warfarin"]}
    med_b = {"drug_classes": [], "aliases": ["Aspirin"]}
    entry = find_curated_pair("warfarin", "aspirin", med_a, med_b)
    assert entry is not None
    assert entry["pair_id"] == "warfarin_aspirin_bleeding"


# ── RxCUI matching helpers (offline catalog tooling) ─────────────────────────

_RXCUI_ENTRY = {
    "pair_id": "test_rxcui_pair",
    "ingredient_a_keywords": ["warfarin"],
    "ingredient_b_keywords": ["aspirin"],
    "ingredient_a_rxcuis": ["11289"],
    "ingredient_b_rxcuis": ["1191"],
    "severity": "high",
}


def test_rxcui_intersection_matches_despite_unrecognized_names():
    from backend.services.knowledge.interaction_catalog import _pair_matches_entry

    med_a = {"drug_classes": [], "ingredient_rxcuis": ["11289"]}
    med_b = {"drug_classes": [], "ingredient_rxcuis": ["1191"]}
    assert _pair_matches_entry("coumadin brand", "asa product", med_a, med_b, _RXCUI_ENTRY)


def test_rxcui_matching_is_order_agnostic():
    from backend.services.knowledge.interaction_catalog import _pair_matches_entry

    med_a = {"drug_classes": [], "ingredient_rxcuis": ["1191"]}
    med_b = {"drug_classes": [], "ingredient_rxcuis": ["11289"]}
    assert _pair_matches_entry("asa product", "coumadin brand", med_a, med_b, _RXCUI_ENTRY)
