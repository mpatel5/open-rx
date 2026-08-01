"""Preventive care and guideline optimization — the 'What's Missing?' engine."""

from __future__ import annotations

from datetime import date, timedelta

PREVENTIVE_SCREENING = [
    ("influenza_vaccine", "Influenza vaccine", {"min_age": 6}),
    ("pneumococcal_vaccine", "Pneumococcal vaccine", {"min_age": 65}),
    ("pcv20", "PCV20 (pneumococcal)", {"min_age": 65}),
    ("rsv_vaccine", "RSV vaccine", {"min_age": 60}),
    ("shingles_vaccine", "Shingles vaccine (Shingrix)", {"min_age": 50}),
    ("covid_booster", "COVID booster", {"min_age": 65}),
    ("diabetic_eye_exam", "Diabetic eye exam", {"condition_keywords": ["diabetes"]}),
    ("diabetic_foot_exam", "Diabetic foot exam", {"condition_keywords": ["diabetes"]}),
    ("urine_albumin", "Urine albumin", {"condition_keywords": ["diabetes", "ckd", "kidney"]}),
    ("depression_screening", "Depression screening", {"min_age": 18}),
    ("fall_risk", "Fall-risk assessment", {"min_age": 65}),
]

LIFESTYLE_BY_CONDITION = {
    "diabetes": ["Nutrition counseling", "Exercise", "Weight management"],
    "ckd": ["Nutrition (sodium/potassium as indicated)", "Blood pressure self-monitoring"],
    "copd": ["Smoking cessation", "Exercise / pulmonary rehab as indicated"],
    "atrial fibrillation": ["Alcohol moderation", "Sleep hygiene"],
    "osteoarthritis": ["Exercise", "Weight management", "Sleep hygiene"],
}


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _visit_date(patient: dict | None, visit_date: str | None = None) -> date:
    if visit_date:
        parsed = _parse_date(visit_date)
        if parsed:
            return parsed
    return date.today()


def _preventive_history(patient: dict | None) -> dict:
    """Structured preventive care already documented (FHIR / EHR ready)."""
    raw = (patient or {}).get("preventive_care") or {}
    immunizations = list(raw.get("immunizations") or [])
    screenings = list(raw.get("screenings") or raw.get("screening") or [])
    labs = list(raw.get("labs") or [])
    return {
        "immunizations": immunizations,
        "screenings": screenings,
        "labs": labs,
    }


def _history_entry(
    history: dict,
    gap_id: str,
) -> dict | None:
    for bucket in ("immunizations", "screenings", "labs"):
        for item in history.get(bucket) or []:
            item_id = (item.get("id") or item.get("type") or "").lower()
            if item_id == gap_id.lower():
                return item
    return None


def _screening_interval_days(gap_id: str) -> int | None:
    return {
        "influenza_vaccine": 240,  # ~same season / 8 months
        "covid_booster": 365,
        "diabetic_eye_exam": 365,
        "diabetic_foot_exam": 365,
        "urine_albumin": 365,
        "depression_screening": 365,
        "fall_risk": 365,
    }.get(gap_id)


def _is_preventive_complete(
    gap_id: str,
    *,
    patient: dict | None,
    visit: date,
) -> tuple[bool, str | None]:
    """Return (complete, reason) based on documented patient preventive history."""
    history = _preventive_history(patient)
    entry = _history_entry(history, gap_id)
    if not entry:
        return False, None

    status = (entry.get("status") or "").lower()
    if status in {"completed", "done", "given", "administered"}:
        return True, entry.get("date") or entry.get("documented_date") or "documented"

    event_date = _parse_date(entry.get("date") or entry.get("documented_date"))
    if not event_date:
        return False, None

    if gap_id in {"pcv20", "pneumococcal_vaccine", "shingles_vaccine"}:
        return True, event_date.isoformat()

    interval = _screening_interval_days(gap_id)
    if interval is None:
        return True, event_date.isoformat()
    if (visit - event_date).days <= interval:
        return True, event_date.isoformat()
    return False, None


