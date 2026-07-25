"""Infer stage — reasoning graph placeholder for Slice 1."""

from __future__ import annotations

from backend.models.finding import Finding
from backend.models.reasoning_graph import ReasoningGraph


def infer_findings(
    *,
    findings: list[Finding],
    reasoning_graph: ReasoningGraph | None = None,
) -> tuple[list[Finding], ReasoningGraph | None]:
    """Slice 1: pass-through. Slice 3 adds governed graph derivations."""
    return list(findings), reasoning_graph
