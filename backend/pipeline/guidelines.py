"""
Guideline Adherence Engine

Runs OpenRx's local guideline database plus calculators, lab rules,
USPSTF preventive gaps, and assessment limitations.
"""

from backend.data.guideline_catalog import DOCUMENT_INDEX
from backend.guideline_db import guideline_db_stats, load_guideline_rules, seed_guideline_db
import json
from pathlib import Path

from backend.pipeline.allergy_conflicts import _normalize
from backend.pipeline.med_matching import (
    class_keyword_match,
    discouraged_meds,
    meds_matching_classes,
    regimen_has_rxclass,
)
from backend.pipeline.guideline_labs import check_lab_based_rules
from backend.pipeline.dosing import build_dose_adjustment_report, build_renal_dose_report
from backend.pipeline.risk_calculators import enrich_patient_renal_labs, run_risk_calculators


def _patient_conditions(patient: dict | None) -> list[str]:
    patient = patient or {}
    return [item for item in (patient.get("conditions") or []) if item]


def _patient_supplements(patient: dict | None) -> list[str]:
    patient = patient or {}
    return [item for item in (patient.get("supplements") or []) if item]


def _condition_hit(conditions: list[str], keywords: list[str]) -> str | None:
    for condition in conditions:
        condition_lower = _normalize(condition)
        for keyword in keywords:
            if keyword in condition_lower:
                return condition
    return None


def _med_classes(med: dict) -> set[str]:
    classes = med.get("related_concepts") or med.get("drug_classes") or []
    return {_normalize(item) for item in classes if item}


def _regimen_classes(medications: list[dict]) -> set[str]:
    classes = set()
    for med in medications:
        if med.get("status") != "found":
            continue
        classes.update(_med_classes(med))
    return classes


def _matches_any(regimen_classes: set[str], required_class_keywords: list[str]) -> bool:
    if not required_class_keywords:
        return False
    return class_keyword_match(regimen_classes, required_class_keywords) is not None


def _discouraged_hits(
    medications: list[dict],
    discouraged_class_keywords: list[str],
) -> list[dict]:
    return discouraged_meds(medications, discouraged_class_keywords)


def _medications_with_any_class(
    medications: list[dict],
    class_keywords: list[str],
) -> list[str]:
    return meds_matching_classes(medications, class_keywords)


def _supplement_match(patient: dict, keywords: list[str]) -> str | None:
    for supplement in _patient_supplements(patient):
        sup = _normalize(supplement)
        for keyword in keywords:
            if keyword in sup:
                return supplement
    return None


def _rule_reference_fields(rule: dict) -> dict:
    return {
        "document_id": rule.get("document_id"),
        "document_title": rule.get("document_title"),
        "reference_url": rule.get("reference_url"),
        "pdf_url": rule.get("pdf_url"),
        "source": f"{rule['guideline']} (OpenRx simplified rule)",
    }


def _append_finding(findings: list[dict], seen: set, finding: dict) -> None:
    key = (
        finding.get("rule_id"),
        finding.get("rule_type"),
        tuple(finding.get("matched_medications") or []),
        finding.get("matched_condition"),
        finding.get("medication"),
    )
    if key in seen:
        return
    seen.add(key)
    findings.append(finding)


def _patient_eligible_for_rule(rule: dict, patient: dict, conditions: list[str], age) -> tuple[bool, str | None, str | None]:
    if rule.get("min_age") is not None and (age is None or age < rule["min_age"]):
        return False, None, None

    if rule.get("max_age") is not None and age is not None and age > rule["max_age"]:
        return False, None, None

    required_sex = rule.get("required_sex")
    if required_sex and (patient.get("sex") or "").lower() != required_sex:
        return False, None, None

    if rule.get("requires_pregnancy") and not patient.get("pregnant"):
        return False, None, None

    if rule.get("requires_smoking") and not patient.get("smoking"):
        return False, None, None

    matched_condition = _condition_hit(conditions, rule.get("condition_keywords", []))
    if rule.get("condition_keywords") and not matched_condition:
        return False, None, None

    secondary_condition = None
    also_requires = rule.get("also_requires_any_condition_keywords", [])
    if also_requires:
        secondary_condition = _condition_hit(conditions, also_requires)
        if not secondary_condition:
            return False, None, None

    return True, matched_condition, secondary_condition


