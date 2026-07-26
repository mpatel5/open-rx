"""Governed recommendation rendering for reports and API surfaces."""

from __future__ import annotations

from typing import Any


def _legacy_alternative_from_governed(item: dict[str, Any]) -> dict[str, Any]:
    legacy = item.get("legacyAlternative") or {}
    if legacy:
        return dict(legacy)
    entry = {
        "alternative": item.get("replacementMedication"),
        "suggestion": item.get("providerSummary") or item.get("summary") or item.get("rationale"),
    }
    governance = item.get("governance") or {}
    if governance.get("estimatedRisk"):
        entry["caution"] = governance["estimatedRisk"]
    if governance.get("estimatedBenefit"):
        entry["context"] = governance["estimatedBenefit"]
    return entry


def index_governed_recommendations(
    clinical_recommendations_report: dict[str, Any] | None,
    *,
    surface: str = "provider",
) -> dict[str, list[dict[str, Any]]]:
    """Index governed recommendations by rule_id and supporting finding ids."""
    governed = (clinical_recommendations_report or {}).get("governed") or {}
    index: dict[str, list[dict[str, Any]]] = {}
    for item in governed.get(surface) or []:
        alt = _legacy_alternative_from_governed(item)
        keys: set[str] = set()
        for key in item.get("supportingFindings") or []:
            text = str(key)
            keys.add(text)
            keys.add(text.upper())
            keys.add(text.lower())
        if alt.get("rule_id"):
            keys.add(str(alt["rule_id"]))
        for key in keys:
            index.setdefault(key, []).append(alt)
    return index


def governed_alternatives_for_rule(
    clinical_recommendations_report: dict[str, Any] | None,
    rule_id: str | None,
    *,
    surface: str = "provider",
) -> list[dict[str, Any]]:
    if not rule_id:
        return []
    index = index_governed_recommendations(clinical_recommendations_report, surface=surface)
    alts: list[dict[str, Any]] = []
    seen: set[tuple[str | None, str]] = set()
    for key in {rule_id, rule_id.upper(), rule_id.lower()}:
        for alt in index.get(key) or []:
            token = (alt.get("alternative"), alt.get("suggestion") or "")
            if token in seen:
                continue
            seen.add(token)
            alts.append(alt)
    return alts


def enrich_action_with_governed(
    action: dict[str, Any],
    clinical_recommendations_report: dict[str, Any] | None,
    *,
    surface: str = "provider",
) -> dict[str, Any]:
    if not clinical_recommendations_report:
        return action
    governed_alts = governed_alternatives_for_rule(
        clinical_recommendations_report,
        action.get("rule_id"),
        surface=surface,
    )
    if not governed_alts:
        return action
    enriched = dict(action)
    if not enriched.get("alternatives"):
        enriched["alternatives"] = governed_alts
    governance_items = (clinical_recommendations_report.get("governed") or {}).get(surface) or []
    for item in governance_items:
        supporting = {str(key).upper() for key in (item.get("supportingFindings") or [])}
        rule_id = str(action.get("rule_id") or "").upper()
        if rule_id and rule_id not in supporting:
            continue
        gov = item.get("governance") or {}
        if enriched.get("expected_benefit") is None and gov.get("estimatedBenefit"):
            enriched["expected_benefit"] = gov["estimatedBenefit"]
        if enriched.get("risk_if_ignored") is None and gov.get("estimatedRisk"):
            enriched["risk_if_ignored"] = gov["estimatedRisk"]
        if enriched.get("confidence") is None and gov.get("confidence"):
            enriched["confidence"] = gov["confidence"]
        break
    return enriched
