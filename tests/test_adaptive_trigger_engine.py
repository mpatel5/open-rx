"""Adaptive trigger engine: DailyMed knowledge × patient context."""

from backend.services.adaptive.engine import evaluate_adaptive_intake


def test_methotrexate_pregnancy_and_hepatotoxicity_followups():
    label_cache = {
        "methotrexate": {
            "boxed_warning": [
                "WARNING: EMBRYO-FETAL TOXICITY, HYPERSENSITIVITY REACTIONS, "
                "BONE MARROW SUPPRESSION, and HEPATOTOXICITY. "
                "Methotrexate can cause embryo-fetal toxicity and fetal death. "
                "Methotrexate can cause severe and fatal hepatotoxicity."
            ],
            "contraindications": [
                "Methotrexate tablets are contraindicated in pregnancy."
            ],
            "warnings": [
                "Monitor liver function tests. Hepatotoxicity may occur. "
                "Bone marrow suppression may occur."
            ],
        }
    }

    result = evaluate_adaptive_intake(
        medications=["methotrexate"],
        age=32,
        sex="female",
        pregnant=True,
        labs={"ast": 200, "alt": 4000},
        label_sections_cache=label_cache,
        dose_documents={},
        fetch_remote=False,
    )

    trigger_types = {t["type"] for t in result["triggers"]}
    assert "pregnancy_contraindication" in trigger_types
    assert "hepatotoxicity_lab_abnormal" in trigger_types

    assert result["follow_ups"], "expected adaptive follow-up questions"
    questions = result["follow_ups"][0]["questions"]
    question_ids = {q["id"] for q in questions}
    prompts = " ".join(q["prompt"].lower() for q in questions)

    assert "currently_taking" in question_ids
    assert "last_dose" in question_ids
    assert "ob_care" in question_ids
    assert "liver_labs_discussed" in question_ids
    assert "methotrexate" in prompts
    assert "obstetrician" in prompts
    assert "liver test" in prompts

    lab_ids = {panel["id"] for panel in result["lab_panels"]}
    assert "liver" in lab_ids


def test_no_followups_without_risk_context():
    result = evaluate_adaptive_intake(
        medications=["acetaminophen"],
        age=45,
        sex="male",
        pregnant=False,
        labs={},
        label_sections_cache={
            "acetaminophen": {
                "warnings": ["Use caution in severe hepatic impairment."],
            }
        },
        dose_documents={},
        fetch_remote=False,
    )
    assert result["follow_ups"] == []
    # Hepatic language alone should still suggest liver labs.
    assert any(panel["id"] == "liver" for panel in result["lab_panels"])


def test_kidney_panel_asks_creatinine_not_egfr():
    result = evaluate_adaptive_intake(
        medications=["metformin"],
        age=60,
        sex="female",
        labs={},
        label_sections_cache={
            "metformin": {
                "warnings": [
                    "Do not use in severe renal impairment. Adjust dose based on eGFR "
                    "and creatinine clearance."
                ],
            }
        },
        dose_documents={},
        fetch_remote=False,
    )
    kidney = next(panel for panel in result["lab_panels"] if panel["id"] == "kidney")
    keys = [lab["key"] for lab in kidney["labs"]]
    assert "creatinine" in keys
    assert "egfr" not in keys


def test_egfr_is_calculated_from_creatinine_for_triggers():
    result = evaluate_adaptive_intake(
        medications=["metformin"],
        age=70,
        sex="female",
        labs={"creatinine": 2.8},
        label_sections_cache={
            "metformin": {
                "warnings": [
                    "Contraindicated in severe renal impairment. Do not use when eGFR "
                    "is below 30. Adjust for creatinine clearance."
                ],
            }
        },
        dose_documents={},
        fetch_remote=False,
    )
    assert result["labs"].get("egfr") is not None
    assert result["labs"]["egfr"] < 30
    assert "renal_lab_abnormal" in {t["type"] for t in result["triggers"]}


def test_acute_therapy_context_from_label_language():
    result = evaluate_adaptive_intake(
        medications=["ciprofloxacin"],
        age=40,
        sex="female",
        pregnant=False,
        label_sections_cache={
            "ciprofloxacin": {
                "warnings": [
                    "Duration of therapy for urinary tract infection is typically 3 days "
                    "for uncomplicated infection. Complete the full course."
                ],
            }
        },
        dose_documents={},
        fetch_remote=False,
    )
    trigger_types = {t["type"] for t in result["triggers"]}
    assert "acute_therapy_context" in trigger_types
    question_ids = {q["id"] for q in result["follow_ups"][0]["questions"]}
    # MIP: course timing matters by default; indication only when labeling says so.
    assert "duration" in question_ids
    assert "start_date" in question_ids
    assert "indication" not in question_ids


def test_indication_question_only_when_label_says_indication_matters():
    result = evaluate_adaptive_intake(
        medications=["ciprofloxacin"],
        age=40,
        sex="female",
        pregnant=False,
        label_sections_cache={
            "ciprofloxacin": {
                "warnings": [
                    "Dosage and administration varies depending on the indication. "
                    "Indicated for the treatment of uncomplicated urinary tract infection "
                    "and skin and skin structure infections. Complete the full course."
                ],
            }
        },
        dose_documents={},
        fetch_remote=False,
    )
    trigger_types = {t["type"] for t in result["triggers"]}
    assert "indication_dependent_therapy" in trigger_types
    question_ids = {q["id"] for q in result["follow_ups"][0]["questions"]}
    assert "indication" in question_ids


def test_chronic_combo_does_not_ask_indication_by_default():
    result = evaluate_adaptive_intake(
        medications=["lisinopril/HCTZ"],
        age=55,
        sex="male",
        label_sections_cache={
            "lisinopril/hctz": {
                "warnings": [
                    "Monitor renal function. Adjust dose for renal impairment."
                ],
            }
        },
        dose_documents={},
        fetch_remote=False,
    )
    question_ids = {
        q["id"]
        for item in result["follow_ups"]
        for q in item.get("questions") or []
    }
    assert "indication" not in question_ids
    # Monitoring language should still surface kidney labs.
    labs = {
        lab["key"]
        for panel in result["lab_panels"]
        for lab in panel["labs"]
    }
    assert "creatinine" in labs
