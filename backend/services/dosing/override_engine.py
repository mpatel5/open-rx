"""
Clinical override engine — RxClass routing + FDA DailyMed SPL parsing at lookup time.

Society-guideline thresholds remain in JSON where labels do not define them (INR targets,
HF GDMT floors, statin intensity). Dose caps and criteria on FDA labels are parsed from
fetched SPL text — not hardcoded in JSON.
"""

from __future__ import annotations

from backend.dose_rule_db import ensure_rules_for_medications, load_dose_documents
from backend.reference_db import ensure_reference_db, load_all_override_rules
from backend.engine_defaults import calculator_config
from backend.services.clinical.allergy_detection import _get_ingredients, _normalize
from backend.services.dosing.lab import enrich_electrolyte_labs
from backend.services.findings.emitter import emit_hepatic_adjustment
from backend.services.dosing.parser import (
    find_interaction_clause,
    parse_apixaban_dose_reduction_criteria,
    parse_geriatric_max_daily_mg,
    parse_interaction_max_daily_mg,
)
from backend.services.normalization.matcher import find_meds_by_rxclass, find_meds_for_rule
from backend.services.dosing.calculators import (
    calculate_ascvd_risk,
    calculate_child_pugh,
    enrich_patient_bsa,
)
from backend.services.normalization.sig_parser import get_estimated_daily_dose_mg, get_med_sig


def _load_statin_intensity_table() -> dict:
    return {}


def _statin_ingredient_from_med(med: dict) -> str | None:
    table = _load_statin_intensity_table()
    for ing in _get_ingredients(med):
        normalized = _normalize(ing)
        for statin_key in table:
            if statin_key in normalized or normalized in statin_key:
                return statin_key
    return None


def _compare(value: float, op: str, threshold: float) -> bool:
    if op == ">=":
        return value >= threshold
    if op == "<=":
        return value <= threshold
    if op == ">":
        return value > threshold
    if op == "<":
        return value < threshold
    if op == "==":
        return value == threshold
    return False


def _med_matches_ingredient_filter(med: dict, keywords: list[str]) -> bool:
    if not keywords:
        return True
    ingredients = {_normalize(i) for i in _get_ingredients(med)}
    for keyword in keywords:
        needle = _normalize(keyword)
        if any(needle in ing or ing in needle for ing in ingredients):
            return True
    return False


def _find_meds(medications: list[dict], rule: dict) -> list[dict]:
    """Match medications via rxclass_keywords, optionally narrowed by resolved ingredient."""
    hits = find_meds_for_rule(medications, rule)
    keywords = rule.get("match_resolved_ingredient_keywords") or []
    if keywords:
        hits = [med for med in hits if _med_matches_ingredient_filter(med, keywords)]
    return hits


def _med_ingredients(medications: list[dict]) -> set[str]:
    ingredients = set()
    for med in medications:
        if med.get("status") != "found":
            continue
        ingredients.update(_normalize(i) for i in _get_ingredients(med))
    return ingredients


def _triggers_match(rule: dict, patient: dict) -> bool:
    triggers = rule.get("triggers") or []
    if not triggers:
        return True

    labs = patient.get("labs") or {}
    vitals = patient.get("vitals") or {}
    pgx = patient.get("pharmacogenomics") or {}
    conditions = " ".join(patient.get("conditions") or []).lower()

    for trigger in triggers:
        typ = trigger["type"]
        if typ == "lab":
            val = labs.get(trigger["key"])
            if val is None or not _compare(float(val), trigger["op"], float(trigger["value"])):
                return False
        elif typ == "vital":
            val = vitals.get(trigger["key"])
            if val is None or not _compare(float(val), trigger["op"], float(trigger["value"])):
                return False
        elif typ == "age":
            age = patient.get("age")
            if age is None or not _compare(float(age), trigger["op"], float(trigger["value"])):
                return False
        elif typ == "phenotype":
            if not pgx.get(trigger["key"]):
                return False
        elif typ == "patient_flag":
            key = trigger.get("key")
            expected = trigger.get("value", True)
            if patient.get(key) is not expected:
                return False
        elif typ == "child_pugh_class":
            cp = calculate_child_pugh(patient)
            child_class = (cp or {}).get("class")
            allowed = trigger.get("classes") or []
            if child_class not in allowed:
                return False
        elif typ == "condition":
            if not any(k.lower() in conditions for k in trigger.get("keywords", [])):
                return False
    return True


