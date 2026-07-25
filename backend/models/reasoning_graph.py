"""Reasoning graph for Infer stage and explainability."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal


ReasoningNodeKind = Literal[
    "finding",
    "knowledge",
    "patient_fact",
    "calculated",
    "inferred",
    "comparison",
]

ReasoningEdgeRelation = Literal[
    "supports",
    "triggers",
    "combines_with",
    "contradicts",
    "derives",
]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@dataclass(frozen=True)
class ReasoningNode:
    id: str
    kind: ReasoningNodeKind
    ref_id: str
    label: str


@dataclass(frozen=True)
class ReasoningEdge:
    source: str
    target: str
    relation: ReasoningEdgeRelation


@dataclass(frozen=True)
class ReasoningGraph:
    """Directed graph of facts, knowledge, and derived conclusions."""

    graph_id: str
    nodes: tuple[ReasoningNode, ...] = field(default_factory=tuple)
    edges: tuple[ReasoningEdge, ...] = field(default_factory=tuple)
    created_at: str = field(default_factory=_utc_now_iso)

    @classmethod
    def build(
        cls,
        *,
        nodes: list[ReasoningNode],
        edges: list[ReasoningEdge],
    ) -> ReasoningGraph:
        payload = json.dumps(
            {
                "nodes": [node.__dict__ for node in nodes],
                "edges": [edge.__dict__ for edge in edges],
            },
            sort_keys=True,
        )
        graph_id = hashlib.sha256(payload.encode()).hexdigest()[:24]
        return cls(
            graph_id=graph_id,
            nodes=tuple(nodes),
            edges=tuple(edges),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "graph_id": self.graph_id,
            "created_at": self.created_at,
            "nodes": [node.__dict__ for node in self.nodes],
            "edges": [edge.__dict__ for edge in self.edges],
        }

    def step_labels(self) -> list[str]:
        """Ordered human-readable trace for reports."""
        if not self.nodes:
            return []
        return [node.label for node in self.nodes]
