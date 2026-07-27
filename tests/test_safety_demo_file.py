"""Integration checks for safety demo upload fixtures."""

from pathlib import Path
from unittest.mock import patch

from backend.pipeline.workflow import extract_patient_context, process_input
from backend.services.clinical.allergy_detection import detect_allergy_conflicts
from backend.services.clinical.contraindication_detection import detect_contraindications
from tests.test_contraindications import (
    HCTZ_ANURIA_LABEL,
    LISINOPRIL_LABEL,
    METFORMIN_LABEL,
)

DEMO_PATH = Path(__file__).resolve().parents[1] / "examples" / "demo_inputs" / "test_contraindication_demo.txt"


def _demo_medications() -> list[dict]:
    return [
        {
            "status": "found",
            "generic_name": "metformin",
            "raw_name": "Metformin 1000 mg",
            "related": {"IN": ["metformin"]},
        },
        {
            "status": "found",
            "generic_name": "lisinopril",
            "raw_name": "Lisinopril 10 mg",
            "related": {"IN": ["lisinopril"]},
            "related_concepts": ["ACE Inhibitor"],
        },
        {
            "status": "found",
            "generic_name": "hydrochlorothiazide",
            "raw_name": "HCTZ 25 mg",
            "related": {"IN": ["hydrochlorothiazide"]},
            "related_concepts": ["Thiazide Diuretic"],
        },
        {
            "status": "found",
            "generic_name": "cephalexin",
            "raw_name": "Cephalexin 500 mg",
            "related": {"IN": ["cephalexin"]},
            "related_concepts": ["Cephalosporin Antibacterial"],
        },
        {
            "status": "found",
            "generic_name": "sulfamethoxazole",
            "raw_name": "Bactrim DS",
            "related": {"IN": ["sulfamethoxazole", "trimethoprim"]},
            "related_concepts": ["Sulfonamide Antibacterial"],
        },
    ]


def test_contraindication_demo_extracts_patient_triggers():
    assert DEMO_PATH.exists()
    patient = extract_patient_context(DEMO_PATH.read_text())
    assert patient["pregnant"] is True
    assert patient["labs"]["egfr"] == 28
    assert any("anuria" in condition.lower() for condition in patient["conditions"])
    assert "Penicillin (anaphylaxis)" in patient["allergies"]
    assert "Sulfonamide (rash)" in patient["allergies"]


def test_contraindication_demo_parses_medications():
    result = process_input(str(DEMO_PATH))
    names = {
        item["name"].lower() if isinstance(item, dict) else item.lower()
        for item in result["medications"]
    }
    assert "metformin" in names
    assert "lisinopril" in names
    assert "hydrochlorothiazide" in names
    assert "cephalexin" in names
    assert "sulfamethoxazole" in names or any("sulfamethoxazole" in n for n in names)


@patch("backend.services.clinical.contraindication_detection._get_label_sections_for_med")
@patch("backend.services.clinical.allergy_detection._get_label_sections_for_med")
def test_contraindication_demo_safety_reports(mock_allergy_sections, mock_contra_sections):
    def _contra_sections(med, *args, **kwargs):
        name = (med.get("generic_name") or "").lower()
        if name == "metformin":
            return METFORMIN_LABEL
        if name == "lisinopril":
            return LISINOPRIL_LABEL
        if name == "hydrochlorothiazide":
            return HCTZ_ANURIA_LABEL
        return {
            "contraindications": [],
            "warnings": [],
            "boxed_warning": [],
            "hypersensitivity": [],
        }

    mock_contra_sections.side_effect = _contra_sections

    def _allergy_sections(med, *args, **kwargs):
        name = (med.get("generic_name") or "").lower()
        if name == "sulfamethoxazole":
            return {
                "contraindications": [
                    "Contraindicated in patients with a known hypersensitivity to "
                    "trimethoprim or sulfonamides."
                ],
                "warnings": [],
                "boxed_warning": [],
                "hypersensitivity": [],
                "_reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=test-smx",
            }
        if name == "cephalexin":
            return {
                "contraindications": [
                    "Hypersensitivity to cephalexin or other beta-lactam antibiotics "
                    "(penicillins and cephalosporins)."
                ],
                "warnings": [],
                "boxed_warning": [],
                "hypersensitivity": [],
                "_reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=test-cephalexin",
            }
        return {
            "contraindications": [],
            "warnings": [],
            "boxed_warning": [],
            "hypersensitivity": [],
        }

    mock_allergy_sections.side_effect = _allergy_sections
    patient = extract_patient_context(DEMO_PATH.read_text())
    meds = _demo_medications()

    contra = detect_contraindications(meds, patient)
    label_hits = {
        (item["medication"], item["matched_condition"])
        for item in contra["contraindications"]
        if any(ev.get("type") == "label_contraindication" for ev in item.get("evidence", []))
    }
    assert ("metformin", "severe_renal_impairment") in label_hits
    assert ("lisinopril", "pregnancy") in label_hits
    assert ("hydrochlorothiazide", "anuria") in label_hits
    assert ("lisinopril", "severe_renal_impairment") not in label_hits
    assert contra["contraindication_count"] == 3

    allergy = detect_allergy_conflicts(meds, patient["allergies"])
    conflict_meds = {item["medication"] for item in allergy["conflicts"]}
    caution_meds = {item["medication"] for item in allergy["cautions"]}
    # SMX is flagged from DailyMed sulfonamide hypersensitivity language.
    # HCTZ is not flagged without sulfonamide language on its label (no curated crosswalk).
    assert "sulfamethoxazole" in conflict_meds
    assert "hydrochlorothiazide" not in conflict_meds | caution_meds
    assert ("hydrochlorothiazide", "anuria") in label_hits
