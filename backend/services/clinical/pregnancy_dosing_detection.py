"""
Neutral pregnancy dose-adjustment detection utilities for Clinical Intelligence.

Reusable mechanics: curated override evaluation, gestational-context matching,
medication resolution, label-reference attachment, and report assembly.

The authoritative finding producer is
``backend.services.intelligence.families.pregnancy_dosing``.

Reproductive safety narrative is owned by ``clinical.reproductive_safety_detection`` /
``intelligence.families.reproductive_safety``.
"""

from __future__ import annotations

from backend.services.clinical.pregnancy_context import (
    is_pregnant,
    missing_pregnancy_context_note,
    pregnancy_context_snapshot,
)
from backend.services.knowledge.pregnancy_dosing_catalog import (
    ensure_pregnancy_dose_catalog,
    ensure_rules_for_regimen,
    load_pregnancy_dose_documents,
    pregnancy_override_rules,
)
from backend.services.knowledge.pregnancy_dosing_rules import PREGNANCY_COVERAGE_NOTE
from backend.services.normalization.sig_parser import get_med_sig


def evaluate_pregnancy_override_adjustments(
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

    if not is_pregnant(patient):
        return []

    adjustments = []
    for rule in rules:
        if rule.get("family") != "pregnancy_dose" or not _triggers_match(rule, patient):
            continue
        for med in _find_meds(medications, rule):
            adj = {
                "rule_id": rule["rule_id"],
                "family": "pregnancy_dose",
                "medication": med.get("generic_name") or med.get("raw_name"),
                "action": rule.get("action"),
                "how_to_adjust": rule.get("how_to_adjust"),
                "pregnant": True,
                "pregnancy_trimester": patient.get("pregnancy_trimester"),
                "sig": get_med_sig(med),
                "severity": rule.get("severity", "moderate"),
                "guideline": rule.get("guideline"),
            }
            adjustments.append(_attach_label_reference(adj, rule, documents, med))
    return adjustments


def _severity_rank(severities: list[str]) -> str:
    if "high" in severities:
        return "high"
    if "moderate" in severities:
        return "moderate"
    if severities:
        return "low"
    return "none"


def _dedupe_pregnancy_adjustments(adjustments: list[dict]) -> list[dict]:
    seen: set[tuple] = set()
    deduped: list[dict] = []
    for adj in adjustments:
        key = (
            adj.get("rule_id"),
            adj.get("medication"),
            adj.get("action"),
        )
        if key in seen:
            continue
        seen.add(key)
        deduped.append(adj)
    return deduped


def detect_pregnancy_dose_adjustments(
    medications: list[dict],
    patient: dict,
    *,
    documents: dict | None = None,
    skip_rules_ensure: bool = False,
) -> list[dict]:
    ensure_pregnancy_dose_catalog()
    ensure_rules_for_regimen(medications, skip_rules_ensure=skip_rules_ensure)
    documents = documents if documents is not None else load_pregnancy_dose_documents()
    adjustments = evaluate_pregnancy_override_adjustments(
        pregnancy_override_rules(),
        medications,
        patient,
        documents,
    )
    return _dedupe_pregnancy_adjustments(adjustments)


def build_pregnancy_dose_report(
    medications: list[dict],
    patient: dict | None = None,
    *,
    override_report: dict | None = None,
    skip_rules_ensure: bool = False,
) -> dict:
    patient = patient or {}
    if override_report is not None:
        report = dict(override_report["pregnancy_dose"])
    else:
        adjustments = detect_pregnancy_dose_adjustments(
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

    context = pregnancy_context_snapshot(patient)
    report["pregnant"] = context.get("pregnant")
    report["pregnancy_trimester"] = context.get("pregnancy_trimester")
    if report["adjustment_count"] == 0:
        note = missing_pregnancy_context_note(patient)
        if note:
            report.setdefault("note", note)
    report["coverage_note"] = PREGNANCY_COVERAGE_NOTE
    return report