def _blob(conditions: list[str] | None, patient: dict | None = None) -> str:
    items = list(conditions or [])
    if patient:
        items.extend(patient.get("conditions") or [])
    return " ".join(str(c).lower() for c in items)


def _med_names(medications: list[dict] | None) -> set[str]:
    names: set[str] = set()
    for med in medications or []:
        for field in ("generic_name", "raw_name"):
            token = (med.get(field) or "").strip().lower()
            if token:
                names.add(token.split()[0])
    return names


def _regimen_med_names(recommended_regimen: dict | None) -> set[str]:
    """Meds on the optimized plan (excludes stops; includes planned additions)."""
    names: set[str] = set()
    for row in (recommended_regimen or {}).get("regimen_plan") or []:
        action = (row.get("action") or "").lower()
        token = (row.get("medication") or "").lower().split()[0]
        if not token:
            continue
        if action in {"stop", "deprescribe", "replace"}:
            continue
        names.add(token)
    return names


def _current_regimen_med_names(recommended_regimen: dict | None) -> set[str]:
    """Meds the patient is actually on now — excludes planned additions."""
    names: set[str] = set()
    for row in (recommended_regimen or {}).get("regimen_plan") or []:
        action = (row.get("action") or "").lower()
        token = (row.get("medication") or "").lower().split()[0]
        if not token or action in {"stop", "deprescribe", "add"}:
            continue
        names.add(token)
    return names


def _planned_additions(recommended_regimen: dict | None) -> list[dict]:
    return [
        row
        for row in (recommended_regimen or {}).get("regimen_plan") or []
        if (row.get("action") or "").lower() == "add"
    ]


def _generic_token(name: str) -> str:
    return (name or "").strip().lower().split()[0]


def _primary_prevention(patient: dict | None, conditions_blob: str) -> list[dict]:
    age = (patient or {}).get("age")
    items: list[dict] = []
    if age is not None and age >= 18:
        items.append({"label": "Tobacco use screening and cessation counseling", "status": "ongoing"})
    if age is not None and age >= 40 and "diabetes" not in conditions_blob:
        items.append({"label": "Diabetes screening", "status": "periodic if risk factors"})
    if age is not None and age >= 18:
        items.append({"label": "Blood pressure screening", "status": "annual"})
    if age is not None and age >= 40 and not any(
        k in conditions_blob for k in ("hyperlipidemia", "coronary", "ascvd", "stroke")
    ):
        items.append({"label": "Lipid screening", "status": "periodic"})
    if age is not None and age >= 50:
        items.append({"label": "Colorectal cancer screening", "status": "per USPSTF age/risk"})
    return items


