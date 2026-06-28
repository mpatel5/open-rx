"""Contraindication screening — label triggers, patient context, curated rules."""

from unittest.mock import patch

from backend.reference_db import load_contraindication_critical_catalog
from backend.services.safety.allergies import check_allergy_conflicts
from backend.services.safety.contraindications import (
    _active_patient_triggers,
    _is_contraindication_sentence,
    check_contraindications,
)

LISINOPRIL_LABEL = {
    "contraindications": [
        "Do not use lisinopril during pregnancy. "
        "Drugs that act directly on the renin-angiotensin system can cause injury and death to the developing fetus."
    ],
    "boxed_warning": [],
    "_reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=test-lisinopril",
}

METFORMIN_LABEL = {
    "contraindications": [
        "Metformin is contraindicated in patients with severe renal impairment "
        "(eGFR below 30 mL/min/1.73 m²)."
    ],
    "boxed_warning": [],
    "_reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=test-metformin",
}

PENICILLIN_LABEL = {
    "contraindications": [
        "Amoxicillin is contraindicated in patients with a history of hypersensitivity to penicillins."
    ],
    "boxed_warning": [],
    "_reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=test-amox",
}


def test_active_triggers_from_pregnancy_and_egfr():
    catalog = load_contraindication_critical_catalog()
    patient = {"pregnant": True, "labs": {"egfr": 22}, "conditions": ["Anuria"]}
    triggers = _active_patient_triggers(patient, catalog)
    assert triggers == {"pregnancy", "severe_renal_impairment", "anuria"}


def test_contraindication_sentence_filters_negatives():
    assert _is_contraindication_sentence(
        "Lisinopril is contraindicated in pregnancy."
    )
    assert not _is_contraindication_sentence(
        "Lisinopril has been used concomitantly with digoxin without evidence of clinically significant interaction."
    )


@patch("backend.services.safety.contraindications._get_label_sections_for_med")
def test_pregnancy_lisinopril_label_match(mock_sections):
    mock_sections.return_value = LISINOPRIL_LABEL
    meds = [{
        "status": "found",
        "generic_name": "lisinopril",
        "raw_name": "Lisinopril 20 mg",
        "rxcui": "29046",
        "related": {"IN": ["lisinopril"]},
        "related_concepts": ["ACE Inhibitor"],
    }]
    result = check_contraindications(meds, {"pregnant": True})
    assert result["contraindication_count"] >= 1
    label_hits = [
        item for item in result["contraindications"]
        if item["source"] == "FDA DailyMed SPL"
    ]
    assert label_hits
    hit = label_hits[0]
    assert hit["medication"] == "lisinopril"
    assert hit["matched_condition"] == "pregnancy"
    assert hit["severity"] == "high"
    assert hit["source"] == "FDA DailyMed SPL"
    assert "pregnancy" in hit["recommendation"].lower()


@patch("backend.services.safety.contraindications._get_label_sections_for_med")
def test_severe_renal_metformin_label_and_curated_rule(mock_sections):
    mock_sections.return_value = METFORMIN_LABEL
    meds = [{
        "status": "found",
        "generic_name": "metformin",
        "raw_name": "Metformin 1000 mg",
        "rxcui": "6809",
        "related": {"IN": ["metformin"]},
    }]
    patient = {"labs": {"egfr": 25}}
    result = check_contraindications(meds, patient)
    assert result["contraindication_count"] >= 1
    conditions = {item["matched_condition"] for item in result["contraindications"]}
    assert "severe_renal_impairment" in conditions
    sources = {item["source"] for item in result["contraindications"]}
    assert "FDA DailyMed SPL" in sources
    assert "Critical contraindication catalog" in sources


@patch("backend.services.safety.contraindications._get_label_sections_for_med")
def test_egfr_42_does_not_trigger_severe_renal_curated_rule(mock_sections):
    mock_sections.return_value = {}
    meds = [{
        "status": "found",
        "generic_name": "metformin",
        "raw_name": "Metformin 1000 mg",
        "related": {"IN": ["metformin"]},
    }]
    result = check_contraindications(meds, {"labs": {"egfr": 42}})
    assert result["contraindication_count"] == 0


@patch("backend.services.safety.contraindications._get_label_sections_for_med")
def test_anuria_thiazide_curated_rule(mock_sections):
    mock_sections.return_value = {}
    meds = [{
        "status": "found",
        "generic_name": "hydrochlorothiazide",
        "raw_name": "HCTZ 25 mg",
        "related": {"IN": ["hydrochlorothiazide"]},
        "related_concepts": ["Thiazide Diuretic"],
    }]
    result = check_contraindications(
        meds,
        {"conditions": ["Anuria"]},
    )
    assert result["contraindication_count"] == 1
    hit = result["contraindications"][0]
    assert hit["matched_condition"] == "anuria"
    assert hit["match_type"] == "curated_rule"


