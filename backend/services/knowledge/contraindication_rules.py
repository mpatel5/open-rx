"""Static contraindication knowledge — label cues and section identifiers.

No patient logic. No finding emission.
"""

from __future__ import annotations

CONTRAINDICATION_SECTIONS = ("contraindications", "boxed_warning")

CONTRAINDICATION_MARKERS = (
    "contraindicated",
    "contraindication",
    "do not use in",
    "do not use during",
    "do not use ",
    "do not administer to",
    "should not be used in",
    "must not be used in",
    "not recommended in patients with",
    "is contraindicated in",
)

NEGATIVE_CONTRAINDICATION_PHRASES = (
    "not contraindicated",
    "no contraindication",
    "without evidence of clinically significant",
    "no known contraindication",
)

HYPERSENSITIVITY_LABEL_TERMS = (
    "hypersensitivity",
    "allergic reaction",
    "allergy to",
    "history of allergy",
    "anaphylaxis",
)

SEVERITY_PRIORITY = {"high": 3, "moderate": 2, "low": 1}
