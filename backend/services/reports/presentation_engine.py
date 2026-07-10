"""Presentation engine — render recommendation objects for CLI, JSON, and future UI."""

from __future__ import annotations

from backend.services.reports.evidence_objects import dedupe_evidence_source_names
from backend.services.reports.clinical_formatting import polish_clinical_display
from backend.services.reports.medication_disposition import disposition_display
from backend.services.reports.recommendation_sorting import recommendation_workflow_sort_key

_PRIORITY_SECTIONS = ("Critical", "High", "Medium", "Low")
_PRIORITY_TO_SECTION = {
    "CRITICAL": "Critical",
    "HIGH": "High",
    "MEDIUM": "Medium",
    "LOW": "Low",
    "Critical": "Critical",
    "High": "High",
    "Medium": "Medium",
    "Low": "Low",
}


def format_collapsed_evidence(sources: list[str] | None) -> str:
    items = dedupe_evidence_source_names(sources)
    if not items:
        return ""
    return " · ".join(items[:8])


def format_confidence_line(confidence: dict | None) -> str:
    if not confidence or confidence.get("percent") is None:
        return ""
    label = confidence.get("label") or ""
    return f"Confidence: {confidence['percent']:g}% ({label})".strip()


def format_mos_bar(label: str, value: float, *, max_value: float = 50.0, width: int = 10) -> str:
    ratio = max(0.0, min(1.0, float(value) / max_value))
    filled = round(ratio * width)
    return f"{label:<14}{'█' * filled}{'░' * (width - filled)}  {value:g}"


def format_mos_visual(mos: dict | None) -> list[str]:
    """Backward-compatible alias."""
    from backend.services.reports.mos_product import format_mos_hero
    return format_mos_hero(mos)


def format_action_dashboard_rec_centric(dashboard: dict | None) -> list[str]:
    groups = (dashboard or {}).get("urgency_groups") or []
    if not groups:
        return []

    title = (dashboard or {}).get("title") or "Clinical Action Dashboard"
    lines = [title, "=" * len(title), ""]
    for group in groups:
        icon = group.get("icon") or ""
        urgency = group.get("urgency") or "Routine"
        lines.append(f"{icon} {urgency}".strip())
        for bucket in ("STOP", "HOLD", "REDUCE", "ADD", "REVIEW"):
            meds = (group.get("actions") or {}).get(bucket) or []
            if not meds:
                continue
            lines.append(bucket)
            for item in meds:
                if isinstance(item, dict):
                    rec = item.get("recommendation_id") or ""
                    med = item.get("medication") or ""
                    if rec:
                        lines.append(f"■ {rec}  {med}")
                    else:
                        lines.append(f"■ {med}")
                else:
                    lines.append(f"■ {item}")
        lines.append("")
    return lines


def _priority_rank(priority: str | None) -> int:
    order = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}
    return order.get(priority or "Low", 9)


def _display(text: str | None) -> str:
    return polish_clinical_display(text)


