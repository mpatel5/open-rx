"""Render the Data Completeness report section.

Placed immediately after the Executive Summary so a clinician sees, up front,
how complete the record is and which analyses could not be fully performed.
"""

from __future__ import annotations


def format_data_completeness(report: dict | None) -> list[str]:
    if not report:
        return []

    pct = report.get("completeness_pct")
    confidence = report.get("confidence_level")
    reliability = report.get("reliability")
    domains = report.get("domains") or []
    missing = report.get("missing") or []
    blocked = report.get("blocked_analyses") or []

    lines = [
        "Data Completeness",
        "=================",
        "",
    ]
    if pct is not None:
        lines.append(f"Overall completeness: {pct:g}%")
    if confidence:
        lines.append(f"Assessment confidence: {str(confidence).title()}")
    if reliability:
        lines.append(f"Recommendation reliability: {str(reliability).title()}")
    lines.append("")

    if domains:
        lines.append("By domain")
        lines.append("---------")
        for domain in domains:
            dpct = domain.get("pct")
            value = f"{dpct:g}%" if dpct is not None else str(domain.get("status") or "").title()
            lines.append(f"  {domain.get('domain'):<14} {value}")
        lines.append("")

    if not missing:
        lines.append("Record is sufficiently complete for regimen review.")
        lines.append("")
        return lines

    lines.append("Missing information")
    lines.append("-------------------")
    for item in missing:
        label = item.get("label") or item.get("key")
        lines.append(f"  \u26a0 {label}")
    lines.append("")

    if blocked:
        lines.append("Analyses that could not be fully performed")
        lines.append("------------------------------------------")
        for analysis in blocked:
            lines.append(f"  \u2022 {analysis}")
        lines.append("")

    next_step = report.get("recommended_next_step")
    if next_step:
        lines.append("Recommended next step")
        lines.append("---------------------")
        lines.append(f"  {next_step}")
        lines.append("")

    return lines
