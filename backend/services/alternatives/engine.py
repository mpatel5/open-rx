"""Alternative Engine — Finding-triggered therapeutic alternative workflow."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from backend.models.finding import Finding


@dataclass
class AlternativeCandidate:
    name: str
    rxcui: str | None = None
    knowledge_record_ids: list[str] = field(default_factory=list)
    cost_quote: dict[str, Any] | None = None
    safety_passed: bool = False
    rank_score: float = 0.0


@dataclass
class AlternativeFinding:
    parent_finding_id: str
    candidate: AlternativeCandidate
    finding: Finding | None = None


class AlternativeEngine:
    """
    Generate screened therapeutic alternatives for a parent clinical finding.

    Requires a Finding trigger — never starts from raw medications.
    """

    def run(self, trigger_finding: Finding, *, context: dict[str, Any]) -> list[AlternativeFinding]:
        if trigger_finding is None:
            raise ValueError("AlternativeEngine requires a parent Finding")
        if not self._is_eligible_trigger(trigger_finding):
            return []

        from backend.services.alternatives.retrieve import retrieve_candidates
        from backend.services.alternatives.normalize import normalize_candidates
        from backend.services.alternatives.safety_screen import safety_screen_candidates
        from backend.services.alternatives.cost import attach_cost_quotes
        from backend.services.alternatives.rank import rank_candidates
        from backend.services.alternatives.emit import emit_alternative_findings

        raw_candidates = retrieve_candidates(trigger_finding, context=context)
        normalized = normalize_candidates(raw_candidates)
        screened = safety_screen_candidates(
            trigger_finding,
            normalized,
            patient=context.get("patient") or {},
            medications=context.get("medications") or [],
        )
        with_cost = attach_cost_quotes(screened, context=context)
        ranked = rank_candidates(with_cost)
        return emit_alternative_findings(trigger_finding, ranked)

    @staticmethod
    def _is_eligible_trigger(finding: Finding) -> bool:
        extra = finding.extra or {}
        if extra.get("triggers_alternative_engine"):
            return True
        return finding.category in {"contraindication", "pregnancy", "interaction", "guideline_gap"}
