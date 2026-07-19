"""Map adaptive risk concerns to patient interview questions.

Questions are organized into internal groups and activated selectively from
DailyMed-derived signals — never as a generic set cloned onto every med in a
risk category. Each rendered question carries provenance.
"""

from __future__ import annotations

from typing import Any

# Internal question groups (activate selectively; not every Q in a group).
ALLERGY_HISTORY = "ALLERGY_HISTORY"
CURRENT_USE = "CURRENT_USE"
ACTIVE_EXPOSURE = "ACTIVE_EXPOSURE"
CARE_COORDINATION = "CARE_COORDINATION"
TREATMENT_COURSE = "TREATMENT_COURSE"
INDICATION = "INDICATION"
PREGNANCY_EXPOSURE = "PREGNANCY_EXPOSURE"
RENAL_MONITORING = "RENAL_MONITORING"
HEPATIC_MONITORING = "HEPATIC_MONITORING"
BLOOD_MONITORING = "BLOOD_MONITORING"

# Patient-facing section headers between allergy follow-up groups.
UI_SECTION_ALLERGY_HISTORY = "Allergy History"
UI_SECTION_CURRENT_EXPOSURE = "Current Exposure"
UI_SECTION_CARE_COORDINATION = "Care Coordination"

QUESTION_GROUPS = (
    ALLERGY_HISTORY,
    CURRENT_USE,
    ACTIVE_EXPOSURE,
    CARE_COORDINATION,
    TREATMENT_COURSE,
    INDICATION,
    PREGNANCY_EXPOSURE,
    RENAL_MONITORING,
    HEPATIC_MONITORING,
    BLOOD_MONITORING,
)

SCOPE_PATIENT = "patient_level"
SCOPE_MEDICATION = "medication_level"

# Allergy HISTORY is once-per-allergen; exposure / care stay per-medication.
ALLERGY_HISTORY_IDS = frozenset(
    {
        "allergy_reaction",
        "allergy_timing",
        "allergy_emergency",
        "allergy_when",
        "allergy_rechallenge",
        "allergy_reaction_other",
    }
)
ACTIVE_EXPOSURE_IDS = frozenset(
    {
        "currently_taking",
        "last_dose",
    }
)
CARE_COORDINATION_IDS = frozenset({"allergy_clinician_aware"})
PATIENT_LEVEL_IDS = frozenset({"ob_care"})

# Start-date chip that means prescribed but not yet taken.
START_NOT_STARTED = "I have not started taking it yet"
START_STATUS_NOT_STARTED = "not_started"
PICK_EXACT_DATE = "Pick an exact date"

