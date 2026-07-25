"""Hepatic dosing rule catalog accessors — static knowledge only."""

from __future__ import annotations

from backend.dose_rule_db import (
    dose_rules_for_ingredients,
    ensure_dose_rule_db,
    ensure_rules_for_medications,
    load_dose_documents,
)
from backend.reference_db import ensure_reference_db, load_all_override_rules


def ensure_hepatic_dose_catalog() -> None:
    ensure_dose_rule_db()
    ensure_reference_db()


def ensure_rules_for_regimen(medications: list[dict], *, skip_rules_ensure: bool = False) -> None:
    if skip_rules_ensure:
        return
    ensure_rules_for_medications(medications)


def load_hepatic_dose_documents() -> dict:
    return load_dose_documents()


def label_rules_for_regimen_ingredients(ingredients: set[str]) -> list[dict]:
    if not ingredients:
        return []
    return dose_rules_for_ingredients(ingredients)


def hepatic_override_rules() -> list[dict]:
    return [rule for rule in load_all_override_rules() if rule.get("family") == "hepatic"]
