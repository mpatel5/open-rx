"""
Neutral hepatic dose-adjustment detection utilities for Clinical Intelligence.

Reusable mechanics: Child-Pugh matching, hepatic severity bands, curated override
matching, label-reference review, and report assembly.

The authoritative finding producer is
``backend.services.intelligence.families.hepatic_dosing``.
"""

from __future__ import annotations

from backend.services.clinical.allergy_detection import _get_ingredients, _normalize
from backend.services.clinical.hepatic_context import (
    MISSING_CHILD_PUGH_NOTE,
    MISSING_HEPATIC_LABS_NOTE,
    calculate_child_pugh,
    child_pugh_snapshot,
    hepatic_severity_actionable,
    resolve_hepatic_severity,
)
from backend.services.findings.emitter import emit_hepatic_adjustment
from backend.services.knowledge.hepatic_dosing_catalog import (
    ensure_hepatic_dose_catalog,
    ensure_rules_for_regimen,
    hepatic_override_rules,
    label_rules_for_regimen_ingredients,
    load_hepatic_dose_documents,
)
from backend.services.knowledge.hepatic_dosing_rules import HEPATIC_COVERAGE_NOTE
from backend.services.normalization.sig_parser import get_med_sig


def _match_medications(medications: list[dict], ingredients: list[str]) -> list[dict]:
    targets = {_normalize(item) for item in ingredients}
    hits = []
    for med in medications:
        if med.get("status") != "found":
            continue
        matched = None
        for ingredient in _get_ingredients(med):
            if any(target in ingredient or ingredient in target for target in targets):
                matched = ingredient
                break
        if not matched:
            generic = _normalize(med.get("generic_name") or med.get("raw_name") or "")
            if any(target in generic for target in targets):
                matched = generic
        if matched:
            hits.append({**med, "matched_ingredient": matched})
    return hits


def _regimen_ingredients(medications: list[dict]) -> set[str]:
    ingredients: set[str] = set()
    for med in medications:
        if med.get("status") != "found":
            continue
        ingredients |= _get_ingredients(med)
        generic = _normalize(med.get("generic_name") or med.get("raw_name"))
        if generic:
            ingredients.add(generic)
    return ingredients


def _attach_label_excerpt(adjustment: dict, matched_ingredient: str, documents: dict) -> dict:
    doc = documents.get(matched_ingredient) or documents.get((matched_ingredient or "").lower())
    if doc and doc.get("dosing_excerpt"):
        adjustment["fda_dailymed_excerpt"] = doc["dosing_excerpt"][:800]
        reference_url = doc.get("reference_url")
        setid = doc.get("setid")
        if reference_url and "/fixture/" not in reference_url:
            adjustment["reference_url"] = reference_url
        elif setid and not str(setid).startswith("fixture-"):
            adjustment["reference_url"] = (
                f"https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid={setid}"
            )
        elif reference_url:
            adjustment["reference_url"] = reference_url
    return adjustment


def _eval_hepatic_label(rule: dict, medications: list[dict], patient: dict, documents: dict) -> list[dict]:
    severity, lab_summary = resolve_hepatic_severity(patient)
    if not hepatic_severity_actionable(severity):
        return []
    payload = rule["payload"]
    if severity == "moderate" and payload.get("severity_level") == "severe":
        return []

    adjustments = []
    for med in _match_medications(medications, payload["ingredients"]):
        adj = {
            "rule_id": rule["rule_id"],
            "family": rule["family"],
            "source": rule["source"],
            "medication": med.get("generic_name") or med.get("raw_name"),
            "matched_ingredient": med["matched_ingredient"],
            "hepatic_severity": severity,
            "lab_summary": lab_summary,
            "action": payload["action"],
            "max_recommended_dose": payload["max_daily_dose"],
            "how_to_adjust": payload["how_to_adjust"],
            "guideline": payload.get("guideline"),
            "reference_url": payload.get("reference_url"),
            "sig": get_med_sig(med),
            "severity": "high" if payload["action"] == "avoid" else "moderate",
        }
        adjustments.append(emit_hepatic_adjustment(
            _attach_label_excerpt(adj, med["matched_ingredient"], documents),
            source_family="label_hepatic",
        ))
    return adjustments


def eval_label_reference_hepatic(
    rule: dict,
    medications: list[dict],
    patient: dict,
    documents: dict,
) -> list[dict]:
    severity, _ = resolve_hepatic_severity(patient)
    if not hepatic_severity_actionable(severity):
        return []

    payload = rule["payload"]
    adjustments = []
    for med in _match_medications(medications, payload["ingredients"]):
        adj = {
            "rule_id": rule["rule_id"],
            "family": rule["family"],
            "source": rule["source"],
            "medication": med.get("generic_name") or med.get("raw_name"),
            "matched_ingredient": med["matched_ingredient"],
            "hepatic_severity": severity,
            "action": "review_label",
            "max_recommended_dose": "See FDA label",
            "how_to_adjust": payload.get("how_to_adjust"),
            "guideline": payload.get("guideline"),
            "reference_url": payload.get("reference_url"),
            "sig": get_med_sig(med),
            "severity": "moderate",
        }
        adjustments.append(_attach_label_excerpt(adj, med["matched_ingredient"], documents))
    return adjustments