def _assessment_gaps(patient: dict, conditions: list[str]) -> list[dict]:
    gaps = []
    blob = " ".join(_normalize(c) for c in conditions)

    if any(k in blob for k in ["heart failure", "hfref", "chf", "hfpef"]):
        gaps.append({
            "topic": "HF device therapy (ICD/CRT/DVR)",
            "reason": "Requires EF, QRS duration, and NYHA class — not available from medication list alone.",
            "recommendation": "Review echo and device eligibility separately from pharmacy review.",
            "document_id": "acc_aha_hf_2022",
        })

    if any(k in blob for k in ["atrial fibrillation", "afib", "a-fib"]):
        gaps.append({
            "topic": "AF rate/rhythm control optimization",
            "reason": "Requires ventricular rate, symptoms, and hemodynamics beyond current med list.",
            "recommendation": "Review rate control agent dose and rhythm control candidacy.",
            "document_id": "acc_aha_af_2023",
        })

    return gaps


def _enrich_lab_findings(findings: list[dict]) -> list[dict]:
    enriched = []
    for finding in findings:
        doc = DOCUMENT_INDEX.get(finding.get("document_id"), {})
        enriched.append({
            **finding,
            "reference_url": doc.get("web_url"),
            "pdf_url": doc.get("pdf_url"),
            "document_title": doc.get("title"),
        })
    return enriched


