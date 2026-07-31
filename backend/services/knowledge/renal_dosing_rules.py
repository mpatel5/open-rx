"""Static renal dosing knowledge — rule types, cues, and clinical boundaries.

No patient logic. No finding emission.
"""

from __future__ import annotations

RENAL_RULE_TYPES = frozenset({
    "renal_band",
    "dialysis",
    "label_reference",
})

RENAL_ADJUSTMENT_FAMILIES = frozenset({
    "renal",
    "dialysis",
})

MISSING_RENAL_LABS_NOTE = (
    "Renal dose guidance requires eGFR and/or creatinine with age, sex, and weight."
)

RENAL_COVERAGE_NOTE = "Renal rules parsed from FDA DailyMed SPL labels."

SEVERE_RENAL_CONTRAINDICATION_PHRASES = (
    "severe renal insufficiency",
    "severe renal impairment",
    "do not use in patients with an egfr below 30",
    "do not use in patients with severe renal",
)

SEVERE_RENAL_CONTRAINDICATION_CONTEXT = (
    "severe renal",
    "renal insufficiency",
    "renal impairment",
    "egfr below 30",
    "crcl below 30",
    "crcl less than 30",
)
