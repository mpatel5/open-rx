"""Curated contraindication catalog accessors — static knowledge only."""

from __future__ import annotations

from backend.reference_db import load_contraindication_critical_catalog


def load_contraindication_catalog() -> dict:
    return load_contraindication_critical_catalog()


def load_contraindication_rules() -> list[dict]:
    """Drug-specific curated rules retired — contraindications come from DailyMed labels."""
    return []


def trigger_definitions(catalog: dict) -> dict[str, dict]:
    return catalog.get("triggers") or {}


def label_keywords(catalog: dict, trigger_id: str) -> tuple[str, ...]:
    trigger = trigger_definitions(catalog).get(trigger_id) or {}
    return tuple(trigger.get("label_keywords") or [])


def trigger_recommendation(catalog: dict, trigger_id: str) -> str:
    trigger = trigger_definitions(catalog).get(trigger_id) or {}
    if trigger.get("recommendation"):
        return str(trigger["recommendation"])
    return f"Avoid use when {trigger_id.replace('_', ' ')} is present."


def trigger_display(catalog: dict, trigger_id: str) -> str:
    trigger = trigger_definitions(catalog).get(trigger_id) or {}
    if trigger.get("description"):
        return str(trigger["description"])
    return trigger_id.replace("_", " ").title()