def _disease_sections(
    conditions_blob: str,
    med_names: set[str],
    *,
    guideline_report: dict | None = None,
    recommended_regimen: dict | None = None,
    duplicate_therapy_report: dict | None = None,
    patient: dict | None = None,
) -> list[dict]:
    sections: list[dict] = []

    if "diabetes" in conditions_blob:
        current_names = _current_regimen_med_names(recommended_regimen) or med_names
        additions = _planned_additions(recommended_regimen)
        diabetes_meds = {"metformin", "glipizide", "empagliflozin", "dapagliflozin", "canagliflozin"}
        current = [name.title() for name in sorted(current_names & diabetes_meds)]
        recommended_addition = [
            row.get("medication") or ""
            for row in additions
            if _generic_token(row.get("medication") or "") in {"empagliflozin", "dapagliflozin", "canagliflozin"}
        ]
        on_sglt2_now = bool(current_names & {"empagliflozin", "dapagliflozin", "canagliflozin"})
        gap = None
        recommendation = None
        reason = None
        status = None
        if not on_sglt2_now and ("ckd" in conditions_blob or "kidney" in conditions_blob):
            gap = "Missing SGLT2 inhibitor on current regimen"
            recommendation = recommended_addition[0] if recommended_addition else "Consider empagliflozin"
            reason = "ADA/KDIGO recommend SGLT2 inhibitor for CKD with diabetes."
            if recommended_addition:
                status = "Guideline gap will be resolved if recommendation accepted."
        elif on_sglt2_now:
            recommendation = "Continue SGLT2 inhibitor for cardiorenal benefit"
            reason = "Regimen includes guideline-directed SGLT2 therapy."
        for finding in (guideline_report or {}).get("findings") or []:
            text = f"{finding.get('recommendation') or ''} {finding.get('reason') or ''}".lower()
            if "sglt2" in text and not on_sglt2_now:
                gap = gap or "Guideline-preferred cardiorenal therapy gap"
                recommendation = finding.get("recommendation") or recommendation
                reason = finding.get("reason") or reason
                if recommended_addition and not status:
                    status = "Guideline gap will be resolved if recommendation accepted."
        section: dict = {
            "condition": "Diabetes",
            "current": current or ["See regimen"],
            "gap": gap,
            "recommendation": recommendation,
            "reason": reason,
        }
        if recommended_addition and not on_sglt2_now:
            section["recommended_addition"] = recommended_addition
        if status:
            section["status"] = status
        sections.append(section)

    if "ckd" in conditions_blob or "kidney" in conditions_blob:
        current_names = _current_regimen_med_names(recommended_regimen) or med_names
        current = [name.title() for name in sorted(current_names & {"lisinopril", "spironolactone", "metformin"})]
        urine_complete, urine_date = _is_preventive_complete(
            "urine_albumin",
            patient=patient,
            visit=_visit_date(patient),
        )
        section = {
            "condition": "CKD",
            "current": current or ["See regimen"],
        }
        if urine_complete:
            section["status"] = f"Urine albumin documented ({urine_date})"
        else:
            section["gap"] = "No recent urine albumin monitoring documented"
            section["recommendation"] = "Obtain urine albumin/creatinine ratio annually"
            section["reason"] = "KDIGO recommends albuminuria monitoring in CKD."
        sections.append(section)

    if "atrial fibrillation" in conditions_blob or "afib" in conditions_blob:
        sections.append({
            "condition": "Atrial Fibrillation",
            "recommendations": [
                "Continue anticoagulation if CHA₂DS₂-VASc indicates",
                "Review bleeding risk annually",
                "Calculate HAS-BLED",
                "Confirm CHA₂DS₂-VASc indication",
            ],
        })

    current_names = _current_regimen_med_names(recommended_regimen) or med_names
    statin_count = len(current_names & {"atorvastatin", "simvastatin", "rosuvastatin", "pravastatin"})
    dup = (duplicate_therapy_report or {}).get("duplicate_therapy_count", 0)
    has_dup_on_plan = statin_count > 1
    if "hyperlipidemia" in conditions_blob or statin_count > 0 or dup:
        current = [name.title() for name in sorted(current_names & {"atorvastatin", "simvastatin", "rosuvastatin", "pravastatin"})]
        sections.append({
            "condition": "Hyperlipidemia",
            "current": current if current else ["Statin therapy"],
            "gap": "Duplicate statin therapy" if has_dup_on_plan else None,
            "recommendation": "Continue one evidence-based statin; repeat lipid panel in 4–12 weeks",
            "reason": "Single high-intensity statin preferred when tolerated.",
        })

    return sections