def _format_rec_definition(rec: dict, *, rec_by_id: dict | None = None) -> list[str]:
    rec_by_id = rec_by_id or {}
    status = rec.get("status") or rec.get("task_status") or "open"
    lines = [
        f"{rec.get('id')} — {_display(rec.get('title'))}",
        f"  Action: {_display(rec.get('action', {}).get('display') or rec.get('title'))}",
        f"  Priority: {rec.get('priority')}  |  Urgency: {rec.get('urgency')}",
        f"  Status: {status}",
    ]
    if status == "completed":
        if rec.get("completed_by"):
            lines.append(f"  Completed by: {rec['completed_by']}")
        if rec.get("completed_date"):
            lines.append(f"  Completed: {rec['completed_date']}")
        if rec.get("outcome"):
            lines.append(f"  Outcome: {rec['outcome']}")
        nxt = rec.get("next_recommendation") or {}
        if nxt.get("id") or nxt.get("title"):
            label = nxt.get("title") or nxt.get("summary") or "Follow-up"
            if nxt.get("id"):
                lines.append(f"  Next recommendation: {nxt['id']} — {label}")
            else:
                lines.append(f"  Next recommendation: {label}")
            if nxt.get("summary") and nxt.get("summary") != label:
                lines.append(f"    {nxt['summary']}")
    else:
        if rec.get("assigned_to"):
            lines.append(f"  Assigned: {rec['assigned_to']}")
        if rec.get("due_date"):
            lines.append(f"  Due: {rec['due_date']}")
        if rec.get("reason"):
            lines.append(f"  Reason: {_display(rec['reason'])}")
        if rec.get("expected_benefit"):
            lines.append(f"  Expected benefit: {_display(rec['expected_benefit'])}")
    if rec.get("timeline"):
        lines.append(f"  Timeline: {rec['timeline']}")
    if rec.get("owner"):
        lines.append(f"  Owner: {rec['owner']}")
    conf = format_confidence_line(rec.get("confidence"))
    if conf:
        lines.append(f"  {conf}")
    collapsed = format_collapsed_evidence(rec.get("evidence_collapsed"))
    if collapsed:
        lines.append(f"  Evidence: {collapsed}")
    depends = rec.get("depends_on") or []
    if depends:
        lines.append(f"  Depends on: {', '.join(depends)}")
    follow = rec.get("follow_up_tasks") or rec.get("enables") or []
    if follow and status != "completed":
        lines.append(f"  Follow-up tasks: {', '.join(follow)}")
    lines.append("")
    return lines


def format_medication_status(registry: dict | None) -> list[str]:
    """Deprecated — dispositions render inside Medication Analysis."""
    return []


