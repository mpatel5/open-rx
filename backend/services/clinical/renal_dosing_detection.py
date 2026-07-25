"""
Neutral renal dose-adjustment detection utilities for Clinical Intelligence.

Reusable mechanics: renal-band matching, dialysis-state matching, label-rule
evaluation, dose comparison, deduplication, and report assembly.

The authoritative finding producer is
``backend.services.intelligence.families.renal_dosing``.
"""

from __future__ import annotations

import re

from backend.services.clinical.allergy_detection import _get_ingredients, _normalize
from backend.services.clinical.renal_function import (
    MISSING_RENAL_LABS_NOTE,
    enrich_patient_renal_labs,
    has_renal_labs,
    pick_renal_band,
    renal_values,
    resolve_renal_metric,
)
from backend.services.findings.emitter import emit_renal_adjustment
from backend.services.knowledge.renal_dosing_catalog import (
    catalog_stats,
    ensure_renal_dose_catalog,
    ensure_rules_for_regimen,
    load_renal_dose_documents,
    rules_for_regimen_ingredients,
)
from backend.services.knowledge.renal_dosing_rules import (
    RENAL_ADJUSTMENT_FAMILIES,
    RENAL_COVERAGE_NOTE,
    RENAL_RULE_TYPES,
    SEVERE_RENAL_CONTRAINDICATION_CONTEXT,
    SEVERE_RENAL_CONTRAINDICATION_PHRASES,
)
from backend.services.normalization.sig_parser import get_estimated_daily_dose_mg, get_med_sig
from backend.services.reports.clinical_text import is_usable_renal_dose_guidance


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


def _compare_dose(action: str, estimated_daily: float | None, max_daily_text: str) -> dict | None:
    if estimated_daily is None or action in {"no_adjustment", "monitor", "standard_or_reduced", "standard"}:
        return None
    max_match = re.search(r"(\d+(?:\.\d+)?)\s*mg", max_daily_text or "")
    if not max_match:
        return None
    max_mg = float(max_match.group(1))
    if estimated_daily <= max_mg:
        return {
            "status": "within_limit",
            "estimated_daily_dose_mg": estimated_daily,
            "max_parsed_mg": max_mg,
        }
    return {
        "status": "exceeds_limit",
        "estimated_daily_dose_mg": estimated_daily,
        "max_parsed_mg": max_mg,
        "note": (
            f"Documented regimen (~{estimated_daily:.0f} mg/day) may exceed limit (~{max_mg:.0f} mg/day)."
        ),
    }


def _dailymed_reference_url(doc: dict | None) -> str | None:
    if not doc:
        return None
    url = doc.get("reference_url")
    if url and "/fixture/" not in url:
        return url
    setid = doc.get("setid")
    if setid and not str(setid).startswith("fixture-"):
        return f"https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid={setid}"
    return url


def _attach_label_excerpt(adjustment: dict, matched_ingredient: str, documents: dict) -> dict:
    doc = documents.get(matched_ingredient) or documents.get((matched_ingredient or "").lower())
    if doc and doc.get("dosing_excerpt"):
        adjustment["fda_dailymed_excerpt"] = doc["dosing_excerpt"][:800]
        reference_url = _dailymed_reference_url(doc)
        if reference_url:
            adjustment["reference_url"] = reference_url
    return adjustment


def _is_unusable_dose_guidance(text: str | None) -> bool:
    return not is_usable_renal_dose_guidance(text)


def _label_indicates_severe_renal_contraindication(payload: dict) -> bool:
    text = (payload.get("label_excerpt") or payload.get("how_to_adjust") or "").lower()
    if "contraindicated" in text and any(
        phrase in text for phrase in SEVERE_RENAL_CONTRAINDICATION_CONTEXT
    ):
        return True
    return any(phrase in text for phrase in SEVERE_RENAL_CONTRAINDICATION_PHRASES)