@patch("backend.services.safety.contraindications._get_label_sections_for_med")
def test_hypersensitivity_contraindication_from_label(mock_sections):
    mock_sections.return_value = PENICILLIN_LABEL
    meds = [{
        "status": "found",
        "generic_name": "amoxicillin",
        "raw_name": "Amoxil",
        "related": {"IN": ["amoxicillin"]},
        "related_concepts": ["Penicillin Antibacterial"],
    }]
    result = check_contraindications(meds, {"allergies": ["Penicillin"]})
    assert result["contraindication_count"] >= 1
    hit = result["contraindications"][0]
    assert hit["matched_condition"] == "Penicillin"
    assert hit["match_type"] == "label_hypersensitivity"


def test_no_patient_context_skips_scan():
    meds = [{
        "status": "found",
        "generic_name": "lisinopril",
        "related": {"IN": ["lisinopril"]},
    }]
    result = check_contraindications(meds, {})
    assert result["contraindication_count"] == 0
    assert "skipped" in result["coverage_note"].lower()


def _curated_hit(result: dict, medication: str) -> dict:
    hits = [
        item for item in result["contraindications"]
        if item["medication"] == medication and item["match_type"] == "curated_rule"
    ]
    assert len(hits) == 1, result["contraindications"]
    assert hits[0]["severity"] == "high"
    return hits[0]


@patch("backend.services.safety.contraindications._get_label_sections_for_med")
def test_demo_metformin_egfr_29_high(mock_sections):
    mock_sections.return_value = {}
    meds = [{
        "status": "found",
        "generic_name": "metformin",
        "raw_name": "Metformin 1000 mg",
        "related": {"IN": ["metformin"]},
    }]
    result = check_contraindications(meds, {"labs": {"egfr": 29}})
    hit = _curated_hit(result, "metformin")
    assert hit["matched_condition"] == "severe_renal_impairment"


@patch("backend.services.safety.contraindications._get_label_sections_for_med")
def test_demo_lisinopril_pregnant_high(mock_sections):
    mock_sections.return_value = {}
    meds = [{
        "status": "found",
        "generic_name": "lisinopril",
        "raw_name": "Lisinopril 20 mg",
        "related": {"IN": ["lisinopril"]},
        "related_concepts": ["ACE Inhibitor"],
    }]
    result = check_contraindications(meds, {"pregnant": True})
    hit = _curated_hit(result, "lisinopril")
    assert hit["matched_condition"] == "pregnancy"


@patch("backend.services.safety.contraindications._get_label_sections_for_med")
def test_demo_losartan_pregnant_high(mock_sections):
    mock_sections.return_value = {}
    meds = [{
        "status": "found",
        "generic_name": "losartan",
        "raw_name": "Losartan 50 mg",
        "related": {"IN": ["losartan"]},
        "related_concepts": ["Angiotensin II Receptor Antagonist"],
    }]
    result = check_contraindications(meds, {"pregnant": True})
    hit = _curated_hit(result, "losartan")
    assert hit["matched_condition"] == "pregnancy"


@patch("backend.services.safety.contraindications._get_label_sections_for_med")
def test_demo_hydrochlorothiazide_anuria_high(mock_sections):
    mock_sections.return_value = {}
    meds = [{
        "status": "found",
        "generic_name": "hydrochlorothiazide",
        "raw_name": "HCTZ 25 mg",
        "related": {"IN": ["hydrochlorothiazide"]},
        "related_concepts": ["Thiazide Diuretic"],
    }]
    result = check_contraindications(meds, {"conditions": ["Anuria"]})
    hit = _curated_hit(result, "hydrochlorothiazide")
    assert hit["matched_condition"] == "anuria"


@patch("backend.services.safety.contraindications._get_label_sections_for_med")
@patch("backend.services.safety.allergies._get_label_sections_for_med")
def test_demo_hydrochlorothiazide_sulfa_allergy_caution_not_contraindication(
    mock_allergy_sections,
    mock_contra_sections,
):
    mock_allergy_sections.return_value = {}
    mock_contra_sections.return_value = {}
    meds = [{
        "status": "found",
        "generic_name": "hydrochlorothiazide",
        "raw_name": "HCTZ 25 mg",
        "related": {"IN": ["hydrochlorothiazide"]},
        "related_concepts": ["Thiazide Diuretic"],
    }]
    patient = {"allergies": ["Sulfonamide"]}

    allergy_report = check_allergy_conflicts(meds, patient["allergies"])
    assert allergy_report["allergy_conflict_count"] == 0
    assert allergy_report["allergy_caution_count"] == 1
    assert allergy_report["cautions"][0]["medication"] == "hydrochlorothiazide"
    assert allergy_report["cautions"][0]["confidence"] == "cautionary"

    contra_report = check_contraindications(meds, patient)
    assert contra_report["contraindication_count"] == 0
