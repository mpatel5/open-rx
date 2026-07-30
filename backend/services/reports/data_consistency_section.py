"""Render the Data Consistency (conflict) section.

Distinct from Data Completeness: these are contradictions in data we *do* have,
not gaps. Surfacing them explicitly is a trust feature — the engine says
"these values disagree" rather than silently picking one.
"""

from __future__ import annotations

_SEVERITY_ICON = {"high": "⚠", "moderate": "•"}


def format_data_consistency(report: dict | None) -> list[str]:
    if not report or not report.get("conflicts"):
        return []

    conflicts = report["conflicts"]
    lines = [
        "Data Conflicts",
        "==============",
        "",
        f"{len(conflicts)} conflict(s) detected in the record — resolve before acting on recommendations.",
        "",
    ]
    for conflict in conflicts:
        icon = _SEVERITY_ICON.get(conflict.get("severity"), "•")
        lines.append(f"{icon} {conflict.get('issue')}")
        if conflict.get("recommendation"):
            lines.append(f"    → {conflict['recommendation']}")
    lines.append("")
    return lines
