"""Monitoring and follow-up care plan derived from optimized regimen and patient context."""

from __future__ import annotations

MED_MONITORING: dict[str, dict] = {
    "empagliflozin": {
        "responsible_clinician": "Endocrinology / Primary Care",
        "before_starting": ["eGFR", "Blood pressure", "Volume status"],
        "follow_up": {
            "2–4 weeks": ["Renal function"],
            "3 months": ["HbA1c"],
        },
        "monitor": [
            "Ketoacidosis symptoms",
            "Genital infections",
            "Volume depletion",
        ],
    },
    "warfarin": {
        "responsible_clinician": "Anticoagulation Clinic / Cardiology",
        "monitor": ["INR", "Bleeding signs", "CBC if indicated"],
        "follow_up": {
            "After medication changes": [
                "Repeat INR within 3–7 days",
                "Adjust dose as needed",
            ],
        },
    },
    "spironolactone": {
        "responsible_clinician": "Nephrology / Cardiology / Primary Care",
        "monitor": ["Potassium", "Creatinine", "Blood pressure"],
        "follow_up": {
            "3–7 days": ["Repeat potassium if K+ elevated or RAAS changed"],
            "2–4 weeks": ["Repeat BMP (creatinine, potassium)"],
        },
    },
    "metformin": {
        "responsible_clinician": "Endocrinology / Primary Care",
        "monitor": ["Renal function", "Vitamin B12 (long-term)"],
        "follow_up": {
            "3 months": ["eGFR", "HbA1c"],
        },
    },
    "lisinopril": {
        "responsible_clinician": "Nephrology / Primary Care",
        "monitor": ["Potassium", "Creatinine", "Blood pressure"],
        "follow_up": {
            "1–2 weeks": ["BMP if dose changed or hyperkalemia risk"],
            "3 months": ["eGFR", "Urine albumin if CKD"],
        },
    },
    "atorvastatin": {
        "responsible_clinician": "Primary Care / Cardiology",
        "monitor": ["LFTs if hepatic impairment", "Muscle symptoms"],
        "follow_up": {
            "4–12 weeks": ["Lipid panel after statin change"],
        },
    },
    "allopurinol": {
        "responsible_clinician": "Primary Care / Rheumatology",
        "monitor": ["Renal function", "Rash/hypersensitivity"],
        "follow_up": {
            "3 months": ["Serum urate"],
        },
    },
}


def _generic_token(name: str) -> str:
    return (name or "").strip().lower().split()[0]


def _conditions_blob(patient: dict | None, conditions: list[str] | None = None) -> str:
    items = list(conditions or [])
    if patient:
        items.extend(patient.get("conditions") or [])
    return " ".join(str(item).lower() for item in items)


def _immediate_actions(recommended_regimen: dict | None) -> list[str]:
    actions: list[str] = []
    for row in (recommended_regimen or {}).get("regimen_plan") or []:
        action = (row.get("action") or "").lower()
        med = row.get("medication") or "Medication"
        reason = row.get("reason") or ""
        if action == "stop" and "duplicate statin" in reason.lower():
            actions.append("Stop duplicate statin therapy")
        elif action == "replace" and "ibuprofen" in med.lower():
            actions.append("Discontinue ibuprofen")
            actions.append("Begin acetaminophen if analgesia needed")
        elif action == "deprescribe":
            actions.append(f"Deprescribe {med}")
        elif action == "replace" and "glipizide" in med.lower():
            actions.append("Switch glipizide to empagliflozin when clinically appropriate")
        elif action == "add" and "empagliflozin" in med.lower():
            if not any("empagliflozin" in item.lower() for item in actions):
                actions.append("Initiate empagliflozin per guideline-directed diabetes/CKD therapy")

    for change in (recommended_regimen or {}).get("changes") or []:
        action = (change.get("action") or "").lower()
        med = change.get("medication") or ""
        if action == "stop" and "statin" in med.lower():
            if "Stop duplicate statin therapy" not in actions:
                actions.append("Stop duplicate statin therapy")
    return list(dict.fromkeys(actions))


