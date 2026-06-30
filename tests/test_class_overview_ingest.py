"""Tests for ClinicalKey class overview PDF ingest pipeline."""

import json
from pathlib import Path

from backend.services.reference.class_overview_parser import (
    display_name_from_filename,
    parse_class_overview_pdf,
    parse_class_overview_text,
    slug_from_filename,
)
from backend.services.safety.curated_interactions import find_curated_pair


SAMPLE_ACE_INTERACTIONS = """
Drug Interactions
Drugs that increase potassium levels
Since ACE inhibitors have been associated with minor increases in serum potassium,
clinically relevant hyperkalemia may occur during coadministration with agents that increase potassium.
Some examples of medications that increase potassium include eplerenone, potassium-sparing diuretics,
and trimethoprim. Monitor serum potassium levels during concomitant therapy.
Safety Issues
"""


def test_slug_and_display_name():
    name = "Angiotensin-Converting Enzyme (ACE) Inhibitors - ClinicalKey.pdf"
    assert slug_from_filename(name) == "angiotensin_converting_enzyme_ace_inhibitors"
    assert "ACE" in display_name_from_filename(name)


def test_parse_interaction_blocks():
    text = f"DRUG CLASS OVERVIEW\nSummary\nDrug Interactions\n{SAMPLE_ACE_INTERACTIONS}"
    parsed = parse_class_overview_text(
        text,
        filename="Angiotensin-Converting Enzyme (ACE) Inhibitors - ClinicalKey.pdf",
    )
    assert parsed["interaction_count"] >= 1
    rule = parsed["interaction_rules"][0]
    assert "potassium" in rule["topic"].lower()
    assert rule["severity"] == "moderate"
    assert "eplerenone" in rule["partner_ingredient_keywords"] or rule["partner_rxclass_keywords"]


def test_lisinopril_spironolactone_matches_class_overview_rules():
    med_ace = {
        "drug_classes": ["ACE Inhibitor"],
        "aliases": ["Lisinopril"],
    }
    med_mra = {
        "drug_classes": ["Aldosterone Antagonist"],
        "aliases": ["Spironolactone"],
    }
    entry = find_curated_pair("lisinopril", "spironolactone", med_ace, med_mra)
    assert entry is not None
    assert entry.get("severity") in {"high", "moderate"}


def test_dopamine_full_ingest_has_off_label_and_safety():
    path = Path.home() / "Desktop" / "Drug Class Overviews" / "Dopamine Agonists - ClinicalKey.pdf"
    if not path.exists():
        import pytest
        pytest.skip("Desktop PDF folder not available")
    parsed = parse_class_overview_pdf(path)
    assert parsed["ingest_version"] == 2
    assert parsed["therapeutic_use"]["legends"]
    assert parsed["counts"]["off_label_entries"] >= 1
    assert parsed["counts"]["dosing_adjustment_flags"] >= 1
    assert parsed["counts"]["references"] >= 5
    assert parsed["safety_issues"]["topics"]
    assert parsed["pharmacology"]["excerpt"]


def test_manifest_exists_after_ingest():
    manifest = Path("data/reference/class_overviews/manifest.json")
    assert manifest.exists()
    data = json.loads(manifest.read_text(encoding="utf-8"))
    assert data["class_count"] == 78
    assert data["totals"]["interaction_rules"] >= 400
