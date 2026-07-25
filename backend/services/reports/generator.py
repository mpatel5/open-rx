"""
OpenRx Module: Clinical Report Generator

Orchestrates deterministic safety layers after RxNorm normalization.

HARDCODED
----------
• Report assembly order and public-view shaping (finding_refs + findings_catalog)

DYNAMIC
-------
• DailyMed / openFDA evidence, safety engines, Cost Plus, pill burden, optimization score
"""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor, as_completed

from backend.services.evidence.dailymed import fetch_label_sections, search_dailymed
from backend.services.optimization.formulary import build_formulary_report
from backend.services.evidence.openfda import summarize_reaction_frequency
from backend.services.intelligence.families.allergies import EMPTY_ALLERGY_REPORT
from backend.services.intelligence.families.duplicate_therapy import EMPTY_DUPLICATE_THERAPY_REPORT
from backend.services.intelligence.families.contraindications import EMPTY_CONTRAINDICATION_REPORT
from backend.services.intelligence.families.interactions import EMPTY_INTERACTION_REPORT
from backend.services.intelligence.families.hepatic_dosing import (
    EMPTY_HEPATIC_DOSE_REPORT,
    EMPTY_HEPATIC_OVERRIDE_REPORT,
)
from backend.services.intelligence.families.lactation_guidance import EMPTY_LACTATION_REPORT
from backend.services.intelligence.families.pregnancy_dosing import EMPTY_PREGNANCY_DOSE_REPORT
from backend.services.intelligence.families.renal_dosing import EMPTY_RENAL_DOSE_REPORT
from backend.services.clinical.lactation_detection import detect_lactation_guidance
from backend.services.safety.pregnancy_dosing import check_pregnancy_dosing
from backend.services.optimization.deprescribing import build_deprescribing_report
from backend.services.safety.geriatric_safety import build_geriatric_safety_report
from backend.services.optimization.alternatives import suggest_combination_pills
from backend.services.optimization.guidelines import check_guideline_adherence
from backend.services.optimization.guideline_optimizer import build_optimization_report
from backend.services.optimization.pill_burden import score_pill_burden
from backend.services.reports.public_view import (
    public_clinical_entry,
    public_dose_adjustment_report,
    public_guideline_report,
    public_lactation_report,
    public_pregnancy_report,
)
from backend.services.intelligence.context import ClinicalIntelligenceContext
from backend.services.intelligence.legacy_adapter import LegacyClinicalBundle
from backend.services.intelligence.pipeline import ClinicalIntelligencePipeline
from backend.services.knowledge.legacy_gate import legacy_clinical_enabled
from backend.services.knowledge.report_sanitizer import apply_governed_clinical_policy
from backend.services.policy.engine import PolicyEngine
from backend.services.reports.optimization_safety import (
    deprescribing_finding_count,
    geriatric_safety_finding_count,
    guideline_optimizer_finding_count,
    public_deprescribing_report,
    public_geriatric_safety_report,
)
from backend.services.reports.finding_catalog import (
    build_findings_catalog_from_findings,
    build_ref_based_medication_report,
    build_ref_based_safety_issue_report,
    public_contraindication_report,
    slim_dose_adjustment_with_refs,
    slim_interaction_report,
    validate_findings_catalog,
)
from backend.services.reports.issue_registry import annotate_reports_with_issue_ids
from backend.services.reports.safety_issues import (
    build_medication_safety_report,
    build_safety_issue_report,
)
from backend.services.reports.executive_summary import build_executive_summary
from backend.services.reports.medication_plan import build_medication_optimization_plan
from backend.services.reports.cost_optimization import build_cost_optimization_report
from backend.services.reports.deprescribing_detail import build_deprescribing_detail_report
from backend.services.reports.expected_clinical_outcomes import build_expected_clinical_outcomes
from backend.services.reports.action_dashboard import build_action_dashboard
from backend.services.reports.clinical_payload import build_clinical_payload
from backend.services.reports.recommendation_engine import build_recommendation_registry
from backend.services.reports.registry_enrichment import (
    enrich_medication_sections,
    enrich_recommendation_registry,
)
from backend.services.reports.shared_decision_making import build_shared_decision_making_report
from backend.services.reports.monitoring_care_plan import build_monitoring_care_plan
from backend.services.reports.patient_report import build_patient_report
from backend.services.reports.preventive_care import build_preventive_care_report
from backend.services.optimization.optimized_regimen import build_recommended_regimen
from backend.services.optimization.score_simulator import (
    build_optimization_projection,
    build_score_simulations,
)
from backend.services.reports.optimization_impact_dashboard import build_optimization_impact_dashboard
from backend.services.reports.optimization_pathways import build_optimization_pathways_preview
from backend.services.reports.validation_benchmark import build_validation_benchmark_spec
from backend.services.reports.hepatic_dosing import hepatic_dose_count
from backend.services.reports.reproductive_safety import (
    lactation_safety_count,
    pregnancy_safety_count,
)
from backend.services.dosing.patient_labs import assess_lab_gaps, enrich_patient_labs
from backend.services.normalization.rxnorm import _clean_lookup_name
from backend.services.dosing import build_dose_adjustment_report
from backend.services.dosing.calculators import (
    calculate_ascvd_risk,
    enrich_patient_renal_labs,
    run_risk_calculators,
)
from backend.services.evidence.condition_router import resolve_active_routes
from backend.pipeline.cache import prefetch_openfda_label_sections, store_label_sections
from backend.pipeline.cache_warm import warm_regimen_evidence


