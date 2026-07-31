"""Knowledge Source — authoritative provenance and navigation for clinical evidence."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

KnowledgeSourceStatus = Literal["governed", "manifest_only", "registry_navigation", "legacy"]
SourceUrlMethod = Literal[
    "verified_publication",
    "pdf_extraction",
    "ingestion_metadata",
    "manual_entry",
    "missing",
]
VerificationStatus = Literal["verified", "needs_review", "invalid", "missing"]

# originalSourceUrl: official publication URL identifying the governed document,
# as printed on the document or verified from the official publisher/guideline org.
# navigationUrl: separate user-facing link to the organization's guideline portal.


@dataclass
class KnowledgeSource:
    sourceId: str
    organization: str = ""
    guideline: str = ""
    version: str = ""
    publicationDate: str = ""
    publisher: str = ""
    doi: str = ""
    originalSourceUrl: str | None = None
    navigationUrl: str | None = None
    localPdf: str | None = None
    contentHash: str | None = None
    snapshotIds: list[str] = field(default_factory=list)
    ingestionMetaFile: str | None = None
    retrievedAt: str | None = None
    status: KnowledgeSourceStatus = "governed"
    sourceUrlMethod: SourceUrlMethod | None = None
    pdfExtractionPage: int | None = None
    extractionContext: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        return {key: value for key, value in payload.items() if value not in (None, "", [])}
