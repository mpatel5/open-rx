"""Retrieve governed DailyMed SPL documents with stable identity metadata."""

from __future__ import annotations

import hashlib
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

import requests

from backend.services.evidence.dailymed import (
    BASE_URL,
    HL7_NS,
    fetch_spl_section_lists,
    search_dailymed,
)
from backend.services.knowledge.ingestion.source_registry import assert_source_registered
from backend.services.knowledge.ingestion.versions import SPL_SECTION_PARSER_VERSION

FetchXmlFn = Callable[[str], bytes]
SearchSplFn = Callable[[str], dict[str, Any]]


@dataclass
class GovernedSplDocument:
    source_id: str
    setid: str
    title: str
    published_date: str | None
    effective_time: str | None
    retrieved_at: str
    document_hash: str
    section_lists: dict[str, list[str]] = field(default_factory=dict)
    raw_xml_bytes: bytes = b""

    def section_text(self, section_key: str) -> str:
        parts = self.section_lists.get(section_key) or []
        return "\n\n".join(part.strip() for part in parts if part and part.strip()).strip()


def _element_text(element: ET.Element | None) -> str:
    if element is None:
        return ""
    chunks = [element.text or ""]
    for child in element.iter():
        if child is not element and child.text:
            chunks.append(child.text)
        if child.tail:
            chunks.append(child.tail)
    return re.sub(r"\s+", " ", "".join(chunks)).strip()


def _extract_effective_time(root: ET.Element) -> str | None:
    for tag in ("effectiveTime",):
        for node in root.iter(f"{{{HL7_NS['hl7']}}}{tag}"):
            value = node.attrib.get("value")
            if value:
                return value
    return None


def _default_fetch_xml(setid: str) -> bytes:
    url = f"{BASE_URL}/spls/{setid}.xml"
    response = requests.get(url, timeout=20)
    response.raise_for_status()
    return response.content


def resolve_spl_search_match(
    ingredient_name: str,
    *,
    search_fn: SearchSplFn = search_dailymed,
) -> dict[str, Any]:
    assert_source_registered("dailymed_spl")
    result = search_fn(ingredient_name)
    primary = result.get("primary_match")
    if not primary or not primary.get("setid"):
        raise ValueError(f"No DailyMed SPL match found for ingredient {ingredient_name!r}.")
    return primary


def retrieve_governed_spl_document(
    *,
    setid: str,
    title: str | None = None,
    published_date: str | None = None,
    fetch_xml: FetchXmlFn | None = None,
    section_fetcher: Callable[[str], dict[str, list[str]]] | None = None,
) -> GovernedSplDocument:
    """Download SPL XML, hash it, parse sections, and return governed document identity."""
    assert_source_registered("dailymed_spl")
    cleaned_setid = str(setid).strip()
    if not cleaned_setid:
        raise ValueError("setid is required.")

    fetch_xml = fetch_xml or _default_fetch_xml
    section_fetcher = section_fetcher or fetch_spl_section_lists

    raw_xml = fetch_xml(cleaned_setid)
    document_hash = hashlib.sha256(raw_xml).hexdigest()
    retrieved_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()

    effective_time = None
    try:
        root = ET.fromstring(raw_xml)
        effective_time = _extract_effective_time(root)
        if not title:
            title_node = root.find(".//hl7:title", HL7_NS)
            title = _element_text(title_node) or cleaned_setid
    except ET.ParseError:
        title = title or cleaned_setid

    sections = section_fetcher(cleaned_setid)
    if not sections:
        raise ValueError(f"No SPL sections parsed for setid {cleaned_setid!r}.")

    return GovernedSplDocument(
        source_id="dailymed_spl",
        setid=cleaned_setid,
        title=title or cleaned_setid,
        published_date=published_date,
        effective_time=effective_time,
        retrieved_at=retrieved_at,
        document_hash=document_hash,
        section_lists=sections,
        raw_xml_bytes=raw_xml,
    )
