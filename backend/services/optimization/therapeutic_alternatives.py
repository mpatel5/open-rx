"""
Deprecated compatibility shim.

Import catalog evaluation from ``backend.services.recommendations.catalog``.
Family #13 (``backend.services.recommendations``) is the sole production attach path.
"""

from __future__ import annotations

from backend.services.recommendations.catalog import (
    drug_classes_for_medication,
    suggest_therapeutic_alternatives,
)

__all__ = [
    "drug_classes_for_medication",
    "suggest_therapeutic_alternatives",
]
