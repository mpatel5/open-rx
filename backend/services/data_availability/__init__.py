"""Data Availability Layer.

Gives every clinical engine a shared way to express the difference between
"no evidence of a problem" and "no data to evaluate the problem" — two very
different clinical situations that must never be conflated.
"""

from backend.services.data_availability.contract import (
    AssessmentStatus,
    Availability,
)
from backend.services.data_availability.patient_data import (
    breastfeeding_status,
    has_lab,
    has_renal_function,
    pregnancy_applicable,
    pregnancy_status,
)
from backend.services.data_availability.completeness import (
    build_data_completeness_report,
)
from backend.services.data_availability.consistency import (
    build_consistency_report,
    conflicted_critical_labs,
)

__all__ = [
    "AssessmentStatus",
    "Availability",
    "breastfeeding_status",
    "build_consistency_report",
    "conflicted_critical_labs",
    "build_data_completeness_report",
    "has_lab",
    "has_renal_function",
    "pregnancy_applicable",
    "pregnancy_status",
]
