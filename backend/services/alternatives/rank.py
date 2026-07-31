"""Rank screened alternative candidates."""

from __future__ import annotations

from typing import Any


def rank_candidates(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    def score(candidate: dict[str, Any]) -> float:
        value = 1.0
        cost = candidate.get("cost_quote") or {}
        price = cost.get("price") or cost.get("monthly_cost")
        if isinstance(price, (int, float)):
            value -= min(float(price) / 1000.0, 0.5)
        return value

    return sorted(candidates, key=score, reverse=True)