def format_medication_analysis(
    medication_sections: list[dict] | None,
    registry: dict | None = None,
    *,
    recommended_regimen: dict | None = None,
) -> list[str]:
    """Unified medication analysis — one disposition per medication."""
    from backend.services.reports.medication_disposition import build_medication_dispositions

    dispositions = (registry or {}).get("medication_dispositions")
    if not dispositions:
        dispositions = build_medication_dispositions(
            recommended_regimen=recommended_regimen,
            registry=registry,
            medication_sections=medication_sections,
        )
    if not dispositions:
        return []

    rec_by_id = (registry or {}).get("by_id") or {}
    lines = [
        "Medication Analysis",
        "=" * 19,
        "",
        "Every medication has exactly one final disposition.",
        "",
        "Final disposition",
        "-" * 16,
    ]
    width = max(len(item.get("medication") or "Medication") for item in dispositions)
    for item in dispositions:
        med = item.get("medication") or "Medication"
        disp = item.get("disposition_display") or disposition_display(item.get("disposition"))
        lines.append(f"{med:<{width}}  {disp}")
    lines.append("")

    grouped: dict[str, list[dict]] = {tier: [] for tier in _PRIORITY_SECTIONS}
    for item in dispositions:
        tier = _PRIORITY_TO_SECTION.get(str(item.get("priority")), "Medium")
        grouped[tier].append(item)

    for tier in _PRIORITY_SECTIONS:
        items = grouped.get(tier) or []
        if not items:
            continue
        lines.append(tier)
        lines.append("-" * len(tier))
        lines.append("")
        for item in items:
            med = item.get("medication") or "Medication"
            disp = item.get("disposition") or "Review"
            disp_label = item.get("disposition_display") or disposition_display(disp)
            rec_id = item.get("recommendation_id")
            rec = item.get("rec") or (rec_by_id.get(rec_id) if rec_id else None)

            if rec_id and disp != "Continue":
                lines.append(f"{med}  [{rec_id}]")
            else:
                lines.append(med)
            lines.append(f"  Disposition: {disp_label}")

            if disp == "Continue":
                review = item.get("optimization_review") or {}
                checks = review.get("checks") if isinstance(review, dict) else list(review)
                monitoring = review.get("monitoring") if isinstance(review, dict) else []
                lines.append("  Optimization review")
                for check in checks or []:
                    lines.append(f"    ✓ {check}")
                if monitoring:
                    lines.append("  Monitoring")
                    for mon in monitoring:
                        lines.append(f"    {mon}")
                if item.get("reason"):
                    lines.append(f"  Reason: {_display(item['reason'])}")
                if item.get("assessment_limitation"):
                    lines.append(f"  Assessment limitation: {_display(item['assessment_limitation'])}")
                if item.get("last_reviewed"):
                    lines.append(f"  Last reviewed: {item['last_reviewed']}")
                lines.append("")
                continue

            status = (rec or {}).get("status") or "open"
            if status == "completed":
                lines.append("  Status: Completed")
                if rec.get("outcome"):
                    lines.append(f"  Outcome: {rec['outcome']}")
                nxt = rec.get("next_recommendation") or {}
                if nxt.get("title") or nxt.get("id"):
                    nxt_label = nxt.get("title") or nxt.get("summary")
                    if nxt.get("id"):
                        lines.append(f"  Next: {nxt['id']} — {nxt_label}")
                    else:
                        lines.append(f"  Next: {nxt_label}")
                lines.append("")
                continue

            problems = item.get("problems") or []
            if problems:
                lines.append("  Problems")
                for problem in problems:
                    lines.append(f"    • {problem}")
                lines.append("")

            if rec and rec_id:
                lines.append(f"  Recommendation  {rec_id}")
                lines.append(f"    {rec.get('action', {}).get('display') or rec.get('title')}")
                lines.append(f"    Priority: {rec.get('priority')}  |  Urgency: {rec.get('urgency')}")
                confidence_line = format_confidence_line(rec.get("confidence"))
                if confidence_line:
                    lines.append(f"    {confidence_line}")
                if rec.get("reason") or item.get("reason"):
                    lines.append(f"    Reason: {rec.get('reason') or item.get('reason')}")
                if rec.get("expected_benefit"):
                    lines.append(f"    Expected benefit: {rec['expected_benefit']}")
                if rec.get("risk_if_ignored"):
                    lines.append(f"    Risk if ignored: {rec['risk_if_ignored']}")
                if rec.get("alternative"):
                    lines.append(f"    Alternative: {rec['alternative']}")
                collapsed = format_collapsed_evidence(rec.get("evidence_collapsed"))
                if collapsed:
                    lines.append(f"    Evidence: {collapsed}")
                follow = rec.get("follow_up_tasks") or rec.get("enables") or []
                if follow:
                    lines.append(f"    Follow-up tasks: {', '.join(follow)}  (see Registry)")
            elif item.get("reason"):
                lines.append(f"  Reason: {item['reason']}")
            if item.get("assessment_limitation"):
                lines.append(f"  Assessment limitation: {_display(item['assessment_limitation'])}")
            lines.append("")

    return lines


def format_recommendation_registry_master(registry: dict | None) -> list[str]:
    """Authoritative definition for every actionable REC-###."""
    all_recs = (registry or {}).get("all_recommendations") or (registry or {}).get("recommendations") or []
    if not all_recs:
        return []

    lines = [
        "Recommendation Registry",
        "=" * 23,
        "",
        "Actionable work items only — stop, change, monitor, review.",
        "",
    ]
    rec_by_id = (registry or {}).get("by_id") or {}

    for tier in _PRIORITY_SECTIONS:
        tier_recs = [
            rec for rec in all_recs
            if _PRIORITY_TO_SECTION.get(str(rec.get("priority")), "Medium") == tier
        ]
        tier_recs.sort(key=recommendation_workflow_sort_key)
        if not tier_recs:
            continue
        lines.append(tier)
        lines.append("-" * len(tier))
        lines.append("")
        for rec in tier_recs:
            lines.extend(_format_rec_definition(rec, rec_by_id=rec_by_id))
    return lines


