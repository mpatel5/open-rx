"""Extract explainability fields from curated JSON and source payloads only."""

from __future__ import annotations

from typing import Any

POTENTIAL_CONSEQUENCE_KEYS = (
    "potential_consequence",
    "consequence",
    "clinical_significance",
    "risk",
    "reason",
)

MONITORING_KEYS = ("monitoring",)

FOLLOW_UP_KEYS = ("follow_up", "followup", "follow_up_plan")

ALTERNATIVE_ITEM_KEYS = (
    "alternative",
    "suggestion",
    "context",
    "caution",
    "reference_url",
    "starting_dose",
    "suggested_dose",
    "monitoring",
    "frequency",
)


def _first_text(source: dict, keys: tuple[str, ...]) -> str | None:
    for key in keys:
        value = source.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return None


def _monitoring_from_dose_suggestions(suggestions: list[dict]) -> list[str]:
    lines: list[str] = []
    for item in suggestions:
        monitoring = item.get("monitoring")
        if monitoring and str(monitoring).strip():
            lines.append(str(monitoring).strip())
    return lines


def _alternatives_from_dose_suggestions(suggestions: list[dict]) -> list[dict]:
    alternatives: list[dict] = []
    for item in suggestions:
        alternative = item.get("alternative")
        if not alternative:
            continue
        entry: dict[str, Any] = {"alternative": alternative}
        suggestion = item.get("suggestion")
        if not suggestion:
            suggestion = item.get("suggested_dose") or item.get("starting_dose")
        if suggestion:
            entry["suggestion"] = str(suggestion).strip()
        for key in ALTERNATIVE_ITEM_KEYS:
            if key in {"alternative", "suggestion"}:
                continue
            if item.get(key):
                entry[key] = item[key]
        alternatives.append(entry)
    return alternatives


def _monitoring_from_alternatives(alternatives: list[dict]) -> list[str]:
    lines: list[str] = []
    for item in alternatives:
        monitoring = item.get("monitoring")
        if monitoring and str(monitoring).strip():
            lines.append(str(monitoring).strip())
    return lines


def _dedupe_lines(lines: list[str]) -> str | None:
    if not lines:
        return None
    ordered = list(dict.fromkeys(lines))
    return "; ".join(ordered)


def explainability_from_source(source: dict | None) -> dict[str, Any]:
    """Return explainability kwargs present on a curated rule or legacy finding dict."""
    source = source or {}
    payload: dict[str, Any] = {}

    potential_consequence = _first_text(source, POTENTIAL_CONSEQUENCE_KEYS)
    if potential_consequence:
        payload["potential_consequence"] = potential_consequence

    monitoring_lines = []
    monitoring = _first_text(source, MONITORING_KEYS)
    if monitoring:
        monitoring_lines.append(monitoring)
    monitoring_lines.extend(_monitoring_from_dose_suggestions(source.get("dose_suggestions") or []))

    alternatives = list(source.get("therapeutic_alternatives") or source.get("alternatives") or [])
    if not alternatives:
        alternatives = _alternatives_from_dose_suggestions(source.get("dose_suggestions") or [])
    monitoring_lines.extend(_monitoring_from_alternatives(alternatives))

    monitoring_text = _dedupe_lines(monitoring_lines)
    if monitoring_text:
        payload["monitoring"] = monitoring_text

    follow_up = _first_text(source, FOLLOW_UP_KEYS)
    if follow_up:
        payload["follow_up"] = follow_up

    if alternatives:
        payload["therapeutic_alternatives"] = alternatives

    return payload


def explainability_kwargs(source: dict | None) -> dict[str, Any]:
    """Keyword args for Finding / emit_finding from a source payload."""
    return explainability_from_source(source)
