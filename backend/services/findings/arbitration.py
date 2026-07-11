"""Hard-stop vs warning arbitration for clinical findings.

OpenRx is primarily a report engine, but consumers (order-entry, approval
workflows, the frontend action list) need a clear gate: which findings must
block an action versus which are advisory.

This module does not change clinical matching — it classifies already-emitted
findings and dispositions into a shared arbitration contract.
"""

from __future__ import annotations

# Categories that are hard stops when severity is high.
_HARD_STOP_CATEGORIES = {
    "contraindication",
    "allergy",
    "allergy_conflict",
}

# Disposition verbs that imply a hard stop regardless of category.
_HARD_STOP_DISPOSITIONS = {
    "stop",
    "hold",
    "temporarily hold",
    "deprescribe",
}

_SEVERITY_RANK = {"critical": 4, "high": 3, "moderate": 2, "low": 1, "needs_review": 1, "none": 0}


def classify_finding(finding: dict) -> str:
    """Return 'hard_stop' or 'warning' for a catalog/finding-style dict."""
    category = (finding.get("category") or finding.get("finding_type") or "").lower()
    severity = (finding.get("severity") or "").lower()
    headline = (finding.get("headline") or "").lower()

    if category in _HARD_STOP_CATEGORIES and _SEVERITY_RANK.get(severity, 0) >= 3:
        return "hard_stop"
    if headline == "contraindicated":
        return "hard_stop"
    if category == "allergy_caution":
        return "warning"
    return "warning"


def classify_disposition(disposition: dict) -> str:
    """Return 'hard_stop' or 'warning' for a medication disposition."""
    verb = (
        disposition.get("disposition")
        or disposition.get("action")
        or ""
    ).strip().lower()
    if verb in _HARD_STOP_DISPOSITIONS:
        return "hard_stop"
    return "warning"


def build_arbitration_report(
    *,
    findings_catalog: dict | list | None = None,
    medication_dispositions: list[dict] | None = None,
) -> dict:
    """Aggregate hard stops and warnings from findings + dispositions."""
    hard_stops: list[dict] = []
    warnings: list[dict] = []

    entries = findings_catalog.values() if isinstance(findings_catalog, dict) else (findings_catalog or [])
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        gate = classify_finding(entry)
        item = {
            "gate": gate,
            "source": "finding",
            "finding_id": entry.get("finding_id") or entry.get("id"),
            "category": entry.get("category") or entry.get("finding_type"),
            "severity": entry.get("severity"),
            "medication": entry.get("medication") or entry.get("display_name"),
            "headline": entry.get("headline"),
            "recommendation": entry.get("recommendation"),
        }
        (hard_stops if gate == "hard_stop" else warnings).append(item)

    for disp in medication_dispositions or []:
        gate = classify_disposition(disp)
        item = {
            "gate": gate,
            "source": "disposition",
            "medication": disp.get("medication"),
            "disposition": disp.get("disposition") or disp.get("action"),
            "reason": disp.get("reason"),
            "priority": disp.get("priority"),
        }
        (hard_stops if gate == "hard_stop" else warnings).append(item)

    return {
        "hard_stop_count": len(hard_stops),
        "warning_count": len(warnings),
        "blocks_action": bool(hard_stops),
        "hard_stops": hard_stops,
        "warnings": warnings,
    }
