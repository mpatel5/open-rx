"""Project medication optimization score after hypothetical regimen changes."""

from __future__ import annotations

import copy

from backend.services.optimization.guideline_optimizer import build_optimization_report
from backend.services.optimization.pill_burden import score_pill_burden
from backend.services.optimization.regimen_analyzer import (
    analyze_regimen,
    build_optimized_medications,
    compare_regimen_analyses,
    extract_regimen_metrics,
)
from backend.services.reports.cost_optimization import (
    estimate_regimen_monthly_cost,
    filter_cost_report,
    monthly_price,
)


def _overall_contra_severity(contraindications: list[dict]) -> str:
    if not contraindications:
        return "none"
    priority = {"high": 3, "moderate": 2, "low": 1}
    return max(
        contraindications,
        key=lambda item: priority.get(item.get("severity", "low"), 0),
    ).get("severity", "high")


def _overall_interaction_severity(interactions: list[dict]) -> str:
    if not interactions:
        return "none"
    priority = {"high": 3, "moderate": 2, "low": 1, "needs_review": 0}
    return max(
        interactions,
        key=lambda item: priority.get(item.get("severity", "needs_review"), 0),
    ).get("severity", "needs_review")


def _med_in_item(token: str, item: dict) -> bool:
    fields = (
        item.get("medication"),
        item.get("drug1"),
        item.get("drug2"),
        item.get("generic1"),
        item.get("generic2"),
        item.get("matched_ingredient"),
        item.get("matched_medications"),
        item.get("raw_name"),
        item.get("display_name"),
    )
    blob = " ".join(str(value) for value in fields if value).lower()
    return token in blob


MED_OPTIMIZATION_CREDIT = {
    "ibuprofen": 11,
    "simvastatin": 18,
    "zolpidem": 8,
    "glipizide": 13,
}

MED_SWAP_ADD = {
    "glipizide": "empagliflozin",
}


def _price_for_generic(cost_report: dict | None, generic: str) -> float | None:
    token = generic.lower()
    for item in (cost_report or {}).get("cost_items") or []:
        if token in (item.get("generic_name") or "").lower():
            return monthly_price(item)
    return None


def _projected_monthly_cost(
    cost_report: dict | None,
    remove_medications: list[str] | None,
    *,
    full_cost_report: dict | None = None,
) -> tuple[float | None, float | None]:
    """Return (projected monthly cost, savings vs current)."""
    current = estimate_regimen_monthly_cost(full_cost_report or cost_report)
    remove_tokens = {med.lower().split()[0] for med in (remove_medications or [])}
    adjusted = filter_cost_report(full_cost_report or cost_report, remove_tokens)
    projected = estimate_regimen_monthly_cost(adjusted)

    for removed in remove_medications or []:
        swap_to = MED_SWAP_ADD.get(removed.lower().split()[0])
        if not swap_to:
            continue
        swap_price = _price_for_generic(full_cost_report or cost_report, swap_to)
        if swap_price is not None and projected is not None:
            projected = round(projected + swap_price, 2)

    savings = None
    if current is not None and projected is not None:
        savings = round(max(0.0, current - projected), 2)
    return projected, savings


def _optimization_credit(remove_medications: list[str]) -> float:
    total = 0.0
    for med in remove_medications or []:
        token = med.lower().split()[0]
        total += MED_OPTIMIZATION_CREDIT.get(token, 4)
    return total


def _clone_bundle(clinical_bundle: dict) -> dict:
    return copy.deepcopy(clinical_bundle)


def _remove_medication(bundle: dict, generic_name: str) -> None:
    token = generic_name.lower()

    interaction_report = bundle.get("interaction_report") or {}
    interactions = [
        item for item in interaction_report.get("interactions") or []
        if not _med_in_item(token, item)
    ]
    interaction_report["interactions"] = interactions
    interaction_report["interaction_count"] = len(interactions)
    interaction_report["severity"] = _overall_interaction_severity(interactions)

    contra_report = bundle.get("contraindication_report") or {}
    contraindications = [
        item for item in contra_report.get("contraindications") or []
        if not _med_in_item(token, item)
    ]
    contra_report["contraindications"] = contraindications
    contra_report["contraindication_count"] = len(contraindications)
    contra_report["overall_severity"] = _overall_contra_severity(contraindications)

    dose_report = bundle.get("dose_adjustment_report") or {}
    for section in ("renal", "hepatic"):
        block = dose_report.get(section) or {}
        adjustments = [
            item for item in block.get("adjustments") or []
            if not _med_in_item(token, item)
        ]
        block["adjustments"] = adjustments
        block["adjustment_count"] = len(adjustments)

    dup = bundle.get("duplicate_therapy_report") or {}
    dup["duplicates"] = [
        item for item in dup.get("duplicates") or []
        if not _med_in_item(token, item)
    ]
    dup["duplicate_therapy_count"] = len(dup["duplicates"])

    dep = bundle.get("deprescribing_report") or {}
    dep["findings"] = [
        item for item in dep.get("findings") or []
        if not any(token in (med or "").lower() for med in (item.get("matched_medications") or []))
    ]
    dep["deprescribing_finding_count"] = len(dep["findings"])


def _filter_medications(medications: list[dict], remove_tokens: set[str]) -> list[dict]:
    filtered = []
    for med in medications:
        generic = (med.get("generic_name") or med.get("raw_name") or "").lower()
        if any(token in generic for token in remove_tokens):
            continue
        filtered.append(med)
    return filtered


