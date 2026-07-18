"""Adaptive trigger engine: DailyMed knowledge × patient context → follow-ups."""

from __future__ import annotations

from typing import Any

from backend.services.adaptive.knowledge import load_medication_knowledge
from backend.services.adaptive.questions import questions_for_triggers

# Lab thresholds used only to decide whether more interview questions are needed.
_ALT_HIGH = 120.0
_AST_HIGH = 120.0
_EGFR_LOW = 30.0
_CREATININE_HIGH = 2.0


def _lab_float(labs: dict, *keys: str) -> float | None:
    for key in keys:
        value = labs.get(key)
        if value is None:
            continue
        try:
            return float(value)
        except (TypeError, ValueError):
            continue
    return None


def _allergy_conflict(medication: str, allergies: list[str]) -> bool:
    med = (medication or "").lower()
    if not med:
        return False
    for allergy in allergies or []:
        label = str(allergy or "").lower()
        if not label or label in {"nkda", "no known medication allergies"}:
            continue
        if label in med or med in label:
            return True
        # Class-ish overlap for common stems.
        stem = med.split()[0]
        if len(stem) >= 5 and stem in label:
            return True
    return False


def _evaluate_med_triggers(packet: dict, patient: dict) -> list[dict[str, Any]]:
    signals = packet.get("signals") or {}
    medication = packet["medication"]
    labs = patient.get("labs") or {}
    allergies = patient.get("allergies") or []
    triggers: list[dict[str, Any]] = []

    def fire(trigger_type: str, severity: str, rationale: str, evidence: dict | None = None):
        triggers.append(
            {
                "id": f"{packet.get('ingredient') or medication}:{trigger_type}",
                "type": trigger_type,
                "medication": medication,
                "severity": severity,
                "rationale": rationale,
                "evidence": {
                    "reference_url": packet.get("reference_url"),
                    "signals": {k: v for k, v in signals.items() if v},
                    **(evidence or {}),
                },
            }
        )

    if patient.get("pregnant") is True and signals.get("pregnancy_risk"):
        fire(
            "pregnancy_contraindication",
            "critical",
            f"Pregnancy is documented and labeling/knowledge for {medication} indicates pregnancy risk.",
            {"knowledge": "pregnancy_risk"},
        )

    if patient.get("breastfeeding") is True and signals.get("lactation_risk"):
        fire(
            "lactation_risk",
            "high",
            f"Breastfeeding is documented and labeling/knowledge for {medication} indicates lactation risk.",
            {"knowledge": "lactation_risk"},
        )

    alt = _lab_float(labs, "alt", "ALT")
    ast = _lab_float(labs, "ast", "AST")
    if signals.get("hepatotoxicity") and (
        (alt is not None and alt >= _ALT_HIGH) or (ast is not None and ast >= _AST_HIGH)
    ):
        fire(
            "hepatotoxicity_lab_abnormal",
            "high",
            f"Liver enzymes are markedly elevated and labeling for {medication} includes hepatotoxicity risk.",
            {"labs": {"alt": alt, "ast": ast}},
        )

    egfr = _lab_float(labs, "egfr", "eGFR")
    creatinine = _lab_float(labs, "creatinine", "Creatinine")
    if signals.get("renal_dosing") and (
        (egfr is not None and egfr < _EGFR_LOW)
        or (creatinine is not None and creatinine >= _CREATININE_HIGH)
    ):
        fire(
            "renal_lab_abnormal",
            "high",
            f"Kidney labs suggest impairment and labeling for {medication} includes renal dosing considerations.",
            {"labs": {"egfr": egfr, "creatinine": creatinine}},
        )

    if _allergy_conflict(medication, allergies):
        fire(
            "severe_allergy_conflict",
            "high",
            f"Reported allergy history overlaps with {medication}.",
            {"allergies": allergies},
        )

    answered = set(patient.get("answered_question_ids") or [])
    med_answers = (patient.get("med_follow_ups") or {}).get(medication, {}) or {}
    if signals.get("acute_therapy") and not (
        med_answers.get("duration") and med_answers.get("start_date")
    ):
        fire(
            "acute_therapy_context",
            "medium",
            f"Labeling for {medication} suggests time-limited therapy; course details are needed.",
            {"knowledge": "acute_therapy"},
        )

    # Minimum Information Principle: ask indication only when it materially changes review.
    if (
        signals.get("indication_dependent")
        and "indication" not in answered
        and not med_answers.get("indication")
    ):
        fire(
            "indication_dependent_therapy",
            "medium",
            f"Labeling for {medication} suggests dosing or course may depend on the treated condition.",
            {"knowledge": "indication_dependent"},
        )

    return triggers


