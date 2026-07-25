"""Lactation guidance catalog accessors — static knowledge only."""

from __future__ import annotations

from backend.reference_db import load_lactation_rules_catalog
from backend.services.evidence.lactmed import LACTMED_ATTRIBUTION
from backend.services.evidence.mothertobaby import ATTRIBUTION as MOTHERTOBABY_ATTRIBUTION
from backend.services.knowledge.lactation_rules import COVERAGE_NOTE, MISSING_BREASTFEEDING_NOTE


def load_curated_lactation_rules() -> dict:
    """Deprecated curated catalog — fixtures/validation only, not production producer."""
    return load_lactation_rules_catalog()


def lactmed_source_name() -> str:
    return LACTMED_ATTRIBUTION


def mothertobaby_source_name() -> str:
    return MOTHERTOBABY_ATTRIBUTION


def missing_breastfeeding_note() -> str:
    return MISSING_BREASTFEEDING_NOTE


def coverage_note() -> str:
    return COVERAGE_NOTE
