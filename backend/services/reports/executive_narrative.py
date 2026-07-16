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


def _join_names(names: list[str]) -> str:
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + f" and {names[-1]}"


def _duplicate_names(duplicate_therapy_report: dict | None) -> list[str]:
    """Name each duplicate by shared class or drug, never assuming 'statin'."""
    names: list[str] = []
    for dup in (duplicate_therapy_report or {}).get("duplicates") or []:
        classes = dup.get("shared_therapeutic_classes") or []
        candidate = str(classes[0]) if classes else ""
        if not candidate:
            token = (dup.get("generic1") or dup.get("drug1") or "").strip().lower().split()
            candidate = token[0] if token else ""
        if candidate and candidate not in names:
            names.append(candidate)
    if not names and (duplicate_therapy_report or {}).get("duplicate_therapy_count"):
        names.append("medication")
    return names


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
    matched_bleeding = [term for term in bleeding_terms if term in actions_text]
    if len(matched_bleeding) >= 2:
        # Name only the agents actually present so the narrative never claims
        # drugs the patient is not taking.
        agents = [term for term in matched_bleeding if term != "bleeding"]
        if agents:
            themes.append(f"bleeding risk with {_join_names(agents)}")
        else:
            themes.append("bleeding risk from the current regimen")

    for name in _duplicate_names(duplicate_therapy_report):
        themes.append(f"duplicate {name} therapy")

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
            str(item.get("headline") or ""),
            str(item.get("reason") or ""),
        ]).lower()
        rule_id = str(item.get("rule_id") or "").lower()
        if rule_id == "hyperkalemia_raas_triple" or "hyperkalemia triple" in text:
            themes.append("hyperkalemia triple threat with ACE/ARB and MRA therapy")
            continue
        if rule_id == "af_anticoagulant_antiplatelet_nsaid_triple" or "triple antithrombotic" in text:
            themes.append("stacked anticoagulant, antiplatelet, and NSAID bleeding risk")
            continue
        if rule_id == "copd_bronchodilator_monotherapy_gap" or "laba/lama" in text:
            themes.append("COPD on LAMA monotherapy without LABA coverage")
            continue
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
        if "hyperkalemia" in theme or "bleeding" in theme or "duplicate" in theme:
            # These themes already name the actual agents/classes involved.
            urgent.append(theme)
        elif "COPD" in theme or "LAMA" in theme:
            urgent.append(theme)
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
