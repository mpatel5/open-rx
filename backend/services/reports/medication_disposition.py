"""Unified medication disposition — one final action per medication."""

from __future__ import annotations

import re

from backend.services.reports.clinical_formatting import format_monitoring_line, polish_clinical_display

_PRIORITY_RANK = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}

_DISPOSITION_FROM_ACTION = {
    "continue": "Continue",
    "stop": "Stop",
    "replace": "Stop",
    "deprescribe": "Stop",
    "switch": "Switch",
    "reduce": "Reduce",
    "adjust": "Reduce",
    "add": "Add",
    "review": "Review",
    "confirm indication": "Review",
    "confirm": "Review",
    "temporarily hold": "Hold",
    "hold": "Hold",
}

_DISPOSITION_PRIORITY = {
    "Stop": "High",
    "Hold": "Critical",
    "Reduce": "High",
    "Add": "High",
    "Review": "Medium",
    "Switch": "Medium",
    "Continue": "Low",
}

_DISPOSITION_ICONS = {
    "Stop": "🟥",
    "Reduce": "🟧",
    "Review": "🟨",
    "Hold": "🟦",
    "Continue": "🟩",
    "Add": "➕",
    "Switch": "🟨",
}


def _normalize_token(name: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).strip().split()[0] if name else ""


def disposition_label(action: str | None) -> str:
    return _DISPOSITION_FROM_ACTION.get((action or "continue").lower(), "Review")


def disposition_display(label: str | None) -> str:
    text = label or "Review"
    icon = _DISPOSITION_ICONS.get(text, "")
    return f"{icon} {text}" if icon else text


def build_optimization_review(
    row: dict | None,
    *,
    status_entry: dict | None = None,
) -> dict:
    """Explain why a medication survived optimization review."""
    row = row or {}
    status_entry = status_entry or {}
    checks = ["Appropriate therapy", "Dose appropriate"]
    if row.get("evidence") or row.get("reason") or status_entry.get("reason"):
        checks.append("Guideline supported")
    else:
        checks.append("Clinically appropriate at current dose")

    monitoring = [
        formatted
        for mon in (status_entry.get("monitoring") or [])
        if (formatted := format_monitoring_line(mon))
    ]
    return {"checks": checks, "monitoring": monitoring}


def build_medication_dispositions(
    *,
    recommended_regimen: dict | None = None,
    registry: dict | None = None,
    medication_sections: list[dict] | None = None,
) -> list[dict]:
    """One disposition per medication on the optimized regimen plan."""
    plan = (recommended_regimen or {}).get("regimen_plan") or []
    if not plan:
        return []

    status_by_token = {
        entry.get("medication_token"): entry
        for entry in (registry or {}).get("medication_status") or []
    }
    rec_by_med = (registry or {}).get("by_medication") or {}
    rec_by_id = (registry or {}).get("by_id") or {}
    card_by_token = {
        _normalize_token(card.get("medication") or card.get("display_name")): card
        for card in (medication_sections or [])
    }

    dispositions: list[dict] = []
    seen: set[str] = set()

    for row in plan:
        token = _normalize_token(row.get("medication"))
        if not token or token in seen:
            continue
        seen.add(token)

        action = row.get("action") or "Continue"
        label = disposition_label(action)
        status_entry = status_by_token.get(token)
        rec_id = rec_by_med.get(token)
        rec = rec_by_id.get(rec_id) if rec_id else None
        card = card_by_token.get(token)

        priority = (
            (rec or {}).get("priority")
            or _DISPOSITION_PRIORITY.get(label, "Medium")
        )

        review = (status_entry or {}).get("optimization_review")
        if isinstance(review, list):
            review = build_optimization_review(row, status_entry=status_entry)
        elif not review:
            review = build_optimization_review(row, status_entry=status_entry)

        entry = {
            "medication": row.get("medication") or token.title(),
            "medication_token": token,
            "disposition": label,
            "disposition_display": disposition_display(label),
            "action": action,
            "recommendation_id": rec_id,
            "priority": priority,
            "reason": polish_clinical_display(
                row.get("reason") or (status_entry or {}).get("reason"),
            ),
            "assessment_limitation": row.get("assessment_limitation"),
            "last_reviewed": (status_entry or {}).get("last_reviewed"),
            "optimization_review": review,
            "problems": [
                polish_clinical_display(problem)
                for problem in ((rec or {}).get("problems") or (card or {}).get("problems") or [])
            ],
            "rec": rec,
        }
        dispositions.append(entry)

    dispositions.sort(
        key=lambda item: (
            _PRIORITY_RANK.get(item.get("priority") or "Low", 9),
            item.get("medication") or "",
        ),
    )
    return dispositions


def attach_medication_dispositions(
    registry: dict,
    *,
    recommended_regimen: dict | None = None,
    medication_sections: list[dict] | None = None,
) -> dict:
    dispositions = build_medication_dispositions(
        recommended_regimen=recommended_regimen,
        registry=registry,
        medication_sections=medication_sections,
    )
    registry["medication_dispositions"] = dispositions

    status_entries = []
    for item in dispositions:
        if item.get("disposition") != "Continue":
            continue
        review = item.get("optimization_review") or {}
        status_entries.append({
            "medication": item.get("medication"),
            "medication_token": item.get("medication_token"),
            "status": "Continue",
            "reason": item.get("reason"),
            "optimization_review": review,
            "monitoring": list(review.get("monitoring") or []),
            "last_reviewed": item.get("last_reviewed"),
        })
    registry["medication_status"] = status_entries
    return registry
