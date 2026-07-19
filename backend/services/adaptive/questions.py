"""Map adaptive risk triggers to patient interview questions.

Question templates are keyed by trigger type — never by medication name.
Medication names are filled in at render time.
"""

from __future__ import annotations

from typing import Any

# Trigger-type question banks (evidence-driven, medication-agnostic).
_QUESTION_BANK: dict[str, list[dict[str, Any]]] = {
    "pregnancy_contraindication": [
        {
            "id": "currently_taking",
            "prompt": "Are you currently taking {medication}?",
            "options": ["Yes", "No", "Not sure"],
            "priority": 10,
        },
        {
            "id": "last_dose",
            "prompt": "When was your last dose of {medication}?",
            "options": [
                "Today",
                "Within the past week",
                "Within the past month",
                "More than a month ago",
                "I don't remember",
            ],
            "priority": 20,
        },
        {
            "id": "prescriber",
            "prompt": "Which healthcare provider prescribed {medication}?",
            "options": [
                "Primary care clinician",
                "Specialist",
                "Emergency department / urgent care",
                "Another clinician",
                "I'm not sure",
            ],
            "priority": 30,
        },
        {
            "id": "ob_care",
            "prompt": "Are you currently under the care of an obstetrician (OB/GYN)?",
            "options": ["Yes", "No", "Not sure"],
            "priority": 40,
        },
    ],
    "hepatotoxicity_lab_abnormal": [
        {
            "id": "currently_taking",
            "prompt": "Are you currently taking {medication}?",
            "options": ["Yes", "No", "Not sure"],
            "priority": 10,
        },
        {
            "id": "liver_labs_discussed",
            "prompt": (
                "Has your healthcare provider discussed your liver test results "
                "with you in relation to {medication}?"
            ),
            "options": ["Yes", "No", "Not sure"],
            "priority": 25,
        },
        {
            "id": "prescriber",
            "prompt": "Which healthcare provider prescribed {medication}?",
            "options": [
                "Primary care clinician",
                "Specialist",
                "Emergency department / urgent care",
                "Another clinician",
                "I'm not sure",
            ],
            "priority": 30,
        },
    ],
    "lactation_risk": [
        {
            "id": "currently_taking",
            "prompt": "Are you currently taking {medication}?",
            "options": ["Yes", "No", "Not sure"],
            "priority": 10,
        },
        {
            "id": "lactation_discussed",
            "prompt": (
                "Has your healthcare provider discussed breastfeeding safety "
                "for {medication} with you?"
            ),
            "options": ["Yes", "No", "Not sure"],
            "priority": 25,
        },
    ],
    "severe_allergy_conflict": [
        # Reaction deep-dive first, then the still-taking / clinician / last-dose trio.
        # Ids are shared across conflicted meds so answered_ids can skip duplicates when
        # already collected; each med still receives the full set unless skipped.
        {
            "id": "allergy_reaction",
            "prompt": (
                "You reported an allergy related to {medication}. "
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
            "priority": 1,
        },
        {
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
            "priority": 2,
        },
        {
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
            "priority": 3,
        },
        {
            "id": "allergy_when",
            "prompt": "About when did this reaction occur?",
            "options": [
                "Within the past year",
                "1–5 years ago",
                "More than 5 years ago",
                "During childhood",
                "I don't remember",
            ],
            "priority": 4,
        },
        {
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
            "priority": 4.5,
        },
        {
            # Share currently_taking / last_dose ids with pregnancy (and other)
            # triggers so overlapping prompts merge when several fire for one med.
            # Use the short form so allergy + pregnancy merges stay concise.
            "id": "currently_taking",
            "prompt": "Are you currently taking {medication}?",
            "options": ["Yes", "No", "Not sure"],
            "priority": 5,
        },
        {
            "id": "allergy_clinician_aware",
            "prompt": "Does the clinician who prescribed {medication} know about this allergy?",
            "options": ["Yes", "No", "Not sure"],
            "priority": 15,
        },
        {
            "id": "last_dose",
            "prompt": "When was your last dose of {medication}?",
            "options": [
                "Today",
                "Within the past week",
                "Within the past month",
                "More than a month ago",
                "I don't remember",
            ],
            "priority": 20,
        },
    ],
    "acute_therapy_context": [
        {
            "id": "start_date",
            "prompt": "When did you start taking {medication}?",
            "options": [
                "Today",
                "Yesterday",
                "Within the past week",
                "More than a week ago",
                "I don't remember",
                "Pick an exact date",
            ],
            "priority": 55,
        },
        {
            "id": "duration",
            "prompt": "How long were you instructed to take {medication}?",
            "options": ["3 days", "5 days", "7 days", "10 days", "14 days", "Other", "Ongoing"],
            "priority": 60,
        },
    ],
    # Indication is MIP-gated: only when course/dose decisions materially depend on it.
    "indication_dependent_therapy": [
        {
            "id": "indication",
            "prompt": "What are you taking {medication} for?",
            "options": [
                "Infection",
                "Pain",
                "Chronic condition",
                "Other",
                "I'm not sure",
            ],
            "priority": 50,
        },
    ],
    "renal_lab_abnormal": [
        {
            "id": "currently_taking",
            "prompt": "Are you currently taking {medication}?",
            "options": ["Yes", "No", "Not sure"],
            "priority": 10,
        },
        {
            "id": "kidney_labs_discussed",
            "prompt": (
                "Has your healthcare provider discussed your kidney test results "
                "with you in relation to {medication}?"
            ),
            "options": ["Yes", "No", "Not sure"],
            "priority": 25,
        },
    ],
}


def questions_for_triggers(
    medication: str,
    trigger_types: list[str],
    *,
    answered_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Render and dedupe question templates for the fired trigger types."""
    answered = answered_ids or set()
    merged: dict[str, dict[str, Any]] = {}
    for trigger_type in trigger_types:
        for template in _QUESTION_BANK.get(trigger_type) or []:
            qid = template["id"]
            if qid in answered:
                continue
            rendered = {
                "id": qid,
                "prompt": template["prompt"].format(medication=medication),
                "priority": template.get("priority", 100),
                "trigger_types": [trigger_type],
            }
            if template.get("options"):
                rendered["options"] = list(template["options"])
            if template.get("type"):
                rendered["type"] = template["type"]
            if template.get("multi"):
                rendered["multi"] = True
            existing = merged.get(qid)
            if existing:
                # Prefer the more urgent (lower priority) prompt when ids collide.
                # For currently_taking, prefer the short "Are you currently taking {med}?"
                # form when allergy + pregnancy (or similar) both fire.
                take_prompt = rendered["priority"] < existing["priority"]
                if qid == "currently_taking":
                    short = "are you currently taking "
                    rendered_short = short in rendered["prompt"].lower()
                    existing_short = short in existing["prompt"].lower()
                    if rendered_short and not existing_short:
                        take_prompt = True
                    elif existing_short and not rendered_short:
                        take_prompt = False
                if take_prompt:
                    existing["prompt"] = rendered["prompt"]
                    if "options" in rendered:
                        existing["options"] = list(rendered["options"])
                    if "type" in rendered:
                        existing["type"] = rendered["type"]
                    if rendered.get("multi"):
                        existing["multi"] = True
                existing["priority"] = min(existing["priority"], rendered["priority"])
                existing["trigger_types"] = sorted(
                    set(existing["trigger_types"]) | set(rendered["trigger_types"])
                )
            else:
                merged[qid] = rendered
    questions = sorted(merged.values(), key=lambda q: (q["priority"], q["id"]))
    for question in questions:
        question.pop("priority", None)
    return questions