def _preventive_gaps(
    patient: dict | None,
    conditions_blob: str,
    *,
    visit_date: str | None = None,
) -> tuple[list[dict], list[dict]]:
    age = (patient or {}).get("age")
    visit = _visit_date(patient, visit_date)
    due: list[dict] = []
    completed: list[dict] = []
    for gap_id, label, rules in PREVENTIVE_SCREENING:
        min_age = rules.get("min_age")
        if min_age is not None and age is not None and age < min_age:
            continue
        keywords = rules.get("condition_keywords") or []
        if keywords and not any(k in conditions_blob for k in keywords):
            continue
        if gap_id == "pneumococcal_vaccine" and _is_preventive_complete("pcv20", patient=patient, visit=visit)[0]:
            completed.append({
                "id": gap_id,
                "label": label,
                "status": "complete",
                "documented": _is_preventive_complete("pcv20", patient=patient, visit=visit)[1],
            })
            continue
        is_complete, documented = _is_preventive_complete(gap_id, patient=patient, visit=visit)
        if is_complete:
            completed.append({
                "id": gap_id,
                "label": label,
                "status": "complete",
                "documented": documented,
            })
            continue
        due.append({"id": gap_id, "label": label, "status": "due"})
    return due, completed


def _personalized_immunizations(
    patient: dict | None,
    *,
    visit_date: str | None = None,
) -> dict:
    age = (patient or {}).get("age")
    visit = _visit_date(patient, visit_date)
    vaccine_ids = {
        "influenza_vaccine",
        "rsv_vaccine",
        "shingles_vaccine",
        "pcv20",
        "pneumococcal_vaccine",
        "covid_booster",
    }
    eligible: list[dict] = []
    completed: list[dict] = []
    for gap_id, label, rules in PREVENTIVE_SCREENING:
        if gap_id not in vaccine_ids:
            continue
        min_age = rules.get("min_age")
        if min_age is not None and age is not None and age < min_age:
            continue
        if gap_id == "pneumococcal_vaccine" and _is_preventive_complete("pcv20", patient=patient, visit=visit)[0]:
            completed.append(_immunization_card("pcv20", "PCV20 (pneumococcal)", patient=patient, visit=visit))
            continue
        is_complete, documented = _is_preventive_complete(gap_id, patient=patient, visit=visit)
        if is_complete:
            completed.append(_immunization_card(gap_id, label, patient=patient, visit=visit))
            continue
        eligible.append(_immunization_card(gap_id, label, patient=patient, visit=visit))

    header = f"Age {age:g} — Eligible" if age is not None else "Eligible immunizations"
    return {
        "age": age,
        "header": header,
        "vaccines": eligible,
        "completed_vaccines": completed,
    }


def _lifestyle_items(conditions_blob: str) -> list[str]:
    items: list[str] = []
    for keyword, recommendations in LIFESTYLE_BY_CONDITION.items():
        if keyword not in conditions_blob:
            continue
        items.extend(recommendations)
    return list(dict.fromkeys(items))


from backend.services.dosing.calculator_report import format_risk_calculator_panel
from backend.services.evidence.uspstf_api import load_cache_meta, recommendations_for_patient
from backend.services.reports.clinical_formatting import format_risk_value, polish_clinical_display

_VACCINE_META: dict[str, dict] = {
    "influenza_vaccine": {
        "short_label": "Influenza",
        "evidence": "CDC",
        "due_recommendation": "Due this season",
    },
    "covid_booster": {
        "short_label": "COVID booster",
        "evidence": "CDC",
        "due_recommendation": "Due per age and risk",
    },
    "rsv_vaccine": {
        "short_label": "RSV",
        "evidence": "CDC",
        "due_recommendation": "Discuss with patient",
    },
    "pcv20": {
        "short_label": "PCV20",
        "evidence": "CDC",
        "due_recommendation": "One-time series if not documented",
    },
    "pneumococcal_vaccine": {
        "short_label": "Pneumococcal",
        "evidence": "CDC",
        "due_recommendation": "Confirm PCV20 status",
    },
    "shingles_vaccine": {
        "short_label": "Shingles (Shingrix)",
        "evidence": "CDC",
        "due_recommendation": "Two-dose series if not complete",
    },
}