def _timed_labs(
    patient: dict | None,
    conditions_blob: str,
    *,
    recommended_regimen: dict | None = None,
    lab_assessment: dict | None = None,
) -> dict[str, list[str]]:
    labs: dict[str, list[str]] = {
        "3–7 days": [],
        "2–4 weeks": [],
        "3 months": [],
    }
    meds_on_plan = {
        _generic_token(row.get("medication") or "")
        for row in (recommended_regimen or {}).get("regimen_plan") or []
        if (row.get("action") or "").lower() not in {"stop", "deprescribe", "replace"}
    }
    for change in (recommended_regimen or {}).get("changes") or []:
        if change.get("action") in {"switch", "add"} and change.get("replacement"):
            meds_on_plan.add(_generic_token(change["replacement"]))

    if "warfarin" in meds_on_plan or "anticoag" in conditions_blob:
        labs["3–7 days"].append("INR")

    if (
        {"lisinopril", "spironolactone", "warfarin"} & meds_on_plan
        or "hyperkalemia" in conditions_blob
        or (patient or {}).get("labs", {}).get("potassium", 0) >= 5.0
    ):
        labs["3–7 days"].append("Potassium")

    if "ckd" in conditions_blob or "diabetes" in conditions_blob or meds_on_plan & {
        "metformin", "empagliflozin", "lisinopril", "spironolactone"
    }:
        labs["3–7 days"].extend(["Serum creatinine", "eGFR"])

    if "diabetes" in conditions_blob:
        labs["3 months"].append("HbA1c")

    if "hyperlipidemia" in conditions_blob or "statin" in conditions_blob or meds_on_plan & {"atorvastatin"}:
        labs["3 months"].append("Lipid panel")

    if "ckd" in conditions_blob or "diabetes" in conditions_blob:
        labs["3 months"].append("Urine albumin/creatinine ratio")

    for item in (lab_assessment or {}).get("missing_labs") or []:
        label = item.get("label") or item.get("lab") or ""
        if not label:
            continue
        if "albumin" in label.lower() and "Urine albumin/creatinine ratio" not in labs["3 months"]:
            labs["3 months"].append("Urine albumin/creatinine ratio")

    for key in labs:
        labs[key] = list(dict.fromkeys(labs[key]))
    return labs


def _timed_assessments(conditions_blob: str, recommended_regimen: dict | None) -> dict[str, list[str]]:
    assess: dict[str, list[str]] = {
        "3–7 days": [],
        "2–4 weeks": [],
        "3 months": [],
    }
    if "warfarin" in {
        _generic_token(row.get("medication") or "")
        for row in (recommended_regimen or {}).get("regimen_plan") or []
    } or "atrial fibrillation" in conditions_blob:
        assess["3–7 days"].append("Bleeding")

    if "potassium" in conditions_blob or "ckd" in conditions_blob:
        assess["3–7 days"].append("Hyperkalemia symptoms")

    assess["3–7 days"].append("Blood pressure")

    assess["2–4 weeks"].extend([
        "Medication adherence",
        "Adverse drug effects",
        "Review medication changes",
        "Pain control",
        "Sleep quality",
    ])

    if "diabetes" in conditions_blob:
        assess["3 months"].append("Diabetes control")
    if "hypertension" in conditions_blob or "blood pressure" in conditions_blob:
        assess["3 months"].append("Blood pressure goal")
    if "ckd" in conditions_blob:
        assess["3 months"].append("CKD progression")

    for key in assess:
        assess[key] = list(dict.fromkeys(assess[key]))
    return assess


def _medication_monitoring(regimen_plan: list[dict]) -> list[dict]:
    blocks: list[dict] = []
    seen: set[str] = set()
    for row in regimen_plan:
        if (row.get("action") or "").lower() in {"stop", "deprescribe"}:
            continue
        token = _generic_token(row.get("medication") or "")
        if not token or token in seen:
            continue
        catalog = MED_MONITORING.get(token)
        if not catalog:
            continue
        seen.add(token)
        blocks.append({
            "medication": row.get("medication") or token.title(),
            **catalog,
        })
    for row in regimen_plan:
        if (row.get("action") or "").lower() != "add":
            continue
        token = _generic_token(row.get("medication") or "")
        if token in seen or token not in MED_MONITORING:
            continue
        seen.add(token)
        blocks.append({
            "medication": row.get("medication") or token.title(),
            **MED_MONITORING[token],
        })
    return blocks


