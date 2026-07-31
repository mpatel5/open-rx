from backend.services.clinical.allergy_detection import _is_plausible_allergen, detect_allergy_conflicts


def test_is_plausible_allergen_rejects_parsing_artifacts():
    assert _is_plausible_allergen("No") is False
    assert _is_plausible_allergen("Pregnant") is False
    assert _is_plausible_allergen("Pregnancy") is False
    assert _is_plausible_allergen("Drug Hypersensitivity") is False
    assert _is_plausible_allergen("Lactation") is False
    assert _is_plausible_allergen("Reaction") is False
    assert _is_plausible_allergen("Allergen") is False
    assert _is_plausible_allergen("eGFR 42 mL/min") is False
    assert _is_plausible_allergen("Sulfonamide antibiotics") is True
    assert _is_plausible_allergen("Penicillin") is True


def test_pdf_table_allergy_headers_are_not_allergies():
    from backend.pipeline.workflow import extract_patient_context

    text = """
Allergies
Allergen
Reaction
Sulfonamide antibiotics
Rash
Medications
Warfarin 5 mg daily
"""
    patient = extract_patient_context(text)
    assert patient["allergies"] == ["Sulfonamide antibiotics"]
    assert "Reaction" not in patient["allergies"]
    assert "Allergen" not in patient["allergies"]


def test_pdf_table_condition_and_medication_headers_are_dropped():
    from backend.pipeline.workflow import (
        _extract_medications_from_named_section,
        extract_patient_context,
    )

    patient = extract_patient_context("""
Conditions
Condition
Heart failure (HFrEF)
Atrial fibrillation
Allergies
Sulfonamide antibiotics
""")
    assert patient["conditions"] == ["Heart failure (HFrEF)", "Atrial fibrillation"]
    assert "Condition" not in patient["conditions"]

    meds = _extract_medications_from_named_section("""
Medications
Medication
Warfarin 5 mg daily
Lisinopril 20 mg daily
Allergies
Penicillin
""")
    assert meds == ["Warfarin 5 mg daily", "Lisinopril 20 mg daily"]
    assert "Medication" not in meds


def test_no_allergy_does_not_match_lisinopril_substring():
    meds = [
        {
            "status": "found",
            "generic_name": "lisinopril",
            "raw_name": "Lisinopril 20 mg",
            "related": {"IN": ["lisinopril"]},
            "related_concepts": ["ACE Inhibitor"],
        }
    ]
    report = detect_allergy_conflicts(meds, ["No"])
    assert report["allergy_conflict_count"] == 0