def _lab_panels_from_packets(packets: list[dict]) -> list[dict[str, Any]]:
    """Recommend lab panels from labeling signals (not hardcoded med lists)."""
    panels: dict[str, dict] = {}

    def add(panel_id: str, title: str, labs: list[dict], reason: str):
        if panel_id not in panels:
            panels[panel_id] = {
                "id": panel_id,
                "title": title,
                "labs": [dict(lab) for lab in labs],
                "reasons": [],
            }
        if reason not in panels[panel_id]["reasons"]:
            panels[panel_id]["reasons"].append(reason)

    _LAB_WHY = {
        "creatinine": "Helps determine whether medication doses should be adjusted.",
        "ast": "Helps check whether liver monitoring is needed for these medicines.",
        "alt": "Helps check whether liver monitoring is needed for these medicines.",
        "wbc": "Helps check blood counts when a medicine can affect the bone marrow.",
        "hemoglobin": "Helps check blood counts when a medicine can affect the bone marrow.",
        "platelets": "Helps check blood counts when a medicine can affect the bone marrow.",
    }

    def with_why(labs: list[dict]) -> list[dict]:
        out = []
        for lab in labs:
            row = dict(lab)
            row["why"] = row.get("why") or _LAB_WHY.get(row.get("key"), "Helps review this medication more accurately.")
            out.append(row)
        return out

    for packet in packets:
        signals = packet.get("signals") or {}
        med = packet["medication"]
        if signals.get("renal_dosing"):
            add(
                "kidney",
                "Kidney Function",
                with_why(
                    [
                        {"key": "creatinine", "label": "Creatinine", "unit": "mg/dL", "required": True},
                    ]
                ),
                f"{med}: renal dosing / impairment language on label",
            )
        if signals.get("hepatotoxicity"):
            add(
                "liver",
                "Liver Function",
                with_why(
                    [
                        {"key": "ast", "label": "AST", "unit": "U/L", "required": True},
                        {"key": "alt", "label": "ALT", "unit": "U/L", "required": True},
                    ]
                ),
                f"{med}: hepatotoxicity / liver monitoring language on label",
            )
        if signals.get("myelosuppression"):
            add(
                "blood_count",
                "Blood Counts",
                with_why(
                    [
                        {"key": "wbc", "label": "WBC", "unit": "×10³/µL", "required": False},
                        {"key": "hemoglobin", "label": "Hemoglobin", "unit": "g/dL", "required": False},
                        {"key": "platelets", "label": "Platelets", "unit": "×10³/µL", "required": False},
                    ]
                ),
                f"{med}: bone marrow suppression language on label",
            )
    return list(panels.values())


def evaluate_adaptive_intake(
    *,
    medications: list[str],
    age: float | None = None,
    sex: str | None = None,
    pregnant: bool | None = None,
    breastfeeding: bool | None = None,
    menopausal: bool | None = None,
    allergies: list[str] | None = None,
    labs: dict | None = None,
    conditions: list[str] | None = None,
    answered_question_ids: list[str] | None = None,
    med_follow_ups: dict | None = None,
    label_sections_cache: dict[str, dict] | None = None,
    dose_documents: dict | None = None,
    fetch_remote: bool = True,
) -> dict[str, Any]:
    """
    Continuously evaluate patient interview state against DailyMed-derived
    knowledge and return adaptive lab prompts + follow-up questions.
    """
    patient = {
        "age": age,
        "sex": sex,
        "pregnant": pregnant,
        "breastfeeding": breastfeeding,
        "menopausal": menopausal,
        "allergies": allergies or [],
        "labs": dict(labs or {}),
        "conditions": conditions or [],
        "answered_question_ids": answered_question_ids or [],
        "med_follow_ups": med_follow_ups or {},
    }

    # eGFR is derived from creatinine + age + sex — never collected as patient input.
    from backend.services.dosing.calculators import enrich_patient_renal_labs

    patient = enrich_patient_renal_labs(patient)

    packets = load_medication_knowledge(
        medications,
        label_sections_cache=label_sections_cache,
        dose_documents=dose_documents,
        fetch_remote=fetch_remote,
    )

    all_triggers: list[dict] = []
    follow_ups: list[dict] = []
    answered = set(answered_question_ids or [])

    for packet in packets:
        triggers = _evaluate_med_triggers(packet, patient)
        if not triggers:
            continue
        all_triggers.extend(triggers)
        trigger_types = [t["type"] for t in triggers]
        questions = questions_for_triggers(
            packet["medication"],
            trigger_types,
            answered_ids=answered,
        )
        if questions:
            follow_ups.append(
                {
                    "id": packet.get("ingredient") or packet["medication"].lower(),
                    "medication": packet["medication"],
                    "trigger_ids": [t["id"] for t in triggers],
                    "questions": questions,
                }
            )

    return {
        "triggers": all_triggers,
        "follow_ups": follow_ups,
        "lab_panels": _lab_panels_from_packets(packets),
        "labs": {
            key: value
            for key, value in (patient.get("labs") or {}).items()
            if isinstance(value, (int, float)) and not isinstance(value, bool)
        },
        "knowledge": [
            {
                "medication": p["medication"],
                "signals": p["signals"],
                "reference_url": p.get("reference_url"),
                "source": p.get("source"),
            }
            for p in packets
        ],
        "engine": "adaptive_trigger_engine",
        "version": 1,
    }
