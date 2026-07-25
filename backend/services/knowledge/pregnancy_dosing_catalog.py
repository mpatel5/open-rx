"""Pregnancy dose-adjustment rule catalog accessors — static knowledge only."""

from __future__ import annotations

from backend.dose_rule_db import ensure_rules_for_medications, load_dose_documents
from backend.reference_db import ensure_reference_db, load_all_override_rules
from backend.services.knowledge.pregnancy_dosing_rules import PREGNANCY_OVERRIDE_FAMILY


def ensure_pregnancy_dose_catalog() -> None:
    ensure_reference_db()


def ensure_rules_for_regimen(medications: list[dict], *, skip_rules_ensure: bool = False) -> None:
    if skip_rules_ensure:
        return
    ensure_rules_for_medications(medications)


def load_pregnancy_dose_documents() -> dict:
    return load_dose_documents()


def pregnancy_override_rules() -> list[dict]:
    return [
        rule for rule in load_all_override_rules()
        if rule.get("family") == PREGNANCY_OVERRIDE_FAMILY
    ]
