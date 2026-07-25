"""Regimen and route gates for governed guideline criteria."""

from __future__ import annotations

from typing import Any

from backend.services.evidence.condition_router import resolve_active_routes
from backend.services.knowledge.medication_concept_matcher import (
    regimen_has_qualifying_medication_concepts,
)
from backend.services.normalization.matcher import (
    find_meds_by_rxclass,
    regimen_has_all_rxclass_groups,
    regimen_has_rxclass,
    regimen_ingredients,
)
from backend.services.clinical.allergy_detection import _normalize


def _conditions_blob(conditions: list[str]) -> str:
    return " ".join(_normalize(item) for item in conditions if item)


def _count_antiplatelet_agents(medications: list[dict]) -> int:
    keywords = ["antiplatelet", "platelet aggregation inhibitor"]
    names: set[str] = set()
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
    names: set[str] = set()
    for med in find_meds_by_rxclass(medications, keywords):
        ingredient = med.get("generic_name") or med.get("raw_name")
        if ingredient:
            names.add(_normalize(ingredient))
    return len(names)


def _labs_match(requirements: dict[str, Any], patient: dict | None) -> bool:
    if not requirements:
        return True
    labs = (patient or {}).get("labs") or {}
    potassium_gte = requirements.get("potassium_gte")
    if potassium_gte is not None:
        potassium = labs.get("potassium")
        if potassium is None or float(potassium) < float(potassium_gte):
            return False
    return True


def _vitals_match(requirements: dict[str, Any], patient: dict | None) -> bool:
    if not requirements:
        return True
    vitals = (patient or {}).get("vitals") or {}
    systolic_gte = requirements.get("systolic_bp_gte")
    if systolic_gte is not None:
        systolic = vitals.get("systolic_bp")
        if systolic is None or float(systolic) < float(systolic_gte):
            return False
    return True


def _condition_keywords_match(keywords: list[str], conditions: list[str]) -> bool:
    if not keywords:
        return True
    blob = _conditions_blob(conditions)
    return any(keyword in blob for keyword in keywords if keyword)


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


def _calculator_gates_match(
    requirements: dict[str, Any],
    risk_calculators: dict | None,
    patient: dict | None,
) -> bool:
    if not requirements:
        return True
    patient = patient or {}
    labs = patient.get("labs") or {}

    cha2ds2_gte = requirements.get("cha2ds2_vasc_gte")
    if cha2ds2_gte is not None:
        score = _calculator_value(risk_calculators, "cha2ds2_vasc")
        if score is None or score < cha2ds2_gte:
            return False

    has_bled_gte = requirements.get("has_bled_gte")
    if has_bled_gte is not None:
        score = _calculator_value(risk_calculators, "has_bled")
        if score is None or score < has_bled_gte:
            return False

    egfr_lt = requirements.get("egfr_lt")
    if egfr_lt is not None:
        egfr = labs.get("egfr") or _calculator_value(risk_calculators, "egfr")
        if egfr is None or float(egfr) >= float(egfr_lt):
            return False

    return True


def active_route_ids_for_patient(
    patient: dict | None,
    conditions: list[str] | None = None,
) -> set[str]:
    patient = patient or {}
    conditions = conditions or patient.get("conditions") or []
    return {route["route_id"] for route in resolve_active_routes(conditions, patient)}


def matched_medications_for_criterion(
    raw: dict[str, Any],
    medications: list[dict],
) -> list[str]:
    names: set[str] = set()
    for group in raw.get("requiresAllRxclassGroups") or []:
        keywords = [str(item) for item in group if item]
        for med in find_meds_by_rxclass(medications, keywords):
            name = med.get("generic_name") or med.get("raw_name")
            if name:
                names.add(str(name))
    return sorted(names)[:5]


def catalog_trigger_rule_match(
    raw: dict[str, Any],
    medications: list[dict],
) -> tuple[bool, list[str]]:
    """Match trigger-catalog rules (lactation, etc.) via curated ingredient/class logic."""
    rule = raw.get("catalogMatchRule")
    if not rule:
        return True, []
    from backend.services.clinical.contraindication_detection import _med_matches_curated_rule

    names: list[str] = []
    for med in medications or []:
        if med.get("status") not in {None, "found"}:
            continue
        if _med_matches_curated_rule(med, rule):
            name = med.get("generic_name") or med.get("raw_name")
            if name:
                names.append(str(name))
    return bool(names), names


