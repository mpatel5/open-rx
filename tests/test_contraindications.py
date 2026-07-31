"""Contraindication screening — DailyMed label triggers and patient context."""

from unittest.mock import patch

from backend.reference_db import load_contraindication_critical_catalog
from backend.services.clinical.allergy_detection import detect_allergy_conflicts
from backend.services.clinical.contraindication_detection import (
    _active_patient_triggers,
    _is_contraindication_sentence,
    _recommendation_for_trigger,
    detect_contraindications,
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

HCTZ_ANURIA_LABEL = {
    "contraindications": [
        "Hydrochlorothiazide is contraindicated in patients with anuria."
    ],
    "boxed_warning": [],
    "_reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=test-hctz",
}

LOSARTAN_LABEL = {
    "contraindications": [
        "Losartan is contraindicated during pregnancy. "
        "Drugs that act directly on the renin-angiotensin system can cause fetal harm."
    ],
    "boxed_warning": [],
    "_reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=test-losartan",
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


def test_label_recommendation_is_not_truncated_in_engine():
    catalog = load_contraindication_critical_catalog()
    sentence = (
        "CONTRAINDICATIONS Sulfamethoxazole and trimethoprim is contraindicated in the "
        "following situations: known hypersensitivity to trimethoprim or sulfonamides, "
        "marked hepatic damage, and severe renal insufficiency when renal function status "
        "cannot be monitored."
    )
    recommendation = _recommendation_for_trigger(
        catalog, "severe_renal_impairment", sentence,
    )
    assert len(recommendation) > 180
    assert recommendation.endswith("cannot be monitored.")
    assert "CONTRAINDICATIONS" not in recommendation


def test_merged_contraindication_includes_trigger_display():
    catalog = load_contraindication_critical_catalog()
    from backend.services.clinical.contraindication_detection import _merge_contraindication_findings

    merged = _merge_contraindication_findings([{
        "medication": "lisinopril",
        "matched_condition": "pregnancy",
        "severity": "high",
        "recommendation": (
            "Do not use lisinopril during pregnancy. "
            "Drugs that act directly on the renin-angiotensin system can cause injury and death to the developing fetus."
        ),
        "match_type": "label_contraindication",
    }], catalog)
    assert merged[0]["trigger_display"] == "Pregnancy"


def _finding_for_medication(result: dict, medication: str) -> dict:
    hits = [item for item in result["contraindications"] if item["medication"] == medication]
    assert len(hits) == 1, result["contraindications"]
    return hits[0]


def _evidence_types(item: dict) -> set[str]:
    return {ev.get("type") for ev in item.get("evidence", [])}


def _evidence_sources(item: dict) -> set[str]:
    return {ev.get("source") for ev in item.get("evidence", [])}


@patch("backend.services.clinical.contraindication_detection._get_label_sections_for_med")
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
    result = detect_contraindications(meds, {"pregnant": True})
    assert result["contraindication_count"] >= 1
    hit = _finding_for_medication(result, "lisinopril")
    assert hit["matched_condition"] == "pregnancy"
    assert hit["severity"] == "high"
    assert "FDA DailyMed" in _evidence_sources(hit)
    assert "summary" in hit
    assert "pregnancy" in hit["summary"].lower()


@patch("backend.services.clinical.contraindication_detection._get_label_sections_for_med")
def test_severe_renal_metformin_label_only(mock_sections):
    mock_sections.return_value = METFORMIN_LABEL
    meds = [{
        "status": "found",
        "generic_name": "metformin",
        "raw_name": "Metformin 1000 mg",
        "rxcui": "6809",
        "related": {"IN": ["metformin"]},
    }]
    patient = {"labs": {"egfr": 25}}
    result = detect_contraindications(meds, patient)
    assert result["contraindication_count"] == 1
    hit = _finding_for_medication(result, "metformin")
    assert hit["matched_condition"] == "severe_renal_impairment"
    assert _evidence_types(hit) == {"label_contraindication"}
    assert "FDA DailyMed" in _evidence_sources(hit)
    assert hit["raw_excerpts"]


@patch("backend.services.clinical.contraindication_detection._get_label_sections_for_med")
def test_egfr_42_does_not_trigger_without_label(mock_sections):
    mock_sections.return_value = {}
    meds = [{
        "status": "found",
        "generic_name": "metformin",
        "raw_name": "Metformin 1000 mg",
        "related": {"IN": ["metformin"]},
    }]
    result = detect_contraindications(meds, {"labs": {"egfr": 42}})
    assert result["contraindication_count"] == 0


@patch("backend.services.clinical.contraindication_detection._get_label_sections_for_med")
def test_anuria_thiazide_requires_dailymed_label(mock_sections):
    mock_sections.return_value = HCTZ_ANURIA_LABEL
    meds = [{
        "status": "found",
        "generic_name": "hydrochlorothiazide",
        "raw_name": "HCTZ 25 mg",
        "related": {"IN": ["hydrochlorothiazide"]},
        "related_concepts": ["Thiazide Diuretic"],
    }]
    result = detect_contraindications(
        meds,
        {"conditions": ["Anuria"]},
    )
    assert result["contraindication_count"] == 1
    hit = result["contraindications"][0]
    assert hit["matched_condition"] == "anuria"
    assert _evidence_types(hit) == {"label_contraindication"}


@patch("backend.services.clinical.contraindication_detection._get_label_sections_for_med")
def test_anuria_without_label_emits_no_finding(mock_sections):
    mock_sections.return_value = {}
    meds = [{
        "status": "found",
        "generic_name": "hydrochlorothiazide",
        "raw_name": "HCTZ 25 mg",
        "related": {"IN": ["hydrochlorothiazide"]},
        "related_concepts": ["Thiazide Diuretic"],
    }]
    result = detect_contraindications(meds, {"conditions": ["Anuria"]})
    assert result["contraindication_count"] == 0


@patch("backend.services.clinical.contraindication_detection._get_label_sections_for_med")
@patch("backend.services.clinical.allergy_detection._get_label_sections_for_med")
def test_hypersensitivity_owned_by_allergy_module_not_contraindications(
    mock_allergy_sections,
    mock_contra_sections,
):
    """Allergy × med hypersensitivity is allergy-module owned — no contra twin."""
    mock_allergy_sections.return_value = PENICILLIN_LABEL
    mock_contra_sections.return_value = PENICILLIN_LABEL
    meds = [{
        "status": "found",
        "generic_name": "amoxicillin",
        "raw_name": "Amoxil",
        "related": {"IN": ["amoxicillin"]},
        "related_concepts": ["Penicillin Antibacterial"],
    }]
    patient = {"allergies": ["Penicillin"]}
    allergy = detect_allergy_conflicts(meds, patient["allergies"])
    assert allergy["allergy_conflict_count"] >= 1
    assert allergy["conflicts"][0]["evidence_source"] == "DailyMed"
    result = detect_contraindications(meds, patient)
    assert result["contraindication_count"] == 0
    assert not any(
        "label_hypersensitivity" in _evidence_types(item)
        for item in result.get("contraindications") or []
    )


def test_no_patient_context_skips_scan():
    meds = [{
        "status": "found",
        "generic_name": "lisinopril",
        "related": {"IN": ["lisinopril"]},
    }]
    result = detect_contraindications(meds, {})
    assert result["contraindication_count"] == 0
    assert "skipped" in result["coverage_note"].lower()


def _label_hit(result: dict, medication: str) -> dict:
    hit = _finding_for_medication(result, medication)
    assert "label_contraindication" in _evidence_types(hit)
    assert hit["severity"] == "high"
    return hit


@patch("backend.services.clinical.contraindication_detection._get_label_sections_for_med")
def test_demo_metformin_egfr_29_requires_label(mock_sections):
    mock_sections.return_value = METFORMIN_LABEL
    meds = [{
        "status": "found",
        "generic_name": "metformin",
        "raw_name": "Metformin 1000 mg",
        "related": {"IN": ["metformin"]},
    }]
    result = detect_contraindications(meds, {"labs": {"egfr": 29}})
    hit = _label_hit(result, "metformin")
    assert hit["matched_condition"] == "severe_renal_impairment"


@patch("backend.services.clinical.contraindication_detection._get_label_sections_for_med")
def test_demo_lisinopril_pregnant_requires_label(mock_sections):
    mock_sections.return_value = LISINOPRIL_LABEL
    meds = [{
        "status": "found",
        "generic_name": "lisinopril",
        "raw_name": "Lisinopril 20 mg",
        "related": {"IN": ["lisinopril"]},
        "related_concepts": ["ACE Inhibitor"],
    }]
    result = detect_contraindications(meds, {"pregnant": True})
    hit = _label_hit(result, "lisinopril")
    assert hit["matched_condition"] == "pregnancy"


@patch("backend.services.clinical.contraindication_detection._get_label_sections_for_med")
def test_demo_losartan_pregnant_requires_label(mock_sections):
    mock_sections.return_value = LOSARTAN_LABEL
    meds = [{
        "status": "found",
        "generic_name": "losartan",
        "raw_name": "Losartan 50 mg",
        "related": {"IN": ["losartan"]},
        "related_concepts": ["Angiotensin II Receptor Antagonist"],
    }]
    result = detect_contraindications(meds, {"pregnant": True})
    hit = _label_hit(result, "losartan")
    assert hit["matched_condition"] == "pregnancy"


@patch("backend.services.clinical.contraindication_detection._get_label_sections_for_med")
def test_demo_hydrochlorothiazide_anuria_requires_label(mock_sections):
    mock_sections.return_value = HCTZ_ANURIA_LABEL
    meds = [{
        "status": "found",
        "generic_name": "hydrochlorothiazide",
        "raw_name": "HCTZ 25 mg",
        "related": {"IN": ["hydrochlorothiazide"]},
        "related_concepts": ["Thiazide Diuretic"],
    }]
    result = detect_contraindications(meds, {"conditions": ["Anuria"]})
    hit = _label_hit(result, "hydrochlorothiazide")
    assert hit["matched_condition"] == "anuria"


@patch("backend.services.clinical.contraindication_detection._get_label_sections_for_med")
@patch("backend.services.clinical.allergy_detection._get_label_sections_for_med")
def test_demo_hydrochlorothiazide_sulfa_allergy_requires_dailymed_label(
    mock_allergy_sections,
    mock_contra_sections,
):
    """Without sulfonamide language on the HCTZ label, sulfa allergy does not invent a finding."""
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

    allergy_report = detect_allergy_conflicts(meds, patient["allergies"])
    assert allergy_report["allergy_conflict_count"] == 0
    assert allergy_report["allergy_caution_count"] == 0
    assert allergy_report["conflicts"] == []
    assert allergy_report["cautions"] == []

    # Label gated: same allergy + sulfonamide hypersensitivity language → finding.
    mock_allergy_sections.return_value = {
        "contraindications": [
            "Hydrochlorothiazide is contraindicated in patients with hypersensitivity "
            "to this product or other sulfonamide-derived drugs."
        ],
        "warnings": [],
        "boxed_warning": [],
        "hypersensitivity": [],
        "_reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=test-hctz",
    }
    allergy_with_label = detect_allergy_conflicts(meds, patient["allergies"])
    assert allergy_with_label["allergy_conflict_count"] == 1
    assert allergy_with_label["conflicts"][0]["match_type"] == "dailymed_label"
    assert allergy_with_label["conflicts"][0]["medication"] == "hydrochlorothiazide"

    contra_report = detect_contraindications(meds, patient)
    assert contra_report["contraindication_count"] == 0