def _get_label_section(documents: dict, ingredient: str, section: str) -> tuple[str | None, str | None]:
    doc = documents.get(ingredient.lower()) or documents.get(ingredient)
    if not doc:
        return None, doc.get("reference_url") if doc else None
    sections = doc.get("label_sections") or {}
    if isinstance(sections, str):
        import json
        sections = json.loads(sections)
    text = sections.get(section) or doc.get("dosing_excerpt")
    return text, doc.get("reference_url")


def _primary_ingredient(med: dict) -> str:
    ingredients = sorted(_get_ingredients(med))
    if ingredients:
        return ingredients[0]
    return _normalize(med.get("generic_name") or med.get("raw_name") or "")


def _attach_label_reference(
    adjustment: dict,
    rule: dict,
    documents: dict,
    med: dict | None = None,
) -> dict:
    section = rule.get("label_section", "warnings")
    ing = _primary_ingredient(med) if med else None
    if ing:
        excerpt, url = _get_label_section(documents, ing, section)
        if excerpt:
            adjustment["label_excerpt"] = excerpt[:800]
        if url:
            adjustment["reference_url"] = url
    adjustment.setdefault("guideline", rule.get("guideline"))
    source = rule.get("rule_source") or "guideline_reference"
    if adjustment.get("label_excerpt") or adjustment.get("label_parsed_from_fda"):
        source = "fda_label"
    adjustment.setdefault("source", source)
    if not adjustment.get("reference_url"):
        adjustment["reference_url"] = rule.get("reference_url")
    return adjustment


def _severity_from_adjustments(adjustments: list[dict]) -> str:
    if any(a.get("severity") == "high" for a in adjustments):
        return "high"
    if any(a.get("severity") == "moderate" for a in adjustments):
        return "moderate"
    if adjustments:
        return "low"
    return "none"


def _eval_electrolyte_and_simple(rules: list[dict], medications: list[dict], patient: dict, documents: dict) -> list[dict]:
    adjustments = []
    for rule in rules:
        if rule.get("rule_type") in {"drug_pair", "inr_band", "apixaban_criteria", "ascvd_intensity"}:
            continue
        if rule["family"] in {
            "interaction",
            "inr",
            "statin",
            "indication_titration",
            "weight_based",
            "bsa_based",
            "hepatic",
            "pregnancy_dose",
        }:
            if rule.get("rule_type"):
                continue
        if not _triggers_match(rule, patient):
            continue

        severity = rule.get("severity", "moderate")
        if rule.get("severity_high_below") and (patient.get("labs") or {}).get("sodium") is not None:
            if float(patient["labs"]["sodium"]) < float(rule["severity_high_below"]):
                severity = "high"

        for med in _find_meds(medications, rule):
            how = rule.get("how_to_adjust", "")
            lab_key = next((t["key"] for t in (rule.get("triggers") or []) if t["type"] == "lab"), None)
            if lab_key and (patient.get("labs") or {}).get(lab_key) is not None:
                how = f"Lab {lab_key} = {patient['labs'][lab_key]} — {how}"

            adj = {
                "rule_id": rule["rule_id"],
                "family": rule["family"],
                "medication": med.get("generic_name") or med.get("raw_name"),
                "action": rule.get("action", "review_guideline"),
                "how_to_adjust": how,
                "max_recommended_dose": rule.get("max_recommended_dose"),
                "sig": get_med_sig(med),
                "severity": severity,
                "guideline": rule.get("guideline"),
            }
            if lab_key:
                adj["electrolyte"] = lab_key.replace("_for_rules", "").replace("_", " ")
                adj["lab_value"] = (patient.get("labs") or {}).get(lab_key)
            adjustments.append(_attach_label_reference(adj, rule, documents, med))
    return adjustments


