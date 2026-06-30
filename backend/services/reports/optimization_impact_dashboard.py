"""One-page optimization impact snapshot for prescriber reports."""

from __future__ import annotations


def _annual_from_monthly(monthly: float | None) -> float | None:
    if monthly is None:
        return None
    return round(monthly * 12, 2)


def _annual_savings(current_monthly: float | None, projected_monthly: float | None) -> float | None:
    if current_monthly is None or projected_monthly is None:
        return None
    return round(max(0.0, (current_monthly - projected_monthly) * 12), 2)


def _build_score_explanation(
    scores: dict,
    metrics: dict,
    *,
    improvements: list[str] | None = None,
) -> dict:
    components: list[dict] = []
    for key, label in (
        ("safety", "Safety"),
        ("cost", "Cost"),
        ("pill_burden", "Pill burden"),
    ):
        block = scores.get(key) or {}
        current = block.get("current")
        projected = block.get("projected")
        if current is None or projected is None:
            continue
        components.append({
            "label": label,
            "current": current,
            "projected": projected,
            "delta": round(projected - current, 1),
        })

    drivers: list[str] = []
    interaction_block = metrics.get("interactions") or {}
    if (
        interaction_block.get("current") is not None
        and interaction_block.get("projected") is not None
        and interaction_block["current"] > interaction_block["projected"]
    ):
        delta = interaction_block["current"] - interaction_block["projected"]
        drivers.append(f"Resolved {delta} interaction(s) improves the safety subscore")

    duplicate_block = metrics.get("duplicate_therapy") or {}
    if (
        duplicate_block.get("current") is not None
        and duplicate_block.get("projected") is not None
        and duplicate_block["current"] > duplicate_block["projected"]
    ):
        drivers.append("Removed duplicate therapy reduces safety penalties")

    pill_block = metrics.get("tablets_per_day") or {}
    if (
        pill_block.get("current") is not None
        and pill_block.get("projected") is not None
        and pill_block["current"] > pill_block["projected"]
    ):
        drivers.append("Lower daily tablet count improves pill-burden subscore")

    for item in improvements or []:
        if item.startswith("Estimated savings") or item.startswith("Savings after"):
            drivers.append(f"{item} improves cost subscore")

    return {"components": components, "drivers": drivers}


