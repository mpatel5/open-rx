"""Enriched deprescribing findings with taper, monitoring, and clinical rationale."""

from __future__ import annotations

TAPER_GUIDANCE = {
    "zolpidem": "Reduce by 25–50% every 1–2 weeks; expect rebound insomnia for 1–2 weeks.",
    "zaleplon": "Reduce by 25–50% every 1–2 weeks; expect rebound insomnia for 1–2 weeks.",
    "eszopiclone": "Reduce by 25–50% every 1–2 weeks; expect rebound insomnia for 1–2 weeks.",
    "benzodiazepine": "Taper slowly (e.g., 10–25% weekly) to avoid withdrawal and seizures.",
    "amitriptyline": "Taper over 2–4 weeks to reduce cholinergic rebound and sleep disruption.",
    "nortriptyline": "Taper over 2–4 weeks if discontinuing.",
    "opioid": "Gradual taper (5–10% every 1–2 weeks) with multimodal pain plan.",
}

MONITORING_GUIDANCE = {
    "zolpidem": "Monitor for falls, daytime sedation, confusion, and sleep quality.",
    "benzodiazepine": "Monitor for withdrawal, falls, cognition, and sleep.",
    "amitriptyline": "Monitor mood, sleep, and anticholinergic effects during taper.",
    "opioid": "Monitor pain control, withdrawal symptoms, and function.",
    "default": "Monitor for return of symptoms and withdrawal effects during taper.",
}

WHY_INAPPROPRIATE = {
    "beers": "Listed as potentially inappropriate in older adults due to fall, cognitive, and safety risk.",
    "stopp": "May cause more harm than benefit in the current clinical context.",
    "anticoagulant_review": (
        "Anticoagulation may remain indicated for stroke prevention; review agent choice, "
        "dosing, and bleeding risk rather than routine discontinuation."
    ),
    "default": "Medication may no longer align with patient goals, comorbidities, or safety profile.",
}


def _med_token(text: str | None) -> str:
    return (text or "").lower().split()[0]


def _taper_for_finding(finding: dict) -> str:
    meds = " ".join(finding.get("matched_medications") or []).lower()
    action = (finding.get("action") or "").lower()
    if action == "review_continuation":
        return "No taper required unless discontinuation is chosen after shared decision-making."

    for key, guidance in TAPER_GUIDANCE.items():
        if key in meds:
            return guidance
    if "benzodiazepine" in (finding.get("rule_id") or "").lower():
        return TAPER_GUIDANCE["benzodiazepine"]
    return "Gradual dose reduction preferred over abrupt discontinuation when deprescribing."


def _monitoring_for_finding(finding: dict) -> str:
    meds = " ".join(finding.get("matched_medications") or []).lower()
    for key, guidance in MONITORING_GUIDANCE.items():
        if key in meds:
            return guidance
    return MONITORING_GUIDANCE["default"]


def _why_inappropriate(finding: dict) -> str:
    reason = finding.get("reason") or finding.get("reason_excerpt") or ""
    action = (finding.get("action") or "").lower()
    meds = " ".join(finding.get("matched_medications") or []).lower()
    if action == "review_continuation" and any(
        token in meds for token in ("warfarin", "apixaban", "rivaroxaban", "dabigatran", "edoxaban")
    ):
        return WHY_INAPPROPRIATE["anticoagulant_review"]
    if reason and len(reason) >= 40:
        return reason
    criterion = (finding.get("criterion") or finding.get("source") or "").lower()
    if "beers" in criterion:
        return WHY_INAPPROPRIATE["beers"]
    return WHY_INAPPROPRIATE["default"]


def _expected_benefit(finding: dict) -> str:
    action = (finding.get("action") or "").lower()
    meds = ", ".join(finding.get("matched_medications") or []) or "this medication"
    if action == "review_continuation" and any(
        token in meds.lower() for token in ("warfarin", "apixaban", "rivaroxaban", "dabigatran", "edoxaban")
    ):
        return (
            "Optimized anticoagulant selection and monitoring may reduce bleeding while "
            "maintaining stroke prevention when indicated."
        )
    if "zolpidem" in meds.lower() or "hypnotic" in (finding.get("rule_id") or ""):
        return "Reduced fall, fracture, and delirium risk; improved daytime alertness."
    if action == "deprescribe":
        return f"Reduced adverse-effect burden and pill complexity after stopping {meds}."
    if action == "switch_therapy":
        return "More appropriate therapy for current comorbidities and safety profile."
    return "Lower medication burden and fewer drug-related adverse events."


def enrich_deprescribing_finding(finding: dict) -> dict:
    enriched = dict(finding)
    enriched["why_inappropriate"] = _why_inappropriate(finding)
    enriched["expected_benefit"] = _expected_benefit(finding)
    enriched["suggested_taper"] = _taper_for_finding(finding)
    enriched["monitoring"] = _monitoring_for_finding(finding)
    action = (finding.get("action") or "").lower()
    meds = " ".join(finding.get("matched_medications") or []).lower()
    is_anticoag_review = action == "review_continuation" and any(
        token in meds for token in ("warfarin", "apixaban", "rivaroxaban", "dabigatran", "edoxaban")
    )
    if is_anticoag_review:
        enriched["recommended_action"] = (
            "Continue anticoagulation if CHA₂DS₂-VASc indicates stroke prevention. "
            "Review whether warfarin vs DOAC is optimal given age, renal function, and HAS-BLED; "
            "do not discontinue solely for age."
        )
    else:
        enriched["recommended_action"] = (
            finding.get("recommendation")
            or finding.get("recommendation_excerpt")
            or "Discuss deprescribing with the patient and caregiver."
        )
    return enriched


def build_deprescribing_detail_report(deprescribing_report: dict | None) -> dict:
    findings = [
        enrich_deprescribing_finding(item)
        for item in (deprescribing_report or {}).get("findings") or []
    ]
    return {
        "title": "Deprescribing Recommendations",
        "finding_count": len(findings),
        "findings": findings,
        "coverage_note": (
            "Each finding includes why the medication may be inappropriate, expected benefit "
            "of stopping, suggested taper, and monitoring."
        ),
    }
