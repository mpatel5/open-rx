"""Expected clinical outcomes summary — last prescriber page before patient report."""

from __future__ import annotations

from backend.services.reports.evidence_metadata import evidence_hierarchy_label
from backend.services.reports.evidence_provenance import (
    build_evidence_summary,
    compute_evidence_certainty,
    compute_recommendation_confidence,
)
from backend.services.reports.intervention_confidence import resolve_outcome_intervention_confidence


def _direction(delta, *, higher_is_better: bool = False) -> str:
    if delta is None or delta == 0:
        return "Unchanged"
    if higher_is_better:
        return "Higher" if delta > 0 else "Lower"
    return "Lower" if delta > 0 else "Higher"


def _stars(score: float | None) -> str:
    if score is None:
        return "★★★☆☆"
    if score >= 85:
        return "★★★★★"
    if score >= 70:
        return "★★★★☆"
    if score >= 50:
        return "★★★☆☆"
    return "★★☆☆☆"


def _outcome_metadata(
    *,
    label: str,
    direction: str,
    evidence_strength: str,
    time_to_benefit: str,
    evidence_basis: list[dict],
    evidence_tier: str = "Society guideline",
    detail: str | None = None,
    intervention_confidence: dict | None = None,
    intervention_source: str | None = None,
) -> dict:
    literature_confidence = compute_recommendation_confidence(evidence_basis)
    outcome_confidence = intervention_confidence or literature_confidence
    return {
        "label": label,
        "direction": direction,
        "detail": detail,
        "evidence_strength": evidence_strength,
        "evidence_certainty": compute_evidence_certainty(evidence_basis),
        "evidence_basis": evidence_basis,
        "evidence_summary": build_evidence_summary(evidence_basis),
        "literature_confidence": literature_confidence,
        "recommendation_confidence": outcome_confidence,
        "confidence_derived_from": intervention_source,
        "time_to_benefit": time_to_benefit,
        "evidence_tier": evidence_tier,
        "evidence_hierarchy": evidence_hierarchy_label(evidence_tier),
    }


def _score_explanation(
    current_components: dict,
    projected_components: dict,
    *,
    interaction_delta: int | None,
    removed_nsaid: bool,
    removed_sulfonylurea: bool,
    duplicate_resolved: bool,
) -> tuple[list[dict], list[str]]:
    explanations: list[dict] = []
    labels = {
        "safety": "Safety",
        "cost": "Cost",
        "pill_burden": "Pill burden",
    }
    for key, label in labels.items():
        current = current_components.get(key)
        projected = projected_components.get(key)
        if current is None or projected is None:
            continue
        explanations.append({
            "component": key,
            "label": label,
            "current": current,
            "projected": projected,
            "delta": round(projected - current, 1),
        })

    drivers: list[str] = []
    if interaction_delta and interaction_delta > 0:
        drivers.append(f"Resolved {interaction_delta} interaction(s) (e.g., NSAID + anticoagulation)")
    if removed_nsaid:
        drivers.append("Removed high-risk NSAID improves safety subscore")
    if removed_sulfonylurea:
        drivers.append("Guideline-aligned diabetes therapy improves safety and long-term outcomes")
    if duplicate_resolved:
        drivers.append("Eliminated duplicate statin therapy reduces myopathy and interaction burden")
    if projected_components.get("pill_burden", 0) > current_components.get("pill_burden", 0):
        drivers.append("Fewer daily tablets improves pill-burden subscore")
    if projected_components.get("cost", 0) > current_components.get("cost", 0):
        drivers.append("Lower-cost generic substitutions improve cost subscore")

    return explanations, drivers