STATUS_SUCCESS = "success"
STATUS_NOT_FOUND = "not_found"
STATUS_ERROR = "error"


def _fetch_drug_evidence(drug_name: str) -> tuple[dict, dict, dict]:
    dailymed_result = search_dailymed(drug_name)
    label_sections: dict = {}
    primary = dailymed_result.get("primary_match") or {}
    setid = primary.get("setid")
    if setid:
        label_sections = fetch_label_sections(setid)
        if label_sections.get("_reference_url") is None and setid:
            label_sections["_reference_url"] = (
                f"https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid={setid}"
            )
        store_label_sections(setid, label_sections)
        store_label_sections(drug_name, label_sections)
    adverse_events = summarize_reaction_frequency(drug_name)
    return dailymed_result, adverse_events, label_sections


def _evidence_cache_for_medications(
    medications: list[dict],
) -> dict[str, tuple[dict, dict, dict]]:
    unique_names: list[str] = []
    seen: set[str] = set()
    for med in medications:
        name = (med.get("generic_name") or med.get("raw_name") or "").strip()
        key = name.lower()
        if not key or key in seen:
            continue
        seen.add(key)
        unique_names.append(name)

    cache: dict[str, tuple[dict, dict, dict]] = {}
    if not unique_names:
        return cache

    workers = min(8, len(unique_names))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(_fetch_drug_evidence, name): name.lower() for name in unique_names}
        for future in as_completed(futures):
            key = futures[future]
            try:
                cache[key] = future.result()
            except Exception as exc:
                cache[key] = (
                    {"error": str(exc), "primary_match": None, "alternative_matches": []},
                    {},
                    {},
                )
    return cache


def _unique_ingredients(medications: list[dict]) -> list[str]:
    seen: set[str] = set()
    for med in medications:
        if med.get("status") != "found":
            continue
        for item in med.get("related", {}).get("IN", []):
            if item:
                seen.add(_clean_lookup_name(item).strip().lower())
        fallback = (med.get("generic_name") or med.get("raw_name") or "").strip()
        if fallback:
            seen.add(_clean_lookup_name(fallback).strip().lower())
    return sorted(token for token in seen if token)


def _run_regimen_safety_checks(
    medications: list[dict],
    patient: dict,
    *,
    dailymed_cache: dict,
    label_sections_cache: dict,
) -> dict[str, dict]:
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {}
        return {key: future.result() for key, future in futures.items()}


def _run_secondary_clinical_checks(
    medications: list[dict],
    patient: dict,
    *,
    dailymed_cache: dict,
    label_sections_cache: dict,
    patient_for_calculators: dict,
    ascvd_result: dict,
    risk_calculators: dict,
) -> dict[str, dict]:
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {
            "lactation_report": executor.submit(
                detect_lactation_guidance,
                medications,
                patient,
                dailymed_cache=dailymed_cache,
                label_sections_cache=label_sections_cache,
            ),
            "pregnancy_dose_report": executor.submit(check_pregnancy_dosing, medications, patient),
            "dose_adjustment_report": executor.submit(
                build_dose_adjustment_report,
                medications,
                patient_for_calculators,
                ascvd_result=ascvd_result,
            ),
            "deprescribing_report": executor.submit(
                build_deprescribing_report,
                medications,
                patient_for_calculators,
                risk_calculators=risk_calculators,
            ),
        }
        return {key: future.result() for key, future in futures.items()}


