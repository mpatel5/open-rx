"""Retrieve governed clinical guideline documents with stable identity metadata."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from backend.services.knowledge.ingestion.source_registry import assert_source_registered
from backend.services.knowledge.ingestion.versions import GUIDELINE_SECTION_PARSER_VERSION

_REPO_ROOT = Path(__file__).resolve().parents[4]
_EVIDENCE_ROOT = _REPO_ROOT / "data" / "evidence"


@dataclass
class GovernedGuidelineDocument:
    source_id: str
    document_id: str
    title: str
    version: str
    organization: str
    published_date: str | None
    retrieved_at: str
    document_hash: str
    route_id: str | None
    topic_id: str | None
    source_url: str | None
    section_text: dict[str, str] = field(default_factory=dict)
    section_hierarchy: dict[str, list[str]] = field(default_factory=dict)
    raw_text: str = ""

    def section_body(self, section_key: str) -> str:
        return self.section_text.get(section_key, "")


def _normalize_span(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _parse_sections(raw_text: str) -> tuple[dict[str, str], dict[str, list[str]]]:
    section_text: dict[str, str] = {}
    section_hierarchy: dict[str, list[str]] = {}
    current_key = "document"
    current_title = "Document"
    current_lines: list[str] = []
    hierarchy_stack: list[str] = []

    def flush() -> None:
        nonlocal current_lines
        body = _normalize_span("\n".join(current_lines))
        if body:
            section_text[current_key] = body
            section_hierarchy[current_key] = list(hierarchy_stack)
        current_lines = []

    for line in raw_text.splitlines():
        heading = re.match(r"^##\s+(.+)$", line.strip())
        if heading:
            flush()
            current_title = heading.group(1).strip()
            current_key = re.sub(r"[^a-z0-9]+", "_", current_title.lower()).strip("_")
            hierarchy_stack = [current_title]
            continue
        if line.strip():
            current_lines.append(line.strip())
    flush()
    return section_text, section_hierarchy


def load_governed_guideline_document(
    *,
    corpus_path: Path,
    retrieved_at: str | None = None,
) -> GovernedGuidelineDocument:
    """Load a versioned guideline excerpt from the governed evidence corpus."""
    assert_source_registered("clinical_guideline")
    meta_path = corpus_path / "meta.json"
    extracted_path = corpus_path / "extracted.txt"
    if not meta_path.exists() or not extracted_path.exists():
        raise FileNotFoundError(f"Guideline corpus missing meta or extracted text at {corpus_path}.")

    meta = json.loads(meta_path.read_text())
    raw_text = extracted_path.read_text()
    document_hash = hashlib.sha256(raw_text.encode()).hexdigest()
    section_text, section_hierarchy = _parse_sections(raw_text)
    acquisition = meta.get("acquisition") or {}

    return GovernedGuidelineDocument(
        source_id="clinical_guideline",
        document_id=str(meta.get("guideline_id") or meta.get("catalog_id") or corpus_path.name),
        title=str(meta.get("title") or ""),
        version=str(meta.get("version") or ""),
        organization=str(meta.get("organization") or ""),
        published_date=meta.get("published_date"),
        retrieved_at=retrieved_at or str(acquisition.get("acquired_at") or ""),
        document_hash=document_hash,
        route_id=meta.get("route_id"),
        topic_id=meta.get("topic_id"),
        source_url=acquisition.get("source_url"),
        section_text=section_text,
        section_hierarchy=section_hierarchy,
        raw_text=raw_text,
    )


def default_af_guideline_corpus_path() -> Path:
    return _EVIDENCE_ROOT / "cardiology" / "acc_aha" / "af_2023_acc_aha_accp_hrs"


def assert_guideline_source_registered() -> dict[str, Any]:
    """Ensure clinical guideline source is registered before ingestion work proceeds."""
    return assert_source_registered("clinical_guideline")
