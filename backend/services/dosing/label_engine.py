"""
Evaluate FDA label-sourced dose rules from openrx_dose_rules.db.
"""

from __future__ import annotations

from backend.clinical_config import hepatic_severity_config, pediatric_age_max, tdm_lab_keys
from backend.dose_rule_db import dose_rule_db_stats, dose_rules_for_ingredients, ensure_dose_rule_db, load_dose_documents
from backend.services.clinical.allergy_detection import _get_ingredients, _normalize
from backend.services.dosing.calculators import enrich_patient_renal_labs
from backend.services.findings.emitter import emit_hepatic_adjustment, emit_renal_adjustment
from backend.services.normalization.sig_parser import get_estimated_daily_dose_mg, get_med_sig

PEDIATRIC_AGE_MAX = pediatric_age_max()

TDM_LAB_KEYS = tdm_lab_keys()


def _score_lab_value(value: float, rules: list[dict]) -> int:
    score = 0
    for rule in rules:
        if "min" in rule and value >= rule["min"]:
            score = max(score, int(rule["points"]))
        if "max_exclusive" in rule and value < rule["max_exclusive"]:
            score = max(score, int(rule["points"]))
    return score


def _estimate_hepatic_severity(patient: dict) -> tuple[str | None, dict]:
    cfg = hepatic_severity_config()
    labs = patient.get("labs") or {}
    bilirubin, albumin, inr = labs.get("bilirubin"), labs.get("albumin"), labs.get("inr")
    if bilirubin is None and albumin is None and inr is None:
        return None, {}
    score, details = 0, {}
    if bilirubin is not None:
        details["bilirubin_mg_dl"] = bilirubin
        score += _score_lab_value(bilirubin, cfg.get("bilirubin_mg_dl") or [])
    if albumin is not None:
        details["albumin_g_dl"] = albumin
        for rule in cfg.get("albumin_g_dl") or []:
            if albumin < rule.get("max_exclusive", 0):
                score += int(rule["points"])
                break
    if inr is not None:
        details["inr"] = inr
        score += _score_lab_value(inr, cfg.get("inr") or [])
    if score >= cfg.get("severe_min_score", 4):
        return "severe", details
    if score >= cfg.get("moderate_min_score", 2):
        return "moderate", details
    if score >= cfg.get("mild_min_score", 1):
        return "mild", details
    return "none", details


def _classify_level(value: float, rule: dict) -> str:
    low, high = rule["therapeutic_range"]
    toxic = rule["toxic_threshold"]
    if value >= toxic:
        return "toxic"
    if value > high:
        return "above_range"
    if value < low:
        return "below_range"
    return "therapeutic"


def _is_pediatric(patient: dict) -> bool:
    age = patient.get("age")
    return age is not None and age <= pediatric_age_max()


def _per_dose_mg(med: dict) -> float | None:
    sig = get_med_sig(med)
    strength = sig.get("strength_mg")
    if strength is None:
        return None
    return strength * (sig.get("units_per_dose") or 1.0)


def _evaluate_daily_rule(rule: dict, weight_kg: float, daily_mg: float | None) -> dict | None:
    if daily_mg is None:
        return None
    mg_per_kg = daily_mg / weight_kg
    min_pk, max_pk = rule["min_mg_per_kg_day"], rule["max_mg_per_kg_day"]
    abs_max = rule.get("absolute_max_daily_mg")
    status = "within_range"
    note = f"Documented {daily_mg:.0f} mg/day = {mg_per_kg:.1f} mg/kg/day (range {min_pk}–{max_pk} mg/kg/day)."
    if mg_per_kg > max_pk or (abs_max and daily_mg > abs_max):
        status = "exceeds_limit"
        note = f"Documented {daily_mg:.0f} mg/day ({mg_per_kg:.1f} mg/kg/day) exceeds pediatric max ~{max_pk} mg/kg/day."
    elif mg_per_kg < min_pk:
        status = "below_range"
    return {"status": status, "documented_daily_mg": daily_mg, "mg_per_kg_day": round(mg_per_kg, 2),
            "expected_mg_per_kg_day_range": [min_pk, max_pk], "note": note}


