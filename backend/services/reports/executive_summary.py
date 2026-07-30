"""
OpenRx Module: Executive Summary

HARDCODED
----------
• format_immediate_action() phrasing templates
• Issue-count labels and pill-burden display shape

DYNAMIC
-------
• Resolves finding_refs from findings_catalog at render time

NOT ENABLED
-----------
• Full society guideline bundle ingestion (PDF corpora not loaded)
"""

from __future__ import annotations

import re

from backend.services.findings.presentation import (
    immediate_action_refs,
    issue_counts_from_findings,
    ranked_finding_refs,
    ranked_priority_lines,
)
from backend.services.reports.finding_catalog import high_priority_finding_refs
from backend.services.reports.reproductive_safety import (
    lactation_safety_count,
    merge_immediate_action_refs,
    pregnancy_safety_count,
    reproductive_immediate_action_refs,
)
from backend.services.reports.hepatic_dosing import hepatic_dose_count, hepatic_immediate_action_refs
from backend.services.reports.optimization_safety import (
    deprescribing_finding_count,
    guideline_optimizer_finding_count,
    optimization_immediate_action_refs,
)
from backend.services.reports.executive_narrative import (
    build_clinical_narrative,
    top_priority_items,
)
from backend.services.reports.safety_issues import build_medication_safety_report

PRIORITY_RANK = {"none": 0, "low": 1, "moderate": 2, "high": 3, "needs_review": 1}

CALCULATOR_KEY_FINDINGS = (
    ("cha2ds2_vasc", "CHA₂DS₂-VASc"),
    ("has_bled", "HAS-BLED"),
)


def _calculator_score(guideline_report: dict | None, calc_id: str) -> int | float | None:
    panel = (guideline_report or {}).get("risk_calculators") or []
    for entry in panel:
        if entry.get("id") != calc_id:
            continue
        if entry.get("status") != "calculated":
            return None
        values = entry.get("values") or {}
        return values.get("score")
    return None


