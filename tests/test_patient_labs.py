"""Tests for patient lab enrichment and regimen-aware lab gap assessment."""

from backend.pipeline.workflow import extract_patient_context
from backend.services.dosing.patient_labs import assess_lab_gaps, enrich_patient_labs
from backend.services.reports.executive_summary import build_key_findings


def _warfarin_regimen() -> list[dict]:
    return [
        {
            "status": "found",
            "generic_name": "warfarin",
            "raw_name": "Warfarin 5 mg",
            "related": {"IN": ["warfarin"]},
            "related_concepts": ["Vitamin K Antagonist"],
        },
        {
            "status": "found",
            "generic_name": "lisinopril",
            "raw_name": "Lisinopril 20 mg",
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
            "generic_name": "metformin",
            "raw_name": "Metformin 1000 mg",
            "related": {"IN": ["metformin"]},
        },
    ]


def test_enrich_patient_labs_computes_egfr_and_crcl_from_demo_text():
    patient = extract_patient_context(
        """
        Age: 76
        Sex: female
        Weight: 154 lbs
        Creatinine: 1.8
        """
    )
    enriched = enrich_patient_labs(patient)
    labs = enriched["labs"]
    assert labs["egfr"] is not None
    assert labs["crcl"] is not None
    assert labs.get("egfr_source") in {"ckd_epi_2021", "documented"}


def test_assess_lab_gaps_flags_missing_inr_potassium_and_renal():
    patient = {"age": 76, "sex": "female", "conditions": ["Hypertension"]}
    assessment = assess_lab_gaps(_warfarin_regimen(), patient)
    missing = {item["lab"] for item in assessment["missing_labs"]}
    assert "inr" in missing
    assert "potassium" in missing
    assert "creatinine" in missing


def test_assess_lab_gaps_resolves_when_labs_present():
    patient = {
        "age": 76,
        "sex": "female",
        "vitals": {"weight_kg": 70},
        "labs": {
            "creatinine": 1.8,
            "egfr": 42,
            "potassium": 5.4,
            "inr": 3.2,
        },
        "conditions": ["Atrial fibrillation", "Chronic kidney disease stage 3"],
    }
    assessment = assess_lab_gaps(_warfarin_regimen(), patient)
    assert assessment["labs_complete_for_regimen"] is True
    assert assessment["renal_function"]["ckd_stage"] == "G3b"
    assert any(item["lab"] == "egfr" for item in assessment["documented_labs"])


def test_assess_lab_gaps_flags_digoxin_level():
    meds = [{
        "status": "found",
        "generic_name": "digoxin",
        "raw_name": "Digoxin 0.125 mg",
        "related": {"IN": ["digoxin"]},
    }]
    patient = {"age": 80, "sex": "male", "labs": {"creatinine": 1.2}}
    assessment = assess_lab_gaps(meds, patient)
    missing = {item["lab"] for item in assessment["missing_labs"]}
    assert "digoxin_level" in missing


def test_key_findings_include_scores_and_missing_labs():
    findings = build_key_findings(
        optimization_report={
            "safety_details": {
                "interaction_count": 6,
                "contraindication_count": 0,
                "allergy_conflicts": 0,
                "renal_dosing_issues": 0,
            },
        },
        pill_burden_report={"tablets_per_day": 11},
        duplicate_therapy_report={"duplicate_therapy_count": 0},
        guideline_report={
            "risk_calculators": [
                {
                    "id": "cha2ds2_vasc",
                    "status": "calculated",
                    "values": {"score": 5},
                },
                {
                    "id": "has_bled",
                    "status": "calculated",
                    "values": {"score": 2},
                },
            ],
        },
        lab_assessment={"missing_labs": [], "renal_function": {"egfr": 42, "ckd_stage": "G3b"}},
        allergy_report={"conflicts": []},
        contraindication_report={"contraindication_count": 0},
        medications=[{"status": "found"}] * 11,
    )
    joined = " | ".join(findings)
    assert "6 clinically significant drug interactions" in joined
    assert "High pill burden (11 tablets/day)" in joined
    assert "No duplicate therapy" in joined
    assert "CHA₂DS₂-VASc = 5" in joined
    assert "HAS-BLED = 2" in joined
    assert "No renal dosing issues identified" in joined


