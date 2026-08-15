"""Adaptive trigger engine: DailyMed knowledge × patient context."""

from unittest.mock import patch

from backend.services.adaptive.engine import evaluate_adaptive_intake, interview_medication_label
from backend.services.adaptive.questions import (
    ALLERGY_HISTORY,
    CARE_COORDINATION,
    CURRENT_USE,
    INDICATION,
    PREGNANCY_EXPOSURE,
    SCOPE_MEDICATION,
    SCOPE_PATIENT,
    UI_SECTION_ALLERGY_HISTORY,
    UI_SECTION_CARE_COORDINATION,
    UI_SECTION_CURRENT_EXPOSURE,
    questions_for_triggers,
)


def _ids(questions):
    return [q["id"] for q in questions]


def _by_med(follow_ups):
    return {
        (item.get("medication") or item.get("id") or "").lower(): item
        for item in follow_ups
    }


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
            "dosage_and_administration": [
                "Dosage and administration varies depending on the indication. "
                "Indicated for the treatment of rheumatoid arthritis and psoriasis."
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

    by = _by_med(result["follow_ups"])
    assert "patient" in by
    patient_ids = {q["id"] for q in by["patient"]["questions"]}
    assert patient_ids == {"ob_care"}
    ob = by["patient"]["questions"][0]
    assert ob["prompt"] == (
        "Are you currently under the care of an obstetrician (OB/GYN)?"
    )
    assert ob["scope"] == SCOPE_PATIENT
    assert ob["provenance"]["scope"] == SCOPE_PATIENT
    assert ob["provenance"]["question_group"] == PREGNANCY_EXPOSURE
    assert ob["provenance"]["medication"] is None

    med = by["methotrexate"]
    questions = med["questions"]
    question_ids = {q["id"] for q in questions}
    prompts = " ".join(q["prompt"].lower() for q in questions)

    assert "currently_taking" in question_ids
    assert "last_dose" in question_ids
    assert "indication" in question_ids  # indication_dependent signal
    assert "ob_care" not in question_ids  # patient-level only
    assert "liver_labs_discussed" in question_ids
    assert "methotrexate" in prompts
    assert "liver test" in prompts

    currently = next(q for q in questions if q["id"] == "currently_taking")
    assert currently["provenance"]["trigger_type"]
    assert currently["provenance"]["question_group"]
    assert currently["scope"] == SCOPE_MEDICATION

    lab_ids = {panel["id"] for panel in result["lab_panels"]}
    assert "liver" in lab_ids


def test_lisinopril_vs_methotrexate_pregnancy_tailoring():
    """Same pregnancy category must not clone identical unnecessary question sets."""
    label_cache = {
        "lisinopril": {
            "boxed_warning": [
                "WARNING: FETAL TOXICITY. When pregnancy is detected, "
                "discontinue lisinopril as soon as possible."
            ],
            "contraindications": ["Do not use in pregnancy."],
            "warnings": [],
        },
        "methotrexate": {
            "boxed_warning": [
                "WARNING: EMBRYO-FETAL TOXICITY. Methotrexate can cause "
                "embryo-fetal toxicity and fetal death."
            ],
            "contraindications": [
                "Methotrexate tablets are contraindicated in pregnancy."
            ],
            "dosage_and_administration": [
                "Dosage and administration varies depending on the indication. "
                "Indicated for the treatment of rheumatoid arthritis."
            ],
        },
    }

    result = evaluate_adaptive_intake(
        medications=["Lisinopril", "Methotrexate"],
        age=30,
        sex="female",
        pregnant=True,
        label_sections_cache=label_cache,
        dose_documents={},
        fetch_remote=False,
    )

    by = _by_med(result["follow_ups"])
    assert "patient" in by
    patient_ids = _ids(by["patient"]["questions"])
    assert patient_ids.count("ob_care") == 1
    assert len(patient_ids) == 1

    lisinopril_ids = _ids(by["lisinopril"]["questions"])
    mtx_ids = _ids(by["methotrexate"]["questions"])

    # Pregnancy alone → exposure trio without indication.
    assert "currently_taking" in lisinopril_ids
    assert "last_dose" in lisinopril_ids
    assert "indication" not in lisinopril_ids
    assert "ob_care" not in lisinopril_ids
    assert lisinopril_ids.count("currently_taking") == 1

    # MTX also indication-dependent → can get indication; not identical to lisinopril.
    assert "currently_taking" in mtx_ids
    assert "last_dose" in mtx_ids
    assert "indication" in mtx_ids
    assert "ob_care" not in mtx_ids
    assert set(lisinopril_ids) != set(mtx_ids)

    for q in by["lisinopril"]["questions"]:
        assert "provenance" in q
        assert q["provenance"]["medication"] == "Lisinopril"
        assert q["provenance"]["trigger_type"] == "pregnancy_contraindication"
        assert q["provenance"]["scope"] == SCOPE_MEDICATION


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


def test_kidney_panel_asks_creatinine_and_egfr():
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
    assert "egfr" in keys
    assert "crcl" not in keys


def test_kidney_panel_asks_weight_after_creatinine():
    """Weight is only requested once creatinine is known (for CrCl)."""
    base = dict(
        medications=["metformin"],
        age=60,
        sex="female",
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
    before = evaluate_adaptive_intake(**base, labs={})
    kidney_before = next(panel for panel in before["lab_panels"] if panel["id"] == "kidney")
    assert "weight_kg" not in [lab["key"] for lab in kidney_before["labs"]]

    after = evaluate_adaptive_intake(**base, labs={"creatinine": 1.4})
    kidney_after = next(panel for panel in after["lab_panels"] if panel["id"] == "kidney")
    keys = [lab["key"] for lab in kidney_after["labs"]]
    assert "weight_kg" in keys

    with_weight = evaluate_adaptive_intake(
        **base, labs={"creatinine": 1.4}, weight_kg=70
    )
    kidney_done = next(
        panel for panel in with_weight["lab_panels"] if panel["id"] == "kidney"
    )
    assert "weight_kg" not in [lab["key"] for lab in kidney_done["labs"]]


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

    by_med = _by_med(result["follow_ups"])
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

    # Patient-level OB once (not under lisinopril).
    assert "patient" in by_med
    assert {q["id"] for q in by_med["patient"]["questions"]} == {"ob_care"}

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
    # Allergy order: HISTORY → currently → indication → course → last_dose → clinician.
    bactrim_order = [q["id"] for q in bactrim["questions"]]
    assert bactrim_order.index("allergy_reaction") < bactrim_order.index("currently_taking")
    assert bactrim_order.index("currently_taking") < bactrim_order.index("indication")
    assert bactrim_order.index("indication") < bactrim_order.index("start_date")
    assert bactrim_order.index("start_date") < bactrim_order.index("duration")
    assert bactrim_order.index("duration") < bactrim_order.index("last_dose")
    assert bactrim_order.index("last_dose") < bactrim_order.index("allergy_clinician_aware")

    # Section headers for the allergy interview groups.
    by_id = {q["id"]: q for q in bactrim["questions"]}
    assert by_id["allergy_reaction"]["ui_section"] == UI_SECTION_ALLERGY_HISTORY
    assert by_id["currently_taking"]["ui_section"] == UI_SECTION_CURRENT_EXPOSURE
    assert by_id["last_dose"]["ui_section"] == UI_SECTION_CURRENT_EXPOSURE
    assert by_id["indication"]["ui_section"] == UI_SECTION_CURRENT_EXPOSURE
    assert by_id["allergy_clinician_aware"]["ui_section"] == UI_SECTION_CARE_COORDINATION
    assert by_id["allergy_clinician_aware"]["question_group"] == CARE_COORDINATION
    assert "Sulfa antibiotics" in by_id["allergy_reaction"]["prompt"]
    assert "Bactrim" in (bactrim.get("display_medication") or "")

    # Provenance on allergy + course questions.
    for q in bactrim["questions"]:
        assert q["provenance"]["medication"]
        assert q["provenance"]["trigger_type"]
        assert q["provenance"]["question_group"]
        assert q["provenance"]["scope"] == SCOPE_MEDICATION
        assert q["provenance"]["reason"]

    reaction = next(q for q in bactrim["questions"] if q["id"] == "allergy_reaction")
    assert reaction["provenance"]["question_group"] == ALLERGY_HISTORY
    assert reaction["provenance"]["dailymed_section"] == "contraindications"

    lisinopril_ids = {q["id"] for q in lisinopril["questions"]}
    assert "currently_taking" in lisinopril_ids
    assert "last_dose" in lisinopril_ids
    assert "ob_care" not in lisinopril_ids
    assert "allergy_clinician_aware" not in lisinopril_ids
    assert "allergy_reaction" not in lisinopril_ids
    assert "indication" not in lisinopril_ids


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
    assert ob["scope"] == SCOPE_PATIENT
    # Deep-dive precedes the still-taking trio.
    assert ids.index("allergy_reaction") < ids.index("currently_taking")
    # Allergy exposure order: currently_taking → last_dose → clinician aware.
    assert ids.index("currently_taking") < ids.index("last_dose")
    assert ids.index("last_dose") < ids.index("allergy_clinician_aware")


def test_allergy_when_and_start_date_wording():
    questions = questions_for_triggers(
        "Bactrim",
        ["severe_allergy_conflict", "acute_therapy_context"],
        medication_display="Sulfamethoxazole and Trimethoprim (Bactrim DS)",
    )
    when = next(q for q in questions if q["id"] == "allergy_when")
    assert when["prompt"] == "About when did this reaction occur?"
    currently = next(q for q in questions if q["id"] == "currently_taking")
    assert currently["prompt"] == (
        "Are you currently taking Sulfamethoxazole and Trimethoprim (Bactrim DS)?"
    )
    start = next(q for q in questions if q["id"] == "start_date")
    assert start["prompt"] == (
        "When did you start taking Sulfamethoxazole and Trimethoprim (Bactrim DS)?"
    )
    assert start.get("type") != "date"
    assert start["options"] == [
        "I have not started taking it yet",
        "Today",
        "Yesterday",
        "Within the past week",
        "Within the past month",
        "More than a month ago",
        "I don't remember",
        "Pick an exact date",
    ]
    last = next(q for q in questions if q["id"] == "last_dose")
    assert last["options"] == [
        "Today",
        "Yesterday",
        "Within the past week",
        "Within the past month",
        "More than a month ago",
        "I don't remember",
        "Pick an exact date",
    ]
    ids = [q["id"] for q in questions]
    assert ids.index("start_date") < ids.index("last_dose")
    assert ids.index("duration") < ids.index("last_dose")
    assert ids.index("last_dose") < ids.index("allergy_clinician_aware")
    assert start["ui_section"] == UI_SECTION_CURRENT_EXPOSURE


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


def test_course_questions_follow_allergy_currently_taking():
    """When allergy + acute + indication fire: HISTORY → exposure/course → care."""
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
    assert ids.index("currently_taking") < ids.index("indication")
    assert ids.index("indication") < ids.index("start_date")
    assert ids.index("start_date") < ids.index("duration")
    assert ids.index("duration") < ids.index("last_dose")
    assert ids.index("last_dose") < ids.index("allergy_clinician_aware")
    assert next(q for q in questions if q["id"] == "allergy_clinician_aware")[
        "ui_section"
    ] == UI_SECTION_CARE_COORDINATION


@patch("backend.services.evidence.medlineplus.fetch_medlineplus_drug", return_value=None)
def test_sulfa_only_allergy_deep_dive_targets_bactrim_not_penicillins(_mock_mp):
    """Sulfa chip alone → SMX/TMP allergy interview; Pen V / cephalexin stay acute-only."""
    label_cache = {
        "penicillin v potassium": {
            "warnings": [
                "Duration of therapy is typically 10 days. Complete the full course."
            ],
        },
        "cephalexin": {
            "dosage_and_administration": [
                "Dosage and administration varies depending on the indication."
            ],
        },
        "sulfamethoxazole and trimethoprim": {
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
    }
    allergies = [
        {
            "allergy": "Sulfa antibiotics",
            "input_method": "label_derived_option",
            "source": "DailyMed",
        }
    ]
    result = evaluate_adaptive_intake(
        medications=[
            "Penicillin V Potassium",
            "Cephalexin",
            "Sulfamethoxazole and Trimethoprim",
        ],
        age=35,
        sex="female",
        allergies=allergies,
        label_sections_cache=label_cache,
        dose_documents={},
        fetch_remote=False,
    )
    by_med = _by_med(result["follow_ups"])
    triggers_by_med: dict[str, set[str]] = {}
    for trigger in result["triggers"]:
        key = trigger["medication"].lower()
        triggers_by_med.setdefault(key, set()).add(trigger["type"])

    assert "severe_allergy_conflict" not in triggers_by_med.get(
        "penicillin v potassium", set()
    )
    assert "severe_allergy_conflict" not in triggers_by_med.get("cephalexin", set())
    assert "severe_allergy_conflict" in triggers_by_med.get(
        "sulfamethoxazole and trimethoprim", set()
    )

    pen = by_med.get("penicillin v potassium") or {}
    ceph = by_med.get("cephalexin") or {}
    bactrim = by_med["sulfamethoxazole and trimethoprim"]

    pen_ids = {q["id"] for q in (pen.get("questions") or [])}
    ceph_ids = {q["id"] for q in (ceph.get("questions") or [])}
    assert "allergy_reaction" not in pen_ids
    assert "allergy_clinician_aware" not in pen_ids
    assert "allergy_reaction" not in ceph_ids
    assert "allergy_clinician_aware" not in ceph_ids

    reaction = next(q for q in bactrim["questions"] if q["id"] == "allergy_reaction")
    assert "Sulfa antibiotics" in reaction["prompt"]
    assert "penicillin" not in reaction["prompt"].lower()
    assert bactrim["display_medication"] == (
        "Sulfamethoxazole and Trimethoprim (Bactrim DS)"
    )
    assert interview_medication_label("Bactrim DS").startswith(
        "Sulfamethoxazole and Trimethoprim"
    )

    # Allergy-conflicted Bactrim precedes acute-only penicillins in the queue.
    med_blocks = [
        b for b in result["follow_ups"] if b.get("scope") == "medication"
    ]
    assert med_blocks[0]["medication"].lower() == (
        "sulfamethoxazole and trimethoprim"
    )


@patch(
    "backend.services.evidence.medlineplus.fetch_medlineplus_drug",
    return_value={
        "found": True,
        "title": "Amoxicillin",
        "document_title": "Amoxicillin",
        "reference_url": "https://medlineplus.gov/druginfo/meds/a685001.html",
        "summary_excerpt": (
            "Tell your doctor if you are allergic to penicillin or cephalosporin antibiotics."
        ),
        "is_drug_page": True,
    },
)
def test_medlineplus_only_allergy_conflict_drives_adaptive_followup(_mock_mp):
    """Empty DailyMed + MedlinePlus allergen warning still counts as allergy conflict."""
    label_cache = {
        "amoxicillin": {
            "contraindications": ["No drug-specific contraindications listed."],
            "warnings": [],
            "hypersensitivity": [],
        },
    }
    allergies = [
        {
            "allergy": "Penicillin",
            "input_method": "label_derived_option",
            "source": "DailyMed",
        }
    ]
    with patch(
        "backend.services.clinical.allergy_detection._expand_allergy_via_rxnorm",
        return_value=({"penicillin"}, {"penicillin", "penicillins"}, set()),
    ):
        result = evaluate_adaptive_intake(
            medications=["Amoxicillin"],
            age=35,
            sex="female",
            allergies=allergies,
            label_sections_cache=label_cache,
            dose_documents={},
            fetch_remote=False,
        )
    triggers = {t["type"] for t in result["triggers"]}
    assert "severe_allergy_conflict" in triggers
    by_med = _by_med(result["follow_ups"])
    amox = by_med["amoxicillin"]
    ids = {q["id"] for q in amox["questions"]}
    assert "allergy_reaction" in ids
    assert "allergy_clinician_aware" in ids


@patch("backend.services.evidence.medlineplus.fetch_medlineplus_drug", return_value=None)
def test_penicillin_chip_only_does_not_interview_smx_tmp(_mock_mp):
    """Penicillin chip × SMX/TMP → no sulfa/allergy interview (chip must match med)."""
    label_cache = {
        "sulfamethoxazole and trimethoprim": {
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
        "penicillin v potassium": {
            "contraindications": [
                "Contraindicated in patients with a history of hypersensitivity "
                "to penicillin."
            ],
            "warnings": [
                "Duration of therapy is typically 10 days. Complete the full course."
            ],
        },
    }
    allergies = [
        {
            "allergy": "Penicillin",
            "input_method": "label_derived_option",
            "source": "DailyMed",
        }
    ]
    result = evaluate_adaptive_intake(
        medications=[
            "Sulfamethoxazole and Trimethoprim",
            "Penicillin V Potassium",
        ],
        age=40,
        sex="female",
        allergies=allergies,
        label_sections_cache=label_cache,
        dose_documents={},
        fetch_remote=False,
    )
    by_med = _by_med(result["follow_ups"])
    triggers_by_med: dict[str, set[str]] = {}
    for trigger in result["triggers"]:
        key = trigger["medication"].lower()
        triggers_by_med.setdefault(key, set()).add(trigger["type"])

    assert "severe_allergy_conflict" not in triggers_by_med.get(
        "sulfamethoxazole and trimethoprim", set()
    )
    assert "severe_allergy_conflict" in triggers_by_med.get(
        "penicillin v potassium", set()
    )

    smx = by_med.get("sulfamethoxazole and trimethoprim") or {}
    smx_ids = {q["id"] for q in (smx.get("questions") or [])}
    assert "allergy_reaction" not in smx_ids
    assert "allergy_clinician_aware" not in smx_ids

    pen = by_med["penicillin v potassium"]
    reaction = next(q for q in pen["questions"] if q["id"] == "allergy_reaction")
    assert "Penicillin" in reaction["prompt"]
    assert "sulfa" not in reaction["prompt"].lower()

    # Allergy-conflicted med precedes non-allergy med even when listed later.
    med_blocks = [
        b for b in result["follow_ups"] if b.get("scope") == "medication"
    ]
    assert med_blocks[0]["medication"].lower() == "penicillin v potassium"
    assert "sulfamethoxazole" in med_blocks[1]["medication"].lower()


@patch("backend.services.evidence.medlineplus.fetch_medlineplus_drug", return_value=None)
def test_allergy_conflict_meds_asked_before_non_allergy_meds(_mock_mp):
    """
    Selected allergy chip × DailyMed match → that med's interview block comes
    before meds that only have pregnancy / acute / indication triggers.
    """
    label_cache = {
        "penicillin v potassium": {
            "contraindications": [
                "Contraindicated in patients with a history of hypersensitivity "
                "to penicillin."
            ],
            "warnings": [
                "Duration of therapy is typically 10 days. Complete the full course."
            ],
        },
        "sulfamethoxazole and trimethoprim": {
            "contraindications": [
                "Contraindicated in patients with a known hypersensitivity to "
                "sulfonamides."
            ],
            "warnings": [
                "Duration of therapy is typically 10 to 14 days. Complete the "
                "full course. Dosage and administration varies depending on "
                "the indication."
            ],
            "boxed_warning": [
                "WARNING: EMBRYO-FETAL TOXICITY. Sulfamethoxazole and "
                "trimethoprim may cause fetal harm."
            ],
        },
    }
    shared_meds = [
        "Penicillin V Potassium",
        "Sulfamethoxazole and Trimethoprim",
    ]

    # Penicillin chip only → Pen V allergy interview first, then Bactrim.
    pen_only = evaluate_adaptive_intake(
        medications=shared_meds,
        age=30,
        sex="female",
        pregnant=True,
        allergies=[
            {
                "allergy": "Penicillin",
                "input_method": "label_derived_option",
                "source": "DailyMed",
            }
        ],
        answered_question_ids=["ob_care"],
        label_sections_cache=label_cache,
        dose_documents={},
        fetch_remote=False,
    )
    pen_meds = [
        b["medication"].lower()
        for b in pen_only["follow_ups"]
        if b.get("scope") == "medication"
    ]
    assert pen_meds[0] == "penicillin v potassium"
    assert "sulfamethoxazole" in pen_meds[1]
    assert "patient" not in _by_med(pen_only["follow_ups"])  # OB already answered

    # Sulfa chip only → Bactrim allergy interview first (even if listed second).
    sulfa_only = evaluate_adaptive_intake(
        medications=shared_meds,
        age=30,
        sex="female",
        pregnant=True,
        allergies=[
            {
                "allergy": "Sulfa antibiotics",
                "input_method": "label_derived_option",
                "source": "DailyMed",
            }
        ],
        answered_question_ids=["ob_care"],
        label_sections_cache=label_cache,
        dose_documents={},
        fetch_remote=False,
    )
    sulfa_meds = [
        b["medication"].lower()
        for b in sulfa_only["follow_ups"]
        if b.get("scope") == "medication"
    ]
    assert "sulfamethoxazole" in sulfa_meds[0]
    assert sulfa_meds[1] == "penicillin v potassium"

    # Both chips → both allergy blocks precede any non-allergy; regimen order
    # among allergy-conflicted meds is preserved (Pen V then Bactrim).
    both = evaluate_adaptive_intake(
        medications=shared_meds,
        age=30,
        sex="female",
        allergies=[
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
        ],
        label_sections_cache=label_cache,
        dose_documents={},
        fetch_remote=False,
    )
    both_meds = [
        b["medication"].lower()
        for b in both["follow_ups"]
        if b.get("scope") == "medication"
    ]
    assert both_meds[0] == "penicillin v potassium"
    assert "sulfamethoxazole" in both_meds[1]


@patch("backend.services.evidence.medlineplus.fetch_medlineplus_drug", return_value=None)
def test_no_allergy_chip_means_no_allergy_interview_for_pen_v(_mock_mp):
    """Pen V acute course without a Penicillin chip → course only, no allergy deep-dive."""
    label_cache = {
        "penicillin v potassium": {
            "warnings": [
                "Duration of therapy is typically 10 days. Complete the full course."
            ],
        },
    }
    result = evaluate_adaptive_intake(
        medications=["Penicillin V Potassium"],
        age=40,
        sex="female",
        allergies=[],
        label_sections_cache=label_cache,
        dose_documents={},
        fetch_remote=False,
    )
    trigger_types = {t["type"] for t in result["triggers"]}
    assert "severe_allergy_conflict" not in trigger_types
    by_med = _by_med(result["follow_ups"])
    pen = by_med.get("penicillin v potassium") or {}
    ids = {q["id"] for q in (pen.get("questions") or [])}
    assert "allergy_reaction" not in ids
    assert "allergy_clinician_aware" not in ids
    # Acute course may still ask start/duration when labeling signals it.
    assert ids <= {"start_date", "duration", "indication", "currently_taking", "last_dose"}


@patch("backend.services.evidence.medlineplus.fetch_medlineplus_drug", return_value=None)
def test_allergy_history_once_per_allergen_exposure_per_med(_mock_mp):
    """HISTORY is once-per-allergen; currently_taking / last_dose stay per-med."""
    label_cache = {
        "penicillin g sodium": {
            "contraindications": [
                "Contraindicated in patients with a history of hypersensitivity "
                "to penicillin."
            ],
        },
        "amoxicillin": {
            "contraindications": [
                "Contraindicated in patients with a history of hypersensitivity "
                "to penicillin."
            ],
        },
    }
    allergies = [
        {
            "allergy": "Penicillin",
            "input_method": "label_derived_option",
            "source": "DailyMed",
        }
    ]

    # First pass: Pen G collects HISTORY.
    first = evaluate_adaptive_intake(
        medications=["Penicillin G Sodium", "Amoxicillin"],
        age=40,
        sex="female",
        allergies=allergies,
        label_sections_cache=label_cache,
        dose_documents={},
        fetch_remote=False,
    )
    by = _by_med(first["follow_ups"])
    pen = by["penicillin g sodium"]
    amox = by["amoxicillin"]
    # Within one evaluation, HISTORY schedules for the first allergen hit only.
    assert "allergy_reaction" in {q["id"] for q in pen["questions"]}
    assert "allergy_reaction" not in {q["id"] for q in amox["questions"]}
    assert "currently_taking" in {q["id"] for q in amox["questions"]}
    assert "last_dose" in {q["id"] for q in amox["questions"]}
    assert "allergy_clinician_aware" in {q["id"] for q in amox["questions"]}
    pen_reaction = next(q for q in pen["questions"] if q["id"] == "allergy_reaction")
    assert "Penicillin" in pen_reaction["prompt"]

    # After HISTORY answered for Pen G, a re-eval still asks Amox exposure only.
    second = evaluate_adaptive_intake(
        medications=["Penicillin G Sodium", "Amoxicillin"],
        age=40,
        sex="female",
        allergies=allergies,
        med_follow_ups={
            "Penicillin G Sodium": {
                "allergy_reaction": ["Hives"],
                "allergy_timing": "Within 1 hour",
                "allergy_emergency": ["No emergency treatment"],
                "allergy_when": "Within the past year",
                "allergy_rechallenge": "No",
            }
        },
        label_sections_cache=label_cache,
        dose_documents={},
        fetch_remote=False,
    )
    by2 = _by_med(second["follow_ups"])
    amox2 = by2["amoxicillin"]
    amox_ids = {q["id"] for q in amox2["questions"]}
    assert "allergy_reaction" not in amox_ids
    assert "currently_taking" in amox_ids


def test_no_duplicate_currently_taking_within_med():
    questions = questions_for_triggers(
        "Methotrexate",
        [
            "pregnancy_contraindication",
            "hepatotoxicity_lab_abnormal",
            "severe_allergy_conflict",
        ],
    )
    assert _ids(questions).count("currently_taking") == 1


def test_question_payloads_include_provenance_fields():
    questions = questions_for_triggers(
        "Lisinopril",
        ["pregnancy_contraindication"],
        dailymed_sections={"pregnancy_contraindication": "boxed_warning"},
        medlineplus_ref={
            "source": "MedlinePlus",
            "title": "Lisinopril",
            "url": "https://medlineplus.gov/druginfo/meds/a692051.html",
            "role": "supporting_validation",
        },
    )
    for q in questions:
        prov = q["provenance"]
        assert "medication" in prov
        assert "trigger_type" in prov
        assert prov["trigger_type"] == "pregnancy_contraindication"
        assert "dailymed_section" in prov
        assert "medlineplus_ref" in prov
        assert "reason" in prov
        assert "question_group" in prov
        assert "scope" in prov
        if q["id"] == "ob_care":
            assert prov["scope"] == SCOPE_PATIENT
            assert prov["medication"] is None
            assert prov["question_group"] == PREGNANCY_EXPOSURE
        else:
            assert prov["scope"] == SCOPE_MEDICATION
            assert prov["medication"] == "Lisinopril"
            assert prov["dailymed_section"] == "boxed_warning"
            assert prov["medlineplus_ref"]["source"] == "MedlinePlus"
            assert prov["question_group"] in {CURRENT_USE, INDICATION, PREGNANCY_EXPOSURE}


def test_start_date_options_include_not_started_yet():
    """Start-date chips must include the exact not-started option."""
    from backend.services.adaptive.questions import START_NOT_STARTED, render_question

    start = render_question(
        "start_date",
        medication="Bactrim",
        trigger_type="acute_therapy_context",
    )
    assert START_NOT_STARTED == "I have not started taking it yet"
    assert START_NOT_STARTED in start["options"]
    assert start["options"][0] == START_NOT_STARTED


def test_currently_taking_options_include_not_started_yet():
    """Currently-taking chips include Yes/No/Not sure + not-started."""
    from backend.services.adaptive.questions import START_NOT_STARTED, render_question

    currently = render_question(
        "currently_taking",
        medication="Penicillin G Potassium",
        trigger_type="severe_allergy_conflict",
    )
    assert currently["options"] == [
        "Yes",
        "No",
        "Not sure",
        START_NOT_STARTED,
    ]
    pregnancy = render_question(
        "currently_taking",
        medication="Lisinopril",
        trigger_type="pregnancy_contraindication",
    )
    assert START_NOT_STARTED in pregnancy["options"]
    assert pregnancy["options"][-1] == START_NOT_STARTED


def test_not_started_skips_last_dose_in_remaining_questions():
    """Not started → no last_dose; indication/duration still asked."""
    label_cache = {
        "sulfamethoxazole and trimethoprim": {
            "contraindications": [
                "Contraindicated in patients with a history of sulfa allergy."
            ],
            "warnings": [
                "Duration of therapy depends on the infection. Complete the full course."
            ],
            "indications_and_usage": [
                "Indicated for urinary tract infections and other susceptible infections. "
                "Dosage depends on the indication."
            ],
            "pregnancy": ["Use during pregnancy only if clearly needed."],
        }
    }
    result = evaluate_adaptive_intake(
        medications=["Sulfamethoxazole and Trimethoprim"],
        age=32,
        sex="female",
        pregnant=True,
        allergies=["Sulfa antibiotics"],
        med_follow_ups={
            "Sulfamethoxazole and Trimethoprim": {
                "start_date": "I have not started taking it yet",
                "start_status": "not_started",
                "currently_taking": "No",
            }
        },
        label_sections_cache=label_cache,
        dose_documents={},
        fetch_remote=False,
    )
    by = _by_med(result["follow_ups"])
    med = next(item for key, item in by.items() if "sulfamethoxazole" in key)
    ids = {q["id"] for q in med["questions"]}
    assert "last_dose" not in ids
    # Remaining relevant course / care questions may still appear.
    assert "duration" in ids or "indication" in ids or "allergy_clinician_aware" in ids


def test_currently_taking_not_started_skips_last_dose_and_start_date():
    """currently_taking not-started → no last_dose; also dedupe start_date."""
    label_cache = {
        "sulfamethoxazole and trimethoprim": {
            "contraindications": [
                "Contraindicated in patients with a history of sulfa allergy."
            ],
            "warnings": [
                "Duration of therapy depends on the infection. Complete the full course."
            ],
            "indications_and_usage": [
                "Indicated for urinary tract infections and other susceptible infections. "
                "Dosage depends on the indication."
            ],
            "pregnancy": ["Use during pregnancy only if clearly needed."],
        }
    }
    result = evaluate_adaptive_intake(
        medications=["Sulfamethoxazole and Trimethoprim"],
        age=32,
        sex="female",
        pregnant=True,
        allergies=["Sulfa antibiotics"],
        med_follow_ups={
            "Sulfamethoxazole and Trimethoprim": {
                "currently_taking": "I have not started taking it yet",
                "start_status": "not_started",
            }
        },
        label_sections_cache=label_cache,
        dose_documents={},
        fetch_remote=False,
    )
    by = _by_med(result["follow_ups"])
    med = next(item for key, item in by.items() if "sulfamethoxazole" in key)
    ids = {q["id"] for q in med["questions"]}
    assert "last_dose" not in ids
    assert "start_date" not in ids
    assert "currently_taking" not in ids
    assert "duration" in ids or "indication" in ids or "allergy_clinician_aware" in ids


def test_started_today_still_asks_last_dose():
    label_cache = {
        "sulfamethoxazole and trimethoprim": {
            "contraindications": [
                "Contraindicated in patients with a history of sulfa allergy."
            ],
            "warnings": [
                "Duration of therapy depends on the infection. Complete the full course."
            ],
            "indications_and_usage": [
                "Indicated for urinary tract infections. Dosage depends on the indication."
            ],
        }
    }
    result = evaluate_adaptive_intake(
        medications=["Sulfamethoxazole and Trimethoprim"],
        age=32,
        sex="female",
        allergies=["Sulfa antibiotics"],
        med_follow_ups={
            "Sulfamethoxazole and Trimethoprim": {
                "start_date": "Today",
                "currently_taking": "Yes",
            }
        },
        label_sections_cache=label_cache,
        dose_documents={},
        fetch_remote=False,
    )
    by = _by_med(result["follow_ups"])
    med = next(item for key, item in by.items() if "sulfamethoxazole" in key)
    ids = {q["id"] for q in med["questions"]}
    assert "last_dose" in ids
    assert "start_date" not in ids  # already answered


def test_currently_taking_no_skips_last_dose():
    result = evaluate_adaptive_intake(
        medications=["Lisinopril"],
        age=32,
        sex="female",
        pregnant=True,
        med_follow_ups={"Lisinopril": {"currently_taking": "No"}},
        label_sections_cache={
            "lisinopril": {
                "boxed_warning": [
                    "WARNING: FETAL TOXICITY. When pregnancy is detected, "
                    "discontinue lisinopril as soon as possible."
                ],
            }
        },
        dose_documents={},
        fetch_remote=False,
    )
    by = _by_med(result["follow_ups"])
    # Exposure questions are done/ruled out; only patient OB remains.
    if "lisinopril" in by:
        ids = {q["id"] for q in by["lisinopril"]["questions"]}
        assert "last_dose" not in ids
        assert "currently_taking" not in ids
    else:
        assert "patient" in by
        assert {q["id"] for q in by["patient"]["questions"]} == {"ob_care"}


def test_ob_care_skipped_when_answered_at_demographics():
    """Demographics OB answer must not reappear in the high-risk follow-up block."""
    label_cache = {
        "lisinopril": {
            "boxed_warning": [
                "WARNING: FETAL TOXICITY. When pregnancy is detected, "
                "discontinue lisinopril as soon as possible."
            ],
            "contraindications": ["Do not use in pregnancy."],
        }
    }
    # answered_question_ids path (profile.obCare → frontend answered ids)
    via_ids = evaluate_adaptive_intake(
        medications=["Lisinopril"],
        age=30,
        sex="female",
        pregnant=True,
        answered_question_ids=["ob_care"],
        label_sections_cache=label_cache,
        dose_documents={},
        fetch_remote=False,
    )
    by_ids = _by_med(via_ids["follow_ups"])
    assert "patient" not in by_ids
    assert "ob_care" not in {
        q["id"] for item in via_ids["follow_ups"] for q in item["questions"]
    }

    # med_follow_ups.patient path (stored when demographics OB is answered)
    via_bag = evaluate_adaptive_intake(
        medications=["Lisinopril"],
        age=30,
        sex="female",
        pregnant=True,
        med_follow_ups={"patient": {"ob_care": "Yes"}},
        label_sections_cache=label_cache,
        dose_documents={},
        fetch_remote=False,
    )
    by_bag = _by_med(via_bag["follow_ups"])
    assert "patient" not in by_bag
    assert "lisinopril" in by_bag
    assert "currently_taking" in {q["id"] for q in by_bag["lisinopril"]["questions"]}


def test_ob_care_skipped_when_answered_at_demographics_breastfeeding():
    """Breastfeeding demographics OB answer also suppresses patient-level re-ask."""
    label_cache = {
        "lisinopril": {
            "boxed_warning": [
                "WARNING: FETAL TOXICITY. When pregnancy is detected, "
                "discontinue lisinopril as soon as possible."
            ],
            "contraindications": ["Do not use in pregnancy."],
        }
    }
    via_bag = evaluate_adaptive_intake(
        medications=["Lisinopril"],
        age=30,
        sex="female",
        pregnant=False,
        breastfeeding=True,
        med_follow_ups={"patient": {"ob_care": "No"}},
        label_sections_cache=label_cache,
        dose_documents={},
        fetch_remote=False,
    )
    by_bag = _by_med(via_bag["follow_ups"])
    assert "patient" not in by_bag
    assert "ob_care" not in {
        q["id"] for item in via_bag["follow_ups"] for q in item["questions"]
    }


def test_male_with_pregnancy_risk_med_asks_no_pregnancy_questions():
    result = evaluate_adaptive_intake(
        medications=["Lisinopril"],
        age=45,
        sex="male",
        pregnant=False,
        label_sections_cache={
            "lisinopril": {
                "boxed_warning": [
                    "WARNING: FETAL TOXICITY. When pregnancy is detected, "
                    "discontinue lisinopril as soon as possible."
                ],
            }
        },
        dose_documents={},
        fetch_remote=False,
    )
    assert not any(
        t["type"] == "pregnancy_contraindication" for t in result["triggers"]
    )
    by = _by_med(result["follow_ups"])
    assert "lisinopril" not in by
    assert "patient" not in by


def test_pregnancy_plus_acute_asks_start_before_last_dose():
    """When both start and last_dose fire, start must precede last_dose for skip."""
    questions = questions_for_triggers(
        "Bactrim",
        ["pregnancy_contraindication", "acute_therapy_context"],
    )
    ids = _ids(questions)
    assert "start_date" in ids
    assert "last_dose" in ids
    assert ids.index("start_date") < ids.index("last_dose")