def _immunization_card(
    gap_id: str,
    label: str,
    *,
    patient: dict | None,
    visit: date,
) -> dict:
    meta = _VACCINE_META.get(gap_id, {})
    short_label = meta.get("short_label") or label
    evidence = meta.get("evidence") or "CDC"
    is_complete, documented = _is_preventive_complete(gap_id, patient=patient, visit=visit)
    if is_complete:
        return {
            "id": gap_id,
            "label": short_label,
            "status": "Already documented",
            "recommendation": "No action",
            "evidence": evidence,
            "documented": documented,
            "checked": True,
        }

    history = _preventive_history(patient)
    entry = _history_entry(history, gap_id)
    status, recommendation = _immunization_status(
        gap_id, entry, history, meta, patient=patient
    )

    return {
        "id": gap_id,
        "label": short_label,
        "status": status,
        "recommendation": recommendation,
        "evidence": evidence,
        "checked": False,
    }


_DECLINED_STATUSES = {"declined", "refused", "patient declined", "patient refused"}


def _has_immunization_history(patient: dict | None, history: dict) -> bool:
    """Was any immunization record supplied at all for this patient?"""
    if history.get("immunizations"):
        return True
    return "preventive_care" in (patient or {})


def _immunization_status(
    gap_id: str,
    entry: dict | None,
    history: dict,
    meta: dict,
    *,
    patient: dict | None,
) -> tuple[str, str]:
    """Distinguish Declined vs Not documented vs Unknown for a due vaccine.

    (Completed is handled earlier via _is_preventive_complete.)
    """
    due_reco = meta.get("due_recommendation") or "Due"
    if entry:
        raw = (entry.get("status") or "").strip().lower()
        if raw in _DECLINED_STATUSES:
            return "Patient declined", "Re-offer and document shared decision"
        return polish_clinical_display(entry.get("status") or "Documented"), due_reco
    # No entry for this vaccine.
    if _has_immunization_history(patient, history):
        # We have an immunization record for this patient, and this vaccine is absent.
        return "Not documented", due_reco
    # No immunization data supplied at all — we genuinely cannot say.
    return "Unknown", due_reco


def _risk_scores(guideline_report: dict | None) -> list[dict]:
    raw = (guideline_report or {}).get("risk_calculators")
    if isinstance(raw, dict):
        panel = format_risk_calculator_panel(raw)
    elif isinstance(raw, list):
        panel = raw
    else:
        panel = []
    scores: list[dict] = []
    for entry in panel:
        if entry.get("status") not in {"calculated", "missing_inputs"}:
            continue
        values = entry.get("values") or {}
        display_bits = []
        for key in ("score", "ten_year_risk_percent", "egfr_ml_min_1_73m2", "ckd_stage", "risk_category"):
            if values.get(key) is not None:
                display_bits.append(format_risk_value(key, values[key]))
        scores.append({
            "name": entry.get("title") or entry.get("id") or "Risk score",
            "status": entry.get("status"),
            "summary": "; ".join(display_bits) if display_bits else entry.get("note"),
            "recommendation": entry.get("recommendation"),
        })
    return scores


def _patient_has_uspstf_demographics(patient: dict | None) -> bool:
    patient = patient or {}
    if patient.get("age") is None:
        return False
    sex_raw = str(patient.get("sex") or "").strip().lower()
    return sex_raw in {"male", "female", "m", "f"}


def _uspstf_section_status(patient: dict | None, uspstf: dict | None) -> str:
    if uspstf is None:
        return "unavailable"
    explicit = uspstf.get("status")
    if explicit in {"ready", "unavailable", "incomplete_profile", "none_due"}:
        return str(explicit)
    if not _patient_has_uspstf_demographics(patient):
        return "incomplete_profile"
    if not (uspstf.get("items") or []):
        return "none_due"
    return "ready"


