"""Renal dosing rule catalog accessors — static knowledge only."""

from __future__ import annotations

from backend.dose_rule_db import (
    dose_rule_db_stats,
    dose_rules_for_ingredients,
    ensure_dose_rule_db,
    ensure_rules_for_medications,
    load_dose_documents,
)


def ensure_renal_dose_catalog() -> None:
    ensure_dose_rule_db()


def ensure_rules_for_regimen(medications: list[dict], *, skip_rules_ensure: bool = False) -> None:
    if skip_rules_ensure:
        return
    ensure_rules_for_medications(medications)


def load_renal_dose_documents() -> dict:
    return load_dose_documents()


def catalog_stats() -> dict:
    return dose_rule_db_stats()


def rules_for_regimen_ingredients(ingredients: set[str]) -> list[dict]:
    if not ingredients:
        return []
    return dose_rules_for_ingredients(ingredients)