def _eval_interactions(rules: list[dict], medications: list[dict], documents: dict) -> list[dict]:
    adjustments = []

    for rule in rules:
        if rule.get("rule_type") != "drug_pair":
            continue
        triggers = find_meds_by_rxclass(medications, rule.get("trigger_rxclass_keywords") or [])
        if not triggers:
            continue
        if not find_meds_by_rxclass(medications, rule.get("interacting_rxclass_keywords") or []):
            continue
        interacting = rule.get("interacting_rxclass_keywords") or []

        label_text, _ = _get_label_section(
            documents,
            _primary_ingredient(triggers[0]),
            rule.get("label_section", "drug_interactions"),
        )
        clause = find_interaction_clause(label_text or "", interacting[0] if interacting else "") if label_text else None
        parse_max = rule.get("parse_interaction_max_dose") or rule.get("rule_source") == "fda_label"
        max_mg = None
        if parse_max and label_text:
            max_mg = parse_interaction_max_daily_mg(label_text, interacting[0] if interacting else None)

        for med in triggers:
            estimated = get_estimated_daily_dose_mg(med)
            dose_check = None
            if max_mg and estimated and estimated > max_mg:
                dose_check = {
                    "status": "exceeds_limit",
                    "estimated_daily_dose_mg": estimated,
                    "max_parsed_mg": max_mg,
                    "note": f"Documented regimen exceeds FDA label interaction cap (~{max_mg} mg/day).",
                }

            how = clause or rule.get("how_to_adjust", "")
            if max_mg and not clause:
                how = f"FDA label caps concomitant dose at ~{max_mg} mg/day — {how}"
            adj = {
                "rule_id": rule["rule_id"],
                "family": "interaction",
                "medication": med.get("generic_name") or med.get("raw_name"),
                "interacting_with": interacting,
                "action": rule.get("action", "reduce_dose"),
                "how_to_adjust": how,
                "max_recommended_dose": f"≤{max_mg} mg/day per FDA label" if max_mg else rule.get("max_recommended_dose"),
                "sig": get_med_sig(med),
                "dose_check": dose_check,
                "severity": "high" if dose_check else "moderate",
                "guideline": rule.get("guideline"),
                "label_parsed_from_fda": bool(max_mg),
            }
            if clause:
                adj["label_excerpt"] = clause
            adjustments.append(_attach_label_reference(adj, rule, documents, med))
    return adjustments


def _has_mechanical_valve(patient: dict) -> bool:
    blob = " ".join(patient.get("conditions") or []).lower()
    return any(k in blob for k in ["mechanical valve", "mechanical mitral", "mechanical aortic"])


def _eval_inr(rules: list[dict], medications: list[dict], patient: dict, documents: dict) -> list[dict]:
    inr = (patient.get("labs") or {}).get("inr")
    warfarin_meds = find_meds_by_rxclass(medications, ["vitamin k antagonist"])
    if inr is None or not warfarin_meds:
        return []

    inr_rules = [r for r in rules if r.get("family") == "inr"]
    meta = inr_rules[0] if inr_rules else {}
    target = (
        meta.get("inr_target_mechanical_valve")
        if _has_mechanical_valve(patient)
        else meta.get("inr_target_default")
    )
    if not target:
        return []
    low, high = target

    priority = {"critical_high": 0, "above_range": 1, "below_range": 2, "therapeutic": 3}
    matched = [r for r in inr_rules if _triggers_match(r, patient)]
    if not matched:
        return []
    matched.sort(key=lambda r: priority.get(r.get("classification"), 99))
    rule = matched[0]

    how = rule.get("how_to_adjust", "")
    if rule.get("classification") == "above_range":
        how = f"INR {inr} above goal ({low}–{high}) — {how}"
    elif rule.get("classification") == "below_range":
        how = f"INR {inr} below goal ({low}–{high}) — {how}"
    elif rule.get("classification") == "critical_high":
        how = f"INR {inr} critically elevated — {how}"
    elif rule.get("classification") == "therapeutic":
        how = f"INR {inr} within goal ({low}–{high}) — {how}"

    adjustments = []
    for med in warfarin_meds:
        adj = {
            "rule_id": rule["rule_id"],
            "family": "inr",
            "medication": med.get("generic_name") or med.get("raw_name"),
            "inr": inr,
            "inr_target": target,
            "level_classification": rule.get("classification"),
            "action": rule.get("action"),
            "how_to_adjust": how,
            "sig": get_med_sig(med),
            "severity": rule.get("severity", "moderate"),
            "guideline": rule.get("guideline"),
        }
        adjustments.append(_attach_label_reference(adj, rule, documents, med))
    return adjustments


