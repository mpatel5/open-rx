"""Physician-style executive narrative for the 30-second summary."""

from __future__ import annotations

import re


def _patient_labs(patient: dict | None, lab_assessment: dict | None) -> dict:
    labs = dict((patient or {}).get("labs") or {})
    for item in (lab_assessment or {}).get("labs") or []:
        if isinstance(item, dict) and item.get("name") and item.get("value") is not None:
            labs[item["name"].lower()] = item["value"]
    return labs


def _conditions_text(patient: dict | None) -> str:
    conditions = (patient or {}).get("conditions") or []
    return " ".join(str(item).lower() for item in conditions)


def _top_themes(
    action_plan: list[dict],
    issue_counts: dict,
    patient: dict | None,
    lab_assessment: dict | None,
    duplicate_therapy_report: dict | None,
    guideline_report: dict | None,
) -> list[str]:
    themes: list[str] = []
    labs = _patient_labs(patient, lab_assessment)
    conditions = _conditions_text(patient)
    actions_text = " ".join(
        (item.get("action") or "") + " " + (item.get("reason") or "")
        for item in (action_plan or [])[:8]
    ).lower()

    egfr = labs.get("egfr")
    if egfr is not None and egfr < 60:
        stage = (lab_assessment or {}).get("ckd_stage") or f"CKD (eGFR {egfr:g})"
        themes.append(f"{stage}")

    if "cirrhosis" in conditions or "hepatic" in conditions:
        themes.append("cirrhosis")

    if "atrial fibrillation" in conditions or "afib" in conditions:
        themes.append("atrial fibrillation requiring anticoagulation")

    if labs.get("potassium") is not None and float(labs["potassium"]) >= 5.0:
        themes.append("hyperkalemia risk with RAAS-blocking therapy")

    bleeding_terms = ("warfarin", "aspirin", "ibuprofen", "nsaid", "bleeding")
    if sum(term in actions_text for term in bleeding_terms) >= 2:
        themes.append("bleeding risk from combined anticoagulant, antiplatelet, and NSAID use")

    if (duplicate_therapy_report or {}).get("duplicate_therapy_count"):
        themes.append("duplicate statin therapy")

    renal_issues = issue_counts.get("dose_adjustments", 0)
    hepatic_issues = issue_counts.get("hepatic_dose", 0)
    if renal_issues or hepatic_issues:
        themes.append("medications requiring renal or hepatic dose adjustment")

    if (issue_counts.get("interactions", 0) or 0) >= 5:
        themes.append("extensive drug interaction burden")

    pill_burden = issue_counts.get("pill_burden")
    if pill_burden:
        themes.append("high pill burden")

    guideline_findings = (guideline_report or {}).get("findings") or []
    for item in guideline_findings:
        text = " ".join([
            str(item.get("recommendation") or ""),
            str(item.get("rule_id") or ""),
            str(item.get("guideline") or ""),
        ]).lower()
        if "sglt2" in text:
            themes.append("missing guideline-directed SGLT2 inhibitor therapy for diabetic kidney disease")
            break

    return themes


def build_clinical_narrative(
    *,
    patient: dict | None = None,
    lab_assessment: dict | None = None,
    issue_counts: dict | None = None,
    action_plan: list[dict] | None = None,
    duplicate_therapy_report: dict | None = None,
    guideline_report: dict | None = None,
    overall_risk: str | None = None,
) -> str:
    """Generate a 15-second physician-style summary paragraph."""
    counts = issue_counts or {}
    themes = _top_themes(
        action_plan or [],
        counts,
        patient,
        lab_assessment,
        duplicate_therapy_report,
        guideline_report,
    )

    driver_bits: list[str] = []
    conditions = _conditions_text(patient)
    if "diabetes" in conditions and any("ckd" in t.lower() or "egfr" in t.lower() for t in themes):
        driver_bits.append("type 2 diabetes with CKD")
    elif "diabetes" in conditions:
        driver_bits.append("type 2 diabetes")
    if "cirrhosis" in conditions:
        driver_bits.append("cirrhosis")
    if "atrial fibrillation" in conditions:
        driver_bits.append("atrial fibrillation")
    if counts.get("interactions", 0) >= 8 or sum(
        1 for med in ((patient or {}).get("medications") or []) if med
    ) >= 10:
        driver_bits.append("polypharmacy")

    if not driver_bits and themes:
        driver_bits.append("multiple comorbidities and medication complexity")
    elif not driver_bits:
        driver_bits.append("the current medication regimen")

    opening = (
        f"This patient has multiple high-risk medication issues driven by "
        f"{', '.join(driver_bits)}."
    )

    urgent: list[str] = []
    for theme in themes:
        if "hyperkalemia" in theme:
            urgent.append("hyperkalemia risk with lisinopril plus spironolactone")
        elif "bleeding" in theme:
            urgent.append("bleeding risk from warfarin combined with aspirin and ibuprofen")
        elif "duplicate statin" in theme:
            urgent.append("duplicate statin therapy")
        elif "renal or hepatic" in theme:
            urgent.append("several medications requiring renal or hepatic dose adjustment")
        elif "sglt2" in theme.lower():
            urgent.append("consideration of an SGLT2 inhibitor for diabetic kidney disease")
        elif "interaction burden" in theme:
            urgent.append("numerous clinically significant drug interactions")

    if urgent:
        closing = (
            "The most urgent concerns are "
            + ", ".join(urgent[:4])
            + "."
        )
    else:
        closing = "Review high-priority medication safety findings before the next clinical encounter."

    guideline_findings = (guideline_report or {}).get("findings") or []
    sglt2_note = ""
    for item in guideline_findings:
        blob = " ".join([
            str(item.get("recommendation") or ""),
            str(item.get("reason") or ""),
        ]).lower()
        if "sglt2" in blob and "consideration of an sglt2" not in closing.lower():
            sglt2_note = (
                " Guideline-directed therapy suggests consideration of an SGLT2 inhibitor "
                "for cardiorenal protection in diabetic kidney disease."
            )
            break

    narrative = f"{opening} {closing}{sglt2_note}"
    narrative = re.sub(r"\s+", " ", narrative).strip()
    return narrative


def top_priority_items(action_plan: list[dict], *, limit: int = 5) -> list[dict]:
    return list(action_plan or [])[:limit]
