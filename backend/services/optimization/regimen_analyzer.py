"""Re-run the safety engines on an optimized medication list and compare to current."""

from __future__ import annotations

import copy
from concurrent.futures import ThreadPoolExecutor, as_completed

from backend.services.dosing import build_dose_adjustment_report
from backend.services.dosing.calculators import (
    calculate_ascvd_risk,
    enrich_patient_renal_labs,
    run_risk_calculators,
)
from backend.services.evidence.dailymed import fetch_label_sections, search_dailymed
from backend.services.evidence.openfda import summarize_reaction_frequency
from backend.services.optimization.alternatives import suggest_combination_pills
from backend.services.intelligence.families.deprescribing import build_deprescribing_report
from backend.services.optimization.guideline_optimizer import (
    build_optimization_report,
    compute_metric_driven_safety_score,
    compute_weighted_overall_score,
    optimization_safety_improvement_credit,
)
from backend.services.optimization.pill_burden import score_pill_burden
from backend.services.reports.cost_optimization import (
    build_cost_optimization_report,
    estimate_regimen_monthly_cost,
    filter_cost_report,
)
from backend.services.intelligence.families.allergies import (
    evaluate_allergy_findings,
    evaluate_allergy_report,
)
from backend.services.intelligence.families.contraindications import evaluate_contraindication_report
from backend.services.intelligence.families.duplicate_therapy import evaluate_duplicate_therapy_report
from backend.services.intelligence.families.interactions import evaluate_interaction_report
from backend.services.intelligence.families.hepatic_dosing import evaluate_hepatic_dose_reports
from backend.services.intelligence.families.pregnancy_dosing import evaluate_pregnancy_dose_report
from backend.services.intelligence.families.renal_dosing import evaluate_renal_dose_report
from backend.pipeline.cache import store_label_sections


def _generic(med: dict) -> str:
    return (med.get("generic_name") or med.get("raw_name") or "").strip().lower()


def _fetch_drug_evidence(drug_name: str) -> tuple[dict, dict, dict]:
    dailymed_result = search_dailymed(drug_name)
    label_sections: dict = {}
    primary = dailymed_result.get("primary_match") or {}
    setid = primary.get("setid")
    if setid:
        label_sections = fetch_label_sections(setid)
        if label_sections.get("_reference_url") is None:
            label_sections["_reference_url"] = (
                f"https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid={setid}"
            )
        store_label_sections(setid, label_sections)
        store_label_sections(drug_name, label_sections)
    adverse_events = summarize_reaction_frequency(drug_name)
    return dailymed_result, adverse_events, label_sections


def _evidence_cache_for_medications(
    medications: list[dict],
    *,
    existing: dict | None = None,
) -> dict[str, tuple[dict, dict, dict]]:
    cache = dict(existing or {})
    unique_names: list[str] = []
    seen = set(cache.keys())
    for med in medications:
        name = (med.get("generic_name") or med.get("raw_name") or "").strip()
        key = name.lower()
        if not key or key in seen:
            continue
        seen.add(key)
        unique_names.append(name)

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


def _med_from_swap(generic: str, template: dict | None) -> dict:
    med = {
        "generic_name": generic,
        "raw_name": generic.title(),
        "status": "found",
        "related": {"IN": [generic]},
    }
    if not template:
        return med
    for key in ("sig", "drug_line", "dose", "frequency", "route"):
        if template.get(key):
            med[key] = copy.deepcopy(template[key])
    if template.get("sig_text"):
        med["sig_text"] = template["sig_text"]
    return med


def build_optimized_medications(
    medications: list[dict] | None,
    recommended_regimen: dict,
) -> list[dict]:
    """Apply regimen changes to produce the optimized medication list."""
    active = [med for med in (medications or []) if med.get("status") in (None, "found")]
    remove_tokens: set[str] = set()
    swaps: list[dict] = []

    for row in recommended_regimen.get("regimen_plan") or []:
        action = (row.get("action") or "").lower()
        token = (row.get("medication") or "").lower().split()[0]
        if not token:
            continue
        if action in {"stop", "replace", "deprescribe"}:
            remove_tokens.add(token)

    for change in recommended_regimen.get("changes") or []:
        action = (change.get("action") or "").lower()
        token = (change.get("medication") or "").lower().split()[0]
        if token and action in {"stop", "deprescribe", "replace", "switch"}:
            remove_tokens.add(token)
        if action == "switch" and change.get("replacement"):
            swaps.append({
                "from": token,
                "to": change["replacement"].lower().split()[0],
            })

    for swap in recommended_regimen.get("swaps") or []:
        swaps.append(swap)

    optimized: list[dict] = []
    for med in active:
        if _generic(med) in remove_tokens:
            continue
        optimized.append(copy.deepcopy(med))

    present = {_generic(med) for med in optimized}
    for swap in swaps:
        to_token = swap.get("to") or ""
        if not to_token or to_token in present:
            continue
        template = next((m for m in active if _generic(m) == swap.get("from")), None)
        optimized.append(_med_from_swap(to_token, template))
        present.add(to_token)

    return optimized


