"""Immutable knowledge records from authoritative sources."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def knowledge_record_id(
    *,
    source: str,
    source_version: str,
    record_type: str,
    content: Mapping[str, Any],
) -> str:
    """Stable content-addressed identifier for an immutable knowledge record."""
    payload = json.dumps(
        {
            "source": source,
            "source_version": source_version,
            "record_type": record_type,
            "content": dict(content),
        },
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(payload.encode()).hexdigest()[:24]


@dataclass(frozen=True)
class KnowledgeRecord:
    """
    Immutable fact from an authoritative source.

    Clinical Intelligence and Policy reference records by id; they never mutate them.
    """

    record_id: str
    source: str
    source_version: str
    record_type: str
    content: Mapping[str, Any]
    retrieved_at: str
    reference_url: str | None = None
    citation: str | None = None
    excerpt: str | None = None

    @classmethod
    def create(
        cls,
        *,
        source: str,
        source_version: str,
        record_type: str,
        content: Mapping[str, Any],
        reference_url: str | None = None,
        citation: str | None = None,
        excerpt: str | None = None,
        retrieved_at: str | None = None,
    ) -> KnowledgeRecord:
        record_id = knowledge_record_id(
            source=source,
            source_version=source_version,
            record_type=record_type,
            content=content,
        )
        return cls(
            record_id=record_id,
            source=source,
            source_version=source_version,
            record_type=record_type,
            content=dict(content),
            retrieved_at=retrieved_at or _utc_now_iso(),
            reference_url=reference_url,
            citation=citation,
            excerpt=excerpt,
        )


@dataclass(frozen=True)
class KnowledgeBundle:
    """Immutable collection of knowledge records returned by a layer query."""

    query_id: str
    records: tuple[KnowledgeRecord, ...] = field(default_factory=tuple)
    resolved_at: str = field(default_factory=_utc_now_iso)

    def by_type(self, record_type: str) -> tuple[KnowledgeRecord, ...]:
        return tuple(record for record in self.records if record.record_type == record_type)

    def record_ids(self) -> list[str]:
        return [record.record_id for record in self.records]