def build_optimization_impact_dashboard(
    optimization_projection: dict,
    *,
    duplicate_therapy_report: dict | None = None,
    guideline_report: dict | None = None,
    recommended_regimen: dict | None = None,
    cost_optimization_report: dict | None = None,
    score_simulations: list[dict] | None = None,
) -> dict:
    current = optimization_projection.get("current") or {}
    projected = optimization_projection.get("projected") or {}
    cost = cost_optimization_report or {}

    current_monthly = (
        optimization_projection.get("monthly_cost_current")
        or cost.get("estimated_monthly_regimen_cost")
    )
    projected_monthly = projected.get("monthly_cost") or cost.get("projected_monthly_regimen_cost")

    duplicates_removed = sum(
        1 for change in (recommended_regimen or {}).get("changes") or []
        if change.get("action") in {"stop", "deprescribe"}
        and "duplicate" in (change.get("rationale") or "").lower()
    )
    if not duplicates_removed and (duplicate_therapy_report or {}).get("duplicate_therapy_count"):
        duplicates_removed = 1 if any(
            change.get("action") == "stop"
            and "statin" in (change.get("medication") or "").lower()
            for change in (recommended_regimen or {}).get("changes") or []
        ) else 0

    guideline_gaps = len((guideline_report or {}).get("findings") or [])
    guideline_addressed = sum(
        1 for change in (recommended_regimen or {}).get("changes") or []
        if change.get("action") in {"switch", "add"}
        and "guideline" in (change.get("rationale") or "").lower()
    ) or (1 if guideline_gaps else 0)

    current_components = current.get("component_scores") or {}
    projected_components = projected.get("component_scores") or {}

    current_score = current.get("overall_score")
    recommended_score = projected.get("overall_score")
    sims = score_simulations or []
    projected_achievable = None
    if sims:
        projected_achievable = max(
            (sim.get("projected_score") or 0 for sim in sims),
            default=None,
        )
        if projected_achievable == 0:
            projected_achievable = sims[-1].get("projected_score")

    score_tiers = [
        {
            "key": "current",
            "label": "Current regimen",
            "score": current_score,
            "description": "Present medication list before optimization",
        },
        {
            "key": "recommended_regimen",
            "label": "Recommended regimen",
            "score": recommended_score,
            "description": "Full safety re-analysis of the optimized medication list",
        },
    ]
    if projected_achievable is not None and (
        recommended_score is None or abs(projected_achievable - recommended_score) > 0.05
    ):
        score_tiers.append({
            "key": "projected_achievable",
            "label": "Projected achievable score",
            "score": projected_achievable,
            "description": (
                "Incremental simulator estimate if all recommended changes are applied "
                "(not a perfect score)"
            ),
        })

    cost_only_annual = (cost_optimization_report or {}).get("estimated_annual_savings")
    full_clinical_annual = _annual_savings(current_monthly, projected_monthly)
    annual_savings_labeled = []
    if cost_only_annual is not None:
        annual_savings_labeled.append({
            "label": "Cost-only optimization",
            "annual_savings": cost_only_annual,
        })
    if full_clinical_annual is not None and full_clinical_annual > 0:
        annual_savings_labeled.append({
            "label": "Full clinical optimization",
            "annual_savings": full_clinical_annual,
        })

    return {
        "title": "Optimization Impact",
        "score_tiers": score_tiers,
        "scores": {
            "overall": {
                "current": current.get("overall_score"),
                "projected": projected.get("overall_score"),
            },
            "safety": {
                "current": current_components.get("safety"),
                "projected": projected_components.get("safety"),
            },
            "cost": {
                "current": current_components.get("cost"),
                "projected": projected_components.get("cost"),
            },
            "pill_burden": {
                "current": current_components.get("pill_burden"),
                "projected": projected_components.get("pill_burden"),
            },
        },
        "score_explanation": _build_score_explanation(
            {
                "safety": {
                    "current": current_components.get("safety"),
                    "projected": projected_components.get("safety"),
                },
                "cost": {
                    "current": current_components.get("cost"),
                    "projected": projected_components.get("cost"),
                },
                "pill_burden": {
                    "current": current_components.get("pill_burden"),
                    "projected": projected_components.get("pill_burden"),
                },
            },
            {
                "interactions": {
                    "current": current.get("interaction_count"),
                    "projected": projected.get("interaction_count"),
                },
                "duplicate_therapy": {
                    "current": current.get("duplicate_therapy_count"),
                    "projected": projected.get("duplicate_therapy_count"),
                },
                "tablets_per_day": {
                    "current": current.get("tablets_per_day"),
                    "projected": projected.get("tablets_per_day"),
                },
            },
            improvements=optimization_projection.get("improvements") or [],
        ),
        "metrics": {
            "interactions": {
                "current": current.get("interaction_count"),
                "projected": projected.get("interaction_count"),
            },
            "contraindications": {
                "current": current.get("contraindication_count"),
                "projected": projected.get("contraindication_count"),
            },
            "renal_dose_issues": {
                "current": current.get("renal_dose_issues"),
                "projected": projected.get("renal_dose_issues"),
            },
            "hepatic_dose_issues": {
                "current": current.get("hepatic_dose_issues"),
                "projected": projected.get("hepatic_dose_issues"),
            },
            "potentially_inappropriate_medications": {
                "current": current.get("deprescribing_findings"),
                "projected": projected.get("deprescribing_findings"),
            },
            "duplicate_therapy": {
                "current": current.get("duplicate_therapy_count"),
                "projected": projected.get("duplicate_therapy_count"),
            },
            "tablets_per_day": {
                "current": current.get("tablets_per_day"),
                "projected": projected.get("tablets_per_day"),
            },
        },
        "cost": {
            "monthly_current": current_monthly,
            "monthly_projected": projected_monthly,
            "monthly_savings": projected.get("monthly_cost_savings"),
            "annual_current": _annual_from_monthly(current_monthly),
            "annual_projected": _annual_from_monthly(projected_monthly),
            "annual_savings": _annual_savings(current_monthly, projected_monthly),
            "annual_financial_impact": (cost_optimization_report or {}).get("annual_financial_impact"),
            "annual_savings_labeled": annual_savings_labeled,
        },
        "optimization_actions": {
            "duplicate_therapies_removed": duplicates_removed,
            "guideline_gaps_addressed": guideline_addressed,
        },
        "improvements": optimization_projection.get("improvements") or [],
        "metric_notes": optimization_projection.get("metric_notes") or [],
    }


