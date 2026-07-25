"""Retrieve governed clinical guideline documents with stable identity metadata."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from backend.services.knowledge.ingestion.guideline_sections import parse_guideline_sections
from backend.services.knowledge.ingestion.source_registry import assert_source_registered

_REPO_ROOT = Path(__file__).resolve().parents[4]
_EVIDENCE_ROOT = _REPO_ROOT / "data" / "evidence"
_METADATA_FILENAMES = ("metadata.json", "meta.json")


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


def _load_package_metadata(corpus_path: Path) -> dict[str, Any]:
    for name in _METADATA_FILENAMES:
        meta_path = corpus_path / name
        if meta_path.exists():
            return json.loads(meta_path.read_text(encoding="utf-8"))
    raise FileNotFoundError(f"Guideline corpus missing metadata at {corpus_path}.")


def _load_sections(corpus_path: Path, raw_text: str) -> tuple[dict[str, str], dict[str, list[str]]]:
    sections_path = corpus_path / "sections.json"
    if sections_path.exists():
        payload = json.loads(sections_path.read_text(encoding="utf-8"))
        section_text: dict[str, str] = {}
        section_hierarchy: dict[str, list[str]] = {}
        parsed_text, parsed_hierarchy = parse_guideline_sections(raw_text)
        for item in payload.get("sections") or []:
            section_key = str(item.get("sectionKey") or "")
            if not section_key:
                continue
            hierarchy = list(item.get("hierarchy") or [])
            section_hierarchy[section_key] = hierarchy
            section_text[section_key] = parsed_text.get(section_key, "")
        if section_text:
            return section_text, section_hierarchy
    return parse_guideline_sections(raw_text)



def load_governed_guideline_document(
    *,
    corpus_path: Path,
    retrieved_at: str | None = None,
) -> GovernedGuidelineDocument:
    """Load a versioned guideline excerpt from the governed evidence corpus."""
    assert_source_registered("clinical_guideline")
    extracted_path = corpus_path / "extracted.txt"
    if not extracted_path.exists():
        raise FileNotFoundError(f"Guideline corpus missing extracted text at {corpus_path}.")

    meta = _load_package_metadata(corpus_path)
    raw_text = extracted_path.read_text()
    document_hash = str(meta.get("extracted_text_hash") or hashlib.sha256(raw_text.encode()).hexdigest())
    section_text, section_hierarchy = _load_sections(corpus_path, raw_text)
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
