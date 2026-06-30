"""Tests for class overview interaction loader."""

from __future__ import annotations

from backend.services.safety.class_overview_interaction_loader import (
    is_boilerplate_text,
    load_class_overview_interaction_pairs,
    match_safety_paraphrase_row,
    normalize_topic_key,
)
from backend.services.safety.curated_interactions import find_curated_pair


def test_boilerplate_detection():
    assert is_boilerplate_text("Combined effects on hemostasis with warfarin increase bleeding risk.")
    assert is_boilerplate_text("Concurrent use with warfarin may alter efficacy or toxicity of NSAID therapy.")
    assert not is_boilerplate_text(
        "Calcium channel blockers, such as verapamil and diltiazem, increase digoxin concentrations."
    )


def test_match_safety_paraphrase_row_by_index():
    batch = [{"topic": "NSAID coagulopathy"}]
    assert match_safety_paraphrase_row(batch, 0, 7, {"topic_index": 7, "paraphrased_summary": "x"})


def test_heuristic_safety_paraphrase_nsaids_coagulopathy():
    from scripts.paraphrase_class_overview_rules import _heuristic_safety_paraphrase

    topic = {
        "topic": "Coagulopathy and gastrointestinal bleeding",
        "summary": (
            "Nonsteroidal antiinflammatory drugs (NSAIDs) may increase the risk of bleeding events; "
            "coagulation disorders or concomitant use of warfarin, other anticoagulants, antiplatelet drugs, "
            "selective serotonin reuptake inhibitors (SSRIs), and serotonin norepinephrine reuptake inhibitors "
            "(SNRIs) may increase this risk. Monitor for signs of bleeding, including gastrointestinal bleeding."
        ),
    }
    text = _heuristic_safety_paraphrase(topic, "Nonsteroidal Antiinflammatory Drugs (NSAIDs)")
    assert "warfarin" in text.lower()
    assert "bleed" in text.lower()
    assert not is_boilerplate_text(text)


def test_match_safety_paraphrase_row_by_fuzzy_title():
    batch = [{"topic": "NSAID coagulopathy and bleeding risk"}]
    assert match_safety_paraphrase_row(
        batch,
        0,
        3,
        {"topic_id": "nsaid coagulopathy bleeding risk", "paraphrased_summary": "x"},
    )
    assert normalize_topic_key("NSAID coagulopathy") == "nsaid coagulopathy"


def test_loader_prefers_specific_ccb_rules():
    pairs = load_class_overview_interaction_pairs()
    digoxin = next(item for item in pairs if item["pair_id"] == "calcium_channel_blockers__digoxin")
    assert "digoxin" in digoxin["clinical_effect"].lower()
    assert not is_boilerplate_text(digoxin["clinical_effect"])


def test_loader_excludes_boilerplate_oral_anticoagulant_rules():
    pairs = load_class_overview_interaction_pairs()
    for item in pairs:
        if item["pair_id"].startswith("oral_anticoagulants__"):
            assert not is_boilerplate_text(item.get("clinical_effect"))


def test_loader_includes_nsaids_anticoagulant_safety_topic():
    pairs = load_class_overview_interaction_pairs()
    nsaid_rules = [
        item for item in pairs
        if item.get("source_class_id") == "nonsteroidal_antiinflammatory_drugs_nsaids"
        and (
            "warfarin" in (item.get("ingredient_b_keywords") or [])
            or "bleeding" in (item.get("clinical_effect") or "").lower()
        )
    ]
    assert nsaid_rules, "Expected NSAID class safety-topic rule for anticoagulant bleeding risk"
    assert "bleeding" in nsaid_rules[0]["clinical_effect"].lower()
    assert not is_boilerplate_text(nsaid_rules[0]["clinical_effect"])


def test_find_curated_pair_ibuprofen_warfarin_uses_class_content():
    med_a = {
        "raw_name": "Ibuprofen",
        "drug_classes": ["Nonsteroidal Anti-inflammatory Drug"],
        "related": {"IN": ["ibuprofen"]},
    }
    med_b = {
        "raw_name": "Warfarin",
        "drug_classes": ["Vitamin K Antagonist", "Anticoagulant"],
        "related": {"IN": ["warfarin"]},
    }
    entry = find_curated_pair("ibuprofen", "warfarin", med_a, med_b)
    assert entry is not None
    assert "bleeding" in (entry.get("clinical_effect") or "").lower()
    assert not is_boilerplate_text(entry.get("clinical_effect"))