def build_key_findings(
    *,
    optimization_report: dict | None = None,
    pill_burden_report: dict | None = None,
    duplicate_therapy_report: dict | None = None,
    guideline_report: dict | None = None,
    lab_assessment: dict | None = None,
    allergy_report: dict | None = None,
    contraindication_report: dict | None = None,
    medications: list[dict] | None = None,
    lactation_report: dict | None = None,
    pregnancy_report: dict | None = None,
    dose_adjustment_report: dict | None = None,
    deprescribing_report: dict | None = None,
) -> list[str]:
    findings: list[str] = []
    safety_details = (optimization_report or {}).get("safety_details") or {}
    medications = medications or []

    interaction_count = safety_details.get("interaction_count", 0)
    if interaction_count:
        noun = "interaction" if interaction_count == 1 else "interactions"
        findings.append(f"{interaction_count} clinically significant drug {noun}")

    pill_total = (pill_burden_report or {}).get("tablets_per_day")
    active_med_count = sum(1 for med in medications if med.get("status") == "found")
    if pill_total is not None and pill_total >= 5:
        findings.append(f"High pill burden ({int(pill_total)} tablets/day)")
    elif active_med_count >= 5:
        findings.append(f"Polypharmacy ({active_med_count} medications)")

    duplicate_count = (duplicate_therapy_report or {}).get("duplicate_therapy_count", 0)
    if duplicate_count:
        findings.append(f"{duplicate_count} duplicate therap{'y' if duplicate_count == 1 else 'ies'}")
    else:
        findings.append("No duplicate therapy")

    contra_count = safety_details.get("contraindication_count", 0)
    if not contra_count:
        contra_count = (contraindication_report or {}).get("contraindication_count", 0)
    if contra_count:
        findings.append(f"{contra_count} contraindication{'s' if contra_count != 1 else ''}")
    else:
        findings.append("No contraindications")

    allergy_count = safety_details.get("allergy_conflicts", 0)
    if not allergy_count:
        allergy_count = (allergy_report or {}).get("allergy_conflict_count", 0)
    if not allergy_count:
        allergy_count = len((allergy_report or {}).get("conflicts") or [])
    caution_count = safety_details.get("allergy_cautions", 0)
    if not caution_count:
        caution_count = (allergy_report or {}).get("allergy_caution_count", 0)
    if not caution_count:
        caution_count = len((allergy_report or {}).get("cautions") or [])
    if allergy_count:
        findings.append(f"{allergy_count} allergy conflict{'s' if allergy_count != 1 else ''}")
    else:
        findings.append("No allergy conflicts")
    if caution_count:
        findings.append(f"{caution_count} allergy caution{'s' if caution_count != 1 else ''}")

    for calc_id, label in CALCULATOR_KEY_FINDINGS:
        score = _calculator_score(guideline_report, calc_id)
        if score is not None:
            findings.append(f"{label} = {score}")

    lactation_count = lactation_safety_count(lactation_report)
    if lactation_count:
        findings.append(
            f"{lactation_count} lactation safety finding{'s' if lactation_count != 1 else ''}",
        )

    pregnancy_count = pregnancy_safety_count(pregnancy_report)
    if pregnancy_count:
        findings.append(
            f"{pregnancy_count} pregnancy safety finding{'s' if pregnancy_count != 1 else ''}",
        )

    hepatic_count = hepatic_dose_count(dose_adjustment_report)
    if hepatic_count:
        findings.append(
            f"{hepatic_count} Child-Pugh hepatic dose adjustment{'s' if hepatic_count != 1 else ''}",
        )

    deprescribing_count = deprescribing_finding_count(deprescribing_report)
    if deprescribing_count:
        findings.append(
            f"{deprescribing_count} deprescribing finding{'s' if deprescribing_count != 1 else ''}",
        )

    guideline_count = guideline_optimizer_finding_count(guideline_report)
    if guideline_count:
        findings.append(
            f"{guideline_count} guideline optimization finding{'s' if guideline_count != 1 else ''}",
        )

    lab_assessment = lab_assessment or {}
    missing_labs = lab_assessment.get("missing_labs") or []
    renal_issues = safety_details.get("renal_dosing_issues", 0)
    renal_function = lab_assessment.get("renal_function") or {}

    if missing_labs:
        labels = [item.get("label") or item.get("lab") for item in missing_labs[:4]]
        labels = [label for label in labels if label]
        if labels:
            findings.append(f"Need {', '.join(labels)}")
    elif renal_issues:
        findings.append(
            f"{renal_issues} renal dosing issue{'s' if renal_issues != 1 else ''}",
        )
    elif renal_function.get("egfr") is not None or renal_function.get("creatinine") is not None:
        findings.append("No renal dosing issues identified")

    ckd_stage = renal_function.get("ckd_stage")
    egfr = renal_function.get("egfr")
    if ckd_stage and egfr is not None:
        findings.append(f"CKD stage {ckd_stage} (eGFR {egfr})")

    recommendations = (guideline_report or {}).get("guideline_recommendations") or {}
    for item in (recommendations.get("recommendations") or [])[:3]:
        society = (item.get("guideline") or {}).get("society")
        topic = item.get("topic")
        if society and topic:
            findings.append(f"{society}: {topic}")

    return findings

GENERIC_INTERACTION_LABELS = frozenset({
    "ace inhibitor",
    "arb",
    "thiazide diuretic",
    "loop diuretic",
    "beta blocker",
    "biguanide",
    "sulfonamide antibiotic",
    "tmp-smx",
    "statin",
    "anticoagulant",
    "proton pump inhibitor",
    "ppi",
    "calcium channel blocker",
    "ccb",
})

ANTICOAGULANT_INGREDIENTS = frozenset({
    "warfarin", "apixaban", "rivaroxaban", "dabigatran", "edoxaban",
    "heparin", "enoxaparin", "fondaparinux",
})

