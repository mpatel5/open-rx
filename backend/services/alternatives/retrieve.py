"""Retrieve guideline-supported alternative candidates from Knowledge Layer."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding
from backend.services.knowledge.layer import KnowledgeLayer
from backend.services.knowledge.query import KnowledgeQuery


def retrieve_candidates(trigger_finding: Finding, *, context: dict[str, Any]) -> list[dict[str, Any]]:
    layer = KnowledgeLayer()
    subject = trigger_finding.medication or (trigger_finding.medications or ["unknown"])[0]
    bundle = layer.query(
        KnowledgeQuery(
            subject=str(subject),
            aspects=("therapy_recommendation",),
            context={
                "guideline_chunks": context.get("guideline_chunks") or [],
                "trigger_finding_id": trigger_finding.finding_id,
            },
            source_filter=("guidelines",),
        )
    )
    candidates: list[dict[str, Any]] = []
    for record in bundle.records:
        text = str(record.content.get("text") or "")
        if not text:
            continue
        candidates.append(
            {
                "name": _candidate_name_from_record(record.content),
                "source_record_id": record.record_id,
                "text": text,
            }
        )
    return candidates


def _candidate_name_from_record(content: dict[str, Any]) -> str:
    text = str(content.get("text") or "")
    for token in ("arb", "losartan", "valsartan", "acetaminophen"):
        if token in text.lower():
            return token
    return "alternative"
