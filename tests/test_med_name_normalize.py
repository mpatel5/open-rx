"""Provenance-preserving medication name normalization."""

from backend.services.med_name_normalize import (
    canonical_medication_key,
    format_medication_display_name,
    normalize_medication_name,
)


def test_potasium_spelling_fix():
    result = normalize_medication_name("penicillin v potasium")
    assert result["source_name"] == "penicillin v potasium"
    assert result["display_name"] == "Penicillin V Potassium"
    assert result["normalized"] is True
    assert "spelling" in (result["normalization_reason"] or "").lower()


def test_lisinoril_spelling_fix():
    result = normalize_medication_name("Lisinoril")
    assert result["source_name"] == "Lisinoril"
    assert result["display_name"] == "Lisinopril"
    assert result["normalized"] is True
    assert canonical_medication_key("Lisinoril") == "lisinopril"

def test_idempotent_on_clean_name():
    once = normalize_medication_name("Penicillin V Potassium")
    twice = normalize_medication_name(once["display_name"])
    assert twice["display_name"] == "Penicillin V Potassium"
    assert twice["normalized"] is False
    assert twice["normalization_reason"] is None


def test_whitespace_and_punctuation_cleanup():
    result = normalize_medication_name("  lisinopril   hydrochloride.  ")
    assert result["display_name"] == "Lisinopril Hydrochloride"
    assert result["normalized"] is True
    assert result["source_name"] == "lisinopril   hydrochloride."


def test_sulphate_to_sulfate_us():
    result = normalize_medication_name("clopidogrel bisulphate")
    assert result["display_name"] == "Clopidogrel Bisulfate"
    assert result["normalized"] is True


def test_does_not_break_unrelated_names():
    cases = {
        "aspirin": "Aspirin",
        "metformin": "Metformin",
        "atorvastatin calcium": "Atorvastatin Calcium",
        "vitamin d": "Vitamin D",
    }
    for source, expected in cases.items():
        result = normalize_medication_name(source)
        assert result["display_name"] == expected
        assert canonical_medication_key(result["display_name"]) == source


def test_format_preserves_single_letter_tokens():
    assert format_medication_display_name("penicillin v potassium") == "Penicillin V Potassium"


def test_tmp_smx_and_sig_abbreviations_stay_uppercase():
    result = normalize_medication_name("TMP-SMX DS BID x7 days")
    assert result["display_name"] == "TMP-SMX DS BID X7 Days"
    assert "TMP-SMX" in result["display_name"]
    assert format_medication_display_name("tmp-smx ds bid") == "TMP-SMX DS BID"
