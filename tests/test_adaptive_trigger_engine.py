"""Adaptive trigger engine: DailyMed knowledge × patient context."""

from unittest.mock import patch

from backend.services.adaptive.engine import evaluate_adaptive_intake
from backend.services.adaptive.questions import questions_for_triggers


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


@patch("backend.services.evidence.medlineplus.fetch_medlineplus_drug", return_value=None)
def test_allergy_followups_for_penicillin_and_sulfa_class_chip(_mock_mp):
    """
    Any med that conflicts with a stored allergy gets the standard allergy
    follow-up set — including class chips like "Sulfa antibiotics" × Bactrim,
    not only same-name substring matches like Penicillin × Penicillin G.
    """
    label_cache = {
        "penicillin g sodium": {
            "contraindications": [
                "Contraindicated in patients with a history of hypersensitivity "
                "to penicillin."
            ],
            "warnings": [],
        },
        "sulfamethoxazole/tmp ds": {
            "contraindications": [
                "Contraindicated in patients with a known hypersensitivity to "
                "sulfonamides."
            ],
            "warnings": [
                "Duration of therapy is typically 10 to 14 days. Complete the "
                "full course. Dosage and administration varies depending on "
                "the indication."
            ],
        },
        "lisinopril": {
            "boxed_warning": [
                "WARNING: FETAL TOXICITY. When pregnancy is detected, "
                "discontinue lisinopril as soon as possible."
            ],
            "contraindications": ["Do not use in pregnancy."],
            "warnings": [],
        },
    }
    allergies = [
        {
            "allergy": "Penicillin",
            "input_method": "label_derived_option",
            "source": "DailyMed",
        },
        {
            "allergy": "Sulfa antibiotics",
            "input_method": "label_derived_option",
            "source": "DailyMed",
        },
    ]

    result = evaluate_adaptive_intake(
        medications=[
            "Penicillin G Sodium",
            "Lisinopril",
            "Sulfamethoxazole/TMP DS",
        ],
        age=28,
        sex="female",
        pregnant=True,
        allergies=allergies,
        label_sections_cache=label_cache,
        dose_documents={},
        fetch_remote=False,
    )

    by_med = {item["medication"].lower(): item for item in result["follow_ups"]}
    triggers_by_med: dict[str, set[str]] = {}
    for trigger in result["triggers"]:
        key = trigger["medication"].lower()
        triggers_by_med.setdefault(key, set()).add(trigger["type"])

    penicillin = by_med["penicillin g sodium"]
    bactrim = next(
        item
        for key, item in by_med.items()
        if "sulfamethoxazole" in key
    )
    lisinopril = by_med["lisinopril"]

    assert "severe_allergy_conflict" in triggers_by_med["penicillin g sodium"]
    assert "severe_allergy_conflict" in {
        t for key, types in triggers_by_med.items() if "sulfamethoxazole" in key for t in types
    }
    assert "severe_allergy_conflict" not in triggers_by_med["lisinopril"]
    assert "pregnancy_contraindication" in triggers_by_med["lisinopril"]

    pen_ids = {q["id"] for q in penicillin["questions"]}
    assert {
        "allergy_reaction",
        "allergy_timing",
        "allergy_emergency",
        "allergy_when",
        "allergy_rechallenge",
        "currently_taking",
        "allergy_clinician_aware",
        "last_dose",
    } <= pen_ids
    assert any("allergy related to" in q["prompt"].lower() for q in penicillin["questions"])
    assert any(q.get("multi") for q in penicillin["questions"] if q["id"] == "allergy_reaction")

    bactrim_ids = {q["id"] for q in bactrim["questions"]}
    assert {
        "allergy_reaction",
        "allergy_timing",
        "allergy_emergency",
        "allergy_when",
        "allergy_rechallenge",
        "currently_taking",
        "allergy_clinician_aware",
        "last_dose",
        "indication",
        "start_date",
        "duration",
    } <= bactrim_ids
    assert any("allergy related to" in q["prompt"].lower() for q in bactrim["questions"])
    # Course continues immediately after allergy last_dose for the same med.
    bactrim_order = [q["id"] for q in bactrim["questions"]]
    assert (
        bactrim_order.index("last_dose")
        < bactrim_order.index("indication")
        < bactrim_order.index("start_date")
        < bactrim_order.index("duration")
    )

    lisinopril_ids = {q["id"] for q in lisinopril["questions"]}
    assert "currently_taking" in lisinopril_ids
    assert "ob_care" in lisinopril_ids
    assert "allergy_clinician_aware" not in lisinopril_ids
    assert "allergy_reaction" not in lisinopril_ids


