"""Connector protocol stub — authorized acquisition only.

Implementations must use APIs, bulk downloads, PMC, licensed channels, or
manual uploads. This module intentionally provides **no scraping helpers**.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from backend.services.evidence.acquisition.types import AcquisitionMethod


@dataclass(frozen=True)
class AcquisitionResult:
    """Placeholder for a future normalized acquisition payload."""

    source_id: str
    method: AcquisitionMethod
    documents: list[dict[str, Any]] = field(default_factory=list)
    notes: str | None = None


@runtime_checkable
class Connector(Protocol):
    """Authorized evidence connector.

    Concrete connectors should populate partitioned stores under
    ``data/evidence/`` via normalize → version → chunk → embed → index.
    They must not scrape HTML behind access controls or bypass 403s.
    """

    source_id: str
    method: AcquisitionMethod

    def acquire(self) -> AcquisitionResult:
        """Fetch authorized raw evidence for this source."""
        ...


class BaseConnector:
    """Optional base class for connectors (raises until implemented)."""

    source_id: str
    method: AcquisitionMethod

    def __init__(self, source_id: str, method: AcquisitionMethod) -> None:
        self.source_id = source_id
        self.method = method

    def acquire(self) -> AcquisitionResult:
        raise NotImplementedError(
            f"Connector {self.source_id!r} ({self.method.value}) is not implemented. "
            "Do not scrape; implement an authorized acquisition path."
        )