def _eval_geriatric(rules: list[dict], medications: list[dict], patient: dict, documents: dict) -> list[dict]:
    age = patient.get("age")
    if age is None or age < 65:
        return []

    adjustments = []
    for rule in rules:
        if rule.get("family") != "geriatric" or not _triggers_match(rule, patient):
            continue

        for med in _find_meds(medications, rule):
            label_text, _ = _get_label_section(
                documents,
                _primary_ingredient(med),
                rule.get("label_section", "geriatric_use"),
            )
            if not label_text:
                continue

            max_mg = None
            if rule.get("parse_geriatric_max_dose") or rule.get("rule_source") == "fda_label":
                max_mg = parse_geriatric_max_daily_mg(label_text)

            sig = get_med_sig(med)
            estimated = get_estimated_daily_dose_mg(med)
            dose_check = None
            if max_mg and estimated and estimated > max_mg:
                dose_check = {
                    "status": "exceeds_limit",
                    "estimated_daily_dose_mg": estimated,
                    "max_parsed_mg": max_mg,
                    "note": f"Documented regimen exceeds FDA label geriatric max (~{max_mg} mg/day).",
                }
            elif max_mg and sig.get("strength_mg") and sig["strength_mg"] > max_mg:
                dose_check = {
                    "status": "exceeds_limit",
                    "strength_mg": sig["strength_mg"],
                    "max_parsed_mg": max_mg,
                }

            how = rule.get("how_to_adjust", "")
            how = f"{how} Label: {label_text[:200]}"

            adj = {
                "rule_id": rule["rule_id"],
                "family": "geriatric",
                "medication": med.get("generic_name") or med.get("raw_name"),
                "age": age,
                "action": rule.get("action"),
                "max_recommended_dose": f"≤{max_mg} mg/day per FDA label" if max_mg else "See FDA label",
                "how_to_adjust": how,
                "sig": sig,
                "dose_check": dose_check,
                "severity": "high" if dose_check or rule.get("action") in {"avoid", "avoid_chronic"} else "moderate",
                "guideline": rule.get("guideline"),
                "label_parsed_from_fda": max_mg is not None,
            }
            adjustments.append(_attach_label_reference(adj, rule, documents, med))
    return adjustments