_DOSAGE_IN_LABEL = re.compile(
    r"\b\d+\.?\d*\s*(mg|mcg|ml|g|units?|tablets?|caps?|capsules?|patch)\b",
    re.IGNORECASE,
)


def _short_medication_name(display_name: str) -> str:
    token = (display_name or "").strip().split()[0]
    if not token:
        return ""
    return token[0].upper() + token[1:] if len(token) > 1 else token.upper()


def _is_generic_interaction_label(label: str) -> bool:
    norm = label.strip().lower()
    if norm in GENERIC_INTERACTION_LABELS:
        return True
    return not _DOSAGE_IN_LABEL.search(label) and len(label.split()) <= 3


def _ingredient_matches_interaction_label(ingredient: str, label: str) -> bool:
    ing = ingredient.strip().lower()
    lab = label.strip().lower()
    if lab == "statin":
        return ing.endswith("statin")
    if lab == "anticoagulant":
        return ing in ANTICOAGULANT_INGREDIENTS
    if lab == "ace inhibitor":
        return ing.endswith("pril")
    if lab == "arb":
        return ing.endswith("sartan")
    if lab == "beta blocker":
        return ing.endswith("olol")
    if lab == "biguanide":
        return ing == "metformin"
    if lab in {"thiazide diuretic", "loop diuretic"}:
        return ing.endswith("thiazide") or ing in {"furosemide", "bumetanide", "torsemide"}
    return False


def _personalize_interaction_pair_label(display_name: str, pair_label: str) -> str:
    """Replace generic class labels with the owning medication name for priority lists."""
    if " + " not in pair_label:
        return pair_label
    short_name = _short_medication_name(display_name)
    if not short_name:
        return pair_label
    left, right = (part.strip() for part in pair_label.split(" + ", 1))
    if _is_generic_interaction_label(left) and _ingredient_matches_interaction_label(short_name, left):
        return f"{short_name} + {right}"
    if _is_generic_interaction_label(right) and _ingredient_matches_interaction_label(short_name, right):
        return f"{left} + {short_name}"
    return pair_label


def format_immediate_action(display_name: str, finding: dict) -> str:
    headline = finding.get("headline") or "Safety concern"
    reason = (finding.get("clinical_reason") or finding.get("reason") or "").strip()
    finding_type = finding.get("finding_type") or ""

    med = display_name
    reason_lower = reason.lower()

    if finding_type == "allergy_conflict":
        if reason:
            return f"Review {med} due to {reason_lower}"
        return f"Review {med} (allergy conflict)"

    if headline == "Contraindicated":
        if "pregnancy" in reason_lower:
            return f"Avoid {med} in pregnancy"
        if reason:
            return f"Avoid {med} ({reason})"
        return f"Avoid {med}"

    if finding_type == "renal_impairment" or headline == "Renal dose adjustment":
        if reason:
            return f"Adjust or avoid {med} ({reason})"
        return f"Review renal dosing for {med}"

    if finding_type == "interaction":
        partner = reason.replace("Interacts with ", "").strip() if reason else "another medication"
        if finding.get("pair_label"):
            pair_label = _personalize_interaction_pair_label(med, finding["pair_label"])
            return f"Review {pair_label} interaction"
        return f"Review {med} interaction with {partner}"

    if finding_type == "lactation_safety":
        if "lactmed" in (finding.get("match_type") or "").lower():
            return f"Review {med} while breastfeeding (LactMed)"
        if "mothertobaby" in (finding.get("match_type") or "").lower():
            return f"Review {med} while breastfeeding (MotherToBaby)"
        return f"Review {med} while breastfeeding"

    if finding_type == "pregnancy_safety":
        if "mothertobaby" in (finding.get("match_type") or "").lower():
            return f"Review {med} in pregnancy (MotherToBaby)"
        if finding.get("headline") == "Pregnancy dosing adjustment":
            return f"Adjust or review {med} dosing in pregnancy"
        return f"Review {med} in pregnancy"

    if finding_type == "hepatic_dose":
        cp_class = finding.get("child_pugh_class")
        if cp_class:
            return f"Adjust {med} for Child-Pugh class {cp_class}"
        return f"Review hepatic dosing for {med}"

    if finding_type == "deprescribing":
        action = (finding.get("action") or "deprescribe").replace("_", " ")
        return f"Consider {action} for {med}"

    if finding_type in {"guideline_gap", "guideline_optimization"}:
        headline_text = (finding.get("headline") or "").strip()
        rule_id = (finding.get("rule_id") or "").lower()
        meds = finding.get("matched_medications") or []
        med_label = ", ".join(str(m) for m in meds[:3] if m) or med
        generic_headlines = {
            "guideline optimization",
            "guideline optimization finding",
            "guideline — optimization",
            "guideline therapy gap",
            "safety concern",
        }
        if headline_text and headline_text.lower() not in generic_headlines:
            if med_label and med_label.lower() not in headline_text.lower():
                return f"{headline_text}: {med_label}"
            return headline_text
        if rule_id == "hyperkalemia_raas_triple":
            return f"Address hyperkalemia triple threat ({med_label})"
        if rule_id == "af_anticoagulant_antiplatelet_nsaid_triple":
            return f"De-escalate triple antithrombotic bleeding risk ({med_label})"
        if rule_id == "copd_bronchodilator_monotherapy_gap":
            return f"Review COPD LABA/LAMA gap ({med_label})"
        guideline = finding.get("guideline") or "Guideline"
        if med_label and med_label != "Regimen":
            return f"Review {med_label} per {guideline}"
        return f"Review regimen per {guideline}"

    if reason:
        return f"{headline}: {med} ({reason})"
    return f"{headline}: {med}"


