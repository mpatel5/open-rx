from backend.services.safety.allergies import _is_plausible_allergen, check_allergy_conflicts


def test_is_plausible_allergen_rejects_parsing_artifacts():
    assert _is_plausible_allergen("No") is False
    assert _is_plausible_allergen("Pregnant") is False
    assert _is_plausible_allergen("eGFR 42 mL/min") is False
    assert _is_plausible_allergen("Sulfonamide antibiotics") is True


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
    report = check_allergy_conflicts(meds, ["No"])
    assert report["allergy_conflict_count"] == 0