def legacy_catalog_rule_match(
    raw: dict[str, Any],
    *,
    patient: dict | None,
    medications: list[dict],
    risk_calculators: dict | None = None,
    dose_override_report: dict | None = None,
) -> tuple[bool, list[str]]:
    """Delegate complex catalog rules to legacy deprescribing/geriatric matchers."""
    legacy = raw.get("legacyRuleGates")
    if not legacy:
        return True, []
    patient = patient or {}
    criterion_type = raw.get("criterionType")
    if criterion_type == "dose_override":
        from backend.services.dosing.override_engine import (
            evaluate_guideline_overrides,
            match_dose_override_rule,
        )

        report = dose_override_report
        if report is None:
            report = evaluate_guideline_overrides(
                medications,
                patient,
                skip_rules_ensure=True,
            )
        return match_dose_override_rule(legacy, override_report=report)
    if criterion_type == "deprescribing":
        from backend.services.clinical.regimen_rule_evaluators import match_regimen_catalog_rule

        return match_regimen_catalog_rule(
            legacy,
            medications,
            patient,
            risk_calculators=risk_calculators,
        )
    if criterion_type == "geriatric_safety":
        from backend.services.clinical.geriatric_detection import geriatric_rule_matches

        return geriatric_rule_matches(
            legacy,
            medications,
            patient,
            risk_calculators=risk_calculators,
        )
    return True, []


def _gap_derivation_match(raw: dict[str, Any], medications: list[dict]) -> bool:
    """Evaluator derivation: qualifying patient without governed qualifying therapy."""
    derivation = raw.get("evaluatorDerivation") or {}
    gap_condition = derivation.get("gapCondition") or {}
    concepts = gap_condition.get("absentQualifyingMedicationConcepts") or []
    if not concepts:
        return True
    return not regimen_has_qualifying_medication_concepts(medications, concepts)


def _pair_derivation_match(raw: dict[str, Any], medications: list[dict]) -> bool:
    """Evaluator derivation: concurrent exposure across governed medication concept groups."""
    from backend.services.knowledge.medication_pair_matcher import pair_concurrent_exposure_match

    derivation = raw.get("evaluatorDerivation") or {}
    if derivation.get("derivationKind") != "concurrent_exposure_requires_review":
        return True
    pair_condition = derivation.get("pairCondition") or {}
    matched, _subject, _object = pair_concurrent_exposure_match(
        medications=medications,
        subject_concepts=pair_condition.get("subjectMedicationConcepts") or [],
        object_concepts=pair_condition.get("objectMedicationConcepts") or [],
    )
    return matched


def criterion_regimen_gates_match(
    raw: dict[str, Any],
    *,
    patient: dict | None,
    medications: list[dict],
    conditions: list[str] | None = None,
    active_route_ids: set[str] | None = None,
    risk_calculators: dict | None = None,
) -> bool:
    """Evaluate route, condition, lab, vital, calculator, and regimen gates on a criterion record."""
    legacy_ok, _ = legacy_catalog_rule_match(
        raw,
        patient=patient,
        medications=medications,
        risk_calculators=risk_calculators,
    )
    if raw.get("legacyRuleGates"):
        return legacy_ok

    patient = patient or {}
    conditions = conditions or patient.get("conditions") or []
    active_route_ids = active_route_ids or active_route_ids_for_patient(patient, conditions)

    route_id = raw.get("routeId")
    if route_id and route_id not in active_route_ids:
        return False

    if not _condition_keywords_match(raw.get("requiresConditionKeywords") or [], conditions):
        return False

    if raw.get("evaluatorDerivation"):
        if derivation_kind := (raw.get("evaluatorDerivation") or {}).get("derivationKind"):
            if derivation_kind == "recommended_therapy_absent":
                if not _gap_derivation_match(raw, medications):
                    return False
            elif derivation_kind == "concurrent_exposure_requires_review":
                if not _pair_derivation_match(raw, medications):
                    return False
    else:
        if not _calculator_gates_match(raw.get("requiresCalculator") or {}, risk_calculators, patient):
            return False
        absent_rxclass = raw.get("absentRxclassKeywords") or []
        if absent_rxclass and regimen_has_rxclass(medications, absent_rxclass):
            return False

    if not _labs_match(raw.get("requiresLabs") or {}, patient):
        return False
    if not _vitals_match(raw.get("requiresVitals") or {}, patient):
        return False

    groups = raw.get("requiresAllRxclassGroups") or []
    if groups and not regimen_has_all_rxclass_groups(medications, groups):
        return False

    if raw.get("requiresMultipleAntiplatelet") and _count_antiplatelet_agents(medications) < 2:
        return False

    max_agents = raw.get("maxAntihypertensiveAgents")
    if max_agents is not None and _count_antihypertensive_agents(medications) > int(max_agents):
        return False

    if not raw.get("evaluatorDerivation"):
        absent_rxclass = raw.get("absentRxclassKeywords") or []
        if absent_rxclass and regimen_has_rxclass(medications, absent_rxclass):
            return False

    absent_ingredients = raw.get("absentIngredients") or []
    if absent_ingredients:
        present = regimen_ingredients(medications)
        if any(item in present for item in absent_ingredients):
            return False

    return True
