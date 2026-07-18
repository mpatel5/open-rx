"""DailyMed monitoring-lab extraction for adaptive intake."""

from backend.services.adaptive.engine import evaluate_adaptive_intake
from backend.services.adaptive.signals import extract_label_signals, extract_monitoring_labs


def _keys(labs):
    return {lab["key"] for lab in labs}


def test_lisinopril_like_label_extracts_creatinine_and_potassium():
    sections = {
        "warnings": [
            "Monitor serum creatinine and potassium periodically. "
            "Lisinopril can cause hyperkalemia. Adjust dose for renal impairment."
        ],
        "dosage_and_administration": [
            "Dosage adjustment is recommended based on creatinine clearance and eGFR."
        ],
        "use_in_specific_populations": [
            "Use caution in patients with renal impairment; monitor renal function."
        ],
    }
    labs = extract_monitoring_labs(sections)
    assert {"creatinine", "potassium"} <= _keys(labs)
    creat = next(lab for lab in labs if lab["key"] == "creatinine")
    assert "renal" in creat["why"].lower()
    pot = next(lab for lab in labs if lab["key"] == "potassium")
    assert "electrolyte" in pot["why"].lower() or "potassium" in pot["why"].lower()


def test_methotrexate_like_label_extracts_cbc_lfts_and_renal():
    sections = {
        "boxed_warning": [
            "WARNING: BONE MARROW SUPPRESSION and HEPATOTOXICITY."
        ],
        "warnings": [
            "Obtain baseline and periodic CBC, liver function tests including "
            "AST, ALT, bilirubin, and albumin, and serum creatinine before and "
            "during methotrexate therapy. Monitor for myelosuppression."
        ],
        "laboratory_tests": [
            "Complete blood count, hepatic enzymes, bilirubin, albumin, and "
            "creatinine should be monitored."
        ],
    }
    signals = extract_label_signals(sections)
    keys = _keys(signals["monitoring_labs"])
    assert {
        "creatinine",
        "ast",
        "alt",
        "bilirubin",
        "albumin",
        "wbc",
        "hemoglobin",
        "platelets",
    } <= keys


def test_warfarin_like_label_extracts_inr():
    sections = {
        "warnings": [
            "Monitor INR regularly. Maintain INR within the therapeutic range."
        ],
        "dosage_and_administration": [
            "Adjust the warfarin dose based on INR results."
        ],
    }
    labs = extract_monitoring_labs(sections)
    assert "inr" in _keys(labs)
    inr = next(lab for lab in labs if lab["key"] == "inr")
    assert "inr" in inr["why"].lower() or "anticoag" in inr["why"].lower()


def test_empty_or_non_monitoring_label_does_not_invent_labs():
    assert extract_monitoring_labs({}) == []
    assert extract_monitoring_labs({"warnings": []}) == []
    # Adverse-event style mention without monitoring / dosing context.
    labs = extract_monitoring_labs(
        {
            "warnings": [
                "In clinical trials, increased creatinine was reported as an "
                "adverse reaction in some patients."
            ]
        }
    )
    assert labs == []

    signals = extract_label_signals({"warnings": ["May cause dizziness or headache."]})
    assert signals["monitoring_labs"] == []
    assert signals["has_label_text"] is True


def test_adaptive_engine_lisinopril_asks_creatinine_and_potassium():
    result = evaluate_adaptive_intake(
        medications=["lisinopril"],
        age=55,
        sex="male",
        label_sections_cache={
            "lisinopril": {
                "warnings": [
                    "Monitor serum creatinine and potassium. "
                    "Adjust dose for renal impairment based on eGFR."
                ],
            }
        },
        dose_documents={},
        fetch_remote=False,
    )
    labs = {
        lab["key"]
        for panel in result["lab_panels"]
        for lab in panel["labs"]
    }
    assert "creatinine" in labs
    assert "potassium" in labs
    assert "egfr" not in labs
    kidney = next(panel for panel in result["lab_panels"] if panel["id"] == "kidney")
    creat = next(lab for lab in kidney["labs"] if lab["key"] == "creatinine")
    assert "renal" in creat["why"].lower()


def test_adaptive_engine_methotrexate_asks_extended_liver_and_cbc():
    result = evaluate_adaptive_intake(
        medications=["methotrexate"],
        age=40,
        sex="female",
        pregnant=False,
        label_sections_cache={
            "methotrexate": {
                "boxed_warning": [
                    "WARNING: BONE MARROW SUPPRESSION and HEPATOTOXICITY."
                ],
                "warnings": [
                    "Monitor CBC, AST, ALT, bilirubin, albumin, and creatinine "
                    "before and during therapy."
                ],
            }
        },
        dose_documents={},
        fetch_remote=False,
    )
    labs = {
        lab["key"]
        for panel in result["lab_panels"]
        for lab in panel["labs"]
    }
    assert {
        "ast",
        "alt",
        "bilirubin",
        "albumin",
        "creatinine",
        "wbc",
        "hemoglobin",
        "platelets",
    } <= labs


def test_adaptive_engine_dedupes_labs_across_medications():
    result = evaluate_adaptive_intake(
        medications=["lisinopril", "methotrexate"],
        age=50,
        sex="female",
        label_sections_cache={
            "lisinopril": {
                "warnings": [
                    "Monitor serum creatinine and potassium. Adjust for renal impairment."
                ],
            },
            "methotrexate": {
                "warnings": [
                    "Monitor creatinine and liver function tests (AST, ALT) periodically."
                ],
            },
        },
        dose_documents={},
        fetch_remote=False,
    )
    creat_rows = [
        lab
        for panel in result["lab_panels"]
        for lab in panel["labs"]
        if lab["key"] == "creatinine"
    ]
    assert len(creat_rows) == 1
    kidney = next(panel for panel in result["lab_panels"] if panel["id"] == "kidney")
    assert len(kidney["reasons"]) >= 2


def test_adaptive_engine_empty_label_asks_no_labs():
    result = evaluate_adaptive_intake(
        medications=["placebo"],
        age=40,
        sex="male",
        label_sections_cache={"placebo": {}},
        dose_documents={},
        fetch_remote=False,
    )
    assert result["lab_panels"] == []
