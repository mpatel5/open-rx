"""Workflow ordering for recommendation lists."""

from __future__ import annotations

_PRIORITY_RANK = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}


def recommendation_workflow_sort_key(rec: dict) -> tuple:
    """Due date, then confidence (desc), then medication name."""
    due = rec.get("due_date") or "9999-99-99"
    confidence = (rec.get("confidence") or {}).get("percent")
    confidence_key = -(confidence if confidence is not None else 0)
    medication = (rec.get("medication") or rec.get("title") or "").lower()
    return due, confidence_key, medication


def sort_recommendations_for_workflow(recommendations: list[dict]) -> list[dict]:
    return sorted(
        recommendations,
        key=lambda item: (
            _PRIORITY_RANK.get(item.get("priority") or "Low", 9),
            *recommendation_workflow_sort_key(item),
            item.get("id") or "",
        ),
    )
