"""Geriatric safety catalog accessors — static knowledge only."""

from __future__ import annotations

from backend.reference_db import load_geriatric_safety_rules_catalog
from backend.services.knowledge.geriatric_rules import GERIATRIC_COVERAGE_NOTE


def load_geriatric_safety_catalog() -> dict:
    return load_geriatric_safety_rules_catalog()


def geriatric_coverage_note() -> str:
    return GERIATRIC_COVERAGE_NOTE
