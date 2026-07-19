"""Adaptive trigger engine: DailyMed knowledge × patient context → follow-ups."""

from __future__ import annotations

from typing import Any

from backend.services.adaptive.knowledge import load_medication_knowledge
from backend.services.adaptive.questions import questions_for_triggers
from backend.services.safety.allergies import check_allergy_conflicts

# Lab thresholds used only to decide whether more interview questions are needed.
_ALT_HIGH = 120.0
_AST_HIGH = 120.0
_EGFR_LOW = 30.0
_CREATININE_HIGH = 2.0


# Allergy reaction deep-dive ids stay per-medication so each conflicted med
# still receives the full interview block (unless that med already answered them).
_PER_MED_ALLERGY_DETAIL_IDS = frozenset(
    {
        "allergy_reaction",
        "allergy_timing",
        "allergy_emergency",
        "allergy_when",
        "allergy_rechallenge",
        "allergy_reaction_other",
        "currently_taking",
        "allergy_clinician_aware",
        "last_dose",
    }
)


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


def _allergy_conflict_medications(
    medications: list[str],
    allergies: list[str | dict] | None,
    *,
    label_sections_cache: dict[str, dict] | None = None,
) -> dict[str, list[str]]:
    """
    Map regimen medication display names → conflicting allergy labels.

    Uses the same allergy×med engine as analysis (ingredient identity + DailyMed
    label mention), not naive name substring matching. Class chips like
    "Sulfa antibiotics" therefore attach follow-ups to sulfamethoxazole/TMP
    the same way "Penicillin" attaches to Penicillin G.
    """
    if not medications or not allergies:
        return {}

    meds: list[dict[str, Any]] = []
    display_by_key: dict[str, str] = {}
    for name in medications:
        display = str(name or "").strip()
        if not display:
            continue
        key = display.lower()
        display_by_key[key] = display
        meds.append(
            {
                "status": "found",
                "generic_name": key,
                "raw_name": display,
            }
        )
    if not meds:
        return {}

    report = check_allergy_conflicts(
        meds,
        allergies,
        label_sections_cache=label_sections_cache,
    )

    conflicted: dict[str, list[str]] = {}
    for entry in report.get("conflicts") or []:
        raw = str(entry.get("raw_name") or "").strip()
        generic = str(entry.get("medication") or "").strip()
        display = (
            display_by_key.get(raw.lower())
            or display_by_key.get(generic.lower())
            or raw
            or generic
        )
        if not display:
            continue
        allergy_label = str(entry.get("allergy") or "").strip()
        bucket = conflicted.setdefault(display, [])
        if allergy_label and allergy_label not in bucket:
            bucket.append(allergy_label)
    return conflicted


def _evaluate_med_triggers(
    packet: dict,
    patient: dict,
    *,
    allergy_conflicts: list[str] | None = None,
) -> list[dict[str, Any]]:
    signals = packet.get("signals") or {}
    medication = packet["medication"]
    labs = patient.get("labs") or {}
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

    if allergy_conflicts:
        fire(
            "severe_allergy_conflict",
            "high",
            f"Reported allergy history conflicts with {medication}.",
            {"allergies": allergy_conflicts},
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
    """Recommend lab panels from DailyMed monitoring extraction (deduped across meds)."""
    panels: dict[str, dict] = {}
    lab_index: dict[str, dict[str, dict]] = {}  # panel_id -> lab_key -> lab row

    for packet in packets:
        signals = packet.get("signals") or {}
        med = packet["medication"]
        monitoring_labs = signals.get("monitoring_labs") or []
        for lab in monitoring_labs:
            key = lab.get("key")
            if not key or key == "egfr":
                # eGFR is derived from creatinine + age + sex — never asked.
                continue
            panel_id = lab.get("panel") or "other"
            title = lab.get("panel_title") or panel_id.replace("_", " ").title()
            why = lab.get("why") or "Label recommends laboratory monitoring for this medicine."
            reason = f"{med}: {why}"

            if panel_id not in panels:
                panels[panel_id] = {
                    "id": panel_id,
                    "title": title,
                    "labs": [],
                    "reasons": [],
                }
                lab_index[panel_id] = {}
            if reason not in panels[panel_id]["reasons"]:
                panels[panel_id]["reasons"].append(reason)

            existing = lab_index[panel_id].get(key)
            if existing is None:
                row = {
                    "key": key,
                    "label": lab.get("label") or key,
                    "unit": lab.get("unit") or "",
                    "required": bool(lab.get("required")),
                    "why": why,
                }
                lab_index[panel_id][key] = row
                panels[panel_id]["labs"].append(row)
            else:
                # Prefer required=True if any med marks it required.
                if lab.get("required"):
                    existing["required"] = True
                if why and why not in (existing.get("why") or ""):
                    if "recommends monitoring" in why:
                        existing["why"] = why

    return list(panels.values())


def evaluate_adaptive_intake(
    *,
    medications: list[str],
    age: float | None = None,
    sex: str | None = None,
    pregnant: bool | None = None,
    breastfeeding: bool | None = None,
    menopausal: bool | None = None,
    allergies: list[str | dict] | None = None,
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

    allergy_by_med = _allergy_conflict_medications(
        [p["medication"] for p in packets],
        allergies,
        label_sections_cache=label_sections_cache,
    )

    all_triggers: list[dict] = []
    follow_ups: list[dict] = []
    answered = set(answered_question_ids or [])

    for packet in packets:
        triggers = _evaluate_med_triggers(
            packet,
            patient,
            allergy_conflicts=allergy_by_med.get(packet["medication"]),
        )
        if not triggers:
            continue
        all_triggers.extend(triggers)
        trigger_types = [t["type"] for t in triggers]
        # Prefer per-medication answered ids so each conflicted med still gets the
        # full allergy deep-dive + trio (predictable per-med interview blocks).
        med_answers = (med_follow_ups or {}).get(packet["medication"], {}) or {}
        answered_for_med = set(med_answers.keys()) | {
            qid for qid in answered if qid not in _PER_MED_ALLERGY_DETAIL_IDS
        }
        questions = questions_for_triggers(
            packet["medication"],
            trigger_types,
            answered_ids=answered_for_med,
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
