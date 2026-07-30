"""Monitoring burden score — overdue labs, open tasks, unresolved abnormal results."""

from __future__ import annotations

from datetime import date, timedelta

from backend.services.reports.recommendation_lifecycle import normalize_status


def _parse_iso(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _today() -> date:
    return date.today()


def compute_monitoring_score(
    registry: dict | None,
    *,
    patient: dict | None = None,
    lab_assessment: dict | None = None,
    visit_date: str | None = None,
) -> dict:
    """Score monitoring burden 0–100 (higher is better). Drives MOS Monitoring component."""
    today = _parse_iso(visit_date) or _today()
    labs = dict((patient or {}).get("labs") or {})
    renal = (lab_assessment or {}).get("renal_function") or {}

    issues: list[dict] = []
    penalty = 0.0

    open_statuses = {"open", "in_progress"}
    for rec in (registry or {}).get("recommendations") or []:
        status = normalize_status(rec.get("status"))
        if status not in open_statuses:
            continue
        if rec.get("type") not in {"monitoring", "medication_change"}:
            continue

        is_monitoring = rec.get("type") == "monitoring" or (rec.get("action") or {}).get("verb") in {
            "MONITOR", "ASSESS",
        }
        due = _parse_iso(rec.get("due_date"))
        if due and due < today:
            days_overdue = (today - due).days
            weight = 12 if rec.get("priority") == "Critical" else 8 if rec.get("priority") == "High" else 5
            penalty += min(weight + days_overdue * 0.5, 18)
            issues.append({
                "kind": "overdue_task",
                "recommendation_id": rec.get("id"),
                "title": rec.get("title"),
                "days_overdue": days_overdue,
                "priority": rec.get("priority"),
            })
        elif is_monitoring and status == "open":
            penalty += 6 if rec.get("priority") in {"Critical", "High"} else 3
            issues.append({
                "kind": "open_monitoring",
                "recommendation_id": rec.get("id"),
                "title": rec.get("title"),
                "priority": rec.get("priority"),
            })

    potassium = labs.get("potassium")
    if potassium is not None and float(potassium) >= 5.0:
        penalty += 15
        issues.append({
            "kind": "unresolved_lab",
            "lab": "potassium",
            "value": potassium,
            "note": "Hyperkalemia not yet resolved",
        })

    egfr = labs.get("egfr") or renal.get("egfr")
    if egfr is not None and float(egfr) < 45:
        has_egfr_task = any(
            "egfr" in (rec.get("title") or "").lower() or "renal" in (rec.get("title") or "").lower()
            for rec in (registry or {}).get("recommendations") or []
            if normalize_status(rec.get("status")) in open_statuses
        )
        if not has_egfr_task:
            penalty += 5
            issues.append({
                "kind": "missing_follow_up",
                "lab": "egfr",
                "value": egfr,
                "note": "CKD present without open renal monitoring task",
            })

    inr = labs.get("inr")
    if inr is not None and any(
        normalize_status(rec.get("status")) in open_statuses
        and "inr" in (rec.get("title") or "").lower()
        for rec in (registry or {}).get("recommendations") or []
    ):
        if float(inr) > 4.0 or float(inr) < 1.5:
            penalty += 8
            issues.append({
                "kind": "unresolved_lab",
                "lab": "inr",
                "value": inr,
                "note": "INR outside usual therapeutic range with pending monitoring",
            })

    score = max(0.0, min(100.0, 100.0 - penalty))
    mos_points = round(score * 0.10, 1)  # Monitoring contributes up to ~10 MOS display points

    return {
        "score": round(score, 1),
        "mos_points": mos_points,
        "penalty": round(penalty, 1),
        "issues": issues,
        "open_monitoring_count": sum(1 for item in issues if item["kind"] == "open_monitoring"),
        "overdue_count": sum(1 for item in issues if item["kind"] == "overdue_task"),
    }