def _enrich_uspstf_block(uspstf: dict, *, status: str) -> dict:
    enriched = dict(uspstf)
    enriched["status"] = status
    meta = load_cache_meta()
    if meta.get("synced_at") and not enriched.get("retrieved_at"):
        enriched["retrieved_at"] = meta["synced_at"]
    if meta.get("etag") and not enriched.get("dataset_version"):
        enriched["dataset_version"] = meta["etag"]
    return enriched


def build_preventive_care_report(
    *,
    patient: dict | None = None,
    medications: list[dict] | None = None,
    recommended_regimen: dict | None = None,
    guideline_report: dict | None = None,
    duplicate_therapy_report: dict | None = None,
    lab_assessment: dict | None = None,
    visit_date: str | None = None,
) -> dict:
    conditions = (patient or {}).get("conditions") or []
    blob = _blob(conditions, patient)
    med_names = _regimen_med_names(recommended_regimen) or _med_names(medications)
    due_screening, completed_screening = _preventive_gaps(patient, blob, visit_date=visit_date)
    uspstf = recommendations_for_patient(patient, grades=["A", "B"])
    uspstf_status = _uspstf_section_status(patient, uspstf)
    if uspstf is not None:
        uspstf = _enrich_uspstf_block(uspstf, status=uspstf_status)
    primary_prevention = (
        []
        if uspstf_status in {"ready", "none_due"}
        else _primary_prevention(patient, blob)
    )

    return {
        "title": "Preventive Care & Guideline Optimization",
        "uspstf_status": uspstf_status,
        "primary_prevention": primary_prevention,
        "uspstf_recommendations": uspstf,
        "disease_sections": _disease_sections(
            blob,
            med_names,
            guideline_report=guideline_report,
            recommended_regimen=recommended_regimen,
            duplicate_therapy_report=duplicate_therapy_report,
            patient=patient,
        ),
        "preventive_screening": due_screening,
        "completed_preventive_care": completed_screening,
        "personalized_immunizations": _personalized_immunizations(patient, visit_date=visit_date),
        "lifestyle": _lifestyle_items(blob),
        "risk_scores": _risk_scores(guideline_report),
        "guideline_findings": [
            {
                "recommendation": item.get("recommendation") or item.get("reason"),
                "reason": item.get("reason"),
                "severity": item.get("severity"),
            }
            for item in (guideline_report or {}).get("findings") or []
            if item.get("recommendation") or item.get("reason")
        ][:8],
        "assessment_gaps": (guideline_report or {}).get("assessment_gaps") or [],
    }


def _format_immunization_card(item: dict, *, checked: bool) -> list[str]:
    prefix = "☑" if checked else "□"
    lines = [f"  {prefix} {item.get('label') or 'Immunization'}"]
    if item.get("status"):
        lines.append(f"    Status: {item['status']}")
    if item.get("recommendation"):
        lines.append(f"    Recommendation: {item['recommendation']}")
    if item.get("evidence"):
        lines.append(f"    Evidence: {item['evidence']}")
    if checked and item.get("documented"):
        lines.append(f"    Documented: {item['documented']}")
    return lines


