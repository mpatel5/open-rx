"""Lactation guidance catalog accessors — static knowledge only (JSON catalog retired)."""

from __future__ import annotations

from backend.services.evidence.lactmed import LACTMED_ATTRIBUTION
from backend.services.evidence.mothertobaby import ATTRIBUTION as MOTHERTOBABY_ATTRIBUTION
from backend.services.knowledge.lactation_rules import COVERAGE_NOTE, MISSING_BREASTFEEDING_NOTE


def load_curated_lactation_rules() -> dict:
    """Retired — lactation findings come from LactMed, MotherToBaby, and DailyMed labels."""
    return {
        "catalog_version": 0,
        "rules": [],
        "triggers": {},
    }


def lactmed_source_name() -> str:
    return LACTMED_ATTRIBUTION


def mothertobaby_source_name() -> str:
    return MOTHERTOBABY_ATTRIBUTION


def missing_breastfeeding_note() -> str:
    return MISSING_BREASTFEEDING_NOTE


def coverage_note() -> str:
    return COVERAGE_NOTE