def _eval_weight(rules: list[dict], medications: list[dict], patient: dict, documents: dict) -> list[dict]:
    adjustments = []
    vitals = patient.get("vitals") or {}
    labs = patient.get("labs") or {}
    weight_kg = vitals.get("weight_kg")
    age = patient.get("age")
    creatinine = labs.get("creatinine")

    for rule in rules:
        if rule.get("family") != "weight_based":
            continue
        if rule.get("rule_type") == "apixaban_criteria":
            for med in _find_meds(medications, rule):
                label_text, _ = _get_label_section(
                    documents,
                    _primary_ingredient(med),
                    rule.get("label_section", "dosage"),
                )
                criteria = parse_apixaban_dose_reduction_criteria(label_text) if label_text else None
                if not criteria:
                    continue

                met = []
                age_threshold = criteria.get("age_threshold")
                weight_threshold = criteria.get("weight_kg_threshold")
                creatinine_threshold = criteria.get("creatinine_mg_dl_threshold")
                if age is not None and age_threshold is not None and age >= age_threshold:
                    met.append(f"age ≥{age_threshold}")
                if weight_kg is not None and weight_threshold is not None and weight_kg <= weight_threshold:
                    met.append(f"weight ≤{weight_threshold} kg")
                if creatinine is not None and creatinine_threshold is not None and creatinine >= creatinine_threshold:
                    met.append(f"creatinine ≥{creatinine_threshold} mg/dL")

                min_needed = criteria.get("min_criteria") or 2
                if len(met) < min_needed:
                    continue

                adj = {
                    "rule_id": rule["rule_id"],
                    "family": "weight_based",
                    "medication": med.get("generic_name") or med.get("raw_name"),
                    "action": "reduce_dose",
                    "max_recommended_dose": criteria.get("max_recommended_dose") or "See FDA label",
                    "how_to_adjust": (
                        f"Criteria met ({', '.join(met)}) per FDA label — "
                        f"{criteria.get('max_recommended_dose') or 'reduce dose per label'}."
                    ),
                    "criteria_met": met,
                    "criteria_source": "fda_label",
                    "sig": get_med_sig(med),
                    "severity": "moderate",
                    "guideline": rule.get("guideline"),
                    "label_parsed_from_fda": True,
                }
                adjustments.append(_attach_label_reference(adj, rule, documents, med))
            continue

        if rule.get("rule_type") == "mg_kg_per_dose_cap":
            if weight_kg is None:
                continue
            max_pk = rule.get("max_mg_per_kg_dose")
            for med in _find_meds(medications, rule):
                sig = get_med_sig(med)
                per_dose = None
                if sig.get("strength_mg") is not None:
                    per_dose = sig["strength_mg"] * (sig.get("units_per_dose") or 1.0)
                if per_dose is None or max_pk is None:
                    continue
                mg_per_kg = per_dose / weight_kg
                if mg_per_kg <= max_pk:
                    continue
                adj = {
                    "rule_id": rule["rule_id"],
                    "family": "weight_based",
                    "medication": med.get("generic_name") or med.get("raw_name"),
                    "action": rule.get("action", "review_dose"),
                    "max_recommended_dose": f"≤{max_pk} mg/kg per dose",
                    "how_to_adjust": rule.get("how_to_adjust"),
                    "weight_kg": weight_kg,
                    "dose_check": {
                        "status": "exceeds_limit",
                        "per_dose_mg": per_dose,
                        "mg_per_kg_dose": round(mg_per_kg, 2),
                        "max_mg_per_kg_dose": max_pk,
                    },
                    "sig": sig,
                    "severity": rule.get("severity", "moderate"),
                    "guideline": rule.get("guideline"),
                }
                adjustments.append(_attach_label_reference(adj, rule, documents, med))
            continue

        if rule.get("rule_type") == "weight_based_review":
            if weight_kg is None or not _triggers_match(rule, patient):
                continue
            for med in _find_meds(medications, rule):
                adj = {
                    "rule_id": rule["rule_id"],
                    "family": "weight_based",
                    "medication": med.get("generic_name") or med.get("raw_name"),
                    "action": rule.get("action", "review_dose"),
                    "how_to_adjust": rule.get("how_to_adjust"),
                    "weight_kg": weight_kg,
                    "sig": get_med_sig(med),
                    "severity": rule.get("severity", "low"),
                    "guideline": rule.get("guideline"),
                }
                adjustments.append(_attach_label_reference(adj, rule, documents, med))
            continue

        if rule.get("rule_type") == "mg_kg_daily_cap":
            if weight_kg is None:
                continue
            max_pk = rule.get("max_mg_per_kg_day")
            for med in _find_meds(medications, rule):
                daily = get_estimated_daily_dose_mg(med)
                if daily is None or max_pk is None:
                    continue
                mg_per_kg = daily / weight_kg
                dose_check = None
                if mg_per_kg > max_pk:
                    dose_check = {
                        "status": "exceeds_limit",
                        "estimated_daily_dose_mg": daily,
                        "mg_per_kg_day": round(mg_per_kg, 1),
                        "max_mg_per_kg_day": max_pk,
                    }
                adj = {
                    "rule_id": rule["rule_id"],
                    "family": "weight_based",
                    "medication": med.get("generic_name") or med.get("raw_name"),
                    "action": rule.get("action", "reduce_dose"),
                    "max_recommended_dose": f"≤{max_pk} mg/kg/day",
                    "how_to_adjust": rule.get("how_to_adjust"),
                    "weight_kg": weight_kg,
                    "dose_check": dose_check,
                    "sig": get_med_sig(med),
                    "severity": rule.get("severity", "high" if dose_check else "moderate"),
                    "guideline": rule.get("guideline"),
                }
                if dose_check is None:
                    continue
                adjustments.append(_attach_label_reference(adj, rule, documents, med))
            continue

        if rule.get("rule_type") == "mg_kg_daily_range":
            if weight_kg is None:
                continue
            min_pk = rule.get("min_mg_per_kg_day")
            max_pk = rule.get("max_mg_per_kg_day")
            for med in _find_meds(medications, rule):
                daily = get_estimated_daily_dose_mg(med)
                if daily is None or min_pk is None or max_pk is None:
                    continue
                mg_per_kg = daily / weight_kg
                status = "within_range"
                if mg_per_kg < min_pk:
                    status = "below_range"
                elif mg_per_kg > max_pk:
                    status = "exceeds_limit"
                if status == "within_range":
                    continue
                adj = {
                    "rule_id": rule["rule_id"],
                    "family": "weight_based",
                    "medication": med.get("generic_name") or med.get("raw_name"),
                    "action": rule.get("action", "review_dose"),
                    "max_recommended_dose": f"{min_pk}–{max_pk} mg/kg/day",
                    "how_to_adjust": rule.get("how_to_adjust"),
                    "weight_kg": weight_kg,
                    "dose_check": {
                        "status": status,
                        "estimated_daily_dose_mg": daily,
                        "mg_per_kg_day": round(mg_per_kg, 1),
                        "target_range_mg_per_kg_day": [min_pk, max_pk],
                    },
                    "sig": get_med_sig(med),
                    "severity": rule.get("severity", "moderate"),
                    "guideline": rule.get("guideline"),
                }
                adjustments.append(_attach_label_reference(adj, rule, documents, med))
            continue

        if not _triggers_match(rule, patient):
            continue
        for med in _find_meds(medications, rule):
            adj = {
                "rule_id": rule["rule_id"],
                "family": "weight_based",
                "medication": med.get("generic_name") or med.get("raw_name"),
                "action": rule.get("action"),
                "how_to_adjust": rule.get("how_to_adjust"),
                "weight_kg": weight_kg,
                "sig": get_med_sig(med),
                "severity": "moderate",
                "guideline": rule.get("guideline"),
            }
            adjustments.append(_attach_label_reference(adj, rule, documents, med))
    return adjustments