def _resolve_renal_label_reference(
    renal: dict,
    payload: dict,
) -> tuple[str, str, str, float | None, str]:
    egfr = renal.get("egfr")
    crcl = renal.get("crcl")
    if egfr is not None:
        metric_value, metric_name = egfr, "eGFR"
    elif crcl is not None:
        metric_value, metric_name = crcl, "CrCl"
    else:
        metric_value, metric_name = None, "eGFR"

    how = payload.get("how_to_adjust")
    if _is_unusable_dose_guidance(how):
        how = None

    if metric_value is not None and metric_value < 30:
        if _label_indicates_severe_renal_contraindication(payload):
            message = (
                f"Avoid use unless benefits clearly outweigh risks in severe renal "
                f"impairment ({metric_name} {metric_value:g}; {metric_name} below 30)."
            )
            return "contraindicated", "high", message, metric_value, metric_name
        message = how or (
            f"Reduce dose and monitor renal function "
            f"(documented {metric_name} {metric_value:g})."
        )
        return "reduce_dose", "moderate", message, metric_value, metric_name

    if metric_value is not None and metric_value < 60:
        message = how or (
            f"Review renal dosing and adjust if needed "
            f"(documented {metric_name} {metric_value:g})."
        )
        return "reduce_dose", "moderate", message, metric_value, metric_name

    default = how or "Review FDA label renal dosing section."
    return "review_label", "moderate", default, metric_value, metric_name


def _eval_renal_band(rule: dict, medications: list[dict], patient: dict, documents: dict) -> list[dict]:
    payload = rule["payload"]
    renal = renal_values(patient)
    metric = payload.get("metric", "egfr")
    metric_value, metric = resolve_renal_metric(renal, preferred_metric=metric)
    if metric_value is None:
        return []

    band = pick_renal_band(payload["bands"], metric_value)
    adjustments = []
    for med in _match_medications(medications, payload["ingredients"]):
        sig = get_med_sig(med)
        estimated = get_estimated_daily_dose_mg(med)
        adj = {
            "rule_id": rule["rule_id"],
            "family": rule["family"],
            "source": rule["source"],
            "medication": med.get("generic_name") or med.get("raw_name"),
            "matched_ingredient": med["matched_ingredient"],
            "metric_used": metric,
            "renal_value": metric_value,
            "action": band["action"],
            "max_recommended_dose": band["max_daily_dose"],
            "how_to_adjust": band["how_to_adjust"],
            "guideline": payload.get("guideline"),
            "reference_url": payload.get("reference_url"),
            "sig": sig,
            "estimated_daily_dose_mg": estimated,
            "dose_check": _compare_dose(band["action"], estimated, band["max_daily_dose"]),
            "severity": (
                "high"
                if band["action"] in {"contraindicated", "avoid", "avoid_or_tdm"}
                or (
                    _compare_dose(band["action"], estimated, band["max_daily_dose"]) or {}
                ).get("status") == "exceeds_limit"
                else "moderate"
                if band["action"] in {"reduce_dose", "extend_interval"}
                else "low"
            ),
        }
        adjustments.append(emit_renal_adjustment(
            _attach_label_excerpt(adj, med["matched_ingredient"], documents),
            source_family="label_renal",
        ))
    return adjustments


def _eval_dialysis(rule: dict, medications: list[dict], patient: dict, documents: dict) -> list[dict]:
    if not patient.get("on_dialysis"):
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
            "metric_used": "dialysis",
            "dialysis_type": patient.get("dialysis_type"),
            "action": payload["action"],
            "max_recommended_dose": payload["max_daily_dose"],
            "how_to_adjust": payload["how_to_adjust"],
            "guideline": payload.get("guideline"),
            "reference_url": payload.get("reference_url"),
            "sig": get_med_sig(med),
            "severity": "high" if payload["action"] in {"contraindicated", "avoid"} else "moderate",
        }
        adjustments.append(emit_renal_adjustment(
            _attach_label_excerpt(adj, med["matched_ingredient"], documents),
            source_family="label_dialysis",
        ))
    return adjustments


def eval_label_reference_renal(
    rule: dict,
    medications: list[dict],
    patient: dict,
    documents: dict,
) -> list[dict]:
    payload = rule["payload"]
    renal = renal_values(patient)
    if renal["egfr"] is None and renal["crcl"] is None and not patient.get("on_dialysis"):
        return []

    adjustments = []
    for med in _match_medications(medications, payload["ingredients"]):
        action, severity, how, metric_value, metric_name = _resolve_renal_label_reference(
            renal, payload,
        )
        adj = {
            "rule_id": rule["rule_id"],
            "family": rule["family"],
            "source": rule["source"],
            "medication": med.get("generic_name") or med.get("raw_name"),
            "matched_ingredient": med["matched_ingredient"],
            "metric_used": metric_name.lower() if metric_value is not None else None,
            "renal_value": metric_value,
            "action": action,
            "max_recommended_dose": "See FDA label",
            "how_to_adjust": how,
            "guideline": payload.get("guideline"),
            "reference_url": payload.get("reference_url"),
            "sig": get_med_sig(med),
            "severity": severity,
        }
        adjustments.append(_attach_label_excerpt(adj, med["matched_ingredient"], documents))
    return adjustments