def build_monitoring_care_plan(
    *,
    patient: dict | None = None,
    recommended_regimen: dict | None = None,
    lab_assessment: dict | None = None,
    medications: list[dict] | None = None,
) -> dict:
    conditions = _conditions_blob(patient)
    regimen_plan = (recommended_regimen or {}).get("regimen_plan") or []
    timed_labs = _timed_labs(
        patient,
        conditions,
        recommended_regimen=recommended_regimen,
        lab_assessment=lab_assessment,
    )
    timed_assess = _timed_assessments(conditions, recommended_regimen)

    return {
        "title": "Monitoring & Follow-Up Care Plan",
        "immediate": _immediate_actions(recommended_regimen),
        "within_3_7_days": {
            "labs": timed_labs.get("3–7 days") or [],
            "assess": timed_assess.get("3–7 days") or [],
        },
        "within_2_4_weeks": timed_assess.get("2–4 weeks") or [],
        "within_3_months": {
            "labs": timed_labs.get("3 months") or [],
            "assess": timed_assess.get("3 months") or [],
        },
        "long_term": [
            "Annual medication reconciliation",
            "Annual deprescribing review",
            "Guideline reassessment",
            "Vaccine review",
        ],
        "medication_monitoring": _medication_monitoring(regimen_plan),
    }


def format_monitoring_care_plan_text(report: dict) -> str:
    if not report:
        return ""

    title = report.get("title", "Monitoring & Follow-Up Care Plan")
    lines = [title, "=" * len(title), ""]

    immediate = report.get("immediate") or []
    if immediate:
        lines.extend(["[Immediate] Immediate (Today)", "-" * 17])
        for item in immediate:
            lines.append(f"✓ {item}")
        lines.append("")

    block_3_7 = report.get("within_3_7_days") or {}
    if block_3_7.get("labs") or block_3_7.get("assess"):
        lines.extend(["[3–7 days] Within 3–7 Days", "-" * 16])
        if block_3_7.get("labs"):
            lines.append("Labs")
            for lab in block_3_7["labs"]:
                lines.append(f" • {lab}")
        if block_3_7.get("assess"):
            lines.append("Assess")
            for item in block_3_7["assess"]:
                lines.append(f" • {item}")
        lines.append("")

    weeks = report.get("within_2_4_weeks") or []
    if weeks:
        lines.extend(["[1–2 weeks] Within 2–4 Weeks", "-" * 18])
        for item in weeks:
            lines.append(f"✓ {item}")
        lines.append("")

    block_3mo = report.get("within_3_months") or {}
    if block_3mo.get("labs") or block_3mo.get("assess"):
        lines.extend(["[3 months] Within 3 Months", "-" * 16])
        if block_3mo.get("labs"):
            lines.append("Labs")
            for lab in block_3mo["labs"]:
                lines.append(f" • {lab}")
        if block_3mo.get("assess"):
            lines.append("Assess")
            for item in block_3mo["assess"]:
                lines.append(f" • {item}")
        lines.append("")

    long_term = report.get("long_term") or []
    if long_term:
        lines.extend(["Long-Term", "-" * 9])
        for item in long_term:
            lines.append(f"✓ {item}")
        lines.append("")

    med_blocks = report.get("medication_monitoring") or []
    if med_blocks:
        lines.append("Medication-Specific Monitoring")
        lines.append("-" * 32)
        lines.append("")
        for block in med_blocks:
            lines.append(block.get("medication") or "Medication")
            responsible = block.get("responsible_clinician")
            if responsible:
                lines.append(f"Responsible: {responsible}")
            lines.append("Monitoring")
            before = block.get("before_starting") or []
            if before:
                lines.extend(["", "Before starting", "-" * 15])
                for item in before:
                    lines.append(f"• {item}")
            follow = block.get("follow_up") or {}
            if follow:
                lines.append("")
                lines.append("Follow-up")
                lines.append("-" * 9)
                for window, items in follow.items():
                    lines.append(window)
                    for item in items:
                        lines.append(f" • {item}")
            monitor = block.get("monitor") or []
            if monitor:
                lines.append("")
                lines.append("Monitor")
                lines.append("-" * 7)
                for item in monitor:
                    lines.append(f"• {item}")
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"