def _evaluate_per_dose_rule(rule: dict, weight_kg: float, med: dict) -> dict | None:
    per_dose = _per_dose_mg(med)
    if per_dose is None:
        return None
    mg_per_kg_dose = per_dose / weight_kg
    min_pk, max_pk = rule["min_mg_per_kg_dose"], rule["max_mg_per_kg_dose"]
    status = "within_range"
    note = f"Documented {per_dose:.0f} mg/dose = {mg_per_kg_dose:.1f} mg/kg/dose (range {min_pk}–{max_pk} mg/kg/dose)."
    if mg_per_kg_dose > max_pk:
        status = "exceeds_limit"
        note = f"Documented {per_dose:.0f} mg/dose ({mg_per_kg_dose:.1f} mg/kg/dose) exceeds pediatric max ~{max_pk} mg/kg/dose."
    elif mg_per_kg_dose < min_pk:
        status = "below_range"
    daily_mg = get_estimated_daily_dose_mg(med)
    abs_cap = rule.get("absolute_max_daily_mg")
    if daily_mg and rule.get("absolute_max_daily_mg_per_kg") and abs_cap:
        daily_per_kg = daily_mg / weight_kg
        if daily_per_kg > abs_cap:
            status = "exceeds_limit"
            note = f"Estimated {daily_mg:.0f} mg/day ({daily_per_kg:.1f} mg/kg/day) exceeds max {abs_cap} mg/kg/day."
    return {"status": status, "documented_mg_per_dose": per_dose, "mg_per_kg_dose": round(mg_per_kg_dose, 2),
            "expected_mg_per_kg_dose_range": [min_pk, max_pk], "estimated_daily_mg": daily_mg, "note": note}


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


def _pick_band(bands: list[dict], value: float) -> dict:
    for band in bands:
        min_val = band.get("min")
        max_val = band.get("max")
        if min_val is not None and value < min_val:
            continue
        if max_val is not None and value > max_val:
            continue
        return band
    return bands[-1]


def _renal_values(patient: dict) -> dict:
    labs = patient.get("labs") or {}
    return {
        "egfr": labs.get("egfr"),
        "crcl": labs.get("crcl"),
        "egfr_source": labs.get("egfr_source"),
        "creatinine_mg_dl": labs.get("creatinine"),
    }


def _compare_dose(action: str, estimated_daily: float | None, max_daily_text: str) -> dict | None:
    import re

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


def _eval_renal_band(rule: dict, medications: list[dict], patient: dict, documents: dict) -> list[dict]:
    payload = rule["payload"]
    renal = _renal_values(patient)
    metric = payload.get("metric", "egfr")
    metric_value = renal["egfr"] if metric == "egfr" else renal["crcl"]
    if metric_value is None:
        fallback = renal["crcl"] if metric == "egfr" else renal["egfr"]
        if fallback is None:
            return []
        metric_value = fallback
        metric = "crcl" if metric == "egfr" else "egfr"

    band = _pick_band(payload["bands"], metric_value)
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


def _eval_tdm(rule: dict, medications: list[dict], patient: dict, documents: dict) -> list[dict]:
    payload = rule["payload"]
    level = (patient.get("labs") or {}).get(payload["lab_key"])
    if level is None:
        return []

    matched = _match_medications(medications, payload["ingredients"])
    adjustments = []
    if not matched:
        return [{
            "rule_id": rule["rule_id"],
            "family": rule["family"],
            "source": rule["source"],
            "lab_key": payload["lab_key"],
            "lab_value": level,
            "medication": None,
            "action": "review",
            "how_to_adjust": (
                f"{payload['lab_key']} documented but {payload['ingredients'][0]} not on medication list."
            ),
            "severity": "low",
            "guideline": payload.get("guideline"),
            "reference_url": payload.get("reference_url"),
        }]

    classification = _classify_level(level, payload)
    for med in matched:
        if classification == "therapeutic":
            action, how, severity = "no_adjustment", (
                f"Level {level} within {payload['therapeutic_range']} — continue regimen."
            ), "low"
        elif classification == "toxic":
            action, how, severity = payload["toxic_action"], payload["how_to_adjust_toxic"], "high"
        elif classification == "above_range":
            action, how, severity = payload["above_range_action"], payload["how_to_adjust_high"], "high"
        else:
            action, how, severity = payload["below_range_action"], payload["how_to_adjust_low"], "moderate"

        adj = {
            "rule_id": rule["rule_id"],
            "family": rule["family"],
            "source": rule["source"],
            "lab_key": payload["lab_key"],
            "lab_value": level,
            "level_classification": classification,
            "medication": med.get("generic_name") or med.get("raw_name"),
            "matched_ingredient": med["matched_ingredient"],
            "action": action,
            "how_to_adjust": how,
            "guideline": payload.get("guideline"),
            "reference_url": payload.get("reference_url"),
            "sig": get_med_sig(med),
            "severity": severity,
        }
        adjustments.append(_attach_label_excerpt(adj, med["matched_ingredient"], documents))
    return adjustments