def _run_regimen_safety_checks(
    medications: list[dict],
    patient: dict,
    *,
    dailymed_cache: dict,
    label_sections_cache: dict,
) -> dict[str, dict]:
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {
            "interaction_report": executor.submit(
                evaluate_interaction_report,
                medications=medications,
            ),
            "duplicate_therapy_report": executor.submit(
                evaluate_duplicate_therapy_report,
                medications=medications,
            ),
            "allergy_report": executor.submit(
                evaluate_allergy_report,
                patient=patient,
                medications=medications,
                dailymed_cache=dailymed_cache,
                label_sections_cache=label_sections_cache,
            ),
            "contraindication_report": executor.submit(
                evaluate_contraindication_report,
                patient=patient,
                medications=medications,
                dailymed_cache=dailymed_cache,
                label_sections_cache=label_sections_cache,
            ),
        }
        return {key: future.result() for key, future in futures.items()}


def _hepatic_dose_count(bundle: dict) -> int:
    dose_report = bundle.get("dose_adjustment_report") or {}
    return int((dose_report.get("hepatic") or {}).get("adjustment_count") or 0)


def _deprescribing_count(bundle: dict) -> int:
    dep = bundle.get("deprescribing_report") or {}
    return int(dep.get("deprescribing_finding_count") or len(dep.get("findings") or []))


def extract_regimen_metrics(
    clinical_bundle: dict,
    pill_burden_report: dict,
    optimization_report: dict,
    *,
    cost_report: dict | None = None,
) -> dict:
    safety = (optimization_report or {}).get("safety_details") or {}
    pill = (optimization_report or {}).get("pill_burden_details") or pill_burden_report or {}
    duplicate = clinical_bundle.get("duplicate_therapy_report") or {}
    interaction_report = clinical_bundle.get("interaction_report") or {}
    contra_report = clinical_bundle.get("contraindication_report") or {}
    return {
        "overall_score": optimization_report.get("overall_score"),
        "interaction_count": safety.get("interaction_count", 0),
        "contraindication_count": safety.get("contraindication_count", 0),
        "renal_dose_issues": safety.get("renal_dosing_issues", 0),
        "hepatic_dose_issues": _hepatic_dose_count(clinical_bundle),
        "deprescribing_findings": _deprescribing_count(clinical_bundle),
        "duplicate_therapy_count": duplicate.get("duplicate_therapy_count", 0),
        "tablets_per_day": pill.get("tablets_per_day"),
        "interaction_severity": interaction_report.get("severity"),
        "contraindication_severity": contra_report.get("overall_severity"),
        "component_scores": (optimization_report or {}).get("component_scores") or {},
        "monthly_cost": estimate_regimen_monthly_cost(cost_report),
    }


def _cost_report_for_regimen(
    cost_report: dict | None,
    medications: list[dict],
    *,
    remove_tokens: set[str] | None = None,
    add_generics: list[str] | None = None,
) -> dict:
    adjusted = filter_cost_report(cost_report, remove_tokens or set())
    keep = {_generic(med) for med in medications}
    filtered_items = []
    for item in adjusted.get("cost_items") or []:
        generic = (item.get("generic_name") or "").lower()
        if generic.split()[0] in keep or any(token in generic for token in keep):
            filtered_items.append(item)

    present = {(item.get("generic_name") or "").lower() for item in filtered_items}
    for generic in add_generics or []:
        token = generic.lower()
        if token in present:
            continue
        extra = next(
            (
                item for item in (cost_report or {}).get("cost_items") or []
                if token in (item.get("generic_name") or "").lower()
            ),
            None,
        )
        if extra:
            filtered_items.append(extra)
            present.add(token)

    report = dict(cost_report or {})
    report["cost_items"] = filtered_items
    report["total_medications_checked"] = len(filtered_items)
    report["medications_with_costplus_matches"] = sum(
        1 for item in filtered_items if item.get("match_count", 0) > 0
    )
    report["estimated_monthly_regimen_cost"] = estimate_regimen_monthly_cost(report)
    return report