def build_expected_clinical_outcomes(
    optimization_projection: dict | None,
    *,
    recommended_regimen: dict | None = None,
    interaction_catalog: dict | None = None,
    patient: dict | None = None,
) -> dict:
    current = (optimization_projection or {}).get("current") or {}
    projected = (optimization_projection or {}).get("projected") or {}
    current_components = current.get("component_scores") or {}
    projected_components = projected.get("component_scores") or {}

    interaction_delta = None
    if current.get("interaction_count") is not None and projected.get("interaction_count") is not None:
        interaction_delta = current["interaction_count"] - projected["interaction_count"]

    has_anticoag = any(
        "warfarin" in (row.get("medication") or "").lower()
        for row in (recommended_regimen or {}).get("regimen_plan") or []
        if (row.get("action") or "").lower() != "stop"
    )
    removed_nsaid = any(
        "ibuprofen" in (row.get("medication") or "").lower()
        and (row.get("action") or "").lower() in {"replace", "stop"}
        for row in (recommended_regimen or {}).get("regimen_plan") or []
    )
    removed_sulfonylurea = any(
        "glipizide" in (row.get("medication") or "").lower()
        and (row.get("action") or "").lower() in {"replace", "stop"}
        for row in (recommended_regimen or {}).get("regimen_plan") or []
    )
    added_sglt2 = any(
        "empagliflozin" in (row.get("medication") or "").lower()
        for row in (recommended_regimen or {}).get("regimen_plan") or []
    )
    duplicate_resolved = any(
        "simvastatin" in (change.get("medication") or "").lower()
        and (change.get("action") or "").lower() == "stop"
        for change in (recommended_regimen or {}).get("changes") or []
    )

    safety_improved = (
        (projected_components.get("safety") or 0) > (current_components.get("safety") or 0)
    )

    bleeding_direction = "Lower" if (has_anticoag and removed_nsaid) else _direction(interaction_delta)
    bleeding_active = bleeding_direction == "Lower"
    hypoglycemia_active = removed_sulfonylurea
    cardiorenal_active = added_sglt2
    hospitalization_active = safety_improved

    bleeding_confidence, bleeding_source = resolve_outcome_intervention_confidence(
        "bleeding_risk",
        interaction_catalog=interaction_catalog,
        recommended_regimen=recommended_regimen,
        patient=patient,
        active=bleeding_active,
    )
    hypoglycemia_confidence, hypoglycemia_source = resolve_outcome_intervention_confidence(
        "hypoglycemia_risk",
        interaction_catalog=interaction_catalog,
        recommended_regimen=recommended_regimen,
        patient=patient,
        active=hypoglycemia_active,
    )
    cardiovascular_confidence, cardiovascular_source = resolve_outcome_intervention_confidence(
        "cardiovascular_protection",
        interaction_catalog=interaction_catalog,
        recommended_regimen=recommended_regimen,
        patient=patient,
        active=cardiorenal_active,
    )
    kidney_confidence, kidney_source = resolve_outcome_intervention_confidence(
        "kidney_protection",
        interaction_catalog=interaction_catalog,
        recommended_regimen=recommended_regimen,
        patient=patient,
        active=cardiorenal_active,
    )
    hospitalization_confidence, hospitalization_source = resolve_outcome_intervention_confidence(
        "hospitalization_risk",
        interaction_catalog=interaction_catalog,
        recommended_regimen=recommended_regimen,
        patient=patient,
        active=hospitalization_active,
    )

    component_explanations, score_drivers = _score_explanation(
        current_components,
        projected_components,
        interaction_delta=interaction_delta,
        removed_nsaid=removed_nsaid,
        removed_sulfonylurea=removed_sulfonylurea,
        duplicate_resolved=duplicate_resolved,
    )

    return {
        "title": "Expected Clinical Outcomes",
        "medication_safety_stars": _stars(projected_components.get("safety")),
        "outcomes": [
            _outcome_metadata(
                label="Bleeding risk",
                direction=bleeding_direction,
                evidence_strength="★★★★★",
                time_to_benefit="Immediate",
                evidence_basis=[
                    {"source": "FDA DailyMed", "source_type": "label"},
                    {"source": "ACC/AHA antithrombotic guidance", "source_type": "guideline"},
                ],
                detail="NSAID removed; anticoagulation monitoring continues" if removed_nsaid and has_anticoag else None,
                intervention_confidence=bleeding_confidence,
                intervention_source=bleeding_source,
            ),
            _outcome_metadata(
                label="Hospitalization risk",
                direction="Lower" if safety_improved else "Unchanged",
                evidence_strength="★★★★☆",
                time_to_benefit="3 months",
                evidence_tier="Observational",
                evidence_basis=[
                    {"source": "PubMed", "source_type": "retrieved"},
                ],
                intervention_confidence=hospitalization_confidence,
                intervention_source=hospitalization_source,
            ),
            _outcome_metadata(
                label="Hypoglycemia risk",
                direction="Lower" if removed_sulfonylurea else "Unchanged",
                evidence_strength="★★★★★",
                time_to_benefit="30 days",
                evidence_basis=[
                    {"source": "ADA Standards of Care", "source_type": "guideline"},
                    {"source": "FDA DailyMed", "source_type": "label"},
                ],
                detail="Sulfonylurea replaced with SGLT2 inhibitor" if removed_sulfonylurea else None,
                intervention_confidence=hypoglycemia_confidence,
                intervention_source=hypoglycemia_source,
            ),
            _outcome_metadata(
                label="Cardiovascular protection",
                direction="Higher" if added_sglt2 else "Unchanged",
                evidence_strength="★★★★★",
                time_to_benefit="Long-term",
                evidence_basis=[
                    {"source": "ADA Standards of Care", "source_type": "guideline"},
                    {"source": "FDA DailyMed", "source_type": "label"},
                    {"source": "Lexicomp", "source_type": "guideline"},
                ],
                intervention_confidence=cardiovascular_confidence,
                intervention_source=cardiovascular_source,
            ),
            _outcome_metadata(
                label="Kidney protection",
                direction="Higher" if added_sglt2 else "Unchanged",
                evidence_strength="★★★★★",
                time_to_benefit="3 months",
                evidence_basis=[
                    {"source": "ADA Standards of Care", "source_type": "guideline"},
                    {"source": "KDIGO", "source_type": "guideline"},
                    {"source": "FDA DailyMed", "source_type": "label"},
                ],
                intervention_confidence=kidney_confidence,
                intervention_source=kidney_source,
            ),
        ],
        "pill_burden": {
            "current": current.get("tablets_per_day"),
            "projected": projected.get("tablets_per_day"),
        },
        "monthly_cost": {
            "current": current.get("monthly_cost"),
            "projected": projected.get("monthly_cost"),
            "savings": projected.get("monthly_cost_savings"),
        },
        "optimization_score": {
            "current": current.get("overall_score"),
            "projected": projected.get("overall_score"),
        },
        "score_explanation": {
            "components": component_explanations,
            "drivers": score_drivers,
        },
        "evidence_confidence": compute_recommendation_confidence([
            {"source": "FDA DailyMed", "source_type": "label"},
            {"source": "ADA Standards of Care", "source_type": "guideline"},
            {"source": "ACC/AHA antithrombotic guidance", "source_type": "guideline"},
        ]),
    }


