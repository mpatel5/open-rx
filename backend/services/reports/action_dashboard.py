"""Scannable action dashboard grouped by urgency and action type."""

from __future__ import annotations

import re

_URGENCY_ORDER = ("Immediate", "Soon", "Routine", "Monitor", "Later")
_URGENCY_ICONS = {
    "Immediate": "🚨",
    "Soon": "⏱",
    "Routine": "📋",
    "Monitor": "👁",
    "Later": "📅",
}
_ACTION_BUCKETS = {
    "stop": "STOP",
    "replace": "STOP",
    "deprescribe": "STOP",
    "switch": "STOP",
    "temporarily hold": "HOLD",
    "hold": "HOLD",
    "reduce": "REDUCE",
    "adjust": "REDUCE",
    "add": "ADD",
    "review": "REVIEW",
    "confirm indication": "REVIEW",
    "confirm": "REVIEW",
}
_BUCKET_ORDER = ("STOP", "HOLD", "REDUCE", "ADD", "REVIEW")


def _normalize_token(name: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).strip().split()[0] if name else ""


def _title_case_med(name: str | None) -> str:
    token = (name or "").strip()
    return token[:1].upper() + token[1:] if token else "Medication"


def _urgency_rank(urgency: str) -> int:
    try:
        return _URGENCY_ORDER.index(urgency)
    except ValueError:
        return len(_URGENCY_ORDER)


def _urgency_for_row(row: dict, interaction_catalog: dict | None) -> str:
    # Conflict-guarded reviews carry their own urgency: the action is only
    # "Review" because the data is disputed, not because it can wait.
    if row.get("urgency_override"):
        return row["urgency_override"]
    med = _normalize_token(row.get("medication"))
    urgencies: list[str] = []
    for item in (interaction_catalog or {}).get("interactions") or []:
        if med not in {item.get("drug_a"), item.get("drug_b")}:
            continue
        urgency = item.get("clinical_urgency") or (
            (item.get("recommendation_confidence") or {}).get("clinical_urgency")
        )
        if urgency:
            urgencies.append(urgency)
    if urgencies:
        return min(urgencies, key=_urgency_rank)

    action = (row.get("action") or "").lower()
    if action in {"stop", "replace", "deprescribe", "switch", "temporarily hold", "hold"}:
        return "Immediate"
    if action in {"reduce", "adjust"}:
        return "Soon"
    if action == "add":
        return "Soon"
    if action in {"review", "confirm indication", "confirm"}:
        return "Routine"
    return "Monitor"


def _action_bucket(action: str | None) -> str | None:
    return _ACTION_BUCKETS.get((action or "").lower())


def build_action_dashboard(
    recommended_regimen: dict | None,
    *,
    interaction_catalog: dict | None = None,
    recommendation_registry: dict | None = None,
) -> dict:
    from backend.services.reports.recommendation_lifecycle import normalize_status

    plan = (recommended_regimen or {}).get("regimen_plan") or []
    rec_by_med = (recommendation_registry or {}).get("by_medication") or {}
    rec_by_id = (recommendation_registry or {}).get("by_id") or {}
    grouped: dict[str, dict[str, list[dict]]] = {}

    for row in plan:
        action = (row.get("action") or "").lower()
        if action in {"continue"}:
            continue
        bucket = _action_bucket(row.get("action"))
        if not bucket:
            continue
        token = _normalize_token(row.get("medication"))
        rec_id = rec_by_med.get(token)
        rec = rec_by_id.get(rec_id) if rec_id else None
        if rec and normalize_status(rec.get("status")) in {"completed", "deferred", "declined"}:
            continue
        urgency = _urgency_for_row(row, interaction_catalog)
        med = _title_case_med(row.get("medication"))
        entry = {
            "medication": med,
            "recommendation_id": rec_id,
            "status": (rec or {}).get("status") or "open",
        }
        grouped.setdefault(urgency, {})
        meds = grouped[urgency].setdefault(bucket, [])
        if not any(item.get("medication") == med for item in meds):
            meds.append(entry)

    urgency_groups = []
    for urgency in _URGENCY_ORDER:
        buckets = grouped.get(urgency)
        if not buckets:
            continue
        urgency_groups.append({
            "urgency": urgency,
            "icon": _URGENCY_ICONS.get(urgency, ""),
            "actions": {
                bucket: list(buckets.get(bucket) or [])
                for bucket in _BUCKET_ORDER
                if buckets.get(bucket)
            },
        })

    return {
        "title": "Clinical Action Dashboard",
        "urgency_groups": urgency_groups,
    }


def format_action_dashboard_text(dashboard: dict | None) -> list[str]:
    groups = (dashboard or {}).get("urgency_groups") or []
    if not groups:
        return []

    title = (dashboard or {}).get("title") or "Clinical Action Dashboard"
    lines = [title, "=" * len(title), ""]
    for group in groups:
        icon = group.get("icon") or ""
        urgency = group.get("urgency") or "Routine"
        prefix = f"{icon} {urgency}".strip()
        lines.append(prefix)
        for bucket in _BUCKET_ORDER:
            meds = (group.get("actions") or {}).get(bucket) or []
            if not meds:
                continue
            lines.append(bucket)
            for item in meds:
                if isinstance(item, dict):
                    rec = item.get("recommendation_id")
                    suffix = f"  [{rec}]" if rec else ""
                    lines.append(f"■ {item.get('medication')}{suffix}")
                else:
                    lines.append(f"■ {item}")
        lines.append("")
    return lines