# Canonical templates keyed by id — tagged with group + scope.
_QUESTION_TEMPLATES: dict[str, dict[str, Any]] = {
    "allergy_reaction": {
        "id": "allergy_reaction",
        "prompt": (
            "You reported an allergy related to {allergen}. "
            "What reaction did you have? (Select all that apply.)"
        ),
        "options": [
            "Hives",
            "Rash",
            "Itching",
            "Swelling of the face, lips, tongue, or throat",
            "Trouble breathing or wheezing",
            "Anaphylaxis",
            "Nausea or vomiting",
            "Diarrhea",
            "Other",
        ],
        "multi": True,
        "group": ALLERGY_HISTORY,
        "ui_section": UI_SECTION_ALLERGY_HISTORY,
        "scope": SCOPE_MEDICATION,
        "priority": 1,
        "need_reason": (
            "Reaction details clarify severity and whether this allergy conflict "
            "is clinically actionable."
        ),
    },
    "allergy_timing": {
        "id": "allergy_timing",
        "prompt": (
            "About how long after taking the medication did the reaction occur?"
        ),
        "options": [
            "Within 1 hour",
            "1–24 hours",
            "More than 24 hours",
            "I don't remember",
        ],
        "group": ALLERGY_HISTORY,
        "ui_section": UI_SECTION_ALLERGY_HISTORY,
        "scope": SCOPE_MEDICATION,
        "priority": 2,
        "need_reason": (
            "Timing after the dose helps distinguish immediate hypersensitivity "
            "from delayed reactions."
        ),
    },
    "allergy_emergency": {
        "id": "allergy_emergency",
        "prompt": (
            "Did you receive emergency treatment because of this reaction? "
            "(Select all that apply.)"
        ),
        "options": [
            "I used an EpiPen®",
            "I went to the emergency department",
            "I was admitted to the hospital",
            "I called 911 or arrived by ambulance",
            "No emergency treatment",
        ],
        "multi": True,
        "group": ALLERGY_HISTORY,
        "ui_section": UI_SECTION_ALLERGY_HISTORY,
        "scope": SCOPE_MEDICATION,
        "priority": 3,
        "need_reason": (
            "Emergency treatment history is needed to grade the severity of the "
            "reported allergy."
        ),
    },
    "allergy_when": {
        "id": "allergy_when",
        "prompt": "About when did this reaction occur?",
        "options": [
            "Within the past year",
            "1–5 years ago",
            "More than 5 years ago",
            "During childhood",
            "I don't remember",
        ],
        "group": ALLERGY_HISTORY,
        "ui_section": UI_SECTION_ALLERGY_HISTORY,
        "scope": SCOPE_MEDICATION,
        "priority": 4,
        "need_reason": (
            "How long ago the reaction occurred helps assess relevance to the "
            "current regimen."
        ),
    },
    "allergy_rechallenge": {
        "id": "allergy_rechallenge",
        "prompt": (
            "Have you taken this medication or a similar medication since then?"
        ),
        "options": [
            "Yes, without problems",
            "Yes, and the reaction happened again",
            "No",
            "I'm not sure",
        ],
        "group": ALLERGY_HISTORY,
        "ui_section": UI_SECTION_ALLERGY_HISTORY,
        "scope": SCOPE_MEDICATION,
        "priority": 5,
        "need_reason": (
            "Rechallenge history clarifies whether the allergy remains clinically "
            "confirmed."
        ),
    },
    "currently_taking": {
        "id": "currently_taking",
        "prompt": "Are you currently taking {medication}?",
        "options": [
            "Yes",
            "No",
            "Not sure",
            START_NOT_STARTED,
        ],
        "group": CURRENT_USE,
        "scope": SCOPE_MEDICATION,
        "priority": 10,
        "need_reason": (
            "Needed to determine whether exposure to this medication is ongoing."
        ),
    },
    "last_dose": {
        "id": "last_dose",
        "prompt": "When was your last dose of {medication}?",
        "options": [
            "Today",
            "Yesterday",
            "Within the past week",
            "Within the past month",
            "More than a month ago",
            "I don't remember",
            "Pick an exact date",
        ],
        "group": CURRENT_USE,
        "scope": SCOPE_MEDICATION,
        # After start_date / duration so not-started answers can skip this.
        "priority": 18,
        "need_reason": (
            "Last-dose timing clarifies how recent the exposure is for this concern."
        ),
    },
    "allergy_clinician_aware": {
        "id": "allergy_clinician_aware",
        "prompt": (
            "Does the clinician who prescribed {medication} know about this allergy?"
        ),
        "options": ["Yes", "No", "Not sure"],
        "group": CARE_COORDINATION,
        "ui_section": UI_SECTION_CARE_COORDINATION,
        "scope": SCOPE_MEDICATION,
        "priority": 70,
        "need_reason": (
            "Clinician awareness of the allergy affects whether the conflict was "
            "already considered."
        ),
    },
    "ob_care": {
        "id": "ob_care",
        "prompt": (
            "Are you currently under the care of an obstetrician (OB/GYN)?"
        ),
        "options": ["Yes", "No", "Not sure"],
        "group": PREGNANCY_EXPOSURE,
        "scope": SCOPE_PATIENT,
        "priority": 5,
        "need_reason": (
            "OB/GYN care status is needed once when pregnancy-risk medications are "
            "present during pregnancy."
        ),
    },
    "indication": {
        "id": "indication",
        "prompt": "What are you taking {medication} for?",
        "options": [
            "Infection",
            "Pain",
            "Chronic condition",
            "Other",
            "I'm not sure",
        ],
        "group": INDICATION,
        "scope": SCOPE_MEDICATION,
        "priority": 50,
        "need_reason": (
            "Labeling indicates dosing or course may depend on the treated condition."
        ),
    },
    "start_date": {
        "id": "start_date",
        "prompt": "When did you start taking {medication}?",
        "options": [
            "I have not started taking it yet",
            "Today",
            "Yesterday",
            "Within the past week",
            "Within the past month",
            "More than a month ago",
            "I don't remember",
            "Pick an exact date",
        ],
        "group": TREATMENT_COURSE,
        "scope": SCOPE_MEDICATION,
        # Before last_dose so "not started" can rule out last-dose timing.
        "priority": 15,
        "need_reason": (
            "Start timing is needed because labeling suggests time-limited therapy."
        ),
    },
    "duration": {
        "id": "duration",
        "prompt": "How long were you instructed to take {medication}?",
        "options": [
            "3 days",
            "5 days",
            "7 days",
            "10 days",
            "14 days",
            "Other",
            "Ongoing",
        ],
        "group": TREATMENT_COURSE,
        "scope": SCOPE_MEDICATION,
        "priority": 16,
        "need_reason": (
            "Planned duration is needed because labeling suggests time-limited therapy."
        ),
    },
    "liver_labs_discussed": {
        "id": "liver_labs_discussed",
        "prompt": (
            "Has your healthcare provider discussed your liver test results "
            "with you in relation to {medication}?"
        ),
        "options": ["Yes", "No", "Not sure"],
        "group": HEPATIC_MONITORING,
        "scope": SCOPE_MEDICATION,
        "priority": 30,
        "need_reason": (
            "Elevated liver enzymes plus hepatotoxicity labeling require confirming "
            "whether results were reviewed with a clinician."
        ),
    },
    "kidney_labs_discussed": {
        "id": "kidney_labs_discussed",
        "prompt": (
            "Has your healthcare provider discussed your kidney test results "
            "with you in relation to {medication}?"
        ),
        "options": ["Yes", "No", "Not sure"],
        "group": RENAL_MONITORING,
        "scope": SCOPE_MEDICATION,
        "priority": 30,
        "need_reason": (
            "Impaired kidney labs plus renal dosing language require confirming "
            "whether results were reviewed with a clinician."
        ),
    },
    "lactation_discussed": {
        "id": "lactation_discussed",
        "prompt": (
            "Has your healthcare provider discussed breastfeeding safety "
            "for {medication} with you?"
        ),
        "options": ["Yes", "No", "Not sure"],
        "group": PREGNANCY_EXPOSURE,
        "scope": SCOPE_MEDICATION,
        "priority": 30,
        "need_reason": (
            "Breastfeeding is documented and labeling indicates lactation risk."
        ),
    },
    "blood_labs_discussed": {
        "id": "blood_labs_discussed",
        "prompt": (
            "Has your healthcare provider discussed your blood count results "
            "with you in relation to {medication}?"
        ),
        "options": ["Yes", "No", "Not sure"],
        "group": BLOOD_MONITORING,
        "scope": SCOPE_MEDICATION,
        "priority": 30,
        "need_reason": (
            "Myelosuppression labeling requires confirming whether blood counts "
            "were reviewed with a clinician."
        ),
    },
}


