"""Canonical note context — the single structured source every renderer projects.

This normalizes the pipeline result into Subjective / Objective / Assessment /
Plan building blocks, with missing and conflicting data represented explicitly
(never fabricated). Renderers then choose *emphasis* (physician vs pharmacist vs
patient) rather than re-deriving anything.
"""

from __future__ import annotations

import re

# Dispositions that represent an actionable drug therapy problem.
_DTP_DISPOSITIONS = {"Stop", "Reduce", "Hold", "Switch", "Review"}

# Missing labs that represent a monitoring gap worth calling out as a DTP.
_MONITORING_LABS = {"inr", "creatinine", "egfr", "potassium"}


def _clinical_payload(pr: dict) -> dict:
    return pr.get("clinical_payload") or {}


def _dispositions(pr: dict) -> list[dict]:
    cp = _clinical_payload(pr)
    if cp.get("medication_dispositions"):
        return cp["medication_dispositions"]
    reg = pr.get("recommendation_registry") or {}
    return reg.get("medication_dispositions") or []


def _subjective(pr: dict) -> dict:
    patient = pr.get("patient") or {}
    age = patient.get("age")
    sex = patient.get("sex")
    header = None
    if age is not None and sex:
        header = f"{age:g}-year-old {sex}"
    elif age is not None:
        header = f"{age:g}-year-old patient"
    return {
        "header": header,
        "conditions": list(patient.get("conditions") or []),
        "reported": list(patient.get("subjective") or patient.get("reported") or []),
        "allergies": patient.get("allergies"),
    }


def _objective(pr: dict) -> dict:
    lab_assessment = pr.get("lab_assessment") or {}
    documented = []
    for item in (lab_assessment.get("documented_labs") or []) + (lab_assessment.get("computed_labs") or []):
        label = item.get("label") or item.get("lab")
        value = item.get("display") or item.get("value")
        # Display strings often repeat the label ("Creatinine 2.1"); strip it so
        # the rendered line is "Creatinine: 2.1", not "Creatinine: Creatinine 2.1".
        if isinstance(value, str) and label and value.lower().startswith(str(label).lower()):
            stripped = value[len(str(label)):].strip(" :=-")
            value = stripped or value
        documented.append({"label": label, "value": value})
    unavailable = [
        item.get("label") or item.get("lab")
        for item in lab_assessment.get("missing_labs") or []
    ]
    medications = []
    for med in pr.get("medications") or []:
        if med.get("status") not in (None, "found"):
            continue
        medications.append(med.get("raw_name") or med.get("generic_name") or "Medication")
    return {
        "medications": medications,
        "documented_labs": documented,
        "unavailable_labs": unavailable,
    }


def _finding_med_tokens(entry: dict) -> set[str]:
    """Lowercased generic tokens named by a finding ("Atorvastatin + Simvastatin")."""
    tokens: set[str] = set()
    for value in (entry.get("medication"), entry.get("pair_label")):
        for part in re.split(r"[+/,]", value or ""):
            part = part.strip().lower()
            if part:
                tokens.add(part.split()[0])
    return tokens


