"""
OpenRx Module: Guidelines (Clinical Adherence)

HARDCODED
----------
• Assessment-gap and catalog stat scaffolding

DYNAMIC
-------
• CPIC pharmacogenomics via override_engine / reference_db
• Renal dosing from FDA label engine

NOT ENABLED
-----------
• Society guideline rule matching (no ADA/ACC/KDIGO bundles loaded)
• Guideline optimization findings (scaffold only)
"""

from __future__ import annotations

from backend.reference_db import (
    API_ONLY_NOTE,
    clinical_catalog_stats,
    ensure_reference_db,
)
from backend.services.dosing import build_dose_adjustment_report
from backend.services.optimization.guideline_labs import check_lab_based_rules
from backend.services.dosing.calculators import (
    calculate_ascvd_risk,
    enrich_patient_renal_labs,
    run_risk_calculators,
)
from backend.services.safety.allergies import _normalize

try:
    from backend.services.evidence.guidelines_retriever import retrieve_for_patient
    _RAG_AVAILABLE = True
except ImportError:
    _RAG_AVAILABLE = False


def _patient_conditions(patient: dict | None) -> list[str]:
    patient = patient or {}
    return [item for item in (patient.get("conditions") or []) if item]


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


def check_guideline_adherence(
    medications: list[dict],
    patient: dict | None = None,
) -> dict:
    ensure_reference_db()

    patient = patient or {}
    conditions = _patient_conditions(patient)
    age = patient.get("age")

    if not conditions and not patient.get("pregnant") and age is None:
        return {
            "guideline_finding_count": 0,
            "overall_severity": "none",
            "findings": [],
            "conditions_evaluated": 0,
            "catalog": clinical_catalog_stats(),
            "note": "No patient conditions documented; guideline checks were skipped.",
        }

    findings = []
    seen = set()

    for finding in check_lab_based_rules(medications, patient):
        _append_finding(findings, seen, finding)

    severities = [item["severity"] for item in findings]
    overall = "none"
    if "high" in severities:
        overall = "high"
    elif "moderate" in severities:
        overall = "moderate"
    elif findings:
        overall = "low"

    stats = clinical_catalog_stats()
    patient = enrich_patient_renal_labs(patient)
    ascvd = calculate_ascvd_risk(patient, medications)
    dose_report = build_dose_adjustment_report(medications, patient, ascvd_result=ascvd)

    # RAG: retrieve relevant guideline chunks for this patient's medications + conditions
    guideline_evidence = []
    if _RAG_AVAILABLE and medications and conditions:
        try:
            guideline_evidence = retrieve_for_patient(medications, conditions)
        except Exception as exc:
            guideline_evidence = [{"error": str(exc)}]

    return {
        "guideline_finding_count": len(findings),
        "overall_severity": overall,
        "findings": findings,
        "conditions_evaluated": len(conditions),
        "rules_loaded": stats["rule_count"],
        "catalog": stats,
        "risk_calculators": run_risk_calculators(patient, medications, ascvd_result=ascvd),
        "dose_adjustment_report": dose_report,
        "assessment_gaps": _assessment_gaps(patient, conditions),
        "coverage_note": API_ONLY_NOTE,
        "guideline_evidence": guideline_evidence,
    }
