"""Load governed evidence records referenced by StructuredCriterion evidenceIds."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Evidence
from backend.models.structured_criterion import StructuredCriterion
from backend.services.evidence.evidence_provenance import resolve_evidence_provenance
from backend.services.evidence.guideline_registry import guideline_navigation_url
from backend.services.evidence.publication_url import _canonicalize_publication_url
from backend.services.knowledge.snapshot import KnowledgeSnapshot


def _http_reference_url(value: str | None) -> str:
    url = _canonicalize_publication_url(str(value or "").strip())
    return url if url.startswith("http") else ""


def _reference_url_from_record(record: dict[str, Any]) -> str:
    for key in ("canonicalUrl", "canonical_url", "reference_url"):
        url = _http_reference_url(record.get(key))
        if url:
            return url

    provenance = resolve_evidence_provenance(record)
    for key in ("originalSourceUrl", "navigationUrl", "canonicalUrl", "reference_url"):
        url = _http_reference_url(provenance.get(key))
        if url:
            return url

    source_id = provenance.get("sourceId")
    if source_id:
        nav = guideline_navigation_url(str(source_id))
        if nav:
            return nav
    return ""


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
            source_type=_evidence_source_type(record),
            reference_url=_reference_url_from_record(record),
            citation=str(excerpt).strip(),
            evidence_excerpt=str(excerpt).strip(),
            confidence="high",
            section=record.get("sectionTitle") or record.get("section"),
        ))
    return evidence


def _evidence_source_type(record: dict[str, Any]) -> str:
    raw = str(record.get("sourceType") or record.get("source_type") or "label").lower()
    if raw in {"dailymed_label", "fda_label", "label"}:
        return "dailymed_label"
    if raw in {"guideline_rag", "guideline", "clinical_guideline"}:
        return "guideline"
    return raw or "label"