def _eval_bsa(rules: list[dict], medications: list[dict], patient: dict, documents: dict) -> list[dict]:
    patient = enrich_patient_bsa(patient)
    vitals = patient.get("vitals") or {}
    bsa_m2 = vitals.get("bsa_m2")
    adjustments = []

    for rule in rules:
        if rule.get("family") != "bsa_based":
            continue
        if not _triggers_match(rule, patient):
            continue
        if bsa_m2 is None:
            continue

        max_mg_per_m2 = rule.get("max_mg_per_m2")
        for med in _find_meds(medications, rule):
            daily = get_estimated_daily_dose_mg(med)
            dose_check = None
            if daily is not None and max_mg_per_m2 is not None:
                mg_per_m2 = daily / bsa_m2
                if mg_per_m2 > max_mg_per_m2:
                    dose_check = {
                        "status": "exceeds_limit",
                        "estimated_daily_dose_mg": daily,
                        "mg_per_m2_day": round(mg_per_m2, 1),
                        "max_mg_per_m2": max_mg_per_m2,
                    }
            if rule.get("rule_type") == "mg_per_m2_daily" and dose_check is None:
                continue

            adj = {
                "rule_id": rule["rule_id"],
                "family": "bsa_based",
                "medication": med.get("generic_name") or med.get("raw_name"),
                "action": rule.get("action", "review_dose"),
                "max_recommended_dose": (
                    f"≤{max_mg_per_m2} mg/m²/day" if max_mg_per_m2 else "Verify mg/m² dosing"
                ),
                "how_to_adjust": rule.get("how_to_adjust"),
                "bsa_m2": bsa_m2,
                "dose_check": dose_check,
                "sig": get_med_sig(med),
                "severity": rule.get("severity", "moderate"),
                "guideline": rule.get("guideline"),
            }
            adjustments.append(_attach_label_reference(adj, rule, documents, med))
    return adjustments


def _eval_hepatic(rules: list[dict], medications: list[dict], patient: dict, documents: dict) -> list[dict]:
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


def _eval_pregnancy(rules: list[dict], medications: list[dict], patient: dict, documents: dict) -> list[dict]:
    if not patient.get("pregnant"):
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


