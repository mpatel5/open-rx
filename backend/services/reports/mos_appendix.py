"""Citeable Medication Optimization Score (MOS) appendix for prescriber reports."""

from __future__ import annotations

from backend.services.reports.mos_product import MOS_BRAND, MOS_FULL_NAME, MOS_VERSION

MOS_COMPONENT_WEIGHTS = [
    {"label": "Safety", "weight_pct": 50},
    {"label": "Cost", "weight_pct": 25},
    {"label": "Pill burden", "weight_pct": 25},
]

MOS_PENALTY_CATEGORIES = [
    {"id": "interactions", "label": "Interactions"},
    {"id": "contraindications", "label": "Contraindications"},
    {"id": "renal_dosing", "label": "Renal dosing"},
    {"id": "hepatic_dosing", "label": "Hepatic dosing"},
    {"id": "duplicate_therapy", "label": "Duplicate therapy"},
    {"id": "beers_medications", "label": "Beers medications"},
    {"id": "guideline_gaps", "label": "Guideline gaps"},
]


def format_mos_appendix_text(
    optimization_report: dict | None = None,
    *,
    methodology: dict | None = None,
) -> list[str]:
    """Dedicated MOS appendix — citeable as 'We used the OpenRx MOS.'"""
    opt = optimization_report or {}
    method = methodology or opt.get("publishable_methodology") or {}
    overall = method.get("overall_score") or opt.get("overall_score")
    components = method.get("components") or []
    applied = method.get("safety_penalties_applied") or (
        (opt.get("safety_details") or {}).get("score_breakdown") or []
    )

    title = f"{MOS_BRAND} — {MOS_FULL_NAME}"
    lines = [
        title,
        "=" * len(title),
        "",
        (
            f"The OpenRx {MOS_BRAND} ({MOS_FULL_NAME}) is a weighted composite (0–100) "
            "of regimen safety, guideline alignment, monitoring burden, cost proxy, "
            "and pill burden. Safety starts at 100 and subtracts penalties for clinical risks."
        ),
        "",
        "Components",
        "----------",
    ]

    for row in MOS_COMPONENT_WEIGHTS:
        label = row["label"]
        weight = row["weight_pct"]
        earned_row = next((c for c in components if c.get("label") == label), None)
        if earned_row and earned_row.get("subscore") is not None:
            lines.append(f"  {label}: {weight}% (subscore {earned_row['subscore']:g}/100)")
        else:
            lines.append(f"  {label}: {weight}%")

    if overall is not None:
        lines.extend(["", f"Overall MOS this case: {overall:g} / 100", ""])

    lines.extend([
        "Penalties (safety subscore)",
        "---------------------------",
    ])
    for item in MOS_PENALTY_CATEGORIES:
        lines.append(f"  • {item['label']}")

    if applied:
        lines.extend(["", "Penalties applied this case:", ""])
        for item in applied:
            lines.append(f"  • {item.get('label')}: −{item.get('penalty')}")

    for equation in method.get("equations") or []:
        lines.append(f"  {equation}")

    lines.extend([
        "",
        f"Citation: OpenRx {MOS_BRAND} ({MOS_FULL_NAME}) {MOS_VERSION}.",
        "",
    ])
    return lines