def _normalize_scope(scope: str | None) -> str:
    raw = str(scope or SCOPE_MEDICATION).strip().lower()
    if raw in {"patient", "patient_level"}:
        return SCOPE_PATIENT
    return SCOPE_MEDICATION


def build_provenance(
    *,
    medication: str | None,
    trigger_type: str,
    question_group: str,
    scope: str,
    reason: str,
    dailymed_section: str | None = None,
    medlineplus_ref: dict[str, Any] | None = None,
    mothertobaby_ref: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Canonical provenance payload attached to every generated question."""
    prov: dict[str, Any] = {
        "medication": medication,
        "trigger_type": trigger_type,
        "dailymed_section": dailymed_section,
        "medlineplus_ref": medlineplus_ref,
        "mothertobaby_ref": mothertobaby_ref,
        "reason": reason,
        "question_group": question_group,
        "scope": _normalize_scope(scope),
    }
    return prov


def render_question(
    question_id: str,
    *,
    medication: str | None,
    trigger_type: str,
    reason: str | None = None,
    dailymed_section: str | None = None,
    medlineplus_ref: dict[str, Any] | None = None,
    mothertobaby_ref: dict[str, Any] | None = None,
    group_override: str | None = None,
    priority_override: float | None = None,
    allergen: str | None = None,
    medication_display: str | None = None,
    ui_section_override: str | None = None,
) -> dict[str, Any] | None:
    """Render a single template with provenance. Returns None if unknown id."""
    template = _QUESTION_TEMPLATES.get(question_id)
    if not template:
        return None

    scope = _normalize_scope(template.get("scope"))
    med_for_prompt = medication_display or medication or "this medication"
    allergen_for_prompt = allergen or med_for_prompt
    prompt = template["prompt"]
    if "{allergen}" in prompt or "{medication}" in prompt:
        prompt = prompt.format(
            allergen=allergen_for_prompt,
            medication=med_for_prompt,
        )

    group = group_override or template["group"]
    need_reason = reason or template.get("need_reason") or (
        f"Needed to resolve a {trigger_type} concern."
    )
    ui_section = ui_section_override or template.get("ui_section")

    rendered: dict[str, Any] = {
        "id": question_id,
        "prompt": prompt,
        "priority": (
            priority_override
            if priority_override is not None
            else template.get("priority", 100)
        ),
        "trigger_types": [trigger_type],
        "question_group": group,
        "scope": scope,
        "provenance": build_provenance(
            medication=medication if scope == SCOPE_MEDICATION else None,
            trigger_type=trigger_type,
            question_group=group,
            scope=scope,
            reason=need_reason,
            dailymed_section=dailymed_section,
            medlineplus_ref=medlineplus_ref,
            mothertobaby_ref=mothertobaby_ref,
        ),
    }
    if ui_section:
        rendered["ui_section"] = ui_section
    if allergen and question_id in ALLERGY_HISTORY_IDS:
        rendered["allergen"] = allergen
    if template.get("options"):
        rendered["options"] = list(template["options"])
    if template.get("type"):
        rendered["type"] = template["type"]
    if template.get("multi"):
        rendered["multi"] = True
    return rendered


def merge_question(existing: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    """Merge duplicate question ids within one interview block."""
    qid = existing["id"]
    take_prompt = incoming["priority"] < existing["priority"]
    if qid == "currently_taking":
        short = "are you currently taking "
        rendered_short = short in incoming["prompt"].lower()
        existing_short = short in existing["prompt"].lower()
        if rendered_short and not existing_short:
            take_prompt = True
        elif existing_short and not rendered_short:
            take_prompt = False
    if take_prompt:
        existing["prompt"] = incoming["prompt"]
        if "options" in incoming:
            existing["options"] = list(incoming["options"])
        if "type" in incoming:
            existing["type"] = incoming["type"]
        if incoming.get("multi"):
            existing["multi"] = True
        # Prefer the incoming group's provenance when it wins the prompt.
        existing["question_group"] = incoming.get(
            "question_group", existing.get("question_group")
        )
        existing["scope"] = incoming.get("scope", existing.get("scope"))
        existing["provenance"] = incoming.get("provenance", existing.get("provenance"))
        if incoming.get("ui_section"):
            existing["ui_section"] = incoming["ui_section"]
        if incoming.get("allergen"):
            existing["allergen"] = incoming["allergen"]
    elif incoming.get("ui_section") and not existing.get("ui_section"):
        existing["ui_section"] = incoming["ui_section"]
    existing["priority"] = min(existing["priority"], incoming["priority"])
    existing["trigger_types"] = sorted(
        set(existing.get("trigger_types") or [])
        | set(incoming.get("trigger_types") or [])
    )
    # Keep earliest (most urgent) provenance trigger visible when merging.
    if not take_prompt and incoming["priority"] < existing.get(
        "_prov_priority", existing["priority"]
    ):
        existing["provenance"] = incoming.get("provenance", existing.get("provenance"))
    return existing


def finalize_questions(merged: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Sort by priority and strip internal ranking fields."""
    questions = sorted(merged.values(), key=lambda q: (q["priority"], q["id"]))
    for question in questions:
        question.pop("priority", None)
        question.pop("_prov_priority", None)
    return questions


def questions_for_activations(
    medication: str | None,
    activations: list[dict[str, Any]],
    *,
    answered_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """
    Render and dedupe questions from selective activations.

    Each activation:
      {
        "question_ids": [...],
        "trigger_type": str,
        "reason": optional str,
        "dailymed_section": optional str,
        "medlineplus_ref": optional dict,
        "mothertobaby_ref": optional dict (supporting_validation),
        "group_overrides": optional {qid: group},
        "priority_overrides": optional {qid: priority},
        "ui_section_overrides": optional {qid: section},
        "allergen": optional str (allergy HISTORY framing),
        "medication_display": optional str (brand-aware prompt label),
      }
    """
    answered = answered_ids or set()
    merged: dict[str, dict[str, Any]] = {}
    for activation in activations:
        trigger_type = str(activation.get("trigger_type") or "unknown")
        reason = activation.get("reason")
        section = activation.get("dailymed_section")
        mp_ref = activation.get("medlineplus_ref")
        mtb_ref = activation.get("mothertobaby_ref")
        group_overrides = activation.get("group_overrides") or {}
        priority_overrides = activation.get("priority_overrides") or {}
        ui_section_overrides = activation.get("ui_section_overrides") or {}
        allergen = activation.get("allergen")
        medication_display = activation.get("medication_display")
        for qid in activation.get("question_ids") or []:
            if qid in answered:
                continue
            rendered = render_question(
                qid,
                medication=medication,
                trigger_type=trigger_type,
                reason=reason,
                dailymed_section=section,
                medlineplus_ref=mp_ref,
                mothertobaby_ref=mtb_ref,
                group_override=group_overrides.get(qid),
                priority_override=priority_overrides.get(qid),
                allergen=allergen,
                medication_display=medication_display,
                ui_section_override=ui_section_overrides.get(qid),
            )
            if not rendered:
                continue
            existing = merged.get(qid)
            if existing:
                merge_question(existing, rendered)
            else:
                merged[qid] = rendered
    return finalize_questions(merged)


def _allergy_conflict_activation(
    *,
    base: dict[str, Any],
    include_allergy_history: bool,
    include_indication: bool = False,
    include_course: bool = False,
    allergen: str | None = None,
    medication_display: str | None = None,
) -> dict[str, Any]:
    """Allergy HISTORY → Current Exposure → Care Coordination ordering."""
    ids: list[str] = []
    if include_allergy_history:
        ids.extend(
            [
                "allergy_reaction",
                "allergy_timing",
                "allergy_emergency",
                "allergy_when",
                "allergy_rechallenge",
            ]
        )
    ids.append("currently_taking")
    if include_indication:
        ids.append("indication")
    if include_course:
        ids.extend(["start_date", "duration"])
    ids.extend(["last_dose", "allergy_clinician_aware"])

    ui_exposure = {
        "currently_taking": UI_SECTION_CURRENT_EXPOSURE,
        "indication": UI_SECTION_CURRENT_EXPOSURE,
        "start_date": UI_SECTION_CURRENT_EXPOSURE,
        "duration": UI_SECTION_CURRENT_EXPOSURE,
        "last_dose": UI_SECTION_CURRENT_EXPOSURE,
        "allergy_clinician_aware": UI_SECTION_CARE_COORDINATION,
    }
    return {
        **base,
        "question_ids": ids,
        "allergen": allergen,
        "medication_display": medication_display,
        "group_overrides": {
            "currently_taking": CURRENT_USE,
            "indication": CURRENT_USE,
            "start_date": CURRENT_USE,
            "duration": CURRENT_USE,
            "last_dose": CURRENT_USE,
            "allergy_clinician_aware": CARE_COORDINATION,
        },
        "priority_overrides": {
            "currently_taking": 10,
            "indication": 12,
            "start_date": 14,
            "duration": 16,
            "last_dose": 18,
            "allergy_clinician_aware": 30,
        },
        "ui_section_overrides": ui_exposure,
    }


def questions_for_triggers(
    medication: str,
    trigger_types: list[str],
    *,
    answered_ids: set[str] | None = None,
    signals: dict[str, Any] | None = None,
    dailymed_sections: dict[str, str | None] | None = None,
    medlineplus_ref: dict[str, Any] | None = None,
    mothertobaby_ref: dict[str, Any] | None = None,
    include_patient_level: bool = True,
    include_allergy_history: bool = True,
    allergen: str | None = None,
    medication_display: str | None = None,
) -> list[dict[str, Any]]:
    """
    Compatibility helper: map trigger types → selective activations.

    Prefer the engine's concern-driven path; this remains for focused unit tests.
    """
    signals = signals or {}
    sections = dailymed_sections or {}
    activations: list[dict[str, Any]] = []
    trigger_set = set(trigger_types)

    for trigger_type in trigger_types:
        section = sections.get(trigger_type)
        base = {
            "trigger_type": trigger_type,
            "dailymed_section": section,
            "medlineplus_ref": medlineplus_ref,
            "mothertobaby_ref": (
                mothertobaby_ref if trigger_type == "pregnancy_contraindication" else None
            ),
        }
        if trigger_type == "pregnancy_contraindication":
            ids = ["currently_taking", "last_dose"]
            if signals.get("indication_dependent"):
                ids.append("indication")
            if include_patient_level:
                ids.append("ob_care")
            activations.append({**base, "question_ids": ids})
        elif trigger_type == "severe_allergy_conflict":
            activations.append(
                _allergy_conflict_activation(
                    base=base,
                    include_allergy_history=include_allergy_history,
                    include_indication="indication_dependent_therapy" in trigger_set,
                    include_course="acute_therapy_context" in trigger_set,
                    allergen=allergen or medication,
                    medication_display=medication_display or medication,
                )
            )
        elif trigger_type == "acute_therapy_context":
            if "severe_allergy_conflict" not in trigger_set:
                activations.append(
                    {**base, "question_ids": ["start_date", "duration"]}
                )
        elif trigger_type == "indication_dependent_therapy":
            if "severe_allergy_conflict" not in trigger_set:
                activations.append({**base, "question_ids": ["indication"]})
        elif trigger_type == "hepatotoxicity_lab_abnormal":
            activations.append(
                {
                    **base,
                    "question_ids": ["currently_taking", "liver_labs_discussed"],
                }
            )
        elif trigger_type == "renal_lab_abnormal":
            activations.append(
                {
                    **base,
                    "question_ids": ["currently_taking", "kidney_labs_discussed"],
                }
            )
        elif trigger_type == "lactation_risk":
            activations.append(
                {
                    **base,
                    "question_ids": ["currently_taking", "lactation_discussed"],
                }
            )

    return questions_for_activations(
        medication,
        activations,
        answered_ids=answered_ids,
    )
