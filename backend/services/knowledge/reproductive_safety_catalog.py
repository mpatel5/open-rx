"""Reproductive safety catalog accessors — static knowledge only."""

from __future__ import annotations

from backend.services.evidence.mothertobaby import ATTRIBUTION as MOTHERTOBABY_ATTRIBUTION  # noqa: F401 — re-export
from backend.services.knowledge.reproductive_safety_rules import (
    MISSING_PREGNANCY_SAFETY_NOTE,
    REPRODUCTIVE_SAFETY_COVERAGE_NOTE,
)

FACT_SHEETS_INDEX = "https://mothertobaby.org/fact-sheets/"


def mothertobaby_source_name() -> str:
    return MOTHERTOBABY_ATTRIBUTION


def missing_pregnancy_safety_note() -> str:
    return MISSING_PREGNANCY_SAFETY_NOTE


def reproductive_safety_coverage_note() -> str:
    return REPRODUCTIVE_SAFETY_COVERAGE_NOTE