def _drug_therapy_problems(pr: dict) -> list[dict]:
    """Pharmacist-oriented DTP list, pooled from every reasoning surface."""
    dtps: list[dict] = []

    # 1. Interactions & contraindications from the findings catalog.
    catalog = pr.get("findings_catalog") or {}
    entries = list(catalog.values()) if isinstance(catalog, dict) else list(catalog or [])
    duplicate_finding_meds: set[str] = set()
    for entry in entries:
        ftype = entry.get("finding_type")
        if ftype not in {"interaction", "contraindication", "duplicate_therapy"}:
            continue
        if ftype == "duplicate_therapy":
            duplicate_finding_meds |= _finding_med_tokens(entry)
        dtps.append({
            "medication": entry.get("medication") or entry.get("pair_label"),
            "problem": entry.get("headline") or entry.get("clinical_reason") or "Drug therapy problem",
            "detail": entry.get("clinical_reason"),
            "action": entry.get("recommendation"),
            "severity": entry.get("severity"),
            "source": "finding",
        })

    # 2. Non-continue dispositions (Stop/Reduce/Hold/Switch/Review).
    for disp in _dispositions(pr):
        if disp.get("disposition") not in _DTP_DISPOSITIONS:
            continue
        dtps.append({
            "medication": disp.get("medication"),
            "problem": disp.get("reason") or f"{disp.get('disposition')} recommended",
            "action": disp.get("disposition"),
            "limitation": disp.get("assessment_limitation"),
            "source": "disposition",
        })

    # 3. Data conflicts (we have data, but it disagrees). A duplicate the safety
    # layer already reported as a duplicate_therapy finding is not re-added.
    consistency = _clinical_payload(pr).get("data_consistency") or pr.get("data_consistency") or {}
    for conflict in consistency.get("conflicts") or []:
        if (
            conflict.get("type") == "duplicate_dose"
            and (conflict.get("medication") or "").strip().lower() in duplicate_finding_meds
        ):
            continue
        dtps.append({
            # Lab conflicts have no medication; their issue text already names
            # the analyte, so no label fallback (avoids "eGFR: eGFR has ...").
            "medication": conflict.get("medication"),
            "problem": conflict.get("issue"),
            "action": conflict.get("recommendation"),
            "severity": conflict.get("severity"),
            "source": "conflict",
        })

    # 4. Missing monitoring data (we have no data to evaluate).
    completeness = _clinical_payload(pr).get("data_completeness") or pr.get("data_completeness") or {}
    for missing in completeness.get("missing") or []:
        if missing.get("key") not in _MONITORING_LABS:
            continue
        dtps.append({
            "medication": None,
            "problem": f"Missing {missing.get('label')} monitoring",
            "action": missing.get("recommendation") or f"Obtain {missing.get('label')}",
            "source": "missing_data",
        })

    return dtps


def _plan(pr: dict) -> dict:
    """Prioritized plan items, split into changes / monitoring / data-gathering."""
    changes: list[str] = []
    monitoring: list[str] = []
    data_gathering: list[str] = []

    for disp in _dispositions(pr):
        d = disp.get("disposition")
        med = disp.get("medication") or "medication"
        if d in {"Stop", "Reduce", "Hold", "Switch", "Add"}:
            changes.append(f"{d} {med}" + (f" — {disp['reason']}" if disp.get("reason") else ""))
        elif d == "Review":
            changes.append(f"Review {med}" + (f" — {disp['reason']}" if disp.get("reason") else ""))

    completeness = _clinical_payload(pr).get("data_completeness") or pr.get("data_completeness") or {}
    for missing in completeness.get("missing") or []:
        target = missing.get("recommendation") or f"Obtain {missing.get('label')}"
        if missing.get("key") in _MONITORING_LABS:
            monitoring.append(target)
        else:
            data_gathering.append(target)

    return {
        "changes": changes,
        "monitoring": monitoring,
        "data_gathering": data_gathering,
    }


def _assessment_by_disease(pr: dict) -> list[dict]:
    """Physician-oriented assessment grouped by condition."""
    patient = pr.get("patient") or {}
    conditions = list(patient.get("conditions") or [])
    dispositions = _dispositions(pr)
    catalog = pr.get("findings_catalog") or {}
    entries = list(catalog.values()) if isinstance(catalog, dict) else list(catalog or [])

    assessments = [{"condition": c, "notes": []} for c in conditions]
    # A cross-cutting bucket for medication safety not tied to one disease.
    safety_notes = []
    for entry in entries:
        if entry.get("finding_type") in {"interaction", "contraindication"}:
            safety_notes.append(entry.get("headline") or entry.get("clinical_reason"))
    if safety_notes:
        assessments.append({"condition": "Medication safety", "notes": safety_notes})
    return assessments


def build_note_context(pr: dict) -> dict:
    """Project the pipeline result into a renderer-agnostic note context."""
    completeness = _clinical_payload(pr).get("data_completeness") or pr.get("data_completeness") or {}
    consistency = _clinical_payload(pr).get("data_consistency") or pr.get("data_consistency") or {}
    mos = _clinical_payload(pr).get("mos") or {}
    return {
        "subjective": _subjective(pr),
        "objective": _objective(pr),
        "drug_therapy_problems": _drug_therapy_problems(pr),
        "assessment_by_disease": _assessment_by_disease(pr),
        "plan": _plan(pr),
        "data_completeness": completeness,
        "data_consistency": consistency,
        "mos": mos,
    }
