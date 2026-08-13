"""Clinician-facing action overlays for validated screening results.

These actions are separate from NIDA score/category labels and never emit a diagnosis.
"""

from __future__ import annotations

from typing import Any

# Non-tobacco/alcohol/marijuana TAPS classes where score >= 1 warrants further assessment
# (NIDA/McNeely guidance). Category label remains the NIDA band; this is an action overlay.
FURTHER_ASSESSMENT_AT_ONE_PLUS = frozenset({
    "cocaine_meth",
    "heroin",
    "opioid_rx",
    "sedative_rx",
    "stimulant_rx",
    "other_recreational",
})

FURTHER_ASSESSMENT_ACTION = (
    "Further assessment recommended. This screening result is not a diagnosis."
)

FURTHER_ASSESSMENT_PROVENANCE = {
    "authority": "NIDA/McNeely",
    "official_source_url": "https://nida.nih.gov/taps2",
    "publication": "McNeely et al., Ann Intern Med. 2016;165:690-699",
    "note": (
        "For selected substance classes, a TAPS score of 1 or higher warrants "
        "further assessment. This recommendation is separate from the NIDA "
        "score category and is not a diagnosis."
    ),
}

DIAGNOSIS_NOT_ASSESSED = "Not assessed by TAPS"
DECLINED_CLINICIAN_LABEL = "Screening declined — no result."

FORBIDDEN_DIAGNOSIS_TERMS = frozenset({
    "substance use disorder",
    "opioid use disorder",
    "addiction",
    "abuse",
    "oud",
    "sud",
})


def build_further_assessment_actions(
    interpretation: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """Return clinician action overlays keyed by dimension; never mutates NIDA labels."""
    interpretation = interpretation or {}
    by_dimension = interpretation.get("by_dimension") or {}
    actions: list[dict[str, Any]] = []
    for dimension_id, detail in by_dimension.items():
        if str(dimension_id) not in FURTHER_ASSESSMENT_AT_ONE_PLUS:
            continue
        if str(detail.get("status") or "") in {"incomplete", "not_assessed"}:
            continue
        try:
            score = int(detail.get("score") if detail.get("score") is not None else -1)
        except (TypeError, ValueError):
            continue
        if score < 1:
            continue
        actions.append(
            {
                "dimension_id": str(dimension_id),
                "nida_category": detail.get("label"),
                "score": score,
                "action": FURTHER_ASSESSMENT_ACTION,
                "provenance": dict(FURTHER_ASSESSMENT_PROVENANCE),
                "separate_from_nida_category": True,
            }
        )
    return actions


def assert_no_forbidden_diagnosis_language(*texts: str | None) -> None:
    joined = " ".join(str(text or "").lower() for text in texts)
    for term in FORBIDDEN_DIAGNOSIS_TERMS:
        if term in joined:
            raise ValueError(f"forbidden_diagnosis_language:{term}")