def build_executive_summary(
    *,
    medication_safety_report: dict | None = None,
    findings_catalog: dict | None = None,
    ranked_findings: list | None = None,
    contraindication_report: dict | None = None,
    dose_adjustment_report: dict | None = None,
    allergy_report: dict | None = None,
    interaction_report: dict | None = None,
    optimization_report: dict | None = None,
    pill_burden_report: dict | None = None,
    medications: list[dict] | None = None,
    duplicate_therapy_report: dict | None = None,
    guideline_report: dict | None = None,
    lab_assessment: dict | None = None,
    lactation_report: dict | None = None,
    pregnancy_report: dict | None = None,
    deprescribing_report: dict | None = None,
    medication_optimization_plan: dict | None = None,
    patient: dict | None = None,
) -> dict:
    catalog = findings_catalog or {}
    if not catalog and medication_safety_report:
        from backend.services.reports.finding_catalog import build_findings_catalog

        catalog = build_findings_catalog(medication_safety_report)

    if not catalog:
        med_report = build_medication_safety_report(
            contraindication_report,
            dose_adjustment_report,
            allergy_report,
            interaction_report,
            medications=medications,
        )
        from backend.services.reports.finding_catalog import build_findings_catalog

        catalog = build_findings_catalog(med_report)

    immediate_action_refs_list: list[str]
    ranked_refs: list[str] = []
    ranked_lines: list[str] = []

    if ranked_findings:
        ranked_refs = ranked_finding_refs(ranked_findings)
        immediate_action_refs_list = immediate_action_refs(ranked_findings)
        ranked_lines = ranked_priority_lines(ranked_findings, catalog)
        finding_issue_counts = issue_counts_from_findings(ranked_findings)
    else:
        immediate_action_refs_list = merge_immediate_action_refs(
            high_priority_finding_refs(catalog),
            reproductive_immediate_action_refs(catalog),
            hepatic_immediate_action_refs(catalog),
            optimization_immediate_action_refs(catalog),
        )
        finding_issue_counts = {}

    optimization = optimization_report or {}
    pill_burden = pill_burden_report or {}
    safety = optimization.get("medication_safety") or {}
    safety_details = optimization.get("safety_details") or {}

    score = optimization.get("overall_score")
    score_display = optimization.get("overall_score_display")
    if score is not None and not score_display:
        score_display = f"{score:g} / 100"

    schedule = pill_burden.get("daily_schedule") or {}
    pill_total = pill_burden.get("tablets_per_day")
    if pill_total is None:
        pill_total = pill_burden.get("current_daily_pill_estimate")

    overall_risk = (safety.get("risk_level") or "UNKNOWN").replace(" RISK", "")

    key_findings = build_key_findings(
        optimization_report=optimization,
        pill_burden_report=pill_burden,
        duplicate_therapy_report=duplicate_therapy_report,
        guideline_report=guideline_report,
        lab_assessment=lab_assessment,
        allergy_report=allergy_report,
        contraindication_report=contraindication_report,
        medications=medications,
        lactation_report=lactation_report,
        pregnancy_report=pregnancy_report,
        dose_adjustment_report=dose_adjustment_report,
        deprescribing_report=deprescribing_report,
    )

    issue_counts = {
        "interactions": safety_details.get("interaction_count", 0),
        "contraindications": safety_details.get("contraindication_count", 0),
        "allergy_conflicts": safety_details.get("allergy_conflicts", 0),
        "allergy_cautions": safety_details.get("allergy_cautions", 0),
        "dose_adjustments": safety_details.get("renal_dosing_issues", 0),
        "lactation_safety": lactation_safety_count(lactation_report),
        "pregnancy_safety": pregnancy_safety_count(pregnancy_report),
        "hepatic_dose": hepatic_dose_count(dose_adjustment_report),
        "deprescribing": deprescribing_finding_count(deprescribing_report),
        "guideline_optimization": guideline_optimizer_finding_count(guideline_report),
    }
    if finding_issue_counts:
        for key, value in finding_issue_counts.items():
            if key in {"interactions", "contraindications"}:
                issue_counts[key] = max(issue_counts.get(key, 0), value)
            else:
                issue_counts[key] = value

    action_plan = (medication_optimization_plan or {}).get("action_plan") or []
    clinical_narrative = build_clinical_narrative(
        patient=patient,
        lab_assessment=lab_assessment,
        issue_counts=issue_counts,
        action_plan=action_plan,
        duplicate_therapy_report=duplicate_therapy_report,
        guideline_report=guideline_report,
        overall_risk=overall_risk,
    )

    return {
        "title": "Executive Summary",
        "optimization_score_title": optimization.get(
            "score_title", "Medication Optimization Score",
        ),
        "optimization_score": score,
        "optimization_score_display": score_display,
        "score_category": optimization.get("score_category"),
        "score_breakdown": optimization.get("score_breakdown") or [],
        "clinical_narrative": clinical_narrative,
        "top_priorities": top_priority_items(action_plan, limit=5),
        "overall_risk": overall_risk,
        "overall_risk_label": safety.get("risk_level"),
        "key_findings": key_findings,
        "ranked_finding_refs": ranked_refs,
        "ranked_priority_lines": ranked_lines,
        "immediate_action_refs": immediate_action_refs_list,
        "action_plan": action_plan,
        "issue_counts": issue_counts,
        "guideline_optimization": {
            "status": "enabled" if guideline_optimizer_finding_count(guideline_report) else "no_findings",
            "finding_count": guideline_optimizer_finding_count(guideline_report),
            "message": (
                "Curated guideline optimizer rules evaluate medication-list gaps against "
                "condition routes and society guideline topics."
            ),
        },
        "pill_burden": {
            "tablets_per_day": pill_total,
            "display": (
                f"{int(pill_total)} tablets/day"
                if pill_total is not None
                else None
            ),
            "daily_schedule": schedule,
            "schedule_display": pill_burden.get("schedule_display"),
            "simplification_suggestions": pill_burden.get("simplification_suggestions") or [],
        },
    }
