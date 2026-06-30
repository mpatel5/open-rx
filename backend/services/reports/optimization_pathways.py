"""Preview scaffolding for multi-objective regimen pathways (Patient Digital Twin)."""

from __future__ import annotations


def _change_summary(changes: list[dict], *, keywords: tuple[str, ...]) -> list[str]:
    summaries: list[str] = []
    for change in changes:
        blob = " ".join(
            str(change.get(key) or "")
            for key in ("medication", "action", "rationale", "replacement")
        ).lower()
        if any(keyword in blob for keyword in keywords):
            med = change.get("medication") or "Medication"
            action = (change.get("action") or "change").replace("_", " ")
            summaries.append(f"{action.title()} {med}")
    return summaries


def build_optimization_pathways_preview(
    *,
    recommended_regimen: dict | None = None,
    cost_optimization_report: dict | None = None,
    optimization_projection: dict | None = None,
) -> dict:
    """Preview four optimization pathways — full multi-objective solver is future work."""
    changes = (recommended_regimen or {}).get("changes") or []
    projected = (optimization_projection or {}).get("projected") or {}
    cost = cost_optimization_report or {}

    pathways = [
        {
            "id": "lowest_bleeding_risk",
            "label": "Lowest bleeding risk",
            "status": "preview",
            "priority": "Safety",
            "changes": _change_summary(changes, keywords=("ibuprofen", "aspirin", "warfarin", "bleeding")),
            "projected_score": projected.get("overall_score"),
        },
        {
            "id": "lowest_cost",
            "label": "Lowest cost",
            "status": "preview",
            "priority": "Cost",
            "changes": [
                row.get("label") or f"Save ~${row.get('monthly_savings'):g}/mo"
                for row in (cost.get("savings_opportunities") or [])[:3]
                if row.get("monthly_savings")
            ],
            "projected_monthly_cost": cost.get("projected_monthly_regimen_cost"),
        },
        {
            "id": "best_guideline_adherence",
            "label": "Best guideline adherence",
            "status": "preview",
            "priority": "Guidelines",
            "changes": _change_summary(changes, keywords=("sglt2", "empagliflozin", "glipizide", "guideline")),
        },
        {
            "id": "fewest_pills",
            "label": "Fewest pills",
            "status": "preview",
            "priority": "Pill burden",
            "changes": _change_summary(changes, keywords=("simvastatin", "zolpidem", "duplicate", "deprescribe")),
            "projected_tablets_per_day": projected.get("tablets_per_day"),
        },
    ]

    return {
        "title": "Optimization Pathways (preview)",
        "status": "preview",
        "note": (
            "Multi-objective pathway optimization is in preview. A future release will "
            "compute Pareto-optimal regimens for cost, safety, guidelines, and pill burden."
        ),
        "pathways": pathways,
    }


def format_optimization_pathways_text(report: dict | None) -> list[str]:
    preview = report or {}
    pathways = preview.get("pathways") or []
    if not pathways:
        return []

    title = preview.get("title") or "Optimization Pathways"
    lines = [title, "=" * len(title), "", preview.get("note") or "", ""]
    for pathway in pathways:
        lines.append(pathway.get("label") or pathway.get("id") or "Pathway")
        for change in pathway.get("changes") or []:
            lines.append(f"  • {change}")
        if pathway.get("projected_score") is not None:
            lines.append(f"  Score: {pathway['projected_score']:g}")
        if pathway.get("projected_monthly_cost") is not None:
            lines.append(f"  Est. monthly cost: ${pathway['projected_monthly_cost']:g}")
        if pathway.get("projected_tablets_per_day") is not None:
            lines.append(f"  Pills/day: {pathway['projected_tablets_per_day']}")
        lines.append("")
    return lines
