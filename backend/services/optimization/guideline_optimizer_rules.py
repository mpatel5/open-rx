"""
OpenRx Module: Guideline Optimizer Rules

HARDCODED
----------
• Rule evaluation against RxNorm drug classes, ingredients, calculators, vitals

CURATED
-------
• data/reference/guideline_routes/guideline_optimizer_rules.json

DYNAMIC
-------
• Active condition routes, medications, patient context, structured recommendations
"""

from __future__ import annotations

from backend.reference_db import load_guideline_optimizer_rules_catalog
from backend.services.findings.audit import build_retrieval_audit
from backend.services.findings.emitter import emit_catalog_rule_finding, evidence_from_rag
from backend.services.evidence.guidelines_db import index_version_label
from backend.services.normalization.matcher import (
    find_meds_by_rxclass,
    regimen_classes,
    regimen_has_all_rxclass_groups,
    regimen_has_rxclass,
)
from backend.services.normalization.matcher import regimen_ingredients
from backend.services.clinical.allergy_detection import _normalize


def _conditions_blob(conditions: list[str]) -> str:
    return " ".join(_normalize(item) for item in conditions if item)


def _calculator_value(risk_calculators: dict | None, key: str):
    risk_calculators = risk_calculators or {}
    if key == "cha2ds2_vasc":
        return (risk_calculators.get("cha2ds2_vasc") or {}).get("score")
    if key == "has_bled":
        return (risk_calculators.get("has_bled") or {}).get("score")
    if key == "egfr":
        value = (risk_calculators.get("ckd_epi_egfr") or {}).get("egfr_ml_min_1_73m2")
        if value is not None:
            return value
        return (risk_calculators.get("renal_labs_used") or {}).get("egfr")
    return None


def _calculator_gates_match(rule: dict, risk_calculators: dict | None, patient: dict | None) -> bool:
    gates = rule.get("requires_calculator") or {}
    if not gates:
        return True
    patient = patient or {}
    labs = patient.get("labs") or {}

    gte = gates.get("cha2ds2_vasc_gte")
    if gte is not None:
        score = _calculator_value(risk_calculators, "cha2ds2_vasc")
        if score is None or score < gte:
            return False

    has_bled_gte = gates.get("has_bled_gte")
    if has_bled_gte is not None:
        score = _calculator_value(risk_calculators, "has_bled")
        if score is None or score < has_bled_gte:
            return False

    egfr_lt = gates.get("egfr_lt")
    if egfr_lt is not None:
        egfr = labs.get("egfr") or _calculator_value(risk_calculators, "egfr")
        if egfr is None or float(egfr) >= float(egfr_lt):
            return False

    return True


def _vitals_match(rule: dict, patient: dict | None) -> bool:
    requirements = rule.get("requires_vitals") or {}
    if not requirements:
        return True
    vitals = (patient or {}).get("vitals") or {}
    systolic = vitals.get("systolic_bp")
    if requirements.get("systolic_bp_gte") is not None:
        if systolic is None or float(systolic) < float(requirements["systolic_bp_gte"]):
            return False
    return True


def _labs_match(rule: dict, patient: dict | None) -> bool:
    requirements = rule.get("requires_labs") or {}
    if not requirements:
        return True
    labs = (patient or {}).get("labs") or {}
    potassium_gte = requirements.get("potassium_gte")
    if potassium_gte is not None:
        potassium = labs.get("potassium")
        if potassium is None or float(potassium) < float(potassium_gte):
            return False
    return True


def _condition_keywords_match(rule: dict, conditions: list[str]) -> bool:
    keywords = rule.get("requires_condition_keywords") or []
    if not keywords:
        return True
    blob = _conditions_blob(conditions)
    return any(keyword in blob for keyword in keywords)


def _absent_rxclass(medications: list[dict], keywords: list[str]) -> bool:
    if not keywords:
        return True
    return not regimen_has_rxclass(medications, keywords)


def _absent_ingredients(medications: list[dict], ingredients: list[str]) -> bool:
    if not ingredients:
        return True
    present = regimen_ingredients(medications)
    return not any(item in present for item in ingredients)


