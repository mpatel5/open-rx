"""Static pregnancy dose-adjustment knowledge — rule types, cues, and boundaries.

No patient logic. No finding emission.

Reproductive safety narrative (MotherToBaby, fetal-risk text) is out of scope —
owned by the separate pregnancy safety track, not this module.
"""

from __future__ import annotations

PREGNANCY_OVERRIDE_FAMILY = "pregnancy_dose"

PREGNANCY_ADJUSTMENT_FAMILIES = frozenset({
    "pregnancy_dose",
})

MISSING_PREGNANCY_NOTE = (
    "Pregnancy dose guidance applies when pregnancy is documented."
)

PREGNANCY_COVERAGE_NOTE = (
    "Pregnancy dose rules from curated clinical_dose_overrides.json."
)

# Dose-adjustment actions owned by this family (not contraindication prohibitions).
DOSE_ADJUSTMENT_ACTIONS = frozenset({
    "switch_therapy",
    "increase_monitoring",
    "intensify_monitoring",
    "reduce_dose",
    "increase_dose",
    "uptitrate",
    "review_label",
    "review",
    "monitor",
})

# Filtered to Contraindications family at CI producer boundary.
CONTRAINDICATION_OWNED_ACTIONS = frozenset({
    "contraindicated",
    "avoid",
    "avoid_or_tdm",
})

REVIEW_ACTIONS = frozenset({
    "review_label",
    "review",
    "monitor",
})

TRIMESTER_KEYS = frozenset({
    "pregnancy_trimester",
    "gestational_age_weeks",
    "estimated_delivery_date",
})