def format_recommendation_tasks(registry: dict | None) -> list[str]:
    """Task management view for longitudinal follow-up."""
    tasks = (registry or {}).get("task_management") or {}
    open_tasks = tasks.get("open") or []
    if not open_tasks and not any(tasks.get(bucket) for bucket in ("completed", "deferred", "declined", "in_progress")):
        open_tasks = [
            {
                "id": rec.get("id"),
                "title": rec.get("title"),
                "priority": rec.get("priority"),
                "assigned_to": rec.get("assigned_to"),
                "due_date": rec.get("due_date"),
            }
            for rec in (registry or {}).get("all_recommendations") or []
            if (rec.get("status") or "open") == "open"
        ]

    lines = ["Recommendation Tasks", "=" * 20, ""]
    lines.append("Open")
    lines.append("-" * 4)
    for item in open_tasks:
        due = f"  (Due: {item['due_date']})" if item.get("due_date") else ""
        assignee = f"  [{item['assigned_to']}]" if item.get("assigned_to") else ""
        lines.append(f"□ {item.get('id')}  {item.get('title')}{assignee}{due}")
    lines.append("")

    for label, symbol, bucket in (
        ("Completed", "☑", "completed"),
        ("In progress", "◐", "in_progress"),
        ("Deferred", "◷", "deferred"),
        ("Declined", "✗", "declined"),
    ):
        items = tasks.get(bucket) or []
        lines.append(label)
        lines.append("-" * len(label))
        if items:
            for item in items:
                detail = f"{symbol} {item.get('id')}  {item.get('title')}"
                if bucket == "completed" and item.get("completed_by"):
                    detail += f"  —  {item['completed_by']}"
                if bucket == "completed" and item.get("completed_date"):
                    detail += f"  ({item['completed_date']})"
                if item.get("outcome"):
                    detail += f"\n    Outcome: {item['outcome']}"
                lines.append(detail)
        else:
            lines.append("(none)")
        lines.append("")
    return lines


def format_monitoring_from_registry(registry: dict | None) -> list[str]:
    """Monitoring summary — references REC tasks only (no duplicated prose)."""
    task_recs = [
        rec for rec in (registry or {}).get("all_recommendations") or []
        if rec.get("type") in {"monitoring", "assessment"}
        or (rec.get("action") or {}).get("verb") in {"MONITOR", "ASSESS"}
    ]
    from backend.services.reports.recommendation_lifecycle import normalize_status
    task_recs = [
        rec for rec in task_recs
        if normalize_status(rec.get("status")) in {"open", "in_progress"}
    ]
    if not task_recs:
        task_recs = [
            rec for rec in (registry or {}).get("all_recommendations") or []
            if rec.get("type") == "monitoring"
            and normalize_status(rec.get("status")) in {"open", "in_progress"}
        ]
    if not task_recs:
        return []

    lines = [
        "Monitoring & Follow-Up",
        "=" * 22,
        "",
        "Monitoring tasks are defined in the Recommendation Registry.",
        "",
    ]
    for tier in _PRIORITY_SECTIONS:
        tier_tasks = [
            rec for rec in task_recs
            if _PRIORITY_TO_SECTION.get(str(rec.get("priority")), "Medium") == tier
        ]
        if not tier_tasks:
            continue
        lines.append(tier)
        for rec in tier_tasks:
            timeline = rec.get("timeline") or (rec.get("monitoring") or ["As indicated"])[0]
            owner = rec.get("owner") or "Primary care"
            lines.append(
                f"  {rec.get('id')}  {rec.get('title')}  —  {timeline}  (Owner: {owner})"
            )
        lines.append("")
    return lines


def format_priority_recommendations_index(registry: dict | None) -> list[str]:
    """Backward-compatible alias — full authoritative registry."""
    return format_recommendation_registry_master(registry)


