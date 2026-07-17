"""DailyMed SPL bulk autocomplete for patient medication typeahead."""

from backend.spl_bulk_db import autocomplete_medication_names, spl_bulk_db_available


def test_spl_bulk_db_available():
    assert spl_bulk_db_available() is True


def test_autocomplete_lisinopril_prefix():
    hits = autocomplete_medication_names("lisi", limit=8)
    names = [h["name"] for h in hits]
    assert "lisinopril" in names


def test_autocomplete_lisopril_typo():
    hits = autocomplete_medication_names("lisopril", limit=8)
    names = [h["name"] for h in hits]
    assert "lisinopril" in names


def test_autocomplete_single_letter_returns_all_prefix():
    from backend.spl_bulk_db import _load_autocomplete_names

    expected = sorted(n for n in _load_autocomplete_names() if n.startswith("m"))
    hits = autocomplete_medication_names("m", limit=600)
    names = [h["name"] for h in hits]
    assert names == expected
    assert len(names) > 100


def test_autocomplete_empty_query():
    assert autocomplete_medication_names("") == []