def format_optimization_impact_dashboard(dashboard: dict) -> list[str]:
    if not dashboard:
        return []

    title = dashboard.get("title", "Optimization Impact")
    lines = [
        title,
        "=" * len(title),
        "",
    ]

    scores = dashboard.get("scores") or {}
    overall = scores.get("overall") or {}
    score_tiers = dashboard.get("score_tiers") or []

    if score_tiers:
        lines.append("Optimization Score Tiers")
        lines.append("-" * 22)
        for tier in score_tiers:
            score = tier.get("score")
            if score is not None:
                lines.append(f"{tier.get('label', 'Score')}: {score:g}")
                if tier.get("description"):
                    lines.append(f"  ({tier['description']})")
        lines.append("")

    if overall.get("current") is not None and overall.get("projected") is not None:
        lines.append("Current Patient")
        lines.append("-" * 15)
        lines.append(f"Optimization Score: {overall['current']:g}")
        lines.append("")

    metrics = dashboard.get("metrics") or {}
    current_patient_metrics = (
        ("interactions", "Interactions"),
        ("contraindications", "Contraindications"),
        ("duplicate_therapy", "Duplicate therapy"),
        ("tablets_per_day", "Pills/day"),
    )
    for key, label in current_patient_metrics:
        block = metrics.get(key) or {}
        if block.get("current") is not None:
            lines.append(f"{label + ':':<22}{block['current']}")
    cost = dashboard.get("cost") or {}
    if cost.get("monthly_current") is not None:
        lines.append(f"{'Monthly cost:':<22}${cost['monthly_current']:g}")
    lines.append("")
    lines.append("↓")
    lines.append("")

    if overall.get("projected") is not None:
        lines.append("Recommended Regimen")
        lines.append("-" * 19)
        lines.append(
            f"Optimization Score: {overall['projected']:g} "
            "(full re-analysis of optimized list)"
        )
        if projected_achievable := next(
            (t.get("score") for t in score_tiers if t.get("key") == "projected_achievable"),
            None,
        ):
            lines.append(
                f"Projected achievable score: {projected_achievable:g} "
                "(incremental simulator — see Appendix)"
            )
        lines.append("")

    for key, label in current_patient_metrics:
        block = metrics.get(key) or {}
        if block.get("projected") is not None:
            lines.append(f"{label + ':':<22}{block['projected']}")
    if cost.get("monthly_projected") is not None:
        lines.append(f"{'Monthly cost:':<22}${cost['monthly_projected']:g}")
    lines.append("")

    extra_metrics = (
        ("renal_dose_issues", "Renal dose issues"),
        ("hepatic_dose_issues", "Hepatic issues"),
        ("potentially_inappropriate_medications", "Beers medications"),
    )
    extra_lines = []
    for key, label in extra_metrics:
        block = metrics.get(key) or {}
        if block.get("current") is not None and block.get("projected") is not None:
            extra_lines.append(f"{label}: {block['current']} → {block['projected']}")
    if extra_lines:
        lines.append("Additional clinical metrics")
        lines.extend(extra_lines)
        lines.append("")

    component_labels = (
        ("safety", "Safety"),
        ("cost", "Cost"),
        ("pill_burden", "Pill burden"),
    )
    component_lines = []
    for key, label in component_labels:
        block = scores.get(key) or {}
        if block.get("current") is not None and block.get("projected") is not None:
            component_lines.append(f"{label}: {block['current']:g} → {block['projected']:g}")
    if component_lines:
        lines.append("Why the score changed")
        lines.extend(f"  {line}" for line in component_lines)
        lines.append("")

    explanation = dashboard.get("score_explanation") or {}
    for driver in explanation.get("drivers") or []:
        lines.append(f"  • {driver}")
    if explanation.get("drivers"):
        lines.append("")

    improvements = dashboard.get("improvements") or []
    if improvements:
        lines.append("Improvement")
        lines.append("")
        for item in improvements:
            lines.append(f"✓ {item}")
        lines.append("")

    for note in dashboard.get("metric_notes") or []:
        lines.append(f"Note: {note}")
        lines.append("")

    actions = dashboard.get("optimization_actions") or {}
    if actions.get("duplicate_therapies_removed"):
        lines.append(f"Duplicate therapies removed: {actions['duplicate_therapies_removed']}")
    if actions.get("guideline_gaps_addressed"):
        lines.append(f"Guideline gaps addressed: {actions['guideline_gaps_addressed']}")
    if actions.get("duplicate_therapies_removed") or actions.get("guideline_gaps_addressed"):
        lines.append("")

    if cost.get("annual_savings") is not None and cost.get("annual_savings") > 0:
        lines.append("Annual savings")
        labeled = cost.get("annual_savings_labeled") or []
        if labeled:
            for row in labeled:
                amount = row.get("annual_savings")
                if amount is not None:
                    lines.append(f"  • {row.get('label')}: +${amount:g}")
        else:
            lines.append(
                f"  • Full clinical optimization: +${cost['annual_savings']:g}"
            )
        lines.append("")

    impact = cost.get("annual_financial_impact") or {}
    clinical_value = impact.get("clinical_value") or []
    if clinical_value:
        lines.append("Clinical outcomes (beyond drug acquisition)")
        grouped: dict[str, list[dict]] = {}
        for item in clinical_value:
            label = item.get("label") or "Clinical Value"
            grouped.setdefault(label, []).append(item)
        for label in ("Avoided Hospitalizations", "Avoided Falls", "Avoided CKD Progression"):
            items = grouped.get(label) or []
            if not items:
                continue
            lines.append(f"  {label}")
            for item in items:
                if item.get("note"):
                    lines.append(f"    • {item['note']}")
        lines.append("")

    lines.append(
        "Metrics above compare the current regimen to a full re-analysis of the recommended "
        "optimized medication list using the same safety engines. Cost estimates use Cost Plus "
        "acquisition pricing; total cost of care is planned for a future release."
    )
    lines.append("")
    return lines