def _eval_indication(rules: list[dict], medications: list[dict], patient: dict, documents: dict) -> list[dict]:
    adjustments = []
    for rule in rules:
        if rule.get("family") != "indication_titration" or not _triggers_match(rule, patient):
            continue
        min_daily = rule.get("min_daily_mg")
        for med in _find_meds(medications, rule):
            daily = get_estimated_daily_dose_mg(med)
            if min_daily is not None and daily is not None and daily >= min_daily:
                continue
            adj = {
                "rule_id": rule["rule_id"],
                "family": "indication_titration",
                "indication": rule.get("triggers", [{}])[0].get("keywords", ["indication"])[0],
                "medication": med.get("generic_name") or med.get("raw_name"),
                "current_daily_dose_mg": daily,
                "target": rule.get("target_text"),
                "action": rule.get("action", "uptitrate"),
                "how_to_adjust": rule.get("how_to_adjust"),
                "sig": get_med_sig(med),
                "severity": "moderate",
                "guideline": rule.get("guideline"),
            }
            adjustments.append(_attach_label_reference(adj, rule, documents, med))
    return adjustments


def _classify_statin_intensity(ingredient: str, daily_mg: float | None) -> str | None:
    table = _load_statin_intensity_table().get(ingredient)
    if not table or daily_mg is None:
        return None
    if daily_mg >= table["high"]:
        return "high"
    if daily_mg >= table["moderate"]:
        return "moderate"
    if daily_mg >= table["low"]:
        return "low"
    return "sub_low"


def _eval_statin(
    rules: list[dict],
    medications: list[dict],
    patient: dict,
    documents: dict,
    ascvd_result: dict | None = None,
) -> list[dict]:
    ascvd = ascvd_result if ascvd_result is not None else calculate_ascvd_risk(patient, medications)
    risk = ascvd.get("ten_year_risk_percent") if ascvd else None
    adjustments = []
    statin_ref = _load_statin_intensity_table()
    statin_meds = find_meds_by_rxclass(medications, ["statin", "hmg-coa reductase inhibitor"])

    for med in statin_meds:
        ingredient = _statin_ingredient_from_med(med)
        if not ingredient:
            continue
        daily = get_estimated_daily_dose_mg(med)
        intensity = _classify_statin_intensity(ingredient, daily)
        rule = next((r for r in rules if r.get("family") == "statin"), {})
        action = "no_adjustment"
        how = "Continue current statin if tolerated and at goal."
        severity = "low"
        max_rec = None

        threshold = rule.get("ascvd_threshold")
        if threshold is None:
            ascvd_calc = calculator_config("ascvd_2013") or {}
            tiers = ascvd_calc.get("risk_tiers") or []
            high_tier = next((t for t in tiers if t.get("category") == "high"), None)
            threshold = high_tier.get("min_percent") if high_tier else None
        if threshold is not None and risk is not None and risk >= threshold and intensity in {None, "sub_low", "low"}:
            action = "intensify"
            how = f"ASCVD 10-year risk {risk}% — {rule.get('how_to_adjust', 'intensify statin per ACC/AHA guideline.')}"
            severity = "moderate"

        adj = {
            "rule_id": rule.get("rule_id", "statin_ascvd"),
            "family": "statin",
            "medication": med.get("generic_name") or med.get("raw_name"),
            "statin_ingredient": ingredient,
            "estimated_daily_dose_mg": daily,
            "current_intensity": intensity,
            "ascvd_ten_year_risk_percent": risk,
            "action": action,
            "max_recommended_dose": max_rec,
            "how_to_adjust": how,
            "sig": get_med_sig(med),
            "severity": severity,
            "guideline": rule.get("guideline", "ACC/AHA Cholesterol 2018"),
        }
        adjustments.append(_attach_label_reference(adj, rule, documents, med))
    return adjustments