def check_guideline_adherence(
    medications: list[dict],
    patient: dict | None = None,
) -> dict:
    seed_guideline_db()
    rules = load_guideline_rules()

    patient = patient or {}
    conditions = _patient_conditions(patient)
    age = patient.get("age")

    if not conditions and not patient.get("pregnant") and age is None:
        return {
            "guideline_finding_count": 0,
            "overall_severity": "none",
            "findings": [],
            "conditions_evaluated": 0,
            "catalog": guideline_db_stats(),
            "note": "No patient conditions documented; guideline checks were skipped.",
        }

    regimen_classes = _regimen_classes(medications)
    findings = []
    seen = set()

    for rule in rules:
        eligible, matched_condition, secondary_condition = _patient_eligible_for_rule(
            rule, patient, conditions, age,
        )
        if not eligible:
            continue

        refs = _rule_reference_fields(rule)
        rule_type = rule["rule_type"]

        if rule_type == "preventive_gap":
            _append_finding(findings, seen, {
                "rule_id": rule["rule_id"],
                "guideline": rule["guideline"],
                "rule_type": rule_type,
                "severity": rule["severity"],
                "screening_topic": rule.get("screening_topic"),
                "matched_condition": matched_condition,
                "reason": rule["reason"],
                "recommendation": rule["recommendation"],
                **refs,
            })
            continue

        if rule_type == "missing_therapy":
            if _matches_any(regimen_classes, rule.get("required_any_class_keywords", [])):
                continue

            _append_finding(findings, seen, {
                "rule_id": rule["rule_id"],
                "guideline": rule["guideline"],
                "rule_type": rule_type,
                "severity": rule["severity"],
                "matched_condition": matched_condition,
                "secondary_condition": secondary_condition,
                "reason": rule["reason"],
                "recommendation": rule["recommendation"],
                **refs,
            })
            continue

        if rule_type == "suboptimal_therapy":
            hits = _discouraged_hits(
                medications,
                rule.get("discouraged_class_keywords", []),
            )
            if not hits:
                continue

            for hit in hits:
                _append_finding(findings, seen, {
                    "rule_id": rule["rule_id"],
                    "guideline": rule["guideline"],
                    "rule_type": rule_type,
                    "severity": rule["severity"],
                    "matched_condition": matched_condition,
                    "medication": hit["medication"],
                    "raw_name": hit["raw_name"],
                    "rxcui": hit["rxcui"],
                    "matched_trigger": hit["matched_trigger"],
                    "reason": rule["reason"],
                    "recommendation": rule["recommendation"],
                    **refs,
                })
            continue

        if rule_type == "review_therapy":
            primary = _medications_with_any_class(
                medications,
                rule.get("requires_any_class_keywords", []),
            )

            if rule.get("requires_supplement_match"):
                supplement = _supplement_match(
                    patient,
                    rule.get("also_requires_supplement_keywords", ["st john", "hypericum"]),
                )
                if not primary or not supplement:
                    continue
                _append_finding(findings, seen, {
                    "rule_id": rule["rule_id"],
                    "guideline": rule["guideline"],
                    "rule_type": rule_type,
                    "severity": rule["severity"],
                    "matched_condition": matched_condition,
                    "matched_medications": primary,
                    "matched_supplement": supplement,
                    "reason": rule["reason"],
                    "recommendation": rule["recommendation"],
                    **refs,
                })
                continue

            secondary = _medications_with_any_class(
                medications,
                rule.get("also_requires_any_class_keywords", []),
            )
            if not primary or not secondary:
                continue

            _append_finding(findings, seen, {
                "rule_id": rule["rule_id"],
                "guideline": rule["guideline"],
                "rule_type": rule_type,
                "severity": rule["severity"],
                "matched_condition": matched_condition,
                "secondary_condition": secondary_condition,
                "matched_medications": primary + secondary,
                "reason": rule["reason"],
                "recommendation": rule["recommendation"],
                **refs,
            })
            continue

        if rule_type == "missing_companion_therapy":
            if not _matches_any(regimen_classes, rule.get("trigger_any_class_keywords", [])):
                continue

            if _matches_any(regimen_classes, rule.get("required_companion_class_keywords", [])):
                continue

            triggers = _medications_with_any_class(
                medications,
                rule.get("trigger_any_class_keywords", []),
            )
            _append_finding(findings, seen, {
                "rule_id": rule["rule_id"],
                "guideline": rule["guideline"],
                "rule_type": rule_type,
                "severity": rule["severity"],
                "matched_condition": matched_condition,
                "matched_medications": triggers,
                "reason": rule["reason"],
                "recommendation": rule["recommendation"],
                **refs,
            })

    patient = enrich_patient_renal_labs(patient or {})
    lab_findings = _enrich_lab_findings(check_lab_based_rules(medications, patient))
    for finding in lab_findings:
        _append_finding(findings, seen, finding)

    severities = [item["severity"] for item in findings]
    overall = "none"
    if "high" in severities:
        overall = "high"
    elif "moderate" in severities:
        overall = "moderate"
    elif findings:
        overall = "low"

    stats = guideline_db_stats()

    return {
        "guideline_finding_count": len(findings),
        "overall_severity": overall,
        "findings": findings,
        "conditions_evaluated": len(conditions),
        "rules_loaded": stats["rule_count"],
        "catalog": stats,
        "risk_calculators": run_risk_calculators(patient, medications),
        "renal_dose_adjustments": build_renal_dose_report(medications, patient),
        "dose_adjustment_report": build_dose_adjustment_report(medications, patient),
        "assessment_gaps": _assessment_gaps(patient, conditions),
        "coverage_note": (
            "Guideline checks use OpenRx's local SQLite catalog of free public "
            "guidelines (ACC/AHA, ADA, ACR, ACP, ACG, GOLD, KDIGO, AGS Beers, "
            "STOPP/START subset, USPSTF subset, NCCIH CAM, IDSA). Lab rules run "
            "when eGFR/potassium/creatinine are documented (eGFR/CrCl may be calculated). "
            "ASCVD, CKD-EPI, and Cockcroft-Gault run when inputs are available. "
            "Renal dose tables provide max doses and adjustment steps when eGFR/CrCl are known. "
            "CMS formulary tiers are not loaded."
        ),
    }
