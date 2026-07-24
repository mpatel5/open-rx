"""Load governed evidence records referenced by StructuredCriterion evidenceIds."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Evidence
from backend.models.structured_criterion import StructuredCriterion
from backend.services.knowledge.snapshot import KnowledgeSnapshot


def evidence_records_for_criterion(
    snapshot: KnowledgeSnapshot,
    criterion: StructuredCriterion,
) -> list[dict[str, Any]]:
    """Return evidence dicts from the snapshot for a criterion's evidenceIds."""
    if not criterion.evidenceIds:
        return []
    by_id = {record["id"]: record for record in snapshot.evidence if record.get("id")}
    return [by_id[evidence_id] for evidence_id in criterion.evidenceIds if evidence_id in by_id]


def evidence_from_records(records: list[dict[str, Any]]) -> list[Evidence]:
    """Convert governed evidence records into canonical Finding evidence objects."""
    evidence: list[Evidence] = []
    for record in records:
        excerpt = (
            record.get("excerpt")
            or record.get("citation")
            or record.get("summary")
            or ""
        )
        evidence.append(Evidence(
            source=record.get("sourceTitle") or record.get("source") or "DailyMed",
            source_type=record.get("sourceType") or "label",
            reference_url=record.get("canonicalUrl") or record.get("reference_url") or "",
            citation=str(excerpt).strip(),
            evidence_excerpt=str(excerpt).strip(),
            confidence="high",
        ))
    return evidence
