"""Conversational case extraction — heuristic path (no live Groq required)."""

from backend.services.llm.clinical_llm import extract_case_from_text, _heuristic_case_extract


def test_heuristic_extracts_age_sex_meds_and_labs():
    text = (
        "78 year old female with atrial fibrillation and diabetes on "
        "warfarin 5 mg daily, metformin 1000 mg BID. eGFR 45."
    )
    result = _heuristic_case_extract(text)
    assert result["age"] == 78
    assert result["sex"] == "female"
    assert any("warfarin" in m.lower() for m in result["medications"])
    assert result["labs"].get("egfr") == 45.0
    assert "Atrial fibrillation" in result["conditions"]


def test_heuristic_extracts_bare_drug_name_lines():
    result = _heuristic_case_extract("lisopril\nmehotrate\n68")
    assert result["age"] == 68
    meds = [m.lower() for m in result["medications"]]
    assert "lisopril" in meds
    assert "mehotrate" in meds


def test_extract_case_from_text_returns_structure():
    result = extract_case_from_text("Patient on lisinopril 20 mg daily")
    assert "medications" in result
    assert "llm_available" in result
