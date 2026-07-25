"""Attach Cost Plus quotes to screened candidates."""

from __future__ import annotations

from typing import Any


def attach_cost_quotes(candidates: list[dict[str, Any]], *, context: dict[str, Any]) -> list[dict[str, Any]]:
    cost_index = context.get("cost_index") or {}
    enriched: list[dict[str, Any]] = []
    for candidate in candidates:
        name = str(candidate.get("normalized_name") or candidate.get("name") or "").lower()
        enriched.append({**candidate, "cost_quote": cost_index.get(name)})
    return enriched