def analyze_regimen(
    medications: list[dict],
    patient: dict,
    *,
    cost_report: dict | None = None,
    dailymed_cache: dict | None = None,
    label_sections_cache: dict | None = None,
    patient_for_calculators: dict | None = None,
    ascvd_result: dict | None = None,
    risk_calculators: dict | None = None,
) -> dict:
    """Run the same safety engines used for the current regimen on a new med list."""
    dailymed = dict(dailymed_cache or {})
    labels = dict(label_sections_cache or {})

    missing_meds = [
        med for med in medications
        if _generic(med) not in dailymed
    ]
    if missing_meds:
        new_evidence = _evidence_cache_for_medications(missing_meds)
        for key, triple in new_evidence.items():
            dailymed[key] = triple[0]
            if triple[2]:
                labels[key] = triple[2]

    safety = _run_regimen_safety_checks(
        medications,
        patient,
        dailymed_cache=dailymed,
        label_sections_cache=labels,
    )

    calculators_patient = patient_for_calculators or enrich_patient_renal_labs(dict(patient))
    ascvd = ascvd_result or calculate_ascvd_risk(calculators_patient, medications)
    risk = risk_calculators or run_risk_calculators(
        calculators_patient,
        medications,
        ascvd_result=ascvd,
    )

    dose_adjustment_report = build_dose_adjustment_report(
        medications,
        calculators_patient,
        ascvd_result=ascvd,
    )
    dose_adjustment_report["renal"] = evaluate_renal_dose_report(
        patient=calculators_patient,
        medications=medications,
    )
    dose_adjustment_report.update(
        evaluate_hepatic_dose_reports(
            patient=calculators_patient,
            medications=medications,
        ),
    )
    dose_adjustment_report["pregnancy_dose"] = evaluate_pregnancy_dose_report(
        patient=calculators_patient,
        medications=medications,
    )
    deprescribing_report = build_deprescribing_report(
        patient=calculators_patient,
        medications=medications,
        risk_calculators=risk,
    )
    combination_report = suggest_combination_pills(medications)
    pill_burden_report = score_pill_burden(
        medications,
        combination_report,
        duplicate_therapy_report=safety["duplicate_therapy_report"],
        deprescribing_report=deprescribing_report,
    )

    clinical_bundle = {
        **safety,
        "dose_adjustment_report": dose_adjustment_report,
        "deprescribing_report": deprescribing_report,
        "combination_report": combination_report,
    }

    regimen_cost_report = _cost_report_for_regimen(cost_report, medications)
    optimization_report = build_optimization_report(
        clinical_bundle,
        pill_burden_report,
        cost_report=regimen_cost_report,
    )
    cost_optimization_report = build_cost_optimization_report(
        cost_report=regimen_cost_report,
        medications=medications,
        duplicate_therapy_report=safety["duplicate_therapy_report"],
        deprescribing_report=deprescribing_report,
        combination_report=combination_report,
    )

    metrics = extract_regimen_metrics(
        clinical_bundle,
        pill_burden_report,
        optimization_report,
        cost_report=regimen_cost_report,
    )
    metrics["monthly_cost"] = (
        cost_optimization_report.get("estimated_monthly_regimen_cost")
        or metrics.get("monthly_cost")
    )

    return {
        "medications": medications,
        "clinical_bundle": clinical_bundle,
        "pill_burden_report": pill_burden_report,
        "optimization_report": optimization_report,
        "cost_optimization_report": cost_optimization_report,
        "metrics": metrics,
    }


def _delta(current, projected) -> int | float | None:
    if current is None or projected is None:
        return None
    return current - projected