def test_allergy_and_pregnancy_questions_dedupe_currently_taking():
    """Overlapping still-taking / last-dose prompts merge across trigger types."""
    questions = questions_for_triggers(
        "Methotrexate",
        ["pregnancy_contraindication", "severe_allergy_conflict"],
    )
    ids = [q["id"] for q in questions]
    assert ids.count("currently_taking") == 1
    assert ids.count("last_dose") == 1
    currently = next(q for q in questions if q["id"] == "currently_taking")
    # Shared still-taking prompt stays short when allergy + pregnancy both fire.
    assert currently["prompt"] == "Are you currently taking Methotrexate?"
    assert "allergy related to" not in currently["prompt"].lower()
    assert "this medication" not in currently["prompt"].lower()
    assert "allergy_clinician_aware" in ids
    assert "allergy_reaction" in ids
    assert "ob_care" in ids
    ob = next(q for q in questions if q["id"] == "ob_care")
    assert ob["prompt"] == "Are you currently under the care of an obstetrician (OB/GYN)?"
    # Deep-dive precedes the still-taking trio.
    assert ids.index("allergy_reaction") < ids.index("currently_taking")


def test_allergy_when_and_start_date_wording():
    questions = questions_for_triggers(
        "Bactrim",
        ["severe_allergy_conflict", "acute_therapy_context"],
    )
    when = next(q for q in questions if q["id"] == "allergy_when")
    assert when["prompt"] == "About when did this reaction occur?"
    currently = next(q for q in questions if q["id"] == "currently_taking")
    assert currently["prompt"] == "Are you currently taking Bactrim?"
    start = next(q for q in questions if q["id"] == "start_date")
    assert start["prompt"] == "When did you start taking Bactrim?"
    assert start.get("type") != "date"
    assert start["options"] == [
        "Today",
        "Yesterday",
        "Within the past week",
        "More than a week ago",
        "I don't remember",
        "Pick an exact date",
    ]
    ids = [q["id"] for q in questions]
    assert ids.index("last_dose") < ids.index("start_date")


def test_allergy_deep_dive_skipped_when_already_answered_for_med():
    questions = questions_for_triggers(
        "Penicillin G",
        ["severe_allergy_conflict"],
        answered_ids={
            "allergy_reaction",
            "allergy_timing",
            "allergy_emergency",
            "allergy_when",
            "allergy_rechallenge",
        },
    )
    ids = {q["id"] for q in questions}
    assert "allergy_reaction" not in ids
    assert "currently_taking" in ids
    assert "allergy_clinician_aware" in ids
    assert "last_dose" in ids


def test_course_questions_follow_allergy_last_dose():
    """When allergy + acute + indication fire, course continues after #8 last_dose."""
    questions = questions_for_triggers(
        "Bactrim",
        [
            "severe_allergy_conflict",
            "indication_dependent_therapy",
            "acute_therapy_context",
        ],
    )
    ids = [q["id"] for q in questions]
    assert ids.index("allergy_reaction") < ids.index("currently_taking")
    assert ids.index("currently_taking") < ids.index("allergy_clinician_aware")
    assert ids.index("allergy_clinician_aware") < ids.index("last_dose")
    assert ids.index("last_dose") < ids.index("indication")
    assert ids.index("indication") < ids.index("start_date")
    assert ids.index("start_date") < ids.index("duration")