def _eval_hepatic(rule: dict, medications: list[dict], patient: dict, documents: dict) -> list[dict]:
    severity, lab_summary = _estimate_hepatic_severity(patient)
    if severity is None or severity in {"none", "mild"}:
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


def _eval_pediatric(rule: dict, medications: list[dict], patient: dict, documents: dict) -> list[dict]:
    if not _is_pediatric(patient):
        return []
    weight_kg = (patient.get("vitals") or {}).get("weight_kg")
    if weight_kg is None:
        return []

    payload = rule["payload"]
    adjustments = []
    for med in _match_medications(medications, payload["ingredients"]):
        if rule["rule_type"] == "pediatric_daily":
            dose_check = _evaluate_daily_rule(payload, weight_kg, get_estimated_daily_dose_mg(med))
        else:
            dose_check = _evaluate_per_dose_rule(payload, weight_kg, med)

        severity = "low"
        if dose_check and dose_check.get("status") == "exceeds_limit":
            severity = "high"
        elif dose_check and dose_check.get("status") == "below_range":
            severity = "moderate"

        adj = {
            "rule_id": rule["rule_id"],
            "family": rule["family"],
            "source": rule["source"],
            "medication": med.get("generic_name") or med.get("raw_name"),
            "matched_ingredient": med["matched_ingredient"],
            "age": patient.get("age"),
            "weight_kg": weight_kg,
            "max_recommended_dose": payload["max_recommended_dose"],
            "how_to_adjust": payload["how_to_adjust"],
            "dose_check": dose_check,
            "guideline": payload.get("guideline"),
            "reference_url": payload.get("reference_url"),
            "sig": get_med_sig(med),
            "severity": severity,
        }
        adjustments.append(_attach_label_excerpt(adj, med["matched_ingredient"], documents))
    return adjustments


def _eval_insulin_egfr(rule: dict, medications: list[dict], patient: dict, documents: dict) -> list[dict]:
    egfr = (patient.get("labs") or {}).get("egfr")
    if egfr is None:
        return []
    payload = rule["payload"]
    band = _pick_band(payload["bands"], egfr)
    adjustments = []
    for med in _match_medications(medications, payload["ingredients"]):
        adj = {
            "rule_id": rule["rule_id"],
            "family": rule["family"],
            "source": rule["source"],
            "medication": med.get("generic_name") or med.get("raw_name"),
            "matched_ingredient": med["matched_ingredient"],
            "metric_used": "egfr",
            "renal_value": egfr,
            "action": band["action"],
            "max_recommended_dose": band.get("max_recommended_dose") or band.get("max_daily_dose"),
            "how_to_adjust": band["how_to_adjust"],
            "guideline": payload.get("guideline"),
            "reference_url": payload.get("reference_url"),
            "sig": get_med_sig(med),
            "severity": "moderate" if band["action"] == "reduce_dose" else "low",
        }
        adjustments.append(_attach_label_excerpt(adj, med["matched_ingredient"], documents))
    return adjustments


def _is_unusable_dose_guidance(text: str | None) -> bool:
    from backend.services.reports.clinical_text import is_usable_renal_dose_guidance

    return not is_usable_renal_dose_guidance(text)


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


def _dedupe_renal_adjustments(adjustments: list[dict]) -> list[dict]:
    """Keep one patient-facing renal row per medication/metric/value; prefer clearer guidance."""
    deduped: list[dict] = []
    renal_groups: dict[tuple, int] = {}

    for idx, adj in enumerate(adjustments):
        if adj.get("family") not in {"renal", "dialysis"}:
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


