"""Compatibility bridge — import legacy JSON catalogs into transitional StructuredCriterion payloads.

NOT the primary source-first ingestion path. See docs/phase-1-source-first-migration-plan.md.

Catalog-imported criteria are stamped ``provenanceClassification=legacy_migrated`` and must be
replaced by criteria from DailyMed, guideline, or MedlinePlus ingestion pipelines before
production promotion.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from backend.services.knowledge.provenance_policy import stamp_legacy_catalog_criterion

_REPO_ROOT = Path(__file__).resolve().parents[3]
_REFERENCE_ROOT = _REPO_ROOT / "data" / "reference"

# Proof-slice criterion ids that supersede catalog imports with the same clinical content.
PROOF_CRITERION_IDS = {
    "warfarin_nsaid_bleeding": "crit_warfarin_nsaid_bleeding",
    "ace_inhibitor_pregnancy": "crit_ace_inhibitor_pregnancy",
    "metformin_severe_renal": "crit_metformin_egfr30",
    "thiazide_anuria": "crit_thiazide_anuria",
    "hyperkalemia_raas_triple": "crit_guideline_hyperkalemia_raas_triple",
}


def _clinical_code(rxcui: str, display: str) -> dict[str, str]:
    return {"system": "rxnorm", "code": str(rxcui), "display": display}


def _codes_from_rxcuis(
    rxcuis: list[str] | None,
    keywords: list[str] | None,
) -> list[dict[str, str]]:
    codes: list[dict[str, str]] = []
    keywords = keywords or []
    for index, rxcui in enumerate(rxcuis or []):
        display = keywords[index] if index < len(keywords) else str(rxcui)
        codes.append(_clinical_code(rxcui, display))
    return codes


def _finalize_catalog_criterion(criterion: dict[str, Any]) -> dict[str, Any]:
    return stamp_legacy_catalog_criterion(criterion)


def _applicability_for_trigger(trigger_id: str, triggers: dict[str, Any]) -> dict[str, Any]:
    if trigger_id == "pregnancy":
        return {
            "kind": "all",
            "expressions": [
                {
                    "kind": "presence",
                    "factType": "demographic",
                    "code": "pregnant",
                    "expected": True,
                },
                {
                    "kind": "not",
                    "expression": {
                        "kind": "comparison",
                        "factType": "demographic",
                        "code": "age",
                        "operator": ">=",
                        "value": 55,
                    },
                },
            ],
        }
    if trigger_id == "severe_renal_impairment":
        return {
            "kind": "comparison",
            "factType": "lab",
            "code": "egfr",
            "operator": "<",
            "value": 30,
            "unit": "mL/min/1.73m2",
        }
    if trigger_id == "anuria":
        return {
            "kind": "presence",
            "factType": "diagnosis",
            "code": "anuria",
            "expected": True,
        }
    if trigger_id == "breastfeeding":
        return {
            "kind": "presence",
            "factType": "demographic",
            "code": "breastfeeding",
            "expected": True,
        }
    if trigger_id == "hyperkalemia":
        return {
            "kind": "comparison",
            "factType": "lab",
            "code": "potassium",
            "operator": ">",
            "value": 5.0,
            "unit": "mEq/L",
        }
    trigger = triggers.get(trigger_id) or {}
    return {
        "kind": "presence",
        "factType": "diagnosis",
        "expected": True,
    }


def _evidence_record(
    *,
    evidence_id: str,
    excerpt: str,
    canonical_url: str,
    source_title: str,
    section_title: str = "Clinical source",
    organization: str = "FDA",
) -> dict[str, Any]:
    return {
        "id": evidence_id,
        "sourceType": "dailymed_label",
        "sourceTitle": source_title,
        "excerpt": excerpt.strip(),
        "organization": organization,
        "sectionTitle": section_title,
        "canonicalUrl": canonical_url,
        "retrievedAt": "2026-07-20",
    }


def interaction_pair_to_criterion(
    pair: dict[str, Any],
    *,
    snapshot_id: str,
    catalog_defaults: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    pair_id = str(pair["pair_id"])
    criterion_id = PROOF_CRITERION_IDS.get(pair_id) or f"crit_ddi_{pair_id}"
    evidence_id = f"ev_ddi_{pair_id}"

    subject_codes = _codes_from_rxcuis(
        pair.get("ingredient_a_rxcuis"),
        pair.get("ingredient_a_keywords"),
    )
    partner_rxcuis = list(pair.get("ingredient_b_rxcuis") or [])
    for rxcui in pair.get("rxclass_b_member_rxcuis") or []:
        if rxcui not in partner_rxcuis:
            partner_rxcuis.append(rxcui)
    object_codes = _codes_from_rxcuis(partner_rxcuis, pair.get("ingredient_b_keywords"))

    mechanism = str(pair.get("mechanism") or "").strip()
    clinical_effect = str(pair.get("clinical_effect") or "").strip()
    source_language = ". ".join(item for item in [mechanism, clinical_effect] if item)
    if not source_language:
        source_language = str(pair.get("citation") or "Review interaction labeling.")

    defaults = catalog_defaults or {}
    reference_url = pair.get("reference_url") or defaults.get("reference_url") or ""
    citation = pair.get("citation") or defaults.get("citation") or source_language

    criterion = {
        "id": criterion_id,
        "knowledgeSnapshotId": snapshot_id,
        "subjectCodes": subject_codes,
        "objectCodes": object_codes,
        "criterionType": "drug_interaction",
        "applicability": {
            "kind": "presence",
            "factType": "medication",
            "expected": True,
        },
        "sourceAction": str(pair.get("management") or "Review interaction management in FDA labeling."),
        "sourceLanguage": source_language,
        "evidenceIds": [evidence_id],
        "lifecycleStatus": "active",
        "validationMethod": "human_pharmacist_review",
        "sourceStrength": pair.get("severity_lexicomp") or pair.get("severity") or "major",
        "catalogSource": "curated_drug_interactions.json",
        "catalogSourceId": pair_id,
    }
    evidence = _evidence_record(
        evidence_id=evidence_id,
        excerpt=str(citation),
        canonical_url=str(reference_url),
        source_title="FDA DailyMed",
        section_title="Drug Interactions",
    )
    return _finalize_catalog_criterion(criterion), evidence


def contraindication_rule_to_criterion(
    rule: dict[str, Any],
    *,
    snapshot_id: str,
    triggers: dict[str, Any],
    catalog_defaults: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    rule_id = str(rule["rule_id"])
    criterion_id = PROOF_CRITERION_IDS.get(rule_id) or f"crit_ci_{rule_id}"
    evidence_id = f"ev_ci_{rule_id}"
    trigger_id = str(rule.get("trigger_id") or "contraindication")

    subject_codes = _codes_from_rxcuis(
        rule.get("ingredient_rxcuis"),
        rule.get("ingredient_keywords"),
    )
    defaults = catalog_defaults or {}
    reference_url = rule.get("reference_url") or defaults.get("reference_url") or ""
    citation = rule.get("citation") or rule.get("recommendation") or defaults.get("citation") or ""
    source_language = str(rule.get("recommendation") or citation).strip()

    criterion = {
        "id": criterion_id,
        "knowledgeSnapshotId": snapshot_id,
        "subjectCodes": subject_codes,
        "criterionType": "contraindication",
        "matchedCondition": trigger_id,
        "triggerId": trigger_id,
        "applicability": _applicability_for_trigger(trigger_id, triggers),
        "sourceAction": source_language,
        "sourceLanguage": str(citation or source_language),
        "evidenceIds": [evidence_id],
        "lifecycleStatus": "active",
        "validationMethod": "human_pharmacist_review",
        "sourceStrength": "contraindicated" if rule.get("severity") == "high" else rule.get("severity"),
        "catalogSource": "critical_contraindication_rules.json",
        "catalogSourceId": rule_id,
    }
    evidence = _evidence_record(
        evidence_id=evidence_id,
        excerpt=str(citation or source_language),
        canonical_url=str(reference_url),
        source_title=str(rule.get("source") or "FDA DailyMed"),
        section_title="Contraindications",
        organization="FDA" if "fda" in str(rule.get("source") or "").lower() else "Clinical guidance",
    )
    return _finalize_catalog_criterion(criterion), evidence


def load_curated_interaction_catalog(path: Path | None = None) -> dict[str, Any]:
    path = path or _REFERENCE_ROOT / "interactions" / "curated_drug_interactions.json"
    return json.loads(path.read_text())


def load_contraindication_catalog(path: Path | None = None) -> dict[str, Any]:
    path = path or _REFERENCE_ROOT / "contraindications" / "critical_contraindication_rules.json"
    return json.loads(path.read_text())


def load_lactation_catalog(path: Path | None = None) -> dict[str, Any]:
    path = path or _REFERENCE_ROOT / "contraindications" / "lactation_rules.json"
    return json.loads(path.read_text())


def lactation_rule_to_criterion(
    rule: dict[str, Any],
    *,
    snapshot_id: str,
    triggers: dict[str, Any],
    catalog_defaults: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    rule_id = str(rule["rule_id"])
    criterion_id = f"crit_lactation_{rule_id}"
    evidence_id = f"ev_lactation_{rule_id}"
    trigger_id = str(rule.get("trigger_id") or "breastfeeding")

    subject_codes = _codes_from_rxcuis(
        rule.get("ingredient_rxcuis"),
        rule.get("ingredient_keywords"),
    )
    defaults = catalog_defaults or {}
    reference_url = rule.get("reference_url") or defaults.get("reference_url") or ""
    citation = rule.get("recommendation") or defaults.get("citation") or ""
    source_language = str(citation).strip()

    criterion: dict[str, Any] = {
        "id": criterion_id,
        "knowledgeSnapshotId": snapshot_id,
        "subjectCodes": subject_codes,
        "criterionType": "lactation_contraindication",
        "matchedCondition": trigger_id,
        "triggerId": trigger_id,
        "catalogMatchRule": dict(rule),
        "applicability": _applicability_for_trigger(trigger_id, triggers),
        "sourceAction": source_language,
        "sourceLanguage": source_language,
        "evidenceIds": [evidence_id],
        "lifecycleStatus": "active",
        "validationMethod": "human_pharmacist_review",
        "sourceStrength": "contraindicated" if rule.get("severity") == "high" else rule.get("severity"),
        "catalogSource": "lactation_rules.json",
        "catalogSourceId": rule_id,
    }
    evidence = _evidence_record(
        evidence_id=evidence_id,
        excerpt=str(citation),
        canonical_url=str(reference_url),
        source_title=str(rule.get("source") or defaults.get("source") or "LactMed"),
        section_title="Lactation",
        organization="LactMed" if "lact" in str(defaults.get("source") or "").lower() else "Clinical guidance",
    )
    return _finalize_catalog_criterion(criterion), evidence


def import_lactation_criteria(
    *,
    snapshot_id: str,
    skip_rule_ids: set[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    catalog = load_lactation_catalog()
    skip = skip_rule_ids or set()
    triggers = catalog.get("triggers") or {}
    criteria: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    for rule in catalog.get("rules") or []:
        rule_id = rule.get("rule_id")
        if not rule_id or rule_id in skip:
            continue
        criterion, ev = lactation_rule_to_criterion(
            rule,
            snapshot_id=snapshot_id,
            triggers=triggers,
            catalog_defaults=catalog.get("evidence_defaults"),
        )
        criteria.append(criterion)
        evidence.append(ev)
    return criteria, evidence


def load_clinical_dose_override_catalog(path: Path | None = None) -> dict[str, Any]:
    path = path or _REFERENCE_ROOT / "catalogs" / "clinical_dose_overrides.json"
    return json.loads(path.read_text())


def _source_strength_from_dose_override(rule: dict[str, Any]) -> str:
    severity = str(rule.get("severity") or "moderate").lower()
    if severity == "high":
        return "major"
    if severity == "low":
        return "minor"
    return "moderate"


def dose_override_rule_to_criterion(
    rule: dict[str, Any],
    *,
    snapshot_id: str,
    catalog_defaults: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    rule_id = str(rule["rule_id"])
    criterion_id = f"crit_dose_override_{rule_id}"
    evidence_id = f"ev_dose_override_{rule_id}"
    defaults = catalog_defaults or {}
    reference_url = rule.get("reference_url") or defaults.get("reference_url") or ""
    citation = rule.get("citation") or rule.get("how_to_adjust") or defaults.get("citation") or ""
    source_language = str(rule.get("how_to_adjust") or citation).strip()

    criterion: dict[str, Any] = {
        "id": criterion_id,
        "knowledgeSnapshotId": snapshot_id,
        "subjectCodes": _codes_from_rxcuis(
            rule.get("ingredient_rxcuis"),
            rule.get("ingredient_keywords"),
        ),
        "criterionType": "dose_override",
        "matchedCondition": rule_id,
        "doseOverrideFamily": rule.get("family"),
        "legacyRuleGates": dict(rule),
        "applicability": {"kind": "all", "expressions": []},
        "sourceAction": source_language or "Review dose against FDA labeling and patient factors.",
        "sourceLanguage": str(citation or source_language),
        "evidenceIds": [evidence_id],
        "lifecycleStatus": "active",
        "validationMethod": "human_pharmacist_review",
        "sourceStrength": _source_strength_from_dose_override(rule),
        "catalogSource": "clinical_dose_overrides.json",
        "catalogSourceId": rule_id,
    }
    if rule.get("action"):
        criterion["clinicalAction"] = rule["action"]

    evidence = _evidence_record(
        evidence_id=evidence_id,
        excerpt=str(citation or source_language),
        canonical_url=str(reference_url),
        source_title=str(rule.get("guideline") or defaults.get("source") or "FDA DailyMed"),
        section_title=str(rule.get("label_section") or "Dosage").replace("_", " ").title(),
        organization="FDA",
    )
    return _finalize_catalog_criterion(criterion), evidence


def import_dose_override_criteria(
    *,
    snapshot_id: str,
    skip_rule_ids: set[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    catalog = load_clinical_dose_override_catalog()
    skip = skip_rule_ids or set()
    criteria: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    for rule in catalog.get("rules") or []:
        rule_id = rule.get("rule_id")
        if not rule_id or rule_id in skip:
            continue
        criterion, ev = dose_override_rule_to_criterion(
            rule,
            snapshot_id=snapshot_id,
            catalog_defaults=catalog.get("evidence_defaults"),
        )
        criteria.append(criterion)
        evidence.append(ev)
    return criteria, evidence


def load_guideline_optimizer_catalog(path: Path | None = None) -> dict[str, Any]:
    path = path or _REFERENCE_ROOT / "guideline_routes" / "guideline_optimizer_rules.json"
    return json.loads(path.read_text())


def _source_strength_from_guideline(rule: dict[str, Any]) -> str:
    severity = str(rule.get("severity") or "moderate").lower()
    if severity == "high":
        return "major"
    if severity == "low":
        return "minor"
    return "moderate"


def _applicability_from_guideline_rule(rule: dict[str, Any]) -> dict[str, Any]:
    expressions: list[dict[str, Any]] = []
    labs = rule.get("requires_labs") or {}
    if labs.get("potassium_gte") is not None:
        expressions.append({
            "kind": "comparison",
            "factType": "lab",
            "code": "potassium",
            "operator": ">=",
            "value": float(labs["potassium_gte"]),
            "unit": "mmol/L",
        })
    vitals = rule.get("requires_vitals") or {}
    if vitals.get("systolic_bp_gte") is not None:
        expressions.append({
            "kind": "comparison",
            "factType": "vital",
            "code": "systolic_bp",
            "operator": ">=",
            "value": float(vitals["systolic_bp_gte"]),
            "unit": "mmHg",
        })
    if not expressions:
        return {"kind": "all", "expressions": []}
    if len(expressions) == 1:
        return expressions[0]
    return {"kind": "all", "expressions": expressions}


def guideline_rule_to_criterion(
    rule: dict[str, Any],
    *,
    snapshot_id: str,
    catalog_defaults: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    rule_id = str(rule["rule_id"])
    criterion_id = PROOF_CRITERION_IDS.get(rule_id) or f"crit_guideline_{rule_id}"
    evidence_id = f"ev_guideline_{rule_id}"
    defaults = catalog_defaults or {}
    reference_url = rule.get("reference_url") or defaults.get("reference_url") or ""
    citation = rule.get("reason") or rule.get("recommendation") or defaults.get("citation") or ""
    source_language = str(rule.get("reason") or citation).strip()
    rule_type = str(rule.get("rule_type") or "guideline_optimization")

    criterion: dict[str, Any] = {
        "id": criterion_id,
        "knowledgeSnapshotId": snapshot_id,
        "subjectCodes": [],
        "criterionType": "guideline_gap" if rule_type == "guideline_gap" else "guideline_optimization",
        "routeId": rule.get("route_id"),
        "matchedCondition": rule_id,
        "applicability": _applicability_from_guideline_rule(rule),
        "sourceAction": str(rule.get("recommendation") or "Review guideline-directed therapy."),
        "sourceLanguage": source_language,
        "evidenceIds": [evidence_id],
        "lifecycleStatus": "active",
        "validationMethod": "human_pharmacist_review",
        "sourceStrength": _source_strength_from_guideline(rule),
        "catalogSource": "guideline_optimizer_rules.json",
        "catalogSourceId": rule_id,
    }
    if rule.get("headline"):
        criterion["headline"] = rule["headline"]
    if rule.get("requires_all_rxclass_groups"):
        criterion["requiresAllRxclassGroups"] = rule["requires_all_rxclass_groups"]
    if rule.get("absent_rxclass_keywords"):
        criterion["absentRxclassKeywords"] = rule["absent_rxclass_keywords"]
    if rule.get("absent_ingredients"):
        criterion["absentIngredients"] = rule["absent_ingredients"]
    if rule.get("requires_condition_keywords"):
        criterion["requiresConditionKeywords"] = rule["requires_condition_keywords"]
    if rule.get("requires_labs"):
        criterion["requiresLabs"] = rule["requires_labs"]
    if rule.get("requires_vitals"):
        criterion["requiresVitals"] = rule["requires_vitals"]
    if rule.get("requires_calculator"):
        criterion["requiresCalculator"] = rule["requires_calculator"]
    if rule.get("requires_multiple_antiplatelet"):
        criterion["requiresMultipleAntiplatelet"] = True
    if rule.get("max_antihypertensive_agents") is not None:
        criterion["maxAntihypertensiveAgents"] = rule["max_antihypertensive_agents"]

    evidence = {
        "id": evidence_id,
        "sourceType": "guideline_rag",
        "sourceTitle": str(rule.get("guideline") or defaults.get("source") or "Clinical guideline"),
        "excerpt": str(citation),
        "organization": str(rule.get("guideline") or "Society clinical practice guidelines").split()[0],
        "sectionTitle": str(rule.get("topic_id") or "Guideline recommendation").replace("_", " ").title(),
        "canonicalUrl": str(reference_url),
        "retrievedAt": defaults.get("last_reviewed") or "2026-07-20",
    }
    return _finalize_catalog_criterion(criterion), evidence


def import_guideline_optimizer_criteria(
    *,
    snapshot_id: str,
    skip_rule_ids: set[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    catalog = load_guideline_optimizer_catalog()
    skip = skip_rule_ids or set()
    criteria: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    for rule in catalog.get("rules") or []:
        rule_id = rule.get("rule_id")
        if not rule_id or rule_id in skip:
            continue
        criterion, ev = guideline_rule_to_criterion(
            rule,
            snapshot_id=snapshot_id,
            catalog_defaults=catalog.get("evidence_defaults"),
        )
        criteria.append(criterion)
        evidence.append(ev)
    return criteria, evidence


def import_interaction_criteria(
    *,
    snapshot_id: str,
    skip_pair_ids: set[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    catalog = load_curated_interaction_catalog()
    skip = skip_pair_ids or set()
    criteria: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    for pair in catalog.get("pairs") or []:
        pair_id = pair.get("pair_id")
        if not pair_id or pair_id in skip:
            continue
        criterion, ev = interaction_pair_to_criterion(
            pair,
            snapshot_id=snapshot_id,
            catalog_defaults=catalog.get("evidence_defaults"),
        )
        criteria.append(criterion)
        evidence.append(ev)
    return criteria, evidence


def import_contraindication_criteria(
    *,
    snapshot_id: str,
    skip_rule_ids: set[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    catalog = load_contraindication_catalog()
    skip = skip_rule_ids or set()
    triggers = catalog.get("triggers") or {}
    criteria: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    for rule in catalog.get("rules") or []:
        rule_id = rule.get("rule_id")
        if not rule_id or rule_id in skip:
            continue
        criterion, ev = contraindication_rule_to_criterion(
            rule,
            snapshot_id=snapshot_id,
            triggers=triggers,
            catalog_defaults=catalog.get("evidence_defaults"),
        )
        criteria.append(criterion)
        evidence.append(ev)
    return criteria, evidence


def load_deprescribing_catalog(path: Path | None = None) -> dict[str, Any]:
    path = path or _REFERENCE_ROOT / "deprescribing" / "deprescribing_rules.json"
    return json.loads(path.read_text())


def load_geriatric_safety_catalog(path: Path | None = None) -> dict[str, Any]:
    path = path or _REFERENCE_ROOT / "geriatric" / "geriatric_safety_rules.json"
    return json.loads(path.read_text())


def _applicability_from_catalog_rule(rule: dict[str, Any]) -> dict[str, Any]:
    min_age = rule.get("requires_age_gte")
    if min_age is not None:
        return {
            "kind": "comparison",
            "factType": "demographic",
            "code": "age",
            "operator": ">=",
            "value": int(min_age),
        }
    return {"kind": "all", "expressions": []}


def catalog_clinical_rule_to_criterion(
    rule: dict[str, Any],
    *,
    snapshot_id: str,
    criterion_type: str,
    catalog_source: str,
    evidence_id_prefix: str,
    catalog_defaults: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    rule_id = str(rule["rule_id"])
    criterion_id = f"crit_{evidence_id_prefix}_{rule_id}"
    evidence_id = f"ev_{evidence_id_prefix}_{rule_id}"
    defaults = catalog_defaults or {}
    reference_url = rule.get("reference_url") or defaults.get("reference_url") or ""
    citation = rule.get("reason") or rule.get("recommendation") or defaults.get("citation") or ""
    source_language = str(rule.get("reason") or citation).strip()

    criterion: dict[str, Any] = {
        "id": criterion_id,
        "knowledgeSnapshotId": snapshot_id,
        "subjectCodes": _codes_from_rxcuis(
            rule.get("ingredient_rxcuis"),
            rule.get("ingredient_keywords"),
        ),
        "criterionType": criterion_type,
        "matchedCondition": rule_id,
        "legacyRuleGates": dict(rule),
        "applicability": _applicability_from_catalog_rule(rule),
        "sourceAction": str(rule.get("recommendation") or "Review medication appropriateness."),
        "sourceLanguage": source_language,
        "evidenceIds": [evidence_id],
        "lifecycleStatus": "active",
        "validationMethod": "human_pharmacist_review",
        "sourceStrength": _source_strength_from_guideline(rule),
        "catalogSource": catalog_source,
        "catalogSourceId": rule_id,
    }
    if rule.get("action"):
        criterion["clinicalAction"] = rule["action"]
    if rule.get("criterion"):
        criterion["geriatricCriterion"] = rule["criterion"]

    evidence = {
        "id": evidence_id,
        "sourceType": "guideline_rag",
        "sourceTitle": str(rule.get("source") or defaults.get("source") or "Clinical guideline"),
        "excerpt": str(citation),
        "organization": str(rule.get("source") or "Clinical guidance"),
        "sectionTitle": str(rule.get("action") or criterion_type).replace("_", " ").title(),
        "canonicalUrl": str(reference_url),
        "retrievedAt": defaults.get("last_reviewed") or "2026-07-20",
    }
    return _finalize_catalog_criterion(criterion), evidence


def import_deprescribing_criteria(
    *,
    snapshot_id: str,
    skip_rule_ids: set[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    catalog = load_deprescribing_catalog()
    skip = skip_rule_ids or set()
    criteria: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    for rule in catalog.get("rules") or []:
        rule_id = rule.get("rule_id")
        if not rule_id or rule_id in skip:
            continue
        criterion, ev = catalog_clinical_rule_to_criterion(
            rule,
            snapshot_id=snapshot_id,
            criterion_type="deprescribing",
            catalog_source="deprescribing_rules.json",
            evidence_id_prefix="deprescribing",
            catalog_defaults=catalog.get("evidence_defaults"),
        )
        criteria.append(criterion)
        evidence.append(ev)
    return criteria, evidence


def import_geriatric_safety_criteria(
    *,
    snapshot_id: str,
    skip_rule_ids: set[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    catalog = load_geriatric_safety_catalog()
    skip = skip_rule_ids or set()
    criteria: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    for rule in catalog.get("rules") or []:
        rule_id = rule.get("rule_id")
        if not rule_id or rule_id in skip:
            continue
        criterion, ev = catalog_clinical_rule_to_criterion(
            rule,
            snapshot_id=snapshot_id,
            criterion_type="geriatric_safety",
            catalog_source="geriatric_safety_rules.json",
            evidence_id_prefix="geriatric",
            catalog_defaults=catalog.get("evidence_defaults"),
        )
        criteria.append(criterion)
        evidence.append(ev)
    return criteria, evidence
