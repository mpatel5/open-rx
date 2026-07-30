"""Shared clinical terminology definitions for prescriber and investor-facing reports."""

from __future__ import annotations

CLINICAL_TERM_DEFINITIONS: list[dict[str, str]] = [
    {
        "term": "Evidence certainty",
        "definition": (
            "How strong the underlying literature and labeling are for this topic — "
            "independent of any one patient."
        ),
    },
    {
        "term": "Recommendation confidence",
        "definition": (
            "How confident OpenRx is that this specific recommendation applies to "
            "THIS patient, given evidence quality, source agreement, available labs, "
            "and data completeness."
        ),
    },
    {
        "term": "Medication Optimization Score (MOS)",
        "definition": (
            "A weighted composite (0–100) of safety, cost proxy, and pill burden "
            "for the current or proposed regimen."
        ),
    },
]


def format_clinical_definitions_block() -> list[str]:
    lines = [
        "Clinical Terminology",
        "===================",
        "",
    ]
    for item in CLINICAL_TERM_DEFINITIONS:
        lines.append(f"{item['term']}: {item['definition']}")
        lines.append("")
    return lines
