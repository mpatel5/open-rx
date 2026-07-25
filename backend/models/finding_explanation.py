"""Explainability contract for clinical findings."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class FindingExplanation:
    """
    Audit trail for why a finding exists and how it was produced.

    Answers:
      - Why did this finding occur?
      - What knowledge supported it?
      - What reasoning steps were applied?
      - What policy determined its severity?
    """

    why: str
    knowledge_record_ids: tuple[str, ...] = field(default_factory=tuple)
    reasoning_graph_id: str | None = None
    policy_snapshot_id: str | None = None
    reasoning_steps: tuple[str, ...] = field(default_factory=tuple)

    def to_extra(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"why": self.why}
        if self.knowledge_record_ids:
            payload["knowledge_record_ids"] = list(self.knowledge_record_ids)
        if self.reasoning_graph_id:
            payload["reasoning_graph_id"] = self.reasoning_graph_id
        if self.policy_snapshot_id:
            payload["policy_snapshot_id"] = self.policy_snapshot_id
        if self.reasoning_steps:
            payload["reasoning_steps"] = list(self.reasoning_steps)
        return payload

    @classmethod
    def from_extra(cls, extra: dict[str, Any] | None) -> FindingExplanation | None:
        if not extra:
            return None
        why = extra.get("why")
        if not why:
            return None
        knowledge_ids = extra.get("knowledge_record_ids") or []
        steps = extra.get("reasoning_steps") or []
        return cls(
            why=str(why),
            knowledge_record_ids=tuple(str(item) for item in knowledge_ids),
            reasoning_graph_id=extra.get("reasoning_graph_id"),
            policy_snapshot_id=extra.get("policy_snapshot_id"),
            reasoning_steps=tuple(str(item) for item in steps),
        )
