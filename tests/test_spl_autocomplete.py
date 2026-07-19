"""DailyMed SPL bulk autocomplete for patient medication typeahead."""

import pytest

from backend.spl_bulk_db import (
    _is_allergenic_extract_title,
    autocomplete_medication_names,
    spl_bulk_db_available,
)

requires_spl_bulk = pytest.mark.skipif(
    not spl_bulk_db_available(),
    reason="openrx_spl_bulk.db is not present (gitignored; required for local DailyMed autocomplete)",
)

# Food / environmental allergen names that DailyMed indexes as skin-test extracts.
_FOOD_ALLERGEN_NAMES = {
    "peanut",
    "egg",
    "milk",
    "shrimp",
    "almond",
    "codfish",
    "catfish",
    "tuna fish",
    "cow milk",
    "peanut food",
}


def test_autocomplete_empty_query():
    assert autocomplete_medication_names("") == []


def test_autocomplete_without_db_returns_empty(monkeypatch):
    """CI and fresh checkouts have no bulk SPL DB — autocomplete must degrade safely."""
    monkeypatch.setattr("backend.spl_bulk_db.spl_bulk_db_available", lambda: False)
    monkeypatch.setattr("backend.spl_bulk_db._cached_names", None)
    assert autocomplete_medication_names("lisi", limit=8) == []


def test_allergenic_extract_title_detection():
    assert _is_allergenic_extract_title("Allergenic Extract") is True
    assert _is_allergenic_extract_title("Allergenic Extracts") is True
    assert _is_allergenic_extract_title("  ALLERGENIC EXTRACT — Peanut  ") is True
    assert _is_allergenic_extract_title("Aspirin Tablets") is False
    assert _is_allergenic_extract_title("Vitamin D") is False
    assert _is_allergenic_extract_title("") is False
    assert _is_allergenic_extract_title(None) is False


@requires_spl_bulk
def test_spl_bulk_db_available():
    assert spl_bulk_db_available() is True


@requires_spl_bulk
def test_autocomplete_lisinopril_prefix():
    hits = autocomplete_medication_names("lisi", limit=8)
    names = [h["name"].lower() for h in hits]
    assert "lisinopril" in names


@requires_spl_bulk
def test_autocomplete_lisopril_typo():
    hits = autocomplete_medication_names("lisopril", limit=8)
    names = [h["name"].lower() for h in hits]
    assert "lisinopril" in names


@requires_spl_bulk
def test_autocomplete_excludes_food_allergen_extracts():
    """Fish/nuts-style queries must not surface food allergen extracts as meds."""
    for query in ("fish", "nut", "egg", "milk", "peanut"):
        hits = autocomplete_medication_names(query, limit=20)
        names = {h["name"].lower() for h in hits}
        leaked = names & _FOOD_ALLERGEN_NAMES
        assert not leaked, f"{query!r} returned food allergens: {sorted(leaked)}"


@requires_spl_bulk
def test_autocomplete_keeps_vitamins_and_drugs():
    vitamin_hits = [h["name"].lower() for h in autocomplete_medication_names("vitamin", limit=15)]
    assert any(n.startswith("vitamin") for n in vitamin_hits)

    calcium_hits = [h["name"].lower() for h in autocomplete_medication_names("calcium", limit=15)]
    assert any("calcium" in n for n in calcium_hits)

    aspirin_hits = [h["name"].lower() for h in autocomplete_medication_names("aspirin", limit=8)]
    assert "aspirin" in aspirin_hits


@requires_spl_bulk
def test_autocomplete_single_letter_returns_all_prefix():
    from backend.spl_bulk_db import _AUTOCOMPLETE_MAX, _load_autocomplete_names

    prefix = sorted(
        (e for e in _load_autocomplete_names() if e["match_key"].startswith("m")),
        key=lambda e: (len(e["match_key"]), e["match_key"]),
    )
    expected = {e["name"] for e in prefix[:_AUTOCOMPLETE_MAX]}
    hits = autocomplete_medication_names("m", limit=600)
    names = [h["name"] for h in hits]
    assert set(names) == expected
    assert len(names) > 100
    # Soft-rank may reorder, but must not drop candidates.
    assert len(names) == len(expected)


@requires_spl_bulk
def test_autocomplete_penicillin_v_dedupes_potasium_typo(monkeypatch):
    """Both SPL spellings exist; patients must only see the corrected display name."""
    monkeypatch.setattr("backend.spl_bulk_db._cached_names", None)
    hits = autocomplete_medication_names("penicillin v", limit=50)
    names = [h["name"] for h in hits]
    lower = [n.lower() for n in names]

    assert "penicillin v potasium" not in lower
    assert any(n == "penicillin v potassium" for n in lower)
    # Display should be title-cased cleaned form.
    assert "Penicillin V Potassium" in names
    assert lower.count("penicillin v potassium") == 1


@requires_spl_bulk
def test_autocomplete_query_with_potasium_typo_resolves(monkeypatch):
    monkeypatch.setattr("backend.spl_bulk_db._cached_names", None)
    hits = autocomplete_medication_names("penicillin v potasium", limit=10)
    names = [h["name"].lower() for h in hits]
    assert "penicillin v potasium" not in names
    assert "penicillin v potassium" in names


@requires_spl_bulk
def test_autocomplete_lisinoril_typo_resolves_to_lisinopril(monkeypatch):
    monkeypatch.setattr("backend.spl_bulk_db._cached_names", None)
    hits = autocomplete_medication_names("Lisinoril", limit=10)
    names = [h["name"] for h in hits]
    lower = [n.lower() for n in names]
    assert "lisinoril" not in lower
    assert "Lisinopril" in names
    assert lower.count("lisinopril") == 1
