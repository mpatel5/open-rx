"""MOS™ — Medication Optimization Score as a first-class product surface."""

from __future__ import annotations

from datetime import date

MOS_BRAND = "MOS™"
MOS_FULL_NAME = "Medication Optimization Score"
MOS_VERSION = "v1"

COMPONENT_ORDER = (
    "Safety",
    "Guidelines",
    "Monitoring",
    "Cost",
    "Pill burden",
)

_COMPONENT_KEY_MAP = {
    "Safety": "Safety",
    "Guidelines": "Guidelines",
    "Monitoring": "Monitoring",
    "Cost": "Cost",
    "Pill burden": "PillBurden",
    "PillBurden": "Pill burden",
}


def _parse_visit_date(value: str | None) -> str | None:
    if not value:
        return None
    return str(value)[:10]


def _visit_label(index: int, visit_date: str | None = None) -> str:
    if visit_date:
        return f"Visit {index} ({visit_date})"
    return f"Visit {index}"


def build_mos_trend(
    current_score: float | int | None,
    *,
    patient: dict | None = None,
    visit_date: str | None = None,
    prior_history: list[dict] | None = None,
) -> list[dict]:
    """Build longitudinal MOS series — prior visits plus the current encounter."""
    history: list[dict] = []
    for entry in prior_history or (patient or {}).get("mos_history") or []:
        score = entry.get("score")
        if score is None:
            continue
        history.append({
            "visit": entry.get("visit") or len(history) + 1,
            "visit_date": _parse_visit_date(entry.get("visit_date")),
            "score": round(float(score), 1),
            "label": entry.get("label") or _visit_label(entry.get("visit") or len(history) + 1, entry.get("visit_date")),
        })

    if current_score is not None:
        visit_index = len(history) + 1
        current_date = _parse_visit_date(visit_date) or date.today().isoformat()
        if not history or history[-1].get("score") != round(float(current_score), 1):
            history.append({
                "visit": visit_index,
                "visit_date": current_date,
                "score": round(float(current_score), 1),
                "label": _visit_label(visit_index, current_date),
                "current": True,
            })
        elif history:
            history[-1]["current"] = True
            history[-1]["visit_date"] = history[-1].get("visit_date") or current_date

    return history


def enrich_mos_payload(
    mos: dict | None,
    *,
    patient: dict | None = None,
    visit_date: str | None = None,
    prior_history: list[dict] | None = None,
    data_completeness: dict | None = None,
) -> dict:
    """Attach MOS™ product identity, display labels, and trend series."""
    payload = dict(mos or {})
    components = dict(payload.get("components") or {})
    display_components: dict[str, float] = {}
    for label in COMPONENT_ORDER:
        key = _COMPONENT_KEY_MAP.get(label, label)
        if key in components:
            display_components[label] = float(components[key])

    score = payload.get("score")
    trend = build_mos_trend(
        score,
        patient=patient,
        visit_date=visit_date,
        prior_history=prior_history,
    )

    payload.update({
        "brand": MOS_BRAND,
        "name": MOS_FULL_NAME,
        "version": MOS_VERSION,
        "display_components": display_components,
        "component_order": list(COMPONENT_ORDER),
        "trend": trend,
        "current_visit": next((item for item in reversed(trend) if item.get("current")), trend[-1] if trend else None),
    })

    if data_completeness is not None:
        completeness_pct = data_completeness.get("completeness_pct")
        confidence = data_completeness.get("confidence_level") or "high"
        payload["data_completeness_pct"] = completeness_pct
        payload["confidence"] = confidence
        payload["reliability"] = data_completeness.get("reliability")
        payload["provisional"] = not data_completeness.get("complete", True)
        if payload.get("provisional"):
            payload["confidence_note"] = (
                f"Provisional — based on {completeness_pct:g}% data completeness; "
                "confirm missing labs/demographics before acting on MOS."
            )

    return payload


def format_mos_hero(mos: dict | None) -> list[str]:
    """Prominent MOS™ block for Executive Summary."""
    if not mos or mos.get("score") is None:
        return []

    score = mos.get("score")
    lines = [
        MOS_BRAND,
        "=" * len(MOS_BRAND),
        "",
        f"{MOS_FULL_NAME}  ·  {score:g} / 100",
    ]

    confidence = mos.get("confidence")
    if confidence:
        completeness = mos.get("data_completeness_pct")
        detail = f" (data completeness {completeness:g}%)" if completeness is not None else ""
        lines.append(f"Assessment Confidence: {str(confidence).title()}{detail}")
    if mos.get("reliability"):
        lines.append(f"Recommendation Reliability: {str(mos['reliability']).title()}")
    if mos.get("confidence_note"):
        lines.append(mos["confidence_note"])

    lines.extend([
        "",
        "Components",
        "----------",
    ])

    components = mos.get("display_components") or mos.get("components") or {}
    peak = max(components.values()) if components else max(float(score), 1)
    peak = max(peak, 1)

    from backend.services.reports.presentation_engine import format_mos_bar

    for label in mos.get("component_order") or COMPONENT_ORDER:
        value = components.get(label)
        if value is None:
            key = _COMPONENT_KEY_MAP.get(label, label)
            value = (mos.get("components") or {}).get(key)
        if value is not None:
            lines.append(format_mos_bar(label, float(value), max_value=peak))

    trend = mos.get("trend") or []
    if len(trend) > 1:
        lines.extend(["", "Trend", "-----", ""])
        for index, point in enumerate(trend):
            marker = "  ← current" if point.get("current") else ""
            label = point.get("label") or _visit_label(point.get("visit") or index + 1, point.get("visit_date"))
            lines.append(f"{label:<24}{point.get('score'):g}{marker}")
            if index < len(trend) - 1:
                lines.append("   ↓")

    lines.append("")
    return lines


def format_mos_visual(mos: dict | None) -> list[str]:
    """Backward-compatible alias — prefer format_mos_hero in new layouts."""
    return format_mos_hero(mos)
