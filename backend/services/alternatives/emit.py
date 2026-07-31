"""Emit AlternativeFinding objects for eligible candidates."""

from __future__ import annotations

from backend.models.finding import Evidence, Finding
from backend.services.alternatives.engine import AlternativeCandidate, AlternativeFinding


def emit_alternative_findings(
    trigger_finding: Finding,
    candidates: list[dict],
) -> list[AlternativeFinding]:
    emitted: list[AlternativeFinding] = []
    parent_id = trigger_finding.finding_id or trigger_finding.resolved_finding_id()
    for candidate in candidates[:3]:
        name = str(candidate.get("normalized_name") or candidate.get("name") or "alternative")
        alt_candidate = AlternativeCandidate(
            name=name,
            rxcui=candidate.get("rxcui"),
            knowledge_record_ids=[candidate.get("source_record_id")] if candidate.get("source_record_id") else [],
            cost_quote=candidate.get("cost_quote"),
            safety_passed=True,
            rank_score=float(candidate.get("rank_score") or 0.0),
        )
        finding = Finding(
            category="guideline_optimization",
            severity="moderate",
            recommendation=f"Consider {name} as a screened alternative.",
            rationale=f"Alternative identified for parent finding {parent_id}.",
            confidence="moderate",
            finding_id=f"alt_{parent_id}_{name}",
            headline="Screened therapeutic alternative",
            engine="alternative_engine",
            medication=name,
            evidence=[
                Evidence(
                    source="Guideline Knowledge",
                    source_type="retrieved",
                    reference_url="https://openrx.local/alternative-engine",
                    citation=candidate.get("text"),
                    confidence="moderate",
                )
            ],
            extra={
                "parent_finding_id": parent_id,
                "knowledge_record_ids": alt_candidate.knowledge_record_ids,
                "alternative_engine": True,
            },
        )
        emitted.append(AlternativeFinding(parent_finding_id=parent_id, candidate=alt_candidate, finding=finding))
    return emitted
