"""Discover relevant official substance-related source pages from publisher indexes."""

from __future__ import annotations

import re
from html.parser import HTMLParser
from typing import Iterable
from urllib.parse import urljoin, urlparse

from backend.services.knowledge.sources.substance_related_risk.validation import (
    assert_https_official_url,
    normalize_host,
)

FDA_INDEX_URL = (
    "https://www.fda.gov/drugs/drug-safety-and-availability/drug-safety-communications"
)
FDA_AVAILABILITY_INDEX_URL = (
    "https://www.fda.gov/drugs/drug-safety-and-availability"
)

FDA_TOPIC_PATTERNS = (
    re.compile(r"opioid.*benzodiazepine|benzodiazepine.*opioid", re.I),
    re.compile(r"cns depressant", re.I),
    re.compile(r"gabapentin|pregabalin", re.I),
    re.compile(r"naloxone", re.I),
    re.compile(r"opioid overdose|overdose", re.I),
    re.compile(r"benzodiazepine.*(withdraw|depend|misuse|abuse|addiction)", re.I),
    re.compile(r"stimulant", re.I),
    re.compile(r"medication-assisted treatment|buprenorphine|methadone|naltrexone", re.I),
)

FDA_EXCLUDE_PATTERNS = (
    re.compile(r"animal|veterinary|pet\b", re.I),
    re.compile(r"cosmetic|device-only", re.I),
)


class _AnchorParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[tuple[str, str]] = []
        self._current_href: str | None = None
        self._text_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "a":
            return
        href = dict(attrs).get("href")
        if href:
            self._current_href = href
            self._text_parts = []

    def handle_data(self, data: str) -> None:
        if self._current_href is not None:
            self._text_parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag != "a" or self._current_href is None:
            return
        text = " ".join(part.strip() for part in self._text_parts if part.strip())
        self.links.append((self._current_href, text))
        self._current_href = None
        self._text_parts = []


def _is_fda_communication_url(url: str) -> bool:
    path = urlparse(url).path.lower()
    if "/drug-safety-communications/" in path:
        suffix = path.split("/drug-safety-communications/", 1)[-1].strip("/")
        return bool(suffix) and suffix != "drug-safety-communications"
    if "/drug-safety-and-availability/" not in path:
        return False
    suffix = path.split("/drug-safety-and-availability/", 1)[-1].strip("/")
    return bool(suffix) and suffix != "drug-safety-communications"


def discover_fda_safety_communications(
    html: str,
    *,
    base_url: str = FDA_INDEX_URL,
) -> list[dict[str, str]]:
    parser = _AnchorParser()
    parser.feed(html)
    discovered: dict[str, dict[str, str]] = {}
    for href, text in parser.links:
        absolute = urljoin(base_url, href)
        if not _is_fda_communication_url(absolute):
            continue
        try:
            assert_https_official_url(absolute, publisher="fda.gov")
        except ValueError:
            continue
        label = text or absolute.rsplit("/", 1)[-1].replace("-", " ")
        haystack = f"{label} {absolute}"
        if any(pattern.search(haystack) for pattern in FDA_EXCLUDE_PATTERNS):
            continue
        if not any(pattern.search(haystack) for pattern in FDA_TOPIC_PATTERNS):
            continue
        slug = absolute.rstrip("/").rsplit("/", 1)[-1]
        source_id = f"fda_safety_comm_{slug[:80]}"
        discovered[absolute] = {
            "source_id": source_id,
            "title": label.strip() or slug,
            "official_source_url": absolute,
            "document_identifier": slug,
        }
    return list(discovered.values())


def assert_resolved_official_domain(
    *,
    official_source_url: str,
    resolved_url: str,
    publisher_key: str,
) -> None:
    assert_https_official_url(official_source_url, publisher=publisher_key)
    official_host = normalize_host(official_source_url)
    resolved_host = normalize_host(resolved_url)
    if official_host != resolved_host:
        allowed = {official_host}
        if publisher_key == "fda.gov":
            allowed.add("www.fda.gov")
        if publisher_key == "cdc.gov":
            allowed.add("www.cdc.gov")
        if publisher_key == "samhsa.gov":
            allowed.update({"www.samhsa.gov", "store.samhsa.gov"})
        if publisher_key == "nida.nih.gov":
            allowed.update({"nida.nih.gov", "www.nida.nih.gov", "datashare.nida.nih.gov"})
        if resolved_host not in allowed:
            raise ValueError(
                f"substance_source_redirect_off_domain:{publisher_key}:{resolved_host}"
            )
