"""Consumer-agnostic knowledge queries."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class KnowledgeQuery:
    """
    Source-agnostic question to the Knowledge Layer.

    The layer does not know which downstream workflow consumes the answer.
    """

    subject: str | tuple[str, ...]
    aspects: tuple[str, ...] = field(default_factory=tuple)
    context: dict[str, Any] = field(default_factory=dict)
    source_filter: tuple[str, ...] = field(default_factory=tuple)

    def query_key(self) -> str:
        subject_key = (
            "|".join(self.subject)
            if isinstance(self.subject, tuple)
            else str(self.subject)
        )
        aspects = ",".join(self.aspects)
        sources = ",".join(self.source_filter) or "*"
        return f"{subject_key}::{aspects}::{sources}"
