"""Deprescribing finding family — sole producer for deprescribing findings.

Commit 2 wires an empty, schema-valid report. Clinical synthesis and knowledge
rules land in later commits; the legacy optimization producer remains unchanged.
"""

from __future__ import annotations

from typing import Any

EMPTY_DEPRESCRIBING_REPORT: dict[str, Any] = {
    "deprescribing_finding_count": 0,
    "overall_severity": "none",
    "findings": [],
    "recommendations": [],
    "metadata": {
        "status": "not_implemented",
        "producer": "clinical_intelligence",
    },
    "coverage_note": (
        "Deprescribing Clinical Intelligence stage is wired; synthesis lands in a later commit."
    ),
}


def build_deprescribing_report(
    *,
    patient: dict[str, Any] | None = None,
    medications: list[dict[str, Any]] | None = None,
    risk_calculators: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return an empty, schema-valid deprescribing report (behaviorally inert)."""
    del patient, medications, risk_calculators
    return dict(EMPTY_DEPRESCRIBING_REPORT)