def _count_antiplatelet_agents(medications: list[dict]) -> int:
    keywords = ["antiplatelet", "platelet aggregation inhibitor"]
    names = set()
    for med in find_meds_by_rxclass(medications, keywords):
        ingredient = med.get("generic_name") or med.get("raw_name")
        if ingredient:
            names.add(_normalize(ingredient))
    return len(names)


def _count_antihypertensive_agents(medications: list[dict]) -> int:
    keywords = [
        "ace inhibitor",
        "angiotensin receptor antagonist",
        "beta-adrenergic blocker",
        "calcium channel blocker",
        "thiazide",
        "loop diuretic",
        "potassium-sparing diuretic",
        "aldosterone antagonist",
    ]
    names = set()
    for med in find_meds_by_rxclass(medications, keywords):
        ingredient = med.get("generic_name") or med.get("raw_name")
        if ingredient:
            names.add(_normalize(ingredient))
    return len(names)


def _as_keyword_list(value) -> list[str]:
    if not value:
        return []
    if isinstance(value, str):
        return [value]
    return [str(item) for item in value if item]


def _matched_medication_names(medications: list[dict], rule: dict) -> list[str]:
    """Names of meds that *satisfy* the rule's positive class requirements.

    Never uses absent_* keywords (those are gaps) and never falls back to the
    entire regimen — that produced misleading FindingCard medication labels.
    """
    names: set[str] = set()
    for group in rule.get("requires_all_rxclass_groups") or []:
        keywords = _as_keyword_list(group)
        for med in find_meds_by_rxclass(medications, keywords):
            name = med.get("generic_name") or med.get("raw_name")
            if name:
                names.add(name)
    for keywords in (
        _as_keyword_list(rule.get("requires_rxclass_keywords")),
        _as_keyword_list(rule.get("rxclass_keywords")),
    ):
        if not keywords:
            continue
        for med in find_meds_by_rxclass(medications, keywords):
            name = med.get("generic_name") or med.get("raw_name")
            if name:
                names.add(name)
    return sorted(names)[:5]


def _recommendation_for_rule(
    guideline_recommendations: dict | None,
    rule: dict,
) -> dict | None:
    route_id = rule.get("route_id")
    topic_id = rule.get("topic_id")
    for item in (guideline_recommendations or {}).get("recommendations") or []:
        if item.get("route_id") != route_id:
            continue
        if topic_id and item.get("topic_id") != topic_id:
            continue
        return item
    return None


def _rule_matches(
    rule: dict,
    *,
    medications: list[dict],
    patient: dict | None,
    conditions: list[str],
    active_route_ids: set[str],
    risk_calculators: dict | None,
) -> bool:
    route_id = rule.get("route_id")
    if route_id and route_id not in active_route_ids:
        return False
    if not _calculator_gates_match(rule, risk_calculators, patient):
        return False
    if not _vitals_match(rule, patient):
        return False
    if not _labs_match(rule, patient):
        return False
    if not _condition_keywords_match(rule, conditions):
        return False

    groups = rule.get("requires_all_rxclass_groups") or []
    if groups and not regimen_has_all_rxclass_groups(medications, groups):
        return False

    if rule.get("requires_multiple_antiplatelet") and _count_antiplatelet_agents(medications) < 2:
        return False

    max_agents = rule.get("max_antihypertensive_agents")
    if max_agents is not None and _count_antihypertensive_agents(medications) > max_agents:
        return False

    if not _absent_rxclass(medications, rule.get("absent_rxclass_keywords") or []):
        return False
    if not _absent_ingredients(medications, rule.get("absent_ingredients") or []):
        return False

    return True


def _route_evidence(
    route_id: str | None,
    *,
    guideline_routes: list[dict] | None,
    guideline_evidence: list[dict] | None,
) -> list[dict]:
    if not route_id:
        return []
    route = next(
        (item for item in (guideline_routes or []) if item.get("route_id") == route_id),
        None,
    )
    items = list(route.get("evidence") or []) if route else []
    seen = {
        (item.get("source_url"), (item.get("excerpt_display") or item.get("text") or "")[:120])
        for item in items
    }
    for item in guideline_evidence or []:
        if item.get("route_id") != route_id:
            continue
        key = (item.get("source_url"), (item.get("excerpt_display") or item.get("text") or "")[:120])
        if key in seen:
            continue
        seen.add(key)
        items.append(item)
    return items