def format_preventive_care_text(report: dict) -> str:
    if not report:
        return ""

    title = report.get("title", "Preventive Care & Guideline Optimization")
    lines = [title, "=" * len(title), ""]

    primary = report.get("primary_prevention") or []
    if primary:
        lines.extend(["Primary Prevention", ""])
        for item in primary:
            status = item.get("status")
            label = item.get("label") or "Preventive measure"
            lines.append(f"□ {label}" + (f" ({status})" if status else ""))
        lines.append("")

    uspstf = report.get("uspstf_recommendations") or {}
    uspstf_items = uspstf.get("items") or []
    if uspstf_items:
        lines.extend(["USPSTF Preventive Recommendations", ""])
        for item in uspstf_items[:12]:
            grade = item.get("grade")
            title = item.get("title") or "Recommendation"
            prefix = f"[Grade {grade}] " if grade else ""
            lines.append(f"• {prefix}{title}")
            if item.get("text"):
                lines.append(f"  {item['text']}")
            if item.get("url"):
                lines.append(f"  Source: {item['url']}")
        if uspstf.get("copyright_notice_url"):
            lines.append(f"  {uspstf.get('citation')}")
            lines.append(f"  Copyright: {uspstf['copyright_notice_url']}")
        lines.append("")

    disease_sections = report.get("disease_sections") or []
    if disease_sections:
        lines.extend(["Secondary Prevention", "Guideline-directed therapy by condition", ""])
        for section in disease_sections:
            lines.append(section.get("condition") or "Condition")
            if section.get("current"):
                lines.append("Current Regimen")
                for item in section["current"]:
                    lines.append(f"  • {item}")
            recommended_addition = section.get("recommended_addition") or []
            if recommended_addition:
                lines.append("Recommended Addition")
                for item in recommended_addition:
                    lines.append(f"  • {item}")
            if section.get("gap"):
                lines.append(f"Gap\n  {section['gap']}")
            if section.get("status"):
                lines.append(f"Status\n  {section['status']}")
            if section.get("recommendation"):
                lines.append(f"Recommendation\n  {section['recommendation']}")
            if section.get("reason"):
                lines.append(f"Reason\n  {section['reason']}")
            for rec in section.get("recommendations") or []:
                lines.append(f"  • {rec}")
            lines.append("")

    screening = report.get("preventive_screening") or []
    personalized = report.get("personalized_immunizations") or {}
    vaccines = personalized.get("vaccines") or []
    completed_vaccines = personalized.get("completed_vaccines") or []
    if completed_vaccines:
        lines.extend(["Completed immunizations", ""])
        for item in completed_vaccines:
            lines.extend(_format_immunization_card(item, checked=True))
        lines.append("")
    if vaccines:
        lines.extend([personalized.get("header") or "Due immunizations", ""])
        for item in vaccines:
            lines.extend(_format_immunization_card(item, checked=False))
        lines.append("")
    else:
        vaccine_items = [
            item for item in screening
            if "vaccine" in item["label"].lower() or "booster" in item["label"].lower()
        ]
        if vaccine_items:
            lines.extend(["Vaccines", ""])
            for item in vaccine_items:
                lines.append(f"□ {item['label']}")
            lines.append("")

    other_screening = [
        item for item in screening
        if "vaccine" not in item["label"].lower() and "booster" not in item["label"].lower()
    ]
    completed_screening = report.get("completed_preventive_care") or []
    if completed_screening:
        lines.extend(["Completed screening / prevention", ""])
        for item in completed_screening:
            if "vaccine" in item["label"].lower() or "booster" in item["label"].lower():
                continue
            documented = item.get("documented")
            suffix = f" ({documented})" if documented else ""
            lines.append(f"  ☑ {item['label']}{suffix}")
        lines.append("")
    if other_screening:
        lines.extend(["Screening", ""])
        for item in other_screening:
            lines.append(f"□ {item['label']}")
        lines.append("")

    lifestyle = report.get("lifestyle") or []
    if lifestyle:
        lines.extend(["Lifestyle", ""])
        for item in lifestyle:
            lines.append(f"• {item}")
        lines.append("")

    risk_scores = report.get("risk_scores") or []
    if risk_scores:
        lines.extend(["Risk Scores", ""])
        for score in risk_scores:
            lines.append(score.get("name") or "Risk score")
            if score.get("summary"):
                lines.append(f"  {score['summary']}")
            if score.get("recommendation"):
                lines.append(f"  {score['recommendation']}")
            lines.append("")

    findings = report.get("guideline_findings") or []
    if findings and not report.get("disease_sections"):
        lines.append("Guideline Optimization")
        for item in findings[:5]:
            if item.get("recommendation"):
                lines.append(f"  • {item['recommendation']}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"
