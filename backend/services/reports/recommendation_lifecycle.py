"""Recommendation lifecycle — status, assignment, visit carry-forward, task buckets."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

RECOMMENDATION_STATUSES = frozenset({
    "open",
    "in_progress",
    "completed",
    "deferred",
    "declined",
})

_STATUS_ALIASES = {
    "recommended": "open",
    "closed": "completed",
}

_DEFAULT_ASSIGNEE = "Primary care"


def _today_iso() -> str:
    return date.today().isoformat()


def _parse_iso(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def normalize_status(status: str | None) -> str:
    token = (status or "open").strip().lower()
    token = _STATUS_ALIASES.get(token, token)
    return token if token in RECOMMENDATION_STATUSES else "open"


def default_assigned_to(rec: dict) -> str:
    return (
        rec.get("assigned_to")
        or rec.get("owner")
        or _DEFAULT_ASSIGNEE
    )


def default_due_date(rec: dict, *, visit_date: str | None = None) -> str:
    if rec.get("due_date"):
        return str(rec["due_date"])[:10]
    base = _parse_iso(visit_date) or date.today()
    timeline = (rec.get("timeline") or "").lower()
    urgency = (rec.get("urgency") or "").lower()
    if "before start" in timeline:
        return base.isoformat()
    if urgency == "immediate" or timeline in {"today", "day0"}:
        return base.isoformat()
    if urgency == "soon" or "3–7" in timeline or "3-7" in timeline:
        return (base + timedelta(days=7)).isoformat()
    if "1–2 week" in timeline or "1-2 week" in timeline:
        return (base + timedelta(days=14)).isoformat()
    if "8 week" in timeline:
        return (base + timedelta(days=56)).isoformat()
    if urgency == "routine":
        return (base + timedelta(days=30)).isoformat()
    bucket = rec.get("timeline_bucket")
    if bucket == "day0":
        return base.isoformat()
    if bucket == "month3":
        return (base + timedelta(days=90)).isoformat()
    return (base + timedelta(days=7)).isoformat()


def finalize_recommendation(
    rec: dict,
    *,
    visit_date: str | None = None,
) -> dict:
    """Ensure every REC has the canonical longitudinal schema."""
    row = dict(rec)
    visit = visit_date or row.get("created_date") or _today_iso()

    status = normalize_status(row.get("status") or row.get("task_status"))
    row["status"] = status
    row["task_status"] = status  # backward compatibility

    if not row.get("created_date"):
        row["created_date"] = (visit or _today_iso())[:10]
    if not row.get("assigned_to"):
        row["assigned_to"] = default_assigned_to(row)
    if not row.get("due_date"):
        row["due_date"] = default_due_date(row, visit_date=visit[:10] if visit else None)

    if status == "completed" and not row.get("completed_date"):
        row["completed_date"] = visit[:10]

    row.setdefault("depends_on", [])
    row.setdefault("enables", [])
    row.setdefault("follow_up_tasks", row.get("enables") or [])
    row.setdefault("outcome", None)
    row.setdefault("completed_by", None)

    return row


def apply_recommendation_update(rec: dict, update: dict) -> dict:
    """Apply a clinician status update to a single REC."""
    row = dict(rec)
    if "status" in update:
        row["status"] = normalize_status(update["status"])
        row["task_status"] = row["status"]
    for field in (
        "assigned_to",
        "due_date",
        "completed_date",
        "completed_by",
        "outcome",
        "reason",
        "timeline",
        "owner",
    ):
        if field in update and update[field] is not None:
            row[field] = update[field]

    if row["status"] == "completed":
        row.setdefault("completed_date", _today_iso())
        if update.get("outcome"):
            row["outcome"] = update["outcome"]
        if update.get("completed_by"):
            row["completed_by"] = update["completed_by"]
    return finalize_recommendation(row, visit_date=row.get("created_date"))


def _task_summary(rec: dict) -> dict:
    return {
        "id": rec.get("id"),
        "title": rec.get("title"),
        "priority": rec.get("priority"),
        "type": rec.get("type"),
        "status": rec.get("status"),
        "assigned_to": rec.get("assigned_to"),
        "due_date": rec.get("due_date"),
        "created_date": rec.get("created_date"),
        "completed_date": rec.get("completed_date"),
        "completed_by": rec.get("completed_by"),
        "outcome": rec.get("outcome"),
    }


def build_task_management(registry: dict | None) -> dict:
    """Bucket actionable RECs by lifecycle status."""
    recs = (registry or {}).get("recommendations") or []
    buckets: dict[str, list[dict]] = {
        "open": [],
        "in_progress": [],
        "completed": [],
        "deferred": [],
        "declined": [],
    }
    for rec in recs:
        status = normalize_status(rec.get("status"))
        if status not in buckets:
            status = "open"
        buckets[status].append(_task_summary(rec))

    for bucket in buckets.values():
        bucket.sort(
            key=lambda item: (
                {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}.get(
                    item.get("priority") or "Low", 9,
                ),
                item.get("id") or "",
            ),
        )
    return buckets


def merge_prior_registry(
    registry: dict,
    prior_registry: dict | None,
    *,
    visit_date: str | None = None,
) -> dict:
    """Carry forward completed/deferred/declined RECs on follow-up visits."""
    if not prior_registry:
        return registry

    visit = visit_date or _today_iso()
    prior_by_id = prior_registry.get("by_id") or {}
    new_by_id = registry.get("by_id") or {}
    merged_recs: list[dict] = []
    seen: set[str] = set()

    for rec in registry.get("recommendations") or []:
        rec_id = rec.get("id")
        prior = prior_by_id.get(rec_id) if rec_id else None
        if prior:
            prior_status = normalize_status(prior.get("status"))
            if prior_status in {"completed", "deferred", "declined"}:
                row = dict(rec)
                for field in (
                    "status",
                    "assigned_to",
                    "created_date",
                    "completed_date",
                    "completed_by",
                    "outcome",
                    "due_date",
                ):
                    if prior.get(field) is not None:
                        row[field] = prior[field]
                row = finalize_recommendation(row, visit_date=visit)
                merged_recs.append(row)
                seen.add(rec_id)
                continue
            if prior_status == "in_progress":
                row = dict(rec)
                row["status"] = "in_progress"
                row["task_status"] = "in_progress"
                if prior.get("assigned_to"):
                    row["assigned_to"] = prior["assigned_to"]
                merged_recs.append(finalize_recommendation(row, visit_date=visit))
                seen.add(rec_id)
                continue
        merged_recs.append(finalize_recommendation(rec, visit_date=visit))
        if rec_id:
            seen.add(rec_id)

    for rec_id, prior in prior_by_id.items():
        if rec_id in seen:
            continue
        prior_status = normalize_status(prior.get("status"))
        if prior_status not in {"completed", "deferred", "declined"}:
            continue
        archived = finalize_recommendation(dict(prior), visit_date=visit)
        archived["archived"] = True
        merged_recs.append(archived)

    merged_recs.sort(
        key=lambda item: (
            {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}.get(
                item.get("priority") or "Low", 9,
            ),
            item.get("id") or "",
        ),
    )
    registry["recommendations"] = merged_recs
    registry["by_id"] = {item["id"]: item for item in merged_recs if item.get("id")}
    registry["visit_date"] = visit[:10]
    registry["prior_visit_merged"] = True
    return registry


def update_recommendation_in_registry(
    registry: dict,
    rec_id: str,
    update: dict,
) -> dict:
    """Update a single REC in-place — for API / follow-up visit workflows."""
    by_id = registry.get("by_id") or {}
    rec = by_id.get(rec_id)
    if not rec:
        raise KeyError(f"Unknown recommendation: {rec_id}")
    updated = apply_recommendation_update(rec, update)
    recs = list(registry.get("recommendations") or [])
    for index, item in enumerate(recs):
        if item.get("id") == rec_id:
            recs[index] = updated
            break
    registry["recommendations"] = recs
    registry["by_id"] = {item["id"]: item for item in recs if item.get("id")}
    registry["task_management"] = build_task_management(registry)
    registry["updated_at"] = datetime.now().isoformat(timespec="seconds")
    return registry