def format_cost_optimization_grouped(
    cost_report: dict | None,
    *,
    registry: dict | None = None,
) -> list[str]:
    report = cost_report or {}
    opportunities = report.get("opportunities") or []
    if (
        not opportunities
        and report.get("estimated_monthly_regimen_cost") is None
        and not report.get("medication_prices")
        and not (report.get("annual_financial_impact") or {}).get("clinical_value")
        and not report.get("total_cost_of_care")
    ):
        return []

    from backend.services.reports.cost_optimization import (
        format_cost_savings_table,
        format_medication_prices_lines,
    )
    from backend.services.reports.recommendation_lifecycle import normalize_status

    title = "Total Cost of Care"
    lines = [title, "=" * len(title), ""]

    price_lines = format_medication_prices_lines(report.get("medication_prices"))
    current_monthly = report.get("estimated_monthly_regimen_cost")
    projected_monthly = report.get("projected_monthly_regimen_cost")
    monthly_savings = report.get("estimated_monthly_savings")
    annual_savings = report.get("estimated_annual_savings")

    lines.append("Drug Cost")
    lines.append("-" * 9)
    lines.append("")
    if price_lines:
        lines.extend(price_lines)
        lines.append("")
    if current_monthly is not None:
        lines.append(f"Current monthly drug cost: ${current_monthly:g}")
    if projected_monthly is not None:
        lines.append(f"Projected monthly drug cost: ${projected_monthly:g}")
    if monthly_savings:
        label = report.get("estimated_monthly_savings_label") or "Estimated monthly drug savings"
        lines.append(f"{label}: ${monthly_savings:g}/month")
    if annual_savings:
        lines.append(f"Estimated annual drug savings: ${annual_savings:g}")
    lines.append("")

    monitoring_tasks = [
        rec for rec in (registry or {}).get("all_recommendations") or []
        if rec.get("type") in {"monitoring", "assessment"}
        or (rec.get("action") or {}).get("verb") in {"MONITOR", "ASSESS"}
    ]
    monitoring_tasks = [
        rec for rec in monitoring_tasks
        if normalize_status(rec.get("status")) in {"open", "in_progress"}
    ]
    lines.append("Monitoring Cost")
    lines.append("-" * 15)
    lines.append("")
    if monitoring_tasks:
        for rec in monitoring_tasks:
            timeline = rec.get("timeline") or (rec.get("monitoring") or ["As indicated"])[0]
            lines.append(f"  • {rec.get('id')}  {_display(rec.get('title'))}  —  {timeline}")
        lines.append("  Follow-up labs and visits are part of total cost of care.")
    else:
        lines.append("  Labs and follow-up visits included in the care plan (see Monitoring).")
    lines.append("")

    clinical_outcomes = (report.get("annual_financial_impact") or {}).get("clinical_value") or []
    if not clinical_outcomes:
        clinical_outcomes = [
            {
                "label": item.get("label") or item.get("category"),
                "note": item.get("note"),
                "estimated_annual_value": item.get("estimated_annual_value"),
            }
            for item in (report.get("total_cost_of_care") or [])
        ]

    if clinical_outcomes:
        lines.append("Potential Hospital Cost")
        lines.append("-" * 23)
        lines.append("")
        for item in clinical_outcomes:
            label = item.get("label") or "Clinical value"
            if item.get("note"):
                lines.append(f"  • {label}: {_display(item['note'])}")
            elif label:
                lines.append(f"  • {label}")
            if item.get("estimated_annual_value"):
                lines.append(f"    Value: {item['estimated_annual_value']}")
        lines.append("")

    lines.append("Estimated Total Value")
    lines.append("-" * 21)
    lines.append("")
    value_bits: list[str] = []
    if annual_savings:
        value_bits.append(f"Drug savings: ${annual_savings:g}/year")
    hospital_labels = {item.get("label") for item in clinical_outcomes}
    if hospital_labels:
        value_bits.append(
            "Potential avoided costs: "
            + ", ".join(sorted(label for label in hospital_labels if label))
        )
    if value_bits:
        for bit in value_bits:
            lines.append(f"  • {bit}")
    else:
        lines.append("  • Clinical optimization value exceeds acquisition cost alone.")
    lines.append("")

    savings_table = format_cost_savings_table(report)
    drug_savings = [
        item for item in opportunities
        if item.get("estimated_monthly_cost") is not None or item.get("estimated_savings_note")
    ]
    if savings_table or drug_savings:
        lines.append("Drug savings detail")
        lines.append("-" * 20)
        lines.append("")
        if savings_table:
            lines.extend(savings_table)

    return lines