RENAL_EVALUATORS = {
    "renal_band": _eval_renal_band,
    "dialysis": _eval_dialysis,
}


def _renal_guidance_quality(adjustment: dict) -> int:
    how = adjustment.get("how_to_adjust") or adjustment.get("recommendation") or ""
    if _is_unusable_dose_guidance(how):
        return 0
    score = min(len(how.strip()), 200)
    if "documented" in how.lower() or "egfr" in how.lower() or "crcl" in how.lower():
        score += 50
    if adjustment.get("reference_url"):
        score += 10
    return score


def dedupe_renal_adjustments(adjustments: list[dict]) -> list[dict]:
    """Keep one patient-facing renal row per medication/metric/value; prefer clearer guidance."""
    deduped: list[dict] = []
    renal_groups: dict[tuple, int] = {}

    for adj in adjustments:
        if adj.get("family") not in RENAL_ADJUSTMENT_FAMILIES:
            deduped.append(adj)
            continue

        key = (
            _normalize(adj.get("medication") or adj.get("matched_ingredient") or ""),
            adj.get("metric_used"),
            adj.get("renal_value"),
            adj.get("action"),
        )
        existing_idx = renal_groups.get(key)
        if existing_idx is None:
            renal_groups[key] = len(deduped)
            deduped.append(adj)
            continue

        if _renal_guidance_quality(adj) > _renal_guidance_quality(deduped[existing_idx]):
            deduped[existing_idx] = adj

    return deduped


def _severity_rank(severities: list[str]) -> str:
    if "high" in severities:
        return "high"
    if "moderate" in severities:
        return "moderate"
    if severities:
        return "low"
    return "none"


def detect_renal_dose_adjustments(
    medications: list[dict],
    patient: dict,
    *,
    documents: dict | None = None,
    skip_rules_ensure: bool = False,
) -> tuple[list[dict], dict]:
    """Evaluate renal label rules and return adjustments plus renal function snapshot."""
    ensure_renal_dose_catalog()
    ensure_rules_for_regimen(medications, skip_rules_ensure=skip_rules_ensure)
    documents = documents if documents is not None else load_renal_dose_documents()
    rules = rules_for_regimen_ingredients(_regimen_ingredients(medications))

    adjustments: list[dict] = []
    for rule in rules:
        rule_type = rule["rule_type"]
        if rule_type in RENAL_EVALUATORS:
            adjustments.extend(RENAL_EVALUATORS[rule_type](rule, medications, patient, documents))
        elif rule_type == "label_reference" and (rule["payload"] or {}).get("topic", rule["family"]) == "renal":
            adjustments.extend(eval_label_reference_renal(rule, medications, patient, documents))

    adjustments = dedupe_renal_adjustments(adjustments)
    return adjustments, renal_values(patient)


def build_renal_dose_report(
    medications: list[dict],
    patient: dict | None = None,
    *,
    label_report: dict | None = None,
    skip_rules_ensure: bool = False,
) -> dict:
    """Assemble the renal block of a dose-adjustment report (neutral detection only)."""
    if label_report is not None:
        report = dict(label_report["renal"])
    else:
        patient = enrich_patient_renal_labs(patient or {})
        adjustments, renal_function = detect_renal_dose_adjustments(
            medications,
            patient,
            skip_rules_ensure=skip_rules_ensure,
        )
        severities = [str(item.get("severity") or "low") for item in adjustments]
        report = {
            "adjustment_count": len(adjustments),
            "overall_severity": _severity_rank(severities),
            "adjustments": adjustments,
            "renal_function": renal_function,
        }

    renal = report.get("renal_function") or {}
    if (
        report["adjustment_count"] == 0
        and renal.get("egfr") is None
        and renal.get("crcl") is None
        and not (patient or {}).get("on_dialysis")
    ):
        report["note"] = MISSING_RENAL_LABS_NOTE
    report["coverage_note"] = RENAL_COVERAGE_NOTE
    return report


def renal_rule_types() -> frozenset[str]:
    return RENAL_RULE_TYPES