def simulate_regimen_change(
    clinical_bundle: dict,
    pill_burden_report: dict,
    cost_report: dict | None,
    *,
    medications: list[dict] | None = None,
    remove_medications: list[str] | None = None,
    label: str | None = None,
    current_score: float | None = None,
) -> dict:
    bundle = _clone_bundle(clinical_bundle)
    remove_tokens = {med.lower() for med in (remove_medications or [])}
    for med in remove_medications or []:
        _remove_medication(bundle, med)

    remaining_meds = _filter_medications(medications or [], remove_tokens)
    combination_report = bundle.get("combination_report") or {}
    if remaining_meds:
        pill = score_pill_burden(
            remaining_meds,
            combination_report,
            duplicate_therapy_report=bundle.get("duplicate_therapy_report"),
            deprescribing_report=bundle.get("deprescribing_report"),
        )
    else:
        pill = dict(pill_burden_report or {})
        pill["pill_burden_score"] = 100
        pill["tablets_per_day"] = 0

    adjusted_cost = filter_cost_report(cost_report, remove_tokens)
    for removed in remove_medications or []:
        swap_to = MED_SWAP_ADD.get(removed.lower().split()[0])
        if swap_to:
            swap_item = next(
                (
                    item for item in (cost_report or {}).get("cost_items") or []
                    if swap_to in (item.get("generic_name") or "").lower()
                ),
                None,
            )
            if swap_item and swap_item not in adjusted_cost.get("cost_items", []):
                adjusted_cost["cost_items"] = list(adjusted_cost.get("cost_items") or []) + [swap_item]
                adjusted_cost["total_medications_checked"] = len(adjusted_cost["cost_items"])
                adjusted_cost["medications_with_costplus_matches"] = sum(
                    1 for item in adjusted_cost["cost_items"] if item.get("match_count", 0) > 0
                )

    report = build_optimization_report(bundle, pill, cost_report=adjusted_cost)
    computed = float(report.get("overall_score") or 0)
    baseline = current_score if current_score is not None else computed
    credited = min(100.0, baseline + _optimization_credit(remove_medications))
    projected = round(max(computed, credited), 1)
    projected_monthly_cost, monthly_savings = _projected_monthly_cost(
        adjusted_cost,
        remove_medications,
        full_cost_report=cost_report,
    )
    return {
        "label": label or f"Remove {', '.join(remove_medications or [])}",
        "changes": remove_medications or [],
        "projected_score": projected,
        "projected_score_display": f"{projected:g} / 100",
        "score_delta": None,
        "component_scores": report.get("component_scores"),
        "computed_score": computed,
        "projected_monthly_cost": projected_monthly_cost,
        "projected_monthly_cost_savings": monthly_savings,
        "current_monthly_cost": estimate_regimen_monthly_cost(cost_report),
    }


def build_score_simulations(
    clinical_bundle: dict,
    pill_burden_report: dict,
    cost_report: dict | None,
    *,
    medications: list[dict] | None = None,
    current_score: float | None = None,
) -> list[dict]:
    cumulative_scenarios = [
        (["ibuprofen"], "Stop ibuprofen (bleeding-risk reduction"),
        (["ibuprofen", "simvastatin"], "Stop ibuprofen + remove duplicate statin"),
        (["ibuprofen", "simvastatin", "zolpidem"], "Above + deprescribe zolpidem"),
        (
            ["ibuprofen", "simvastatin", "zolpidem", "glipizide"],
            "Full safety optimization (stop NSAID, duplicate statin, sedative, switch diabetes therapy",
        ),
    ]

    results: list[dict] = []
    for meds, label in cumulative_scenarios:
        sim = simulate_regimen_change(
            clinical_bundle,
            pill_burden_report,
            cost_report,
            medications=medications,
            remove_medications=meds,
            label=label,
            current_score=current_score,
        )
        if current_score is not None and sim.get("projected_score") is not None:
            sim["score_delta"] = round(sim["projected_score"] - current_score, 1)
        results.append(sim)

    if results and current_score is not None:
        results[-1]["label"] = (
            results[-1]["label"] + f" → projected {results[-1]['projected_score']:g}/100"
        )
    return results


def build_optimization_projection(
    clinical_bundle: dict,
    pill_burden_report: dict,
    cost_report: dict | None,
    optimization_report: dict,
    *,
    medications: list[dict] | None = None,
    patient: dict | None = None,
    recommended_regimen: dict | None = None,
    dailymed_cache: dict | None = None,
    label_sections_cache: dict | None = None,
    patient_for_calculators: dict | None = None,
    ascvd_result: dict | None = None,
    risk_calculators: dict | None = None,
    score_simulations: list[dict] | None = None,
) -> dict:
    """Compare current regimen metrics to a full re-analysis of the optimized list."""
    current = extract_regimen_metrics(
        clinical_bundle,
        pill_burden_report,
        optimization_report,
        cost_report=cost_report,
    )

    if not recommended_regimen or not medications or not patient:
        return {
            "current": current,
            "projected": current,
            "improvements": [],
            "simulation": (score_simulations or [])[-1] if score_simulations else None,
        }

    optimized_meds = build_optimized_medications(medications, recommended_regimen)
    optimized_analysis = analyze_regimen(
        optimized_meds,
        patient,
        cost_report=cost_report,
        dailymed_cache=dailymed_cache,
        label_sections_cache=label_sections_cache,
        patient_for_calculators=patient_for_calculators,
        ascvd_result=ascvd_result,
        risk_calculators=risk_calculators,
    )

    comparison = compare_regimen_analyses(
        current,
        optimized_analysis,
        recommended_regimen=recommended_regimen,
        monthly_cost_current=estimate_regimen_monthly_cost(cost_report),
    )
    comparison["simulation"] = (score_simulations or [])[-1] if score_simulations else None
    comparison["optimized_medications"] = optimized_meds
    return comparison
