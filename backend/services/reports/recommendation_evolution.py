"""Status-driven recommendation evolution — completed tasks spawn next clinical steps."""

from __future__ import annotations

import re

from backend.services.reports.recommendation_lifecycle import (
    build_task_management,
    finalize_recommendation,
    normalize_status,
)


def _normalize_token(name: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).strip().split()[0] if name else ""


def _next_rec_id(registry: dict) -> str:
    max_index = 0
    for rec in (registry or {}).get("recommendations") or []:
        rec_id = rec.get("id") or ""
        if rec_id.startswith("REC-"):
            try:
                max_index = max(max_index, int(rec_id.split("-", 1)[1]))
            except ValueError:
                continue
    return f"REC-{max_index + 1:03d}"


def _outcome_suggests_resolution(outcome: str | None, keywords: tuple[str, ...]) -> bool:
    lower = (outcome or "").lower()
    return any(keyword in lower for keyword in keywords)


def _potassium_normalized(patient: dict | None, outcome: str | None) -> bool:
    labs = (patient or {}).get("labs") or {}
    potassium = labs.get("potassium")
    if potassium is not None and float(potassium) < 5.0:
        return True
    return _outcome_suggests_resolution(
        outcome,
        ("normalized", "resolved", "improved", "5.0", "4.", "3."),
    )


def _spawn_follow_up(
    registry: dict,
    *,
    parent: dict,
    title: str,
    action_verb: str,
    reason: str,
    priority: str,
    urgency: str,
    visit_date: str | None,
    evolution_note: str,
) -> dict:
    rec_id = _next_rec_id(registry)
    child = finalize_recommendation({
        "id": rec_id,
        "type": "medication_change",
        "title": title,
        "medication": parent.get("medication"),
        "medication_token": parent.get("medication_token"),
        "action": {
            "verb": action_verb,
            "medication": parent.get("medication") or "",
            "display": f"{action_verb} {parent.get('medication') or title}",
        },
        "priority": priority,
        "urgency": urgency,
        "reason": reason,
        "expected_benefit": "Resume therapy safely after clinical response",
        "depends_on": [parent.get("id")],
        "enables": [],
        "follow_up_tasks": [],
        "status": "open",
        "evolved_from": parent.get("id"),
        "evolution_note": evolution_note,
        "timeline_bucket": "week1",
    }, visit_date=visit_date)
    return child


def evolve_registry_from_status(
    registry: dict,
    *,
    patient: dict | None = None,
    lab_assessment: dict | None = None,
    visit_date: str | None = None,
) -> dict:
    """Spawn follow-up RECs and attach lifecycle links on completed parents."""
    recs = list(registry.get("recommendations") or [])
    by_id = {item["id"]: item for item in recs if item.get("id")}

    for rec in recs:
        if normalize_status(rec.get("status")) != "completed":
            continue
        token = rec.get("medication_token") or _normalize_token(rec.get("medication"))
        verb = (rec.get("action") or {}).get("verb", "").upper()
        outcome = rec.get("outcome") or ""

        if token == "spironolactone" and verb == "HOLD":
            already_spawned = any(
                item.get("evolved_from") == rec.get("id") for item in recs
            )
            if not already_spawned and _potassium_normalized(patient, outcome):
                child = _spawn_follow_up(
                    registry,
                    parent=rec,
                    title="Restart spironolactone at 12.5 mg daily",
                    action_verb="REVIEW",
                    reason=(
                        "Potassium normalized — reassess spironolactone dose depending on "
                        "indication and repeat potassium in 1–2 weeks"
                    ),
                    priority="High",
                    urgency="Soon",
                    visit_date=visit_date,
                    evolution_note="Potassium normalized after hold",
                )
                recs.append(child)
                by_id[child["id"]] = child
                rec["next_recommendation"] = {
                    "id": child["id"],
                    "title": child["title"],
                    "summary": child.get("reason") or child["title"],
                }

    registry["recommendations"] = recs
    registry["by_id"] = by_id
    registry["recommendation_count"] = len(recs)
    registry["task_management"] = build_task_management(registry)
    return registry


def open_recommendations(registry: dict | None) -> list[dict]:
    """Actionable RECs still requiring work."""
    return [
        rec for rec in (registry or {}).get("recommendations") or []
        if normalize_status(rec.get("status")) in {"open", "in_progress"}
    ]