def evaluate_guideline_optimizer_rules(
    medications: list[dict],
    patient: dict | None,
    *,
    conditions: list[str] | None = None,
    active_route_ids: set[str] | None = None,
    risk_calculators: dict | None = None,
    guideline_recommendations: dict | None = None,
    guideline_routes: list[dict] | None = None,
    guideline_evidence: list[dict] | None = None,
    skip_rule_ids: set[str] | None = None,
    only_rule_ids: set[str] | None = None,
) -> list[dict]:
    catalog = load_guideline_optimizer_rules_catalog()
    conditions = conditions or _patient_conditions(patient)
    active_route_ids = active_route_ids or set()

    findings: list[dict] = []
    for rule in catalog.get("rules") or []:
        rule_id = str(rule.get("rule_id") or "")
        if skip_rule_ids and rule_id in skip_rule_ids:
            continue
        if only_rule_ids and rule_id not in only_rule_ids:
            continue
        if not _rule_matches(
            rule,
            medications=medications,
            patient=patient,
            conditions=conditions,
            active_route_ids=active_route_ids,
            risk_calculators=risk_calculators,
        ):
            continue

        recommendation_ref = _recommendation_for_rule(guideline_recommendations, rule)
        med_names = _matched_medication_names(medications, rule)
        reason = rule.get("reason") or ""
        recommendation = rule.get("recommendation") or ""
        labs = (patient or {}).get("labs") or {}
        potassium = labs.get("potassium")
        if potassium is not None and "{potassium}" in reason:
            reason = reason.replace("{potassium}", f"{float(potassium):g}")
        if potassium is not None and "{potassium}" in recommendation:
            recommendation = recommendation.replace("{potassium}", f"{float(potassium):g}")
        rag_evidence = evidence_from_rag(
            recommendation_ref.get("evidence") if recommendation_ref else None,
            source_label=(recommendation_ref or {}).get("guideline", {}).get("society"),
        )
        route_id = rule.get("route_id")
        retrieval_audit = build_retrieval_audit(
            route_id=route_id,
            route_evidence=_route_evidence(
                route_id,
                guideline_routes=guideline_routes,
                guideline_evidence=guideline_evidence,
            ),
            used_evidence=recommendation_ref.get("evidence") if recommendation_ref else None,
            index_version=index_version_label(),
        )
        finding = emit_catalog_rule_finding(
            category=(
                "guideline_gap"
                if rule.get("rule_type") == "guideline_gap"
                else "guideline_optimization"
            ),
            rule=rule,
            catalog=catalog,
            engine="guidelines",
            match_type="guideline_optimizer_rule",
            recommendation=recommendation,
            rationale=reason,
            medications=med_names,
            retrieved_evidence=rag_evidence or None,
            retrieval_audit=retrieval_audit,
            legacy_fields={
                "guideline": rule.get("guideline"),
                "rule_type": rule.get("rule_type", "guideline_optimization"),
                "route_id": rule.get("route_id"),
                "matched_condition": recommendation_ref.get("condition") if recommendation_ref else None,
                "document_id": rule.get("document_id"),
                "source": rule.get("guideline") or rule.get("source") or "Guideline optimizer catalog",
                "recommendation_ref": recommendation_ref.get("recommendation_id") if recommendation_ref else None,
                "headline": rule.get("headline"),
                **({"patient_labs": {"potassium": potassium}} if potassium is not None else {}),
            },
            extra={
                "guideline": rule.get("guideline"),
                "rule_type": rule.get("rule_type", "guideline_optimization"),
                "document_id": rule.get("document_id"),
                "route_id": rule.get("route_id"),
                "recommendation_ref": recommendation_ref.get("recommendation_id") if recommendation_ref else None,
                "headline": rule.get("headline"),
            },
        )
        findings.append(finding)

    return findings


def _patient_conditions(patient: dict | None) -> list[str]:
    patient = patient or {}
    return [item for item in (patient.get("conditions") or []) if item]