HEPATIC_LABEL_EVALUATOR = _eval_hepatic_label


def evaluate_hepatic_override_adjustments(
    rules: list[dict],
    medications: list[dict],
    patient: dict,
    documents: dict,
) -> list[dict]:
    from backend.services.dosing.override_engine import (
        _attach_label_reference,
        _find_meds,
        _triggers_match,
    )

    cp = calculate_child_pugh(patient)
    child_class = (cp or {}).get("class")
    if not child_class:
        return []

    adjustments = []
    for rule in rules:
        if rule.get("family") != "hepatic" or not _triggers_match(rule, patient):
            continue
        for med in _find_meds(medications, rule):
            adj = {
                "rule_id": rule["rule_id"],
                "family": "hepatic",
                "medication": med.get("generic_name") or med.get("raw_name"),
                "action": rule.get("action"),
                "how_to_adjust": rule.get("how_to_adjust"),
                "child_pugh_score": cp.get("score"),
                "child_pugh_class": child_class,
                "sig": get_med_sig(med),
                "severity": rule.get("severity", "moderate"),
                "guideline": rule.get("guideline"),
            }
            adjustments.append(emit_hepatic_adjustment(
                _attach_label_reference(adj, rule, documents, med),
                source_family="child_pugh_override",
            ))
    return adjustments


def _severity_rank(severities: list[str]) -> str:
    if "high" in severities:
        return "high"
    if "moderate" in severities:
        return "moderate"
    if severities:
        return "low"
    return "none"


def detect_hepatic_label_adjustments(
    medications: list[dict],
    patient: dict,
    *,
    documents: dict | None = None,
    skip_rules_ensure: bool = False,
) -> list[dict]:
    ensure_hepatic_dose_catalog()
    ensure_rules_for_regimen(medications, skip_rules_ensure=skip_rules_ensure)
    documents = documents if documents is not None else load_hepatic_dose_documents()
    rules = label_rules_for_regimen_ingredients(_regimen_ingredients(medications))

    adjustments: list[dict] = []
    for rule in rules:
        rule_type = rule["rule_type"]
        if rule_type == "hepatic":
            adjustments.extend(_eval_hepatic_label(rule, medications, patient, documents))
        elif rule_type == "label_reference" and (rule["payload"] or {}).get("topic", rule["family"]) != "renal":
            adjustments.extend(eval_label_reference_hepatic(rule, medications, patient, documents))
    return adjustments


def detect_hepatic_override_adjustments(
    medications: list[dict],
    patient: dict,
    *,
    documents: dict | None = None,
    skip_rules_ensure: bool = False,
) -> list[dict]:
    ensure_hepatic_dose_catalog()
    ensure_rules_for_regimen(medications, skip_rules_ensure=skip_rules_ensure)
    documents = documents if documents is not None else load_hepatic_dose_documents()
    return evaluate_hepatic_override_adjustments(
        hepatic_override_rules(),
        medications,
        patient,
        documents,
    )


def build_hepatic_dose_report(
    medications: list[dict],
    patient: dict | None = None,
    *,
    label_report: dict | None = None,
    skip_rules_ensure: bool = False,
) -> dict:
    patient = patient or {}
    if label_report is not None:
        report = dict(label_report["hepatic"])
    else:
        adjustments = detect_hepatic_label_adjustments(
            medications,
            patient,
            skip_rules_ensure=skip_rules_ensure,
        )
        severities = [str(item.get("severity") or "low") for item in adjustments]
        report = {
            "adjustment_count": len(adjustments),
            "overall_severity": _severity_rank(severities),
            "adjustments": adjustments,
        }

    severity, lab_summary = resolve_hepatic_severity(patient)
    if severity is None:
        report.setdefault("note", MISSING_HEPATIC_LABS_NOTE)
    report["hepatic_severity"] = severity
    report["lab_summary"] = lab_summary
    cp_snapshot = child_pugh_snapshot(patient)
    if cp_snapshot:
        report["child_pugh"] = cp_snapshot
    report["coverage_note"] = HEPATIC_COVERAGE_NOTE
    return report


def build_hepatic_override_report(
    medications: list[dict],
    patient: dict | None = None,
    *,
    override_report: dict | None = None,
    skip_rules_ensure: bool = False,
) -> dict:
    patient = patient or {}
    if override_report is not None:
        report = dict(override_report["hepatic"])
    else:
        adjustments = detect_hepatic_override_adjustments(
            medications,
            patient,
            skip_rules_ensure=skip_rules_ensure,
        )
        severities = [str(item.get("severity") or "low") for item in adjustments]
        report = {
            "adjustment_count": len(adjustments),
            "overall_severity": _severity_rank(severities),
            "adjustments": adjustments,
        }

    cp_snapshot = child_pugh_snapshot(patient)
    if cp_snapshot:
        report["child_pugh"] = cp_snapshot
    elif report["adjustment_count"] == 0:
        report["note"] = MISSING_CHILD_PUGH_NOTE
    return report
