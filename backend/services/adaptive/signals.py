"""Extract structured medication knowledge signals from DailyMed label text.

Signals are keyword/pattern detections against labeling sections — not
medication-specific interview workflows.
"""

from __future__ import annotations

import re
from typing import Any

# Strong pregnancy risk language (contraindication / boxed-style).
_PREGNANCY_STRONG = (
    "contraindicated in pregnancy",
    "contraindicated during pregnancy",
    "do not use in pregnancy",
    "do not use during pregnancy",
    "embryo-fetal toxicity",
    "embryofetal toxicity",
    "teratogenic",
    "teratogen",
    "abortifacient",
    "verify pregnancy status",
    "pregnancy test",
    "females of reproductive potential",
)

_PREGNANCY_GENERAL = (
    "pregnancy",
    "pregnant",
    "fetal",
    "trimester",
)

_HEPATIC = (
    "hepatotoxicity",
    "hepatic toxicity",
    "liver toxicity",
    "hepatic failure",
    "liver failure",
    "hepatic impairment",
    "liver disease",
    "transaminase",
    "aminotransferase",
    "elevated liver",
    "monitor liver",
    "liver function test",
    "hepatic enzyme",
    "alanine aminotransferase",
    "aspartate aminotransferase",
)

_MYELO = (
    "bone marrow suppression",
    "bone marrow toxicity",
    "myelosuppression",
    "pancytopenia",
    "neutropenia",
    "thrombocytopenia",
    "aplastic anemia",
    "severe hematologic",
)

_RENAL = (
    "renal impairment",
    "renal dosing",
    "dose adjust",
    "dosage adjustment",
    "creatinine clearance",
    "crcl",
    "egfr",
    "severe renal",
    "end-stage renal",
    "dialysis",
    "kidney impairment",
)

_LACTATION = (
    "lactation",
    "breastfeeding",
    "breast feeding",
    "nursing mothers",
    "nursing mother",
)

_ACUTE_THERAPY = (
    "duration of therapy",
    "days of therapy",
    "for 3 days",
    "for 5 days",
    "for 7 days",
    "for 10 days",
    "for 14 days",
    "complete the full course",
    "urinary tract infection",
    "bacterial infection",
    "skin infection",
    "acute bacterial",
)

# Indication only when labeling implies course/dose varies by treated condition.
_INDICATION_DEPENDENT = (
    "depending on the indication",
    "depending upon the indication",
    "based on the indication",
    "for the treatment of",
    "indicated for the treatment",
    "dosage and administration varies",
    "dose depends on",
    "uncomplicated urinary tract infection",
    "complicated urinary tract infection",
    "skin and skin structure",
    "community acquired pneumonia",
    "community-acquired pneumonia",
)


def _blob(sections: dict[str, Any] | None, extra_text: str | None = None) -> str:
    parts: list[str] = []
    for key in (
        "boxed_warning",
        "contraindications",
        "warnings",
        "hypersensitivity",
        "lactation",
        "dosing_excerpt",
    ):
        value = (sections or {}).get(key)
        if isinstance(value, list):
            parts.extend(str(item) for item in value if item)
        elif value:
            parts.append(str(value))
    if extra_text:
        parts.append(extra_text)
    return re.sub(r"\s+", " ", " ".join(parts)).lower()


def _has_any(text: str, needles: tuple[str, ...]) -> bool:
    return any(n in text for n in needles)


def extract_label_signals(
    sections: dict[str, Any] | None,
    *,
    extra_text: str | None = None,
    curated_triggers: set[str] | None = None,
) -> dict[str, Any]:
    """Return structured signals inferred from DailyMed labeling text."""
    text = _blob(sections, extra_text)
    # curated_triggers retained for call-site compat; always empty in production.
    curated = curated_triggers or set()

    boxed = bool((sections or {}).get("boxed_warning"))
    pregnancy_from_label = _has_any(text, _PREGNANCY_STRONG) or (
        boxed and _has_any(text, _PREGNANCY_GENERAL)
    )
    pregnancy = pregnancy_from_label or ("pregnancy" in curated)

    hepatic = _has_any(text, _HEPATIC) or ("hepatic_impairment" in curated)
    myelosuppression = _has_any(text, _MYELO)
    renal = _has_any(text, _RENAL) or ("severe_renal_impairment" in curated) or ("anuria" in curated)
    lactation = _has_any(text, _LACTATION) or ("lactation" in curated)
    acute_therapy = _has_any(text, _ACUTE_THERAPY)
    indication_dependent = _has_any(text, _INDICATION_DEPENDENT)

    return {
        "pregnancy_risk": pregnancy,
        "hepatotoxicity": hepatic,
        "myelosuppression": myelosuppression,
        "renal_dosing": renal,
        "lactation_risk": lactation,
        "boxed_warning": boxed,
        "acute_therapy": acute_therapy,
        "indication_dependent": indication_dependent,
        "has_label_text": bool(text.strip()),
        "curated_triggers": sorted(curated),
    }
