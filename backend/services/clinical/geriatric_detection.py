"""
Clinical geriatric safety detection — Beers, STOPP, START, burden, and label findings.

Neutral regimen evaluators live in clinical.regimen_rule_evaluators; deprescribing consumes
the same helpers without owning geriatric risk detection.
"""

from __future__ import annotations

from backend.services.clinical.geriatric_context import is_geriatric_patient, patient_age
from backend.services.clinical.regimen_rule_evaluators import (
    calculator_gates_match,
    count_anticholinergic_meds,
    has_condition,
    match_regimen_catalog_rule,
    med_ingredient_blob,
    sedating_prn_meds,
)
from backend.services.findings.emitter import emit_catalog_rule_finding, emit_geriatric_adjustment
from backend.services.knowledge.geriatric_catalog import geriatric_coverage_note, load_geriatric_safety_catalog
from backend.services.knowledge.geriatric_rules import MIN_GERIATRIC_AGE, SEDATING_AGENT_KEYWORDS
from backend.services.normalization.matcher import regimen_classes


def _count_active_medications(medications: list[dict]) -> int:
    return sum(1 for med in medications if med.get("status") == "found")


def _count_sedating_agents(medications: list[dict]) -> int:
    count = 0
    for med in medications:
        if med.get("status") != "found":
            continue
        blob = med_ingredient_blob(med)
        classes = " ".join(cls.lower() for cls in regimen_classes([med]))
        if any(keyword in blob or keyword in classes for keyword in SEDATING_AGENT_KEYWORDS):
            count += 1
            continue
        if "benzodiazepine" in classes or "opioid" in classes:
            count += 1
    return count


def geriatric_rule_matches(
    rule: dict,
    medications: list[dict],
    patient: dict,
    *,
    risk_calculators: dict | None = None,
) -> tuple[bool, list[str]]:
    age = patient_age(patient)
    min_age = rule.get("requires_age_gte", MIN_GERIATRIC_AGE)
    if age is None or age < min_age:
        return False, []

    active_min = rule.get("requires_active_med_count_gte")
    if active_min is not None:
        active_count = _count_active_medications(medications)
        if active_count < active_min:
            return False, []
        names = [
            med.get("generic_name") or med.get("raw_name")
            for med in medications
            if med.get("status") == "found"
        ]
        return True, names[:8]

    sedating_min = rule.get("requires_sedating_agent_count_gte")
    if sedating_min is not None:
        if _count_sedating_agents(medications) < sedating_min:
            return False, []
        names = [
            med.get("generic_name") or med.get("raw_name")
            for med in medications
            if med.get("status") == "found"
            and (
                any(k in med_ingredient_blob(med) for k in SEDATING_AGENT_KEYWORDS)
                or "benzodiazepine" in " ".join(regimen_classes([med])).lower()
            )
        ]
        return True, names[:5]

    if rule.get("requires_duplicate_sedating_prn"):
        prns = sedating_prn_meds(medications)
        if len(prns) < 2:
            return False, []
        return True, prns

    if rule.get("requires_anticholinergic_burden_gte") is not None:
        burden_min = rule.get("requires_anticholinergic_burden_gte")
        if count_anticholinergic_meds(medications) < burden_min:
            return False, []
        names = [
            med.get("generic_name") or med.get("raw_name")
            for med in medications
            if med.get("status") == "found"
        ]
        return True, names[:5]

    condition_keywords = rule.get("requires_condition_keywords") or []
    if condition_keywords and not has_condition(condition_keywords, patient):
        return False, []

    if not calculator_gates_match(rule, risk_calculators):
        return False, []

    return match_regimen_catalog_rule(
        rule,
        medications,
        patient,
        risk_calculators=risk_calculators,
    )


def evaluate_geriatric_safety_rules(
    medications: list[dict],
    patient: dict | None = None,
    *,
    risk_calculators: dict | None = None,
) -> list[dict]:
    patient = patient or {}
    if not is_geriatric_patient(patient):
        return []

    catalog = load_geriatric_safety_catalog()
    findings: list[dict] = []
    for rule in catalog.get("rules") or []:
        matched, med_names = geriatric_rule_matches(
            rule,
            medications,
            patient,
            risk_calculators=risk_calculators,
        )
        if not matched:
            continue
        criterion = rule.get("criterion") or "geriatric"
        finding = emit_catalog_rule_finding(
            category="geriatric_safety",
            rule=rule,
            catalog=catalog,
            engine="geriatric_safety",
            match_type=f"geriatric_{criterion}_rule",
            recommendation=rule.get("recommendation") or "",
            rationale=rule.get("reason") or "",
            medications=med_names,
            legacy_finding_type="geriatric_safety",
            legacy_fields={
                "rule_type": "geriatric_safety",
                "criterion": criterion,
                "action": rule.get("action"),
                "source": rule.get("source") or "Geriatric safety catalog",
            },
            extra={
                "action": rule.get("action"),
                "rule_type": "geriatric_safety",
                "criterion": criterion,
            },
        )
        findings.append(finding)
    return findings


def evaluate_geriatric_label_findings(
    dose_adjustment_report: dict | None,
) -> list[dict]:
    if not dose_adjustment_report:
        return []
    geriatric = dose_adjustment_report.get("geriatric") or {}
    findings: list[dict] = []
    for adjustment in geriatric.get("adjustments") or []:
        dose_check = adjustment.get("dose_check") or {}
        if dose_check.get("status") != "exceeds_limit":
            continue
        findings.append(emit_geriatric_adjustment(adjustment))
    return findings


def _overall_severity(findings: list[dict]) -> str:
    if not findings:
        return "none"
    priority = {"high": 3, "moderate": 2, "low": 1}
    return max(findings, key=lambda item: priority.get(item.get("severity", "low"), 0)).get(
        "severity",
        "low",
    )


def build_geriatric_safety_report(
    medications: list[dict],
    patient: dict | None = None,
    *,
    dose_adjustment_report: dict | None = None,
    risk_calculators: dict | None = None,
) -> dict:
    patient = patient or {}
    catalog_findings = evaluate_geriatric_safety_rules(
        medications,
        patient,
        risk_calculators=risk_calculators,
    )
    label_findings = (
        evaluate_geriatric_label_findings(dose_adjustment_report)
        if is_geriatric_patient(patient)
        else []
    )
    findings = catalog_findings + label_findings
    return {
        "geriatric_safety_finding_count": len(findings),
        "overall_severity": _overall_severity(findings),
        "findings": findings,
        "patient_age": patient_age(patient),
        "eligible": is_geriatric_patient(patient),
        "coverage_note": geriatric_coverage_note(),
    }


def geriatric_safety_finding_count(report: dict | None) -> int:
    return int((report or {}).get("geriatric_safety_finding_count", 0))