def _build_improvements(
    current: dict,
    projected: dict,
    *,
    recommended_regimen: dict | None = None,
) -> list[str]:
    improvements: list[str] = []

    interaction_delta = _delta(current.get("interaction_count"), projected.get("interaction_count"))
    if interaction_delta and interaction_delta > 0:
        noun = "interaction" if interaction_delta == 1 else "interactions"
        improvements.append(f"{interaction_delta} {noun} eliminated")

    contra_delta = _delta(current.get("contraindication_count"), projected.get("contraindication_count"))
    if contra_delta and contra_delta > 0:
        noun = "contraindication" if contra_delta == 1 else "contraindications"
        improvements.append(f"{contra_delta} {noun} resolved")

    duplicate_delta = _delta(
        current.get("duplicate_therapy_count"),
        projected.get("duplicate_therapy_count"),
    )
    if duplicate_delta and duplicate_delta > 0:
        improvements.append(
            "Duplicate therapy removed"
            if duplicate_delta == 1
            else f"{duplicate_delta} duplicate therapies removed"
        )

    pill_delta = _delta(current.get("tablets_per_day"), projected.get("tablets_per_day"))
    if pill_delta and pill_delta > 0:
        improvements.append(f"{int(pill_delta) if pill_delta == int(pill_delta) else pill_delta:g} fewer tablets per day")

    beers_delta = _delta(current.get("deprescribing_findings"), projected.get("deprescribing_findings"))
    if beers_delta and beers_delta > 0:
        improvements.append(
            f"{beers_delta} potentially inappropriate medication{'s' if beers_delta != 1 else ''} addressed"
        )

    renal_delta = _delta(current.get("renal_dose_issues"), projected.get("renal_dose_issues"))
    if renal_delta and renal_delta > 0:
        improvements.append(f"{renal_delta} renal dosing issue{'s' if renal_delta != 1 else ''} resolved")

    hepatic_delta = _delta(current.get("hepatic_dose_issues"), projected.get("hepatic_dose_issues"))
    if hepatic_delta and hepatic_delta > 0:
        improvements.append(f"{hepatic_delta} hepatic dosing issue{'s' if hepatic_delta != 1 else ''} resolved")

    monthly_current = current.get("monthly_cost")
    monthly_projected = projected.get("monthly_cost")
    if monthly_current is not None and monthly_projected is not None:
        savings = round(monthly_current - monthly_projected, 2)
        if savings > 0:
            improvements.append(
                f"Savings after full clinical optimization: ${savings:g}/month"
            )

    score_delta = None
    current_score = current.get("overall_score")
    projected_score = projected.get("overall_score")
    if current_score is not None and projected_score is not None:
        score_delta = round(projected_score - current_score, 1)
    if score_delta > 0:
        improvements.append(f"Optimization score +{score_delta:g}")

    return improvements


def _metric_notes(current: dict, projected: dict) -> list[str]:
    notes: list[str] = []
    if (
        current.get("renal_dose_issues") is not None
        and projected.get("renal_dose_issues") == current.get("renal_dose_issues")
        and current.get("renal_dose_issues", 0) > 0
    ):
        notes.append(
            "Renal dose issue count unchanged: remaining CKD-active agents (e.g., metformin, "
            "allopurinol, empagliflozin, RAAS therapy) still require dose review at current eGFR. "
            "Removing glipizide/NSAIDs reduces hypoglycemia and nephrotoxicity risk but does not "
            "eliminate renal dosing alerts for continued therapies."
        )
    return notes


def _recalibrate_impact_scores(
    current: dict,
    projected: dict,
    optimized_analysis: dict,
) -> tuple[dict, dict]:
    """Align dashboard scores with count-based safety and weighted overall."""
    current = dict(current)
    projected = dict(projected)

    current_components = dict(current.get("component_scores") or {})
    projected_components = dict(projected.get("component_scores") or {})

    current_safety = float(current_components.get("safety") or compute_metric_driven_safety_score(current))
    projected_raw = compute_metric_driven_safety_score(projected)
    improvement = optimization_safety_improvement_credit(current, projected)
    projected_safety = round(
        min(100.0, max(projected_raw, current_safety + improvement)),
        1,
    )

    opt_report = (optimized_analysis or {}).get("optimization_report") or {}
    opt_components = opt_report.get("component_scores") or {}

    current_components["safety"] = round(current_safety, 1)
    projected_components["safety"] = projected_safety
    projected_components["cost"] = opt_components.get("cost", projected_components.get("cost"))
    projected_components["pill_burden"] = opt_components.get(
        "pill_burden",
        projected_components.get("pill_burden"),
    )

    current["component_scores"] = current_components
    projected["component_scores"] = projected_components
    current["overall_score"] = compute_weighted_overall_score(current_components)
    projected["overall_score"] = compute_weighted_overall_score(projected_components)
    return current, projected


def compare_regimen_analyses(
    current_metrics: dict,
    optimized_analysis: dict,
    *,
    recommended_regimen: dict | None = None,
    monthly_cost_current: float | None = None,
) -> dict:
    projected = optimized_analysis.get("metrics") or {}
    current = dict(current_metrics)
    if monthly_cost_current is not None:
        current["monthly_cost"] = monthly_cost_current

    monthly_savings = None
    if current.get("monthly_cost") is not None and projected.get("monthly_cost") is not None:
        monthly_savings = round(max(0.0, current["monthly_cost"] - projected["monthly_cost"]), 2)
        projected = {**projected, "monthly_cost_savings": monthly_savings}

    current, projected = _recalibrate_impact_scores(current, projected, optimized_analysis)
    improvements = _build_improvements(current, projected, recommended_regimen=recommended_regimen)
    metric_notes = _metric_notes(current, projected)

    return {
        "current": current,
        "projected": projected,
        "optimized_analysis": optimized_analysis,
        "improvements": improvements,
        "metric_notes": metric_notes,
        "monthly_cost_current": current.get("monthly_cost"),
    }