def format_expected_clinical_outcomes_text(report: dict) -> str:
    if not report:
        return ""

    title = report.get("title", "Expected Clinical Outcomes")
    lines = [title, "=" * len(title), "", "Expected Outcomes", ""]

    lines.append("Medication Safety")
    lines.append("")
    lines.append(report.get("medication_safety_stars") or "★★★☆☆")
    lines.append("")

    for item in report.get("outcomes") or []:
        direction = item.get("direction") or "Unchanged"
        arrow = "↑" if direction == "Higher" else "↓" if direction == "Lower" else "→"
        lines.append(item.get("label") or "Outcome")
        lines.append(f"{arrow} {direction}")
        if item.get("detail"):
            lines.append(f"  ({item['detail']})")
        lines.append(f"  Evidence quality: {item.get('evidence_strength') or '★★★☆☆'}")
        confidence = item.get("recommendation_confidence") or {}
        if confidence.get("percent") is not None:
            lines.append(
                f"  Outcome confidence: {confidence['percent']:g}% ({confidence.get('label') or ''})"
            )
            if item.get("confidence_derived_from"):
                lines.append(f"    Based on: {item['confidence_derived_from']}")
        certainty = item.get("evidence_certainty")
        if certainty:
            lines.append(f"  Evidence certainty: {certainty}")
        lines.append(f"  Expected time to benefit: {item.get('time_to_benefit') or 'Varies'}")
        lines.append("")

    pills = report.get("pill_burden") or {}
    if pills.get("current") is not None and pills.get("projected") is not None:
        lines.append(f"Pill burden: {pills['current']} → {pills['projected']} tablets/day")
        lines.append("")

    cost = report.get("monthly_cost") or {}
    if cost.get("savings") is not None and cost.get("savings") > 0:
        lines.append(f"Medication cost: ↓ ${cost['savings']:g}/month estimated savings")
    elif cost.get("current") is not None and cost.get("projected") is not None:
        lines.append(f"Medication cost: ${cost['current']:g} → ${cost['projected']:g}/month")
    lines.append("")

    score = report.get("optimization_score") or {}
    if score.get("current") is not None and score.get("projected") is not None:
        delta = round(score["projected"] - score["current"], 1)
        lines.append(
            f"Optimization score: {score['current']:g} → {score['projected']:g} (+{delta:g})"
        )
        lines.append("")

    derived_confidences = [
        (item.get("recommendation_confidence") or {}).get("percent")
        for item in report.get("outcomes") or []
        if item.get("confidence_derived_from") and (item.get("recommendation_confidence") or {}).get("percent") is not None
    ]
    if derived_confidences:
        overall_percent = max(derived_confidences)
        from backend.services.reports.evidence_provenance import confidence_label_from_percent
        lines.append(
            f"Overall outcome confidence: {overall_percent:g}% ({confidence_label_from_percent(overall_percent)})"
        )
        lines.append("  (Highest linked intervention confidence across projected outcomes)")
        lines.append("")
    else:
        confidence = report.get("evidence_confidence") or {}
        if confidence.get("percent") is not None:
            lines.append(
                f"Recommendation confidence: {confidence['percent']:g}% ({confidence.get('label') or ''})"
            )
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"
