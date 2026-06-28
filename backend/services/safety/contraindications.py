"""
Contraindication screening — disabled in API-only mode.

Condition–drug contraindication rules had no public sync API. Use FDA DailyMed
labels and allergy scanning instead.
"""

from __future__ import annotations

from backend.services.safety.allergies import _get_ingredients, _normalize


def load_contraindication_rules() -> list[dict]:
    return []


def check_contraindications(medications: list[dict], patient: dict | None = None) -> dict:
    return {
        "contraindication_count": 0,
        "overall_severity": "none",
        "contraindications": [],
        "coverage_note": (
            "Society contraindication rules removed (no public API). "
            "Use FDA DailyMed labels and allergy conflict checks."
        ),
    }