OPENRX_SAMPLE_PDF_TEXT = """OpenRx Sample Patient Input
Field
Value
Patient
Jane Doe
Age
76
Sex
Female
Conditions
Heart failure (HFrEF), Atrial fibrillation, CKD stage 3, Hypertension
Medications
Warfarin 5 mg daily
TMP-SMX DS BID x7 days
Diazepam 5 mg nightly
Lisinopril 20 mg daily
Metoprolol succinate 100 mg daily
Furosemide 40 mg daily
Allergies
Sulfonamide antibiotics
Labs
eGFR 42 mL/min, SCr 1.6 mg/dL, K 4.8 mmol/L
Weight
68 kg
Pregnant
No
Breastfeeding
No
"""


def test_male_patient_cannot_be_pregnant_or_breastfeeding():
    from backend.services.dosing.patient_labs import enrich_patient_labs

    patient = enrich_patient_labs({
        "sex": "male",
        "age": 71,
        "pregnant": True,
        "breastfeeding": True,
        "pregnancy_trimester": 2,
    })
    assert patient["pregnant"] is False
    assert patient["breastfeeding"] is False
    assert "pregnancy_trimester" not in patient


def test_male_patient_txt_pregnant_no_does_not_flag_pregnant():
    text = """
Sex
Male
Age
71
Pregnant
No
Breastfeeding
No
"""
    patient = extract_patient_context(text)
    assert patient["sex"] == "male"
    assert patient["pregnant"] is False
    assert patient["breastfeeding"] is False


def test_openrx_sample_pdf_patient_context_parsing():
    patient = extract_patient_context(OPENRX_SAMPLE_PDF_TEXT)
    assert patient["name"] == "Jane Doe"
    assert patient["age"] == 76
    assert patient["sex"] == "female"
    assert patient["pregnant"] is False
    assert patient["breastfeeding"] is False
    assert patient["allergies"] == ["Sulfonamide antibiotics"]
    assert patient["labs"]["egfr"] == 42.0
    assert patient["labs"]["creatinine"] == 1.6
    assert patient["labs"]["potassium"] == 4.8


def test_openrx_sample_pdf_potassium_not_flagged_missing():
    patient = extract_patient_context(OPENRX_SAMPLE_PDF_TEXT)
    meds = [
        {"status": "found", "generic_name": "lisinopril", "raw_name": "Lisinopril 20 mg daily"},
        {"status": "found", "generic_name": "furosemide", "raw_name": "Furosemide 40 mg daily"},
    ]
    assessment = assess_lab_gaps(meds, patient)
    missing = {item["lab"] for item in assessment["missing_labs"]}
    assert "potassium" not in missing
    assert any(item["lab"] == "potassium" for item in assessment["documented_labs"])


def test_openrx_sample_pdf_medication_section_extraction():
    from backend.pipeline.workflow import _extract_medications

    medications, method = _extract_medications(OPENRX_SAMPLE_PDF_TEXT)
    raw_lines = [item.get("raw_line") or item.get("name") for item in medications]
    assert method == "medication_section"
    assert any("Warfarin" in line for line in raw_lines)
    assert any("TMP-SMX" in line for line in raw_lines)
    assert not any("eGFR" in line for line in raw_lines)


def test_nightly_sig_parses_as_qhs_and_evening_schedule():
    from backend.services.normalization.sig_parser import parse_medication_sig
    from backend.services.optimization.pill_burden import score_pill_burden

    sig = parse_medication_sig("Diazepam 5 mg nightly")
    assert sig["frequency"] == "QHS"
    assert sig["estimated_daily_dose_mg"] == 5.0

    report = score_pill_burden([
        {"status": "found", "raw_name": "Diazepam 5 mg nightly", "generic_name": "diazepam", "sig": sig},
        {"status": "found", "raw_name": "Lisinopril 20 mg daily", "generic_name": "lisinopril"},
    ])
    assert report["daily_schedule"]["evening"] == 1
    assert report["daily_schedule"]["morning"] == 1