def evaluate_guideline_overrides(
    medications: list[dict],
    patient: dict | None = None,
    *,
    skip_rules_ensure: bool = False,
    ascvd_result: dict | None = None,
) -> dict:
    ensure_reference_db()
    if not skip_rules_ensure:
        ensure_rules_for_medications(medications)
    patient = enrich_electrolyte_labs(patient or {})
    documents = load_dose_documents()
    rules = load_all_override_rules()

    electrolyte_rules = [r for r in rules if r["family"] == "electrolyte"]
    pgx_rules = [r for r in rules if r["family"] == "pharmacogenomics"]

    all_adjustments = []
    all_adjustments.extend(_eval_electrolyte_and_simple(pgx_rules, medications, patient, documents))
    all_adjustments.extend(_eval_electrolyte_and_simple(electrolyte_rules, medications, patient, documents))
    all_adjustments.extend(_eval_interactions(rules, medications, documents))
    all_adjustments.extend(_eval_inr(rules, medications, patient, documents))
    all_adjustments.extend(_eval_geriatric(rules, medications, patient, documents))
    all_adjustments.extend(_eval_weight(rules, medications, patient, documents))
    all_adjustments.extend(_eval_bsa(rules, medications, patient, documents))
    all_adjustments.extend(_eval_hepatic(rules, medications, patient, documents))
    all_adjustments.extend(_eval_pregnancy(rules, medications, patient, documents))
    all_adjustments.extend(_eval_indication(rules, medications, patient, documents))
    all_adjustments.extend(_eval_statin(rules, medications, patient, documents, ascvd_result))

    by_family: dict[str, list] = {}
    for adj in all_adjustments:
        by_family.setdefault(adj["family"], []).append(adj)

    def _report(family: str, note: str | None = None) -> dict:
        items = by_family.get(family, [])
        rep = {
            "adjustment_count": len(items),
            "overall_severity": _severity_from_adjustments(items),
            "adjustments": items,
        }
        if note and not items:
            rep["note"] = note
        return rep

    return {
        "overall_severity": _severity_from_adjustments(all_adjustments),
        "adjustment_count": len(all_adjustments),
        "by_family": by_family,
        "electrolyte": _report(
            "electrolyte",
            "Electrolyte guidance requires documented potassium, calcium (+ albumin), magnesium, phosphorus, or sodium.",
        ),
        "inr": _report("inr", "INR-based warfarin guidance requires documented INR and warfarin on the medication list."),
        "interaction": _report("interaction"),
        "geriatric": _report("geriatric", "Geriatric label/Beers guidance applies at age ≥65."),
        "pharmacogenomics": _report(
            "pharmacogenomics",
            "Pharmacogenomics guidance requires phenotype flags (e.g. CYP2C19 poor metabolizer).",
        ),
        "statin": _report("statin"),
        "weight_based": _report(
            "weight_based",
            "Weight-based guidance requires documented weight (kg) and matching medication.",
        ),
        "bsa_based": _report(
            "bsa_based",
            "BSA-based guidance requires documented height (cm) and weight (kg).",
        ),
        "hepatic": _report(
            "hepatic",
            "Child-Pugh hepatic guidance requires bilirubin, albumin, INR, ascites, and encephalopathy grade.",
        ),
        "pregnancy_dose": _report(
            "pregnancy_dose",
            "Pregnancy dose guidance applies when pregnancy is documented on the patient profile.",
        ),
        "indication_titration": _report(
            "indication_titration",
            "Indication titration applies when heart failure or atrial fibrillation is documented.",
        ),
        "note": (
            "Clinical overrides use CPIC pharmacogenomics sync, curated clinical dose rules, "
            "and FDA DailyMed SPL excerpts."
        ),
    }


def build_family_override_report(
    family: str,
    medications: list[dict],
    patient: dict | None = None,
    *,
    override_report: dict | None = None,
) -> dict:
    report = override_report or evaluate_guideline_overrides(medications, patient)
    base = report.get(family, report["by_family"].get(family, {}))
    if isinstance(base, dict) and "adjustments" in base:
        return base
    return {
        "adjustment_count": len(report["by_family"].get(family, [])),
        "overall_severity": _severity_from_adjustments(report["by_family"].get(family, [])),
        "adjustments": report["by_family"].get(family, []),
    }


def match_dose_override_rule(
    rule: dict,
    *,
    override_report: dict,
) -> tuple[bool, list[str]]:
    """Return whether a single clinical dose override rule fired in a precomputed report."""
    rule_id = rule.get("rule_id")
    if not rule_id:
        return False, []
    names: list[str] = []
    for adjustments in override_report.get("by_family", {}).values():
        for adj in adjustments:
            if adj.get("rule_id") == rule_id:
                medication = adj.get("medication")
                if medication:
                    names.append(str(medication))
    return bool(names), names