def _label_indicates_severe_renal_contraindication(payload: dict) -> bool:
    text = (payload.get("label_excerpt") or payload.get("how_to_adjust") or "").lower()
    if "contraindicated" in text and any(
        phrase in text
        for phrase in (
            "severe renal",
            "renal insufficiency",
            "renal impairment",
            "egfr below 30",
            "crcl below 30",
            "crcl less than 30",
        )
    ):
        return True
    return any(
        phrase in text
        for phrase in (
            "severe renal insufficiency",
            "severe renal impairment",
            "do not use in patients with an egfr below 30",
            "do not use in patients with severe renal",
        )
      )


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


def _eval_label_reference(rule: dict, medications: list[dict], patient: dict, documents: dict) -> list[dict]:
    payload = rule["payload"]
    topic = payload.get("topic", rule["family"])
    renal = _renal_values(patient)

    if topic == "renal":
        if renal["egfr"] is None and renal["crcl"] is None and not patient.get("on_dialysis"):
            return []
    elif topic == "hepatic":
        severity, _ = _estimate_hepatic_severity(patient)
        if severity is None or severity in {"none", "mild"}:
            return []

    adjustments = []
    for med in _match_medications(medications, payload["ingredients"]):
        if topic == "renal":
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
        else:
            adj = {
                "rule_id": rule["rule_id"],
                "family": rule["family"],
                "source": rule["source"],
                "medication": med.get("generic_name") or med.get("raw_name"),
                "matched_ingredient": med["matched_ingredient"],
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


EVALUATORS = {
    "renal_band": _eval_renal_band,
    "dialysis": _eval_dialysis,
    "tdm": _eval_tdm,
    "hepatic": _eval_hepatic,
    "pediatric_daily": _eval_pediatric,
    "pediatric_per_dose": _eval_pediatric,
    "insulin_egfr": _eval_insulin_egfr,
    "label_reference": _eval_label_reference,
}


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



def _med_for_ingredient(medications: list[dict], ingredient: str) -> dict | None:
    norm = _normalize(ingredient)
    for med in medications:
        if med.get("status") != "found":
            continue
        if _normalize(med.get("generic_name")) == norm:
            return med
        for item in _get_ingredients(med):
            if norm in item or item in norm:
                return med
    return None


def _reconcile_renal_severe_impairment_actions(
    adjustments: list[dict],
    medications: list[dict],
    patient: dict,
    documents: dict,
) -> None:
    """Align renal dose actions with FDA label contraindications when eGFR < 30."""
    egfr = (patient.get("labs") or {}).get("egfr")
    if egfr is None or egfr >= 30:
        return

    from backend.reference_db import load_contraindication_critical_catalog
    from backend.services.clinical.allergy_detection import _get_label_sections_for_med
    from backend.services.clinical.contraindication_detection import (
        _active_patient_triggers,
        _scan_label_contraindications,
    )

    catalog = load_contraindication_critical_catalog()
    active = _active_patient_triggers(patient, catalog)
    if "severe_renal_impairment" not in active:
        return

    for adj in adjustments:
        if adj.get("family") not in {"renal", "dialysis"}:
            continue
        if adj.get("action") in {"contraindicated", "avoid"}:
            continue
        ingredient = adj.get("matched_ingredient") or adj.get("medication") or ""
        med = _med_for_ingredient(medications, ingredient)
        if not med:
            continue
        sections = _get_label_sections_for_med(med, documents)
        if not sections or sections.get("error"):
            continue
        hits = _scan_label_contraindications(
            med, sections, {"severe_renal_impairment"}, catalog,
        )
        if not hits:
            continue
        adj["action"] = "contraindicated"
        adj["severity"] = "high"
        adj["how_to_adjust"] = (
            f"Avoid use unless benefits clearly outweigh risks in severe renal "
            f"impairment (eGFR {egfr:g}; eGFR below 30)."
        )
        recommendation = hits[0].get("recommendation")
        if recommendation and len(recommendation) >= 20:
            adj["how_to_adjust"] = recommendation


def _candidate_rules(medications: list[dict]) -> list[dict]:
    med_ingredients = _regimen_ingredients(medications)
    if not med_ingredients:
        return []
    return dose_rules_for_ingredients(med_ingredients)


def evaluate_label_dose_rules(
    medications: list[dict],
    patient: dict | None = None,
    *,
    skip_rules_ensure: bool = False,
    skip_patient_enrich: bool = False,
    skip_renal_reconciliation: bool = False,
) -> dict:
    from backend.dose_rule_db import ensure_rules_for_medications

    ensure_dose_rule_db()
    if not skip_rules_ensure:
        ensure_rules_for_medications(medications)
    if not skip_patient_enrich:
        patient = enrich_patient_renal_labs(patient or {})
    else:
        patient = patient or {}
    documents = load_dose_documents()
    rules = _candidate_rules(medications)

    all_adjustments = []
    for rule in rules:
        evaluator = EVALUATORS.get(rule["rule_type"])
        if not evaluator:
            continue
        all_adjustments.extend(evaluator(rule, medications, patient, documents))

    if not skip_renal_reconciliation:
        _reconcile_renal_severe_impairment_actions(
            all_adjustments, medications, patient, documents,
        )
    all_adjustments = _dedupe_renal_adjustments(all_adjustments)

    by_family: dict[str, list] = {}
    for adj in all_adjustments:
        by_family.setdefault(adj["family"], []).append(adj)

    def _family_report(family: str) -> dict:
        items = by_family.get(family, [])
        severities = [i.get("severity", "low") for i in items]
        overall = "none"
        if "high" in severities:
            overall = "high"
        elif "moderate" in severities:
            overall = "moderate"
        elif items:
            overall = "low"
        return {
            "adjustment_count": len(items),
            "overall_severity": overall,
            "adjustments": items,
        }

    stats = dose_rule_db_stats()
    overall = "none"
    if any(a.get("severity") == "high" for a in all_adjustments):
        overall = "high"
    elif any(a.get("severity") == "moderate" for a in all_adjustments):
        overall = "moderate"
    elif all_adjustments:
        overall = "low"

    renal_items = by_family.get("renal", []) + by_family.get("dialysis", [])
    renal_sev = "none"
    if any(i.get("severity") == "high" for i in renal_items):
        renal_sev = "high"
    elif any(i.get("severity") == "moderate" for i in renal_items):
        renal_sev = "moderate"
    elif renal_items:
        renal_sev = "low"

    return {
        "overall_severity": overall,
        "adjustment_count": len(all_adjustments),
        "adjustments": all_adjustments,
        "by_family": {fam: _family_report(fam) for fam in sorted(by_family)},
        "catalog": stats,
        "renal_function": _renal_values(patient),
        "renal": {
            "adjustment_count": len(renal_items),
            "overall_severity": renal_sev,
            "adjustments": renal_items,
            "renal_function": _renal_values(patient),
        },
        "tdm": _family_report("tdm"),
        "hepatic": _family_report("hepatic"),
        "pediatric": _family_report("pediatric"),
        "antibiotic_insulin": {
            "adjustment_count": len(by_family.get("antibiotic", [])) + len(by_family.get("insulin", [])),
            "overall_severity": _max_sev(
                _family_report("antibiotic")["overall_severity"],
                _family_report("insulin")["overall_severity"],
            ),
            "adjustments": by_family.get("antibiotic", []) + by_family.get("insulin", []),
        },
        "note": (
            "Label-sourced rules from openrx_dose_rules.db — parsed from FDA DailyMed SPL "
            f"(v{stats.get('catalog_version')}, {stats.get('rule_count', 0)} rules, "
            f"{stats.get('documents_with_excerpts', 0)} label excerpts)."
        ),
    }


def _max_sev(a: str, b: str) -> str:
    order = {"none": 0, "low": 1, "moderate": 2, "high": 3}
    return a if order.get(a, 0) >= order.get(b, 0) else b


def build_family_report(family: str, medications: list[dict], patient: dict | None = None) -> dict:
    """Backward-compatible helper for a single family."""
    report = evaluate_label_dose_rules(medications, patient)
    if family == "renal":
        return report["renal"]
    return report["by_family"].get(family, {
        "adjustment_count": 0,
        "overall_severity": "none",
        "adjustments": [],
    })
