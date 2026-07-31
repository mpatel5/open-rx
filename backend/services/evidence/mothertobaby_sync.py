"""Build the MotherToBaby fact-sheet index catalog from the WordPress REST API."""

from __future__ import annotations

import re
from typing import Any

import requests

from backend.services.evidence.mothertobaby import (
    ATTRIBUTION,
    FACT_SHEETS_INDEX_URL,
    REQUEST_HEADERS,
    REQUEST_TIMEOUT,
    REST_BASE,
    _normalize_alias,
    _strip_tags,
)

_PAGE_SIZE = 100


def _aliases_from_title(title: str) -> list[str]:
    aliases: list[str] = []
    seen: set[str] = set()

    def add(value: str) -> None:
        normalized = _normalize_alias(value)
        if not normalized or normalized in seen:
            return
        seen.add(normalized)
        aliases.append(normalized)

    clean = _strip_tags(title)
    for segment in re.split(r"\s*\|\s*", clean):
        segment = segment.strip()
        if not segment:
            continue
        add(segment)
        match = re.match(r"^(.+?)\s*\(([^)]+)\)\s*$", segment)
        if match:
            add(match.group(1))
            for brand in re.split(r"\s*,\s*|\s+and\s+", match.group(2)):
                add(brand)

    return aliases


def _sheet_from_api_row(row: dict[str, Any]) -> dict[str, Any] | None:
    slug = str(row.get("slug") or "").strip()
    url = str(row.get("link") or "").strip()
    if not slug or not url:
        return None

    title = _strip_tags((row.get("title") or {}).get("rendered") or slug)
    aliases = _aliases_from_title(title)
    return {
        "display_name": title,
        "sheet_title": title,
        "slug": slug,
        "url": url,
        "aliases": aliases,
        "guideline_id": f"mothertobaby_{slug}",
        "modified_gmt": row.get("modified_gmt") or row.get("modified"),
    }


def fetch_fact_sheet_rows(
    *,
    api_base: str = REST_BASE,
    session: requests.Session | None = None,
) -> list[dict[str, Any]]:
    client = session or requests.Session()
    rows: list[dict[str, Any]] = []
    page = 1

    while True:
        response = client.get(
            api_base,
            params={"per_page": _PAGE_SIZE, "page": page},
            timeout=REQUEST_TIMEOUT,
            headers=REQUEST_HEADERS,
        )
        response.raise_for_status()
        batch = response.json()
        if not isinstance(batch, list) or not batch:
            break
        rows.extend(batch)
        total_pages = int(response.headers.get("X-WP-TotalPages") or 1)
        if page >= total_pages:
            break
        page += 1

    return rows


def build_fact_sheet_catalog(
    rows: list[dict[str, Any]],
    *,
    existing: dict[str, Any] | None = None,
) -> dict[str, Any]:
    sheets: list[dict[str, Any]] = []
    for row in rows:
        sheet = _sheet_from_api_row(row)
        if sheet is not None:
            sheets.append(sheet)

    sheets.sort(key=lambda item: str(item.get("slug") or ""))
    payload = dict(existing or {})
    payload.update(
        {
            "source": ATTRIBUTION,
            "source_id": "mothertobaby_api",
            "source_type": "synced",
            "title": "MotherToBaby fact sheets (synced from mothertobaby.org API)",
            "index_url": FACT_SHEETS_INDEX_URL,
            "api": REST_BASE,
            "sheet_count": len(sheets),
            "sheets": sheets,
        }
    )
    return payload
