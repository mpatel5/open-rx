"""Adaptive trigger engine: DailyMed knowledge × patient context → follow-ups.

Workflow per medication:
  Medication → DailyMed review → MedlinePlus validation/clarification →
  identify specific concern → determine required info → ask only missing questions.

Questions are selected from activated groups based on specific signals — never
by cloning a generic risk-category question set onto every med.
"""

from __future__ import annotations

from typing import Any

from backend.services.adaptive.knowledge import load_medication_knowledge
from backend.services.adaptive.questions import (
    ALLERGY_HISTORY_IDS,
    PATIENT_LEVEL_IDS,
    SCOPE_PATIENT,
    START_NOT_STARTED,
    START_STATUS_NOT_STARTED,
    _allergy_conflict_activation,
    questions_for_activations,
)
from backend.services.intelligence.families.allergies import evaluate_allergy_findings

# Lab thresholds used only to decide whether more interview questions are needed.
_ALT_HIGH = 120.0
_AST_HIGH = 120.0
_EGFR_LOW = 30.0
_CREATININE_HIGH = 2.0

# Synthetic follow-up block for patient-scoped questions (OB care, etc.).
_PATIENT_FOLLOWUP_ID = "patient"
_PATIENT_FOLLOWUP_KEY = "patient"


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
    Map regimen medication display names → conflicting **selected** allergy labels.

    Chip-driven gate: both are required —
      1) patient selected an allergy chip / allergen, and
      2) Clinical Intelligence allergy evaluation matches that allergen to a regimen med
         via DailyMed and/or MedlinePlus (OR; agreement not required).

    Never starts an allergy interview merely because a med belongs to a class
    (e.g. Pen V alone does not imply a penicillin interview without a
    Penicillin chip). Class chips like "Sulfa antibiotics" attach follow-ups
    only to matched meds (SMX/TMP), the same way "Penicillin" attaches to
    Penicillin V.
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

    _, report = evaluate_allergy_findings(
        patient={"allergies": allergies},
        medications=meds,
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


def _normalize_allergen_key(label: str) -> str:
    return " ".join(str(label or "").lower().split())


def _allergen_keys(labels: list[str] | None) -> frozenset[str]:
    return frozenset(
        key for key in (_normalize_allergen_key(label) for label in (labels or [])) if key
    )


def _allergy_history_allergen_label(
    conflicts: list[str] | None,
    medication_display: str,
) -> str:
    """
    Frame HISTORY by the **selected allergy chip** that matched this med.

    Chip-driven: conflicts come only from selected allergens that DailyMed
    matched to the regimen med (never invent a class interview without a chip).
    Prefer the matched chip label (e.g. "Sulfa antibiotics") over the med name.
    """
    for label in conflicts or []:
        cleaned = str(label or "").strip()
        if cleaned:
            return cleaned
    return medication_display


def interview_medication_label(name: str) -> str:
    """
    Patient-facing med label for follow-up headers/prompts.

    Prefer ``Generic (Brand)`` when a common brand is known (e.g. SMX/TMP →
    Bactrim DS). Stored canonical medication keys stay unchanged.
    """
    raw = str(name or "").strip()
    if not raw:
        return raw
    lower = raw.lower()
    brand_hit = any(token in lower for token in ("bactrim", "septra", "sulfatrim"))
    smx_hit = (
        "sulfamethoxazole" in lower
        or "tmp-smx" in lower
        or "tmp/smx" in lower
        or "co-trimoxazole" in lower
        or "cotrimoxazole" in lower
        or ("trimethoprim" in lower and "sulfa" in lower)
    )
    if brand_hit or smx_hit:
        brand = "Bactrim DS"
        if "septra" in lower:
            brand = "Septra DS" if "ds" in lower else "Septra"
        elif "sulfatrim" in lower:
            brand = "Sulfatrim"
        elif "bactrim" in lower and "ds" not in lower and lower.strip() not in {
            "bactrim",
            "bactrim ds",
        }:
            # Preserve a more specific entered brand string when present.
            brand = raw if raw[0].isupper() else raw.title()
            if brand.lower() == "bactrim":
                brand = "Bactrim DS"
        return f"Sulfamethoxazole and Trimethoprim ({brand})"
    return raw


def _history_answered_allergens(
    med_follow_ups: dict | None,
    allergy_by_med: dict[str, list[str]],
) -> set[str]:
    """Allergens whose ALLERGY_HISTORY deep-dive was already collected."""
    done: set[str] = set()
    for med, answers in (med_follow_ups or {}).items():
        if not isinstance(answers, dict):
            continue
        if not (ALLERGY_HISTORY_IDS & set(answers.keys())):
            continue
        done |= set(_allergen_keys(allergy_by_med.get(med)))
    return done


def _allergy_section_from_packet(packet: dict) -> str | None:
    """Best-effort DailyMed section for allergy-conflict provenance."""
    explicit = packet.get("allergy_section")
    if explicit:
        return str(explicit)
    # Hypersensitivity language is most often in Contraindications.
    return "contraindications"


def _section_for_signal(packet: dict, signal_key: str) -> str | None:
    signals = packet.get("signals") or {}
    sections = signals.get("signal_sections") or {}
    return sections.get(signal_key)


def _medlineplus_ref(packet: dict) -> dict[str, Any] | None:
    ref = packet.get("medlineplus_ref")
    return ref if isinstance(ref, dict) and ref else None


def _mothertobaby_ref(packet: dict) -> dict[str, Any] | None:
    """MotherToBaby supporting_validation when MTB contributed pregnancy concern."""
    ref = packet.get("mothertobaby_ref")
    if not isinstance(ref, dict) or not ref:
        return None
    sources = (packet.get("signals") or {}).get("pregnancy_risk_sources") or []
    if "mothertobaby" in sources or (packet.get("signals") or {}).get(
        "signal_sections", {}
    ).get("pregnancy_risk") == "mothertobaby":
        return ref
    return None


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

    def fire(
        trigger_type: str,
        severity: str,
        rationale: str,
        *,
        signal_key: str | None = None,
        evidence: dict | None = None,
        dailymed_section: str | None = None,
        include_mothertobaby: bool = False,
    ):
        section = dailymed_section
        if section is None and signal_key:
            section = _section_for_signal(packet, signal_key)
        mtb_ref = _mothertobaby_ref(packet) if include_mothertobaby else None
        triggers.append(
            {
                "id": f"{packet.get('ingredient') or medication}:{trigger_type}",
                "type": trigger_type,
                "medication": medication,
                "severity": severity,
                "rationale": rationale,
                "dailymed_section": section,
                "medlineplus_ref": _medlineplus_ref(packet),
                "mothertobaby_ref": mtb_ref,
                "evidence": {
                    "reference_url": packet.get("reference_url"),
                    "signals": {k: v for k, v in signals.items() if v and k != "signal_sections"},
                    "dailymed_section": section,
                    **({"mothertobaby_ref": mtb_ref} if mtb_ref else {}),
                    **(evidence or {}),
                },
            }
        )

    if patient.get("pregnant") is True and signals.get("pregnancy_risk"):
        fire(
            "pregnancy_contraindication",
            "critical",
            f"Pregnancy is documented and labeling/knowledge for {medication} indicates pregnancy risk.",
            signal_key="pregnancy_risk",
            evidence={"knowledge": "pregnancy_risk"},
            include_mothertobaby=True,
        )

    if patient.get("breastfeeding") is True and signals.get("lactation_risk"):
        fire(
            "lactation_risk",
            "high",
            f"Breastfeeding is documented and labeling/knowledge for {medication} indicates lactation risk.",
            signal_key="lactation_risk",
            evidence={"knowledge": "lactation_risk"},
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
            signal_key="hepatotoxicity",
            evidence={"labs": {"alt": alt, "ast": ast}},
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
            signal_key="renal_dosing",
            evidence={"labs": {"egfr": egfr, "creatinine": creatinine}},
        )

    if allergy_conflicts:
        fire(
            "severe_allergy_conflict",
            "high",
            f"Reported allergy history conflicts with {medication}.",
            dailymed_section=_allergy_section_from_packet(packet),
            evidence={"allergies": allergy_conflicts},
        )

    med_answers = _med_follow_up_answers(patient.get("med_follow_ups"), medication)
    if signals.get("acute_therapy") and not (
        med_answers.get("duration") and med_answers.get("start_date")
    ):
        fire(
            "acute_therapy_context",
            "medium",
            f"Labeling for {medication} suggests time-limited therapy; course details are needed.",
            signal_key="acute_therapy",
            evidence={"knowledge": "acute_therapy"},
        )

    # Minimum Information Principle: ask indication only when it materially changes review.
    answered = set(patient.get("answered_question_ids") or [])
    if (
        signals.get("indication_dependent")
        and "indication" not in answered
        and not med_answers.get("indication")
    ):
        fire(
            "indication_dependent_therapy",
            "medium",
            f"Labeling for {medication} suggests dosing or course may depend on the treated condition.",
            signal_key="indication_dependent",
            evidence={"knowledge": "indication_dependent"},
        )

    return triggers


def _activations_for_med(
    packet: dict,
    triggers: list[dict[str, Any]],
    *,
    include_allergy_history: bool,
    allergy_conflicts: list[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Build medication-level and patient-level activations from fired concerns.

    Selection is concern- and signal-specific:
      pregnancy_risk alone → currently_taking, last_dose (+ patient OB once)
      pregnancy_risk + indication_dependent → also indication
      allergy → HISTORY (once/allergen) then Current Exposure then Care
        Coordination; course/indication nest under Current Exposure when those
        concerns also fired
    """
    signals = packet.get("signals") or {}
    med_activations: list[dict[str, Any]] = []
    patient_activations: list[dict[str, Any]] = []
    trigger_types = {t["type"] for t in triggers}
    by_type = {t["type"]: t for t in triggers}
    medication = packet["medication"]
    medication_display = interview_medication_label(medication)
    allergen_label = _allergy_history_allergen_label(
        allergy_conflicts, medication_display
    )

    def _base(trigger: dict[str, Any]) -> dict[str, Any]:
        return {
            "trigger_type": trigger["type"],
            "reason": trigger.get("rationale"),
            "dailymed_section": trigger.get("dailymed_section"),
            "medlineplus_ref": trigger.get("medlineplus_ref") or _medlineplus_ref(packet),
            "mothertobaby_ref": trigger.get("mothertobaby_ref") or (
                _mothertobaby_ref(packet)
                if trigger["type"] == "pregnancy_contraindication"
                else None
            ),
            "medication_display": medication_display,
        }

    if "pregnancy_contraindication" in by_type:
        trigger = by_type["pregnancy_contraindication"]
        ids = ["currently_taking", "last_dose"]
        # Tailor by evidence: only ask indication when labeling says it matters.
        if signals.get("indication_dependent") or "indication_dependent_therapy" in trigger_types:
            ids.append("indication")
        med_activations.append({**_base(trigger), "question_ids": ids})
        patient_activations.append(
            {**_base(trigger), "question_ids": ["ob_care"]}
        )

    if "lactation_risk" in by_type:
        trigger = by_type["lactation_risk"]
        med_activations.append(
            {
                **_base(trigger),
                "question_ids": ["currently_taking", "lactation_discussed"],
            }
        )

    if "hepatotoxicity_lab_abnormal" in by_type:
        trigger = by_type["hepatotoxicity_lab_abnormal"]
        med_activations.append(
            {
                **_base(trigger),
                "question_ids": ["currently_taking", "liver_labs_discussed"],
            }
        )

    if "renal_lab_abnormal" in by_type:
        trigger = by_type["renal_lab_abnormal"]
        med_activations.append(
            {
                **_base(trigger),
                "question_ids": ["currently_taking", "kidney_labs_discussed"],
            }
        )

    if "severe_allergy_conflict" in by_type:
        trigger = by_type["severe_allergy_conflict"]
        med_activations.append(
            _allergy_conflict_activation(
                base=_base(trigger),
                include_allergy_history=include_allergy_history,
                include_indication=(
                    "indication_dependent_therapy" in trigger_types
                    or bool(signals.get("indication_dependent"))
                ),
                include_course="acute_therapy_context" in trigger_types,
                allergen=allergen_label,
                medication_display=medication_display,
            )
        )

    if (
        "indication_dependent_therapy" in by_type
        and "pregnancy_contraindication" not in by_type
        and "severe_allergy_conflict" not in by_type
    ):
        # Pregnancy / allergy paths already included indication when signaled.
        trigger = by_type["indication_dependent_therapy"]
        med_activations.append({**_base(trigger), "question_ids": ["indication"]})

    if (
        "acute_therapy_context" in by_type
        and "severe_allergy_conflict" not in by_type
    ):
        trigger = by_type["acute_therapy_context"]
        med_activations.append(
            {**_base(trigger), "question_ids": ["start_date", "duration"]}
        )

    return med_activations, patient_activations


def _med_follow_up_answers(
    med_follow_ups: dict | None,
    medication: str,
) -> dict:
    """Lookup med_follow_ups for a medication (exact, then case-insensitive)."""
    bag = med_follow_ups or {}
    if medication in bag and isinstance(bag[medication], dict):
        return bag[medication]
    target = str(medication or "").strip().lower()
    if not target:
        return {}
    for key, answers in bag.items():
        if str(key or "").strip().lower() == target and isinstance(answers, dict):
            return answers
    return {}


def _is_not_started(med_answers: dict) -> bool:
    """True when the patient has marked this med as prescribed but not started."""
    if not isinstance(med_answers, dict):
        return False
    if str(med_answers.get("start_status") or "") == START_STATUS_NOT_STARTED:
        return True
    if str(med_answers.get("start_date") or "") == START_NOT_STARTED:
        return True
    return str(med_answers.get("currently_taking") or "") == START_NOT_STARTED


def _ruled_out_question_ids(med_answers: dict | None) -> set[str]:
    """
    Questions already logically ruled out by prior answers for this med.

    Never ask for information a previous answer made irrelevant:
      - not started yet → no last_dose (and no redundant start_date)
      - currently_taking = No → no last_dose
    """
    skip: set[str] = set()
    if not isinstance(med_answers, dict):
        return skip
    currently = str(med_answers.get("currently_taking") or "")
    if _is_not_started(med_answers):
        skip.add("last_dose")
        # Dedupe: not-started via currently_taking already answers start timing.
        skip.add("start_date")
    elif currently == "No":
        skip.add("last_dose")
    return skip


def _answered_ids_for_med(
    *,
    medication: str,
    answered: set[str],
    med_follow_ups: dict | None,
) -> set[str]:
    """
    Skip ids already answered for this med, or answered patient-level globally.

    Exposure trio stays per-medication (not skipped from other meds' answers).
    Patient-level ids (ob_care) are always global.
    Also skip ids ruled out by prior answers (e.g. not started → no last_dose).
    """
    med_answers = _med_follow_up_answers(med_follow_ups, medication)
    patient_answers = _med_follow_up_answers(med_follow_ups, _PATIENT_FOLLOWUP_KEY)
    skip = set(med_answers.keys()) | set(patient_answers.keys())
    # Global answered_question_ids: honor patient-level + anything already
    # recorded for this med; do not import another med's exposure trio.
    for qid in answered:
        if qid in PATIENT_LEVEL_IDS:
            skip.add(qid)
        elif qid in med_answers:
            skip.add(qid)
    skip |= _ruled_out_question_ids(med_answers)
    return skip


def _block_has_severe_allergy_conflict(block: dict[str, Any]) -> bool:
    """True when a medication follow-up block was driven by an allergy conflict."""
    if block.get("allergens"):
        return True
    for tid in block.get("trigger_ids") or []:
        token = str(tid or "")
        if token.endswith(":severe_allergy_conflict") or (
            ":severe_allergy_conflict" in token
        ):
            return True
    return False


def _allergy_conflict_meds_first(follow_ups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Stable partition: allergy-conflict med blocks before other med blocks.

    Preserves relative regimen order within each partition. Patient-scoped
    blocks (if any) stay at the front.
    """
    patient: list[dict[str, Any]] = []
    allergy: list[dict[str, Any]] = []
    other: list[dict[str, Any]] = []
    for block in follow_ups:
        if block.get("scope") == "patient" or block.get("id") == _PATIENT_FOLLOWUP_ID:
            patient.append(block)
        elif _block_has_severe_allergy_conflict(block):
            allergy.append(block)
        else:
            other.append(block)
    return patient + allergy + other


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
            if not key or key in {"crcl", "weight_kg"}:
                # CrCl is derived. Weight is asked only after creatinine is present
                # (see _augment_panels_for_missing_renal_inputs).
                # eGFR may be entered from a lab report or calculated from creatinine.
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


def _patient_weight_kg(patient: dict | None) -> float | None:
    patient = patient or {}
    vitals = patient.get("vitals") or {}
    for source in (vitals.get("weight_kg"), patient.get("weight_kg")):
        if isinstance(source, bool):
            continue
        if isinstance(source, (int, float)):
            return float(source)
    # Allow weight collected via lab-panel draft key.
    return _lab_float(patient.get("labs") or {}, "weight_kg")


def _augment_panels_for_missing_renal_inputs(
    panels: list[dict[str, Any]],
    patient: dict | None,
) -> list[dict[str, Any]]:
    """
    After creatinine is known, ask for still-missing CrCl inputs (weight).

    Does not ask for weight before creatinine — patients who only know eGFR
    should not be prompted for CrCl inputs.
    """
    labs = (patient or {}).get("labs") or {}
    creatinine = _lab_float(labs, "creatinine")
    if creatinine is None:
        return panels

    if _patient_weight_kg(patient) is not None:
        return panels

    weight_row = {
        "key": "weight_kg",
        "label": "Weight",
        "unit": "kg",
        "required": False,
        "why": "Needed to estimate creatinine clearance (CrCl) from your creatinine.",
    }

    next_panels = [dict(panel) for panel in panels]
    kidney = next((panel for panel in next_panels if panel.get("id") == "kidney"), None)
    if kidney is None:
        kidney = {
            "id": "kidney",
            "title": "Kidney Function",
            "labs": [],
            "reasons": ["Creatinine clearance needs body weight."],
        }
        next_panels.insert(0, kidney)
    else:
        kidney["labs"] = list(kidney.get("labs") or [])
        kidney["reasons"] = list(kidney.get("reasons") or [])

    if not any(lab.get("key") == "weight_kg" for lab in kidney["labs"]):
        kidney["labs"].append(weight_row)
    reason = "Weight is needed to estimate creatinine clearance (CrCl)."
    if reason not in kidney["reasons"]:
        kidney["reasons"].append(reason)
    return next_panels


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
    weight_kg: float | None = None,
    conditions: list[str] | None = None,
    answered_question_ids: list[str] | None = None,
    med_follow_ups: dict | None = None,
    label_sections_cache: dict[str, dict] | None = None,
    dose_documents: dict | None = None,
    mothertobaby_cache: dict[str, dict] | None = None,
    medlineplus_cache: dict[str, dict] | None = None,
    fetch_remote: bool = True,
) -> dict[str, Any]:
    """
    Continuously evaluate patient interview state against DailyMed-derived
    knowledge (plus MotherToBaby / MedlinePlus pregnancy OR-check) and return
    adaptive lab prompts + follow-up questions.
    """
    labs_in = dict(labs or {})
    # Weight may arrive as a lab-panel key; keep it on vitals for CrCl.
    weight_from_labs = labs_in.pop("weight_kg", None)
    resolved_weight = weight_kg
    if resolved_weight is None and isinstance(weight_from_labs, (int, float)):
        resolved_weight = float(weight_from_labs)

    patient = {
        "age": age,
        "sex": sex,
        "pregnant": pregnant,
        "breastfeeding": breastfeeding,
        "menopausal": menopausal,
        "allergies": allergies or [],
        "labs": labs_in,
        "conditions": conditions or [],
        "answered_question_ids": answered_question_ids or [],
        "med_follow_ups": med_follow_ups or {},
    }
    if resolved_weight is not None:
        patient["weight_kg"] = resolved_weight
        patient["vitals"] = {"weight_kg": resolved_weight}

    # Fill eGFR from creatinine + age + sex when not already documented.
    from backend.services.dosing.calculators import enrich_patient_renal_labs

    patient = enrich_patient_renal_labs(patient)

    packets = load_medication_knowledge(
        medications,
        label_sections_cache=label_sections_cache,
        dose_documents=dose_documents,
        mothertobaby_cache=mothertobaby_cache,
        medlineplus_cache=medlineplus_cache,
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
    patient_activations: list[dict[str, Any]] = []
    scheduled_history_allergens = _history_answered_allergens(
        med_follow_ups, allergy_by_med
    )

    for packet in packets:
        conflicts = allergy_by_med.get(packet["medication"])
        triggers = _evaluate_med_triggers(
            packet,
            patient,
            allergy_conflicts=conflicts,
        )
        if not triggers:
            continue
        all_triggers.extend(triggers)

        allergen_keys = _allergen_keys(conflicts)
        include_history = True
        if conflicts:
            # Once-per-allergen HISTORY; exposure trio remains per-med.
            if allergen_keys and allergen_keys <= scheduled_history_allergens:
                include_history = False
            elif allergen_keys & scheduled_history_allergens:
                # Partial overlap: still skip HISTORY when any shared allergen
                # already completed the deep-dive.
                include_history = False

        med_acts, patient_acts = _activations_for_med(
            packet,
            triggers,
            include_allergy_history=include_history,
            allergy_conflicts=conflicts,
        )
        if conflicts and include_history and allergen_keys:
            scheduled_history_allergens |= set(allergen_keys)
        patient_activations.extend(patient_acts)

        answered_for_med = _answered_ids_for_med(
            medication=packet["medication"],
            answered=answered,
            med_follow_ups=med_follow_ups,
        )
        # Never put patient-level questions under a med block.
        answered_for_med |= PATIENT_LEVEL_IDS

        questions = questions_for_activations(
            packet["medication"],
            med_acts,
            answered_ids=answered_for_med,
        )
        if questions:
            display_med = interview_medication_label(packet["medication"])
            follow_ups.append(
                {
                    "id": packet.get("ingredient") or packet["medication"].lower(),
                    "medication": packet["medication"],
                    "display_medication": display_med,
                    "scope": "medication",
                    "trigger_ids": [t["id"] for t in triggers],
                    "questions": questions,
                    **(
                        {"allergens": list(conflicts)}
                        if conflicts
                        else {}
                    ),
                }
            )

    # High-risk interview order: allergy-conflicted meds before pregnancy /
    # acute / indication / monitoring-only med blocks (stable within each group).
    follow_ups = _allergy_conflict_meds_first(follow_ups)

    # Patient-level once: OB care (and similar) when any pregnancy-risk concern fired.
    # Skip when already answered at demographics (answered_question_ids / patient bag).
    if patient_activations:
        patient_answered: set[str] = set()
        patient_bag = (med_follow_ups or {}).get(_PATIENT_FOLLOWUP_KEY, {}) or {}
        patient_answered |= set(patient_bag.keys())
        patient_answered |= PATIENT_LEVEL_IDS & answered
        # Also treat answers stored under any med for patient-level ids as done.
        for answers in (med_follow_ups or {}).values():
            if isinstance(answers, dict):
                patient_answered |= PATIENT_LEVEL_IDS & set(answers.keys())

        patient_questions = questions_for_activations(
            None,
            patient_activations,
            answered_ids=patient_answered,
        )
        # Deduplicate patient-level ids (multiple pregnancy-risk meds → OB once).
        seen_patient: set[str] = set()
        deduped_patient: list[dict] = []
        for question in patient_questions:
            if question["id"] in seen_patient:
                continue
            seen_patient.add(question["id"])
            # Ensure scope stamp is patient_level.
            question["scope"] = SCOPE_PATIENT
            if isinstance(question.get("provenance"), dict):
                question["provenance"]["scope"] = SCOPE_PATIENT
                question["provenance"]["medication"] = None
            deduped_patient.append(question)
        if deduped_patient:
            follow_ups.insert(
                0,
                {
                    "id": _PATIENT_FOLLOWUP_ID,
                    "medication": None,
                    "label": "Your care",
                    "scope": "patient",
                    "trigger_ids": [
                        act.get("trigger_type") for act in patient_activations if act.get("trigger_type")
                    ],
                    "questions": deduped_patient,
                },
            )

    return {
        "triggers": all_triggers,
        "follow_ups": follow_ups,
        "lab_panels": _augment_panels_for_missing_renal_inputs(
            _lab_panels_from_packets(packets),
            patient,
        ),
        "labs": {
            key: value
            for key, value in (patient.get("labs") or {}).items()
            if isinstance(value, (int, float)) and not isinstance(value, bool)
        },
        "weight_kg": _patient_weight_kg(patient),
        "knowledge": [
            {
                "medication": p["medication"],
                "signals": p["signals"],
                "reference_url": p.get("reference_url"),
                "medlineplus_ref": p.get("medlineplus_ref"),
                "mothertobaby_ref": p.get("mothertobaby_ref"),
                "source": p.get("source"),
            }
            for p in packets
        ],
        "engine": "adaptive_trigger_engine",
        "version": 2,
    }
