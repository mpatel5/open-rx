"""Static hepatic dosing knowledge — rule types, cues, and clinical boundaries.

No patient logic. No finding emission.
"""

from __future__ import annotations

HEPATIC_LABEL_RULE_TYPES = frozenset({
    "hepatic",
    "label_reference",
})

HEPATIC_OVERRIDE_FAMILY = "hepatic"

HEPATIC_ADJUSTMENT_FAMILIES = frozenset({
    "hepatic",
})

MISSING_HEPATIC_LABS_NOTE = (
    "Add bilirubin, albumin, INR (+ ascites/encephalopathy grades) for hepatic dose guidance."
)

MISSING_CHILD_PUGH_NOTE = (
    "Child-Pugh hepatic override rules require cirrhosis context and full Child-Pugh inputs."
)

HEPATIC_COVERAGE_NOTE = "Hepatic rules parsed from FDA DailyMed SPL labels."

SKIPPED_HEPATIC_SEVERITIES = frozenset({
    "none",
    "mild",
})

DOSE_GUIDANCE_ACTIONS = frozenset({
    "reduce_dose",
    "extend_interval",
    "avoid_or_reduce",
    "monitor",
    "review_label",
    "review",
    "no_adjustment",
})