def build_clinical_report(
    normalized_result: dict,
    patient: dict | None = None,
    cost_report: dict | None = None,
    prior_recommendation_registry: dict | None = None,
    visit_date: str | None = None,
):
    patient = enrich_patient_labs(patient or {})
    medications = normalized_result.get("medications", [])

    if not os.environ.get("OPENRX_SKIP_PIPELINE_WARM"):
        warm_regimen_evidence(medications, patient, skip_cached=True)

    # Prefetch DailyMed + openFDA once (parallel) — shared by allergy + per-med report
    evidence_cache = _evidence_cache_for_medications(medications)
    dailymed_cache = {key: triple[0] for key, triple in evidence_cache.items()}
    label_sections_cache = {key: triple[2] for key, triple in evidence_cache.items() if triple[2]}

    prefetch_openfda_label_sections(_unique_ingredients(medications))

    # ── Regimen-level safety checks (parallel after shared evidence prefetch) ─
    if legacy_clinical_enabled():
        safety_reports = _run_regimen_safety_checks(
            medications,
            patient,
            dailymed_cache=dailymed_cache,
            label_sections_cache=label_sections_cache,
        )
    else:
        safety_reports = {}
    interaction_report = dict(EMPTY_INTERACTION_REPORT)
    contraindication_report = dict(EMPTY_CONTRAINDICATION_REPORT)
    allergy_report = dict(EMPTY_ALLERGY_REPORT)
    duplicate_therapy_report = dict(EMPTY_DUPLICATE_THERAPY_REPORT)

    patient_for_calculators = enrich_patient_renal_labs(dict(patient))
    ascvd_result = calculate_ascvd_risk(patient_for_calculators, medications)
    risk_calculators = run_risk_calculators(
        patient_for_calculators,
        medications,
        ascvd_result=ascvd_result,
    )
    conditions = patient.get("conditions") or []
    active_routes = resolve_active_routes(conditions, patient_for_calculators)

    if legacy_clinical_enabled():
        secondary_reports = _run_secondary_clinical_checks(
            medications,
            patient,
            dailymed_cache=dailymed_cache,
            label_sections_cache=label_sections_cache,
            patient_for_calculators=patient_for_calculators,
            ascvd_result=ascvd_result,
            risk_calculators=risk_calculators,
        )
    else:
        secondary_reports = {
            "lactation_report": {"findings": []},
            "pregnancy_dose_report": {"findings": []},
            "dose_adjustment_report": {"renal": {"adjustments": []}, "hepatic_override": {"adjustments": []}},
            "deprescribing_report": {"findings": []},
        }
    lactation_report = secondary_reports["lactation_report"]
    pregnancy_dose_report = secondary_reports["pregnancy_dose_report"]
    dose_adjustment_report = secondary_reports["dose_adjustment_report"]
    lactation_report = dict(EMPTY_LACTATION_REPORT)
    dose_adjustment_report = {
        **dose_adjustment_report,
        "renal": dict(EMPTY_RENAL_DOSE_REPORT),
        "hepatic": dict(EMPTY_HEPATIC_DOSE_REPORT),
        "hepatic_override": dict(EMPTY_HEPATIC_OVERRIDE_REPORT),
        "pregnancy_dose": dict(EMPTY_PREGNANCY_DOSE_REPORT),
    }
    deprescribing_report = secondary_reports["deprescribing_report"]

    if legacy_clinical_enabled():
        guideline_raw = check_guideline_adherence(
            medications,
            patient_for_calculators,
            deprescribing_findings=deprescribing_report.get("findings"),
            risk_calculators=risk_calculators,
            ascvd_result=ascvd_result,
            dose_adjustment_report=dose_adjustment_report,
            active_routes=active_routes,
        )
        guideline_raw.pop("dose_adjustment_report", None)
        geriatric_safety_report = build_geriatric_safety_report(
            medications,
            patient_for_calculators,
            dose_adjustment_report=dose_adjustment_report,
            risk_calculators=risk_calculators,
        )
    else:
        guideline_raw = {"findings": []}
        geriatric_safety_report = {"findings": []}
    formulary_report = build_formulary_report(medications, patient.get("insurance"))
    combination_report = suggest_combination_pills(medications)
    pill_burden_report = score_pill_burden(
        medications,
        combination_report,
        duplicate_therapy_report=duplicate_therapy_report,
        deprescribing_report=deprescribing_report,
    )

    clinical_bundle = {
        "interaction_report": interaction_report,
        "duplicate_therapy_report": duplicate_therapy_report,
        "allergy_report": allergy_report,
        "contraindication_report": contraindication_report,
        "lactation_report": lactation_report,
        "pregnancy_dose_report": pregnancy_dose_report,
        "deprescribing_report": deprescribing_report,
        "geriatric_safety_report": geriatric_safety_report,
        "combination_report": combination_report,
        "dose_adjustment_report": dose_adjustment_report,
    }
    medication_safety_report_full = build_medication_safety_report(
        contraindication_report,
        dose_adjustment_report,
        allergy_report,
        interaction_report,
        medications=medications,
        patient=patient,
    )
    annotate_reports_with_issue_ids(
        medication_safety_report_full,
        contraindication_report,
        dose_adjustment_report,
        interaction_report,
    )
    ci_result = ClinicalIntelligencePipeline().run(
        ClinicalIntelligenceContext(
            normalized_result=normalized_result,
            patient=patient,
            medications=medications,
            patient_for_calculators=patient_for_calculators,
            ascvd_result=ascvd_result,
            risk_calculators=risk_calculators,
            dailymed_cache=dailymed_cache,
            label_sections_cache=label_sections_cache,
            active_routes=active_routes,
        ),
        legacy_bundle=LegacyClinicalBundle(
            medication_safety_report_full=medication_safety_report_full,
            dose_adjustment_report=dose_adjustment_report,
            lactation_report=lactation_report,
            pregnancy_report=pregnancy_dose_report,
            deprescribing_report=deprescribing_report,
            geriatric_safety_report=geriatric_safety_report,
            guideline_report=guideline_raw,
            patient=patient,
            medications=medications,
            risk_calculators=risk_calculators,
        ),
    )
    policy_result = PolicyEngine().apply(ci_result.findings)
    ranked_findings = policy_result.findings
    governed_slice_parity = ci_result.governed_slice_parity
    allergy_report = ci_result.allergy_report or dict(EMPTY_ALLERGY_REPORT)
    lactation_report = ci_result.lactation_report or dict(EMPTY_LACTATION_REPORT)
    duplicate_therapy_report = ci_result.duplicate_therapy_report or dict(EMPTY_DUPLICATE_THERAPY_REPORT)
    contraindication_report = ci_result.contraindication_report or dict(EMPTY_CONTRAINDICATION_REPORT)
    interaction_report = ci_result.interaction_report or dict(EMPTY_INTERACTION_REPORT)
    renal_dose_report = ci_result.renal_dose_report or dict(EMPTY_RENAL_DOSE_REPORT)
    hepatic_dose_report = ci_result.hepatic_dose_report or dict(EMPTY_HEPATIC_DOSE_REPORT)
    hepatic_override_report = ci_result.hepatic_override_report or dict(EMPTY_HEPATIC_OVERRIDE_REPORT)
    pregnancy_dose_adjustment_report = (
        ci_result.pregnancy_dose_adjustment_report or dict(EMPTY_PREGNANCY_DOSE_REPORT)
    )
    dose_adjustment_report = {
        **dose_adjustment_report,
        "renal": renal_dose_report,
        "hepatic": hepatic_dose_report,
        "hepatic_override": hepatic_override_report,
        "pregnancy_dose": pregnancy_dose_adjustment_report,
    }
    clinical_bundle["allergy_report"] = allergy_report
    clinical_bundle["lactation_report"] = lactation_report
    clinical_bundle["duplicate_therapy_report"] = duplicate_therapy_report
    clinical_bundle["contraindication_report"] = contraindication_report
    clinical_bundle["interaction_report"] = interaction_report
    clinical_bundle["dose_adjustment_report"] = dose_adjustment_report
    pill_burden_report = score_pill_burden(
        medications,
        combination_report,
        duplicate_therapy_report=duplicate_therapy_report,
        deprescribing_report=deprescribing_report,
    )
    findings_catalog = build_findings_catalog_from_findings(ranked_findings)
    validate_findings_catalog(findings_catalog)
    lactation_report = public_lactation_report(lactation_report)
    pregnancy_report = public_pregnancy_report(pregnancy_dose_report)
    deprescribing_report = public_deprescribing_report(deprescribing_report)
    geriatric_safety_report = public_geriatric_safety_report(geriatric_safety_report)
    guideline_report = public_guideline_report(guideline_raw)
    medication_safety_report = build_ref_based_medication_report(medication_safety_report_full)
    safety_issue_report = build_ref_based_safety_issue_report(findings_catalog)
    contraindication_report = public_contraindication_report(
        contraindication_report,
        findings_catalog,
    )
    dose_adjustment_report = slim_dose_adjustment_with_refs(
        public_dose_adjustment_report(dose_adjustment_report),
        findings_catalog,
    )
    interaction_report = slim_interaction_report(interaction_report, findings_catalog)
    lab_assessment = assess_lab_gaps(medications, patient)
    optimization_report = build_optimization_report(
        clinical_bundle,
        pill_burden_report,
        cost_report=cost_report,
    )
    cost_optimization_report = build_cost_optimization_report(
        cost_report=cost_report,
        medications=medications,
        duplicate_therapy_report=duplicate_therapy_report,
        guideline_report=guideline_raw,
        patient=patient,
        deprescribing_report=deprescribing_report,
        combination_report=combination_report,
    )
    score_simulations = build_score_simulations(
        clinical_bundle,
        pill_burden_report,
        cost_report,
        medications=medications,
        current_score=optimization_report.get("overall_score"),
    )
    recommended_regimen = build_recommended_regimen(
        medications,
        duplicate_therapy_report=duplicate_therapy_report,
        deprescribing_report=deprescribing_report,
        guideline_report=guideline_raw,
        optimization_report=optimization_report,
        score_simulations=score_simulations,
        cost_optimization_report=cost_optimization_report,
        interaction_report=interaction_report,
        patient=patient,
    )
    optimization_projection = build_optimization_projection(
        clinical_bundle,
        pill_burden_report,
        cost_report,
        optimization_report,
        medications=medications,
        patient=patient,
        recommended_regimen=recommended_regimen,
        dailymed_cache=dailymed_cache,
        label_sections_cache=label_sections_cache,
        patient_for_calculators=patient_for_calculators,
        ascvd_result=ascvd_result,
        risk_calculators=risk_calculators,
        score_simulations=score_simulations,
    )
    projected = optimization_projection.get("projected") or {}
    monthly_clinical_savings = projected.get("monthly_cost_savings")
    if monthly_clinical_savings and cost_optimization_report.get("annual_financial_impact"):
        full_annual = round(float(monthly_clinical_savings) * 12, 2)
        labeled = cost_optimization_report["annual_financial_impact"].setdefault(
            "annual_savings_labeled",
            [],
        )
        if not any(row.get("label") == "Full clinical optimization" for row in labeled):
            labeled.append({
                "label": "Full clinical optimization",
                "annual_savings": full_annual,
            })
    recommended_regimen = build_recommended_regimen(
        medications,
        duplicate_therapy_report=duplicate_therapy_report,
        deprescribing_report=deprescribing_report,
        guideline_report=guideline_raw,
        optimization_report=optimization_report,
        score_simulations=score_simulations,
        cost_optimization_report=cost_optimization_report,
        optimization_projection=optimization_projection,
        interaction_report=interaction_report,
        patient=patient,
    )
    optimization_impact_dashboard = build_optimization_impact_dashboard(
        optimization_projection,
        duplicate_therapy_report=duplicate_therapy_report,
        guideline_report=guideline_raw,
        recommended_regimen=recommended_regimen,
        cost_optimization_report=cost_optimization_report,
        score_simulations=score_simulations,
    )
    deprescribing_detail_report = build_deprescribing_detail_report(deprescribing_report)
    monitoring_care_plan = build_monitoring_care_plan(
        patient=patient,
        recommended_regimen=recommended_regimen,
        lab_assessment=lab_assessment,
        medications=medications,
    )
    preventive_care_report = build_preventive_care_report(
        patient=patient,
        medications=medications,
        recommended_regimen=recommended_regimen,
        guideline_report=guideline_raw,
        duplicate_therapy_report=duplicate_therapy_report,
        lab_assessment=lab_assessment,
        visit_date=visit_date,
    )
    shared_decision_making_report = {}
    medication_optimization_plan = build_medication_optimization_plan(
        medication_safety_report_full,
        ranked_findings=ranked_findings,
        findings_catalog=findings_catalog,
        medications=medications,
        duplicate_therapy_report=duplicate_therapy_report,
        guideline_report=guideline_raw,
        dose_adjustment_report=dose_adjustment_report,
        deprescribing_report=deprescribing_report,
        interaction_report=interaction_report,
        patient=patient,
        recommended_regimen=recommended_regimen,
    )
    expected_clinical_outcomes = build_expected_clinical_outcomes(
        optimization_projection,
        recommended_regimen=recommended_regimen,
        interaction_catalog=medication_optimization_plan.get("interaction_catalog"),
        patient=patient,
    )
    executive_summary = build_executive_summary(
        findings_catalog=findings_catalog,
        ranked_findings=ranked_findings,
        optimization_report=optimization_report,
        pill_burden_report=pill_burden_report,
        medications=medications,
        duplicate_therapy_report=duplicate_therapy_report,
        guideline_report=guideline_report,
        lab_assessment=lab_assessment,
        allergy_report=allergy_report,
        contraindication_report=contraindication_report,
        dose_adjustment_report=dose_adjustment_report,
        lactation_report=lactation_report,
        pregnancy_report=pregnancy_report,
        deprescribing_report=deprescribing_report,
        medication_optimization_plan=medication_optimization_plan,
        patient=patient,
    )
    executive_summary["score_tiers"] = optimization_impact_dashboard.get("score_tiers") or []
    recommendation_registry = enrich_recommendation_registry(
        build_recommendation_registry(
            recommended_regimen=recommended_regimen,
            interaction_catalog=medication_optimization_plan.get("interaction_catalog"),
            patient=patient,
            monitoring_care_plan=monitoring_care_plan,
            prior_registry=prior_recommendation_registry,
            visit_date=visit_date,
        ),
        medication_sections=medication_optimization_plan.get("medications"),
        interaction_catalog=medication_optimization_plan.get("interaction_catalog"),
        recommended_regimen=recommended_regimen,
        patient=patient,
        lab_assessment=lab_assessment,
        visit_date=visit_date,
    )
    medication_optimization_plan["medications"] = enrich_medication_sections(
        medication_optimization_plan.get("medications") or [],
        recommendation_registry,
    )
    shared_decision_making_report = build_shared_decision_making_report(
        recommended_regimen,
        recommendation_registry=recommendation_registry,
    )
    action_dashboard = build_action_dashboard(
        recommended_regimen,
        interaction_catalog=medication_optimization_plan.get("interaction_catalog"),
        recommendation_registry=recommendation_registry,
    )
    clinical_payload = build_clinical_payload(
        patient=patient,
        medications=medications,
        recommended_regimen=recommended_regimen,
        interaction_catalog=medication_optimization_plan.get("interaction_catalog"),
        monitoring_care_plan=monitoring_care_plan,
        optimization_report=optimization_report,
        optimization_projection=optimization_projection,
        lab_assessment=lab_assessment,
        recommendation_registry=recommendation_registry,
    )
    patient_report = build_patient_report(
        patient=patient,
        lab_assessment=lab_assessment,
        executive_summary=executive_summary,
        medication_optimization_plan=medication_optimization_plan,
        score_simulations=score_simulations,
        cost_optimization_report=cost_optimization_report,
        recommended_regimen=recommended_regimen,
        recommendation_registry=recommendation_registry,
    )
    optimization_pathways = build_optimization_pathways_preview(
        recommended_regimen=recommended_regimen,
        cost_optimization_report=cost_optimization_report,
        optimization_projection=optimization_projection,
    )
    validation_benchmark = build_validation_benchmark_spec()

    # ── Per-medication DailyMed + openFDA lookups (from prefetch cache) ───────
    report = []
    evidence_detail = []

    for med in medications:
        drug_name = med.get("generic_name") or med.get("raw_name")
        cache_key = (drug_name or "").strip().lower()

        try:
            dailymed_result, adverse_events, _label_sections = evidence_cache.get(
                cache_key,
                ({"primary_match": None, "alternative_matches": [], "error": "not fetched"}, {}, {}),
            )

            label = dailymed_result.get("primary_match")
            alternatives = dailymed_result.get("alternative_matches", [])

            if label is None:
                public, _detail = public_clinical_entry(
                    med,
                    drug_name,
                    None,
                    [],
                    status=STATUS_NOT_FOUND,
                    error=dailymed_result.get("error"),
                )
                report.append(public)
                continue

            public, detail = public_clinical_entry(
                med,
                drug_name,
                label,
                adverse_events,
                status=STATUS_SUCCESS,
            )
            report.append(public)
            if detail:
                detail["alternative_label_count"] = len(alternatives)
                detail["alternative_labels"] = [
                    {
                        "setid": item.get("setid"),
                        "title": item.get("title"),
                        "published_date": item.get("published_date"),
                        "match_score": item.get("match_score"),
                    }
                    for item in alternatives
                ]
                evidence_detail.append(detail)

        except Exception as e:
            public, _detail = public_clinical_entry(
                med,
                drug_name,
                None,
                [],
                status=STATUS_ERROR,
                error=str(e),
            )
            report.append(public)

    payload = {
        "clinical_report": report,
        "clinical_evidence_detail": evidence_detail,
        "findings_catalog": findings_catalog,
        "interaction_report": interaction_report,
        "duplicate_therapy_report": duplicate_therapy_report,
        "allergy_report": allergy_report,
        "contraindication_report": contraindication_report,
        "lactation_report": lactation_report,
        "pregnancy_report": pregnancy_report,
        "pregnancy_dose_report": pregnancy_report,
        "lactation_safety_count": lactation_safety_count(lactation_report),
        "pregnancy_safety_count": pregnancy_safety_count(pregnancy_report),
        "hepatic_dose_count": hepatic_dose_count(dose_adjustment_report),
        "deprescribing_finding_count": deprescribing_finding_count(deprescribing_report),
        "geriatric_safety_finding_count": geriatric_safety_finding_count(geriatric_safety_report),
        "guideline_optimizer_finding_count": guideline_optimizer_finding_count(guideline_report),
        "deprescribing_report": deprescribing_report,
        "geriatric_safety_report": geriatric_safety_report,
        "safety_issue_report": safety_issue_report,
        "medication_safety_report": medication_safety_report,
        "guideline_report": guideline_report,
        "dose_adjustment_report": dose_adjustment_report,
        "formulary_report": formulary_report,
        "combination_report": combination_report,
        "pill_burden_report": pill_burden_report,
        "optimization_report": optimization_report,
        "cost_optimization_report": cost_optimization_report,
        "score_simulations": score_simulations,
        "optimization_projection": optimization_projection,
        "optimization_impact_dashboard": optimization_impact_dashboard,
        "recommended_regimen": recommended_regimen,
        "monitoring_care_plan": monitoring_care_plan,
        "preventive_care_report": preventive_care_report,
        "expected_clinical_outcomes": expected_clinical_outcomes,
        "shared_decision_making_report": shared_decision_making_report,
        "deprescribing_detail_report": deprescribing_detail_report,
        "patient_report": patient_report,
        "action_dashboard": action_dashboard,
        "recommendation_registry": recommendation_registry,
        "clinical_payload": clinical_payload,
        "medication_optimization_plan": medication_optimization_plan,
        "executive_summary": executive_summary,
        "ranked_findings": ranked_findings,
        "lab_assessment": lab_assessment,
        "optimization_pathways": optimization_pathways,
        "validation_benchmark": validation_benchmark,
    }
    if governed_slice_parity is not None:
        payload["governed_slice_parity"] = governed_slice_parity
        payload["renal_slice_parity"] = governed_slice_parity.get("renal_metformin_egfr30")
    return apply_governed_clinical_policy(payload)
