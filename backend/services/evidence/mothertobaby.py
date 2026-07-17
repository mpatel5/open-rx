"""
OpenRx Module: MotherToBaby Fact Sheets

RETRIEVED
---------
• MotherToBaby pregnancy and breastfeeding exposure fact sheets via WordPress REST API
• https://mothertobaby.org/fact-sheets/

CURATED
-------
• data/reference/mothertobaby/fact_sheets.json — drug-specific sheet URLs for RAG + lookup

DYNAMIC
-------
• Ingredient lookup at runtime when pregnancy or breastfeeding is documented
"""

from __future__ import annotations

import html
import json
import re
from functools import lru_cache
from pathlib import Path

import requests

from backend.db_cache import get_cached, set_cached
from backend.paths import REFERENCE_DATA_DIR

REST_BASE = "https://mothertobaby.org/wp-json/wp/v2/fact-sheets"
FACT_SHEETS_INDEX_URL = "https://mothertobaby.org/fact-sheets/"
EXPOSURES_URL = "https://mothertobaby.org/pregnancy-breastfeeding-exposures/"
ATTRIBUTION = (
    "MotherToBaby, Organization of Teratology Information Specialists (OTIS)"
)
CACHE_SOURCE = "MotherToBaby"
REQUEST_TIMEOUT = 20
CATALOG_PATH = REFERENCE_DATA_DIR / "mothertobaby" / "fact_sheets.json"


def _strip_tags(text: str) -> str:
    cleaned = re.sub(r"(?is)<script.*?>.*?</script>", " ", text)
    cleaned = re.sub(r"(?is)<style.*?>.*?</style>", " ", cleaned)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = html.unescape(cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _slugify_ingredient(ingredient: str) -> str:
    slug = ingredient.strip().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", slug)
    return slug.strip("-")


def _normalize_alias(value: str) -> str:
    text = (value or "").strip().lower()
    text = text.replace("®", "").replace("©", "").replace("™", "")
    text = re.sub(r"\s+", " ", text)
    return text


@lru_cache(maxsize=1)
def load_mothertobaby_catalog() -> dict:
    """Load curated MotherToBaby fact-sheet catalog (drug → specific URL)."""
    path = Path(CATALOG_PATH)
    if not path.exists():
        return {"sheets": [], "by_alias": {}}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"sheets": [], "by_alias": {}}

    by_alias: dict[str, dict] = {}
    for sheet in payload.get("sheets") or []:
        if not isinstance(sheet, dict) or not sheet.get("url"):
            continue
        keys = [
            sheet.get("display_name"),
            sheet.get("sheet_title"),
            sheet.get("slug"),
            *(sheet.get("aliases") or []),
        ]
        for key in keys:
            normalized = _normalize_alias(str(key or ""))
            if normalized and normalized not in by_alias:
                by_alias[normalized] = sheet
    return {
        "source": payload.get("source") or ATTRIBUTION,
        "index_url": payload.get("index_url") or FACT_SHEETS_INDEX_URL,
        "sheets": payload.get("sheets") or [],
        "by_alias": by_alias,
    }


def lookup_mothertobaby_sheet(ingredient: str) -> dict | None:
    """Return curated sheet metadata for an ingredient/brand/class name."""
    key = _normalize_alias(ingredient)
    if not key:
        return None
    catalog = load_mothertobaby_catalog()
    by_alias = catalog.get("by_alias") or {}
    if key in by_alias:
        return by_alias[key]

    # Prefix / containment fallback for multi-word aliases.
    for alias, sheet in by_alias.items():
        if len(alias) < 4:
            continue
        if key.startswith(alias) or alias.startswith(key) or f" {alias} " in f" {key} ":
            return sheet
    return None


def mothertobaby_rag_sources() -> list[dict]:
    """Guideline-crawler source entries for MotherToBaby fact sheets."""
    catalog = load_mothertobaby_catalog()
    sources: list[dict] = []
    for sheet in catalog.get("sheets") or []:
        url = sheet.get("url")
        if not url:
            continue
        title = sheet.get("sheet_title") or sheet.get("display_name") or "MotherToBaby"
        sources.append({
            "url": url,
            "title": f"MotherToBaby: {title}",
            "category": "Reproductive",
            "guideline_id": sheet.get("guideline_id") or f"mothertobaby_{sheet.get('slug') or 'sheet'}",
        })
    return sources


def _extract_h2_section(raw_html: str, heading_fragment: str) -> str:
    pattern = (
        rf"<h2[^>]*>[^<]*{re.escape(heading_fragment)}[^<]*</h2>"
        rf"(.*?)(?=<h2|<div class=\"pdfprnt|$)"
    )
    match = re.search(pattern, raw_html, re.IGNORECASE | re.DOTALL)
    if not match:
        return ""
    return _strip_tags(match.group(1))


def _intro_paragraph(raw_html: str) -> str:
    match = re.search(r"<p[^>]*>(.*?)</p>", raw_html, re.IGNORECASE | re.DOTALL)
    if not match:
        return ""
    return _strip_tags(match.group(1))


def _title_matches_ingredient(title: str, ingredient: str) -> bool:
    title_norm = re.sub(r"\s+", " ", title.strip().lower())
    ingredient_norm = re.sub(r"\s+", " ", ingredient.strip().lower())
    if title_norm == ingredient_norm:
        return True
    if title_norm.startswith(f"{ingredient_norm} "):
        return True
    if title_norm.startswith(f"{ingredient_norm}("):
        return True
    return bool(re.search(rf"\b{re.escape(ingredient_norm)}\b", title_norm))


def _pick_best_sheet(sheets: list[dict], ingredient: str) -> dict | None:
    for sheet in sheets:
        title = (sheet.get("title") or {}).get("rendered") or ""
        if _title_matches_ingredient(_strip_tags(title), ingredient):
            return sheet
    return None


def _classify_pregnancy_severity(summary: str) -> str:
    lower = summary.lower()
    if any(
        phrase in lower
        for phrase in (
            "contraindicated",
            "should not be used during pregnancy",
            "avoid use during pregnancy",
            "do not use during pregnancy",
        )
    ):
        return "high"
    if any(
        phrase in lower
        for phrase in (
            "increase the chance of birth defects",
            "increase the chance of miscarriage",
            "serious adverse",
            "withdrawal",
            "monitor",
        )
    ):
        return "moderate"
    if "not known" in lower or "unlikely to increase risks" in lower:
        return "low"
    return "moderate"


def _classify_breastfeeding_severity(summary: str) -> str:
    lower = summary.lower()
    if any(
        phrase in lower
        for phrase in (
            "contraindicated during breast",
            "avoid breast",
            "discontinue breast",
            "not recommended during breast",
        )
    ):
        return "high"
    if "recommends not using this medication while breastfeeding" in lower:
        return "moderate"
    if any(word in lower for word in ("monitor", "passes into the breast milk", "caution")):
        return "moderate"
    if "benefit" in lower and "outweigh" in lower:
        return "moderate"
    return "low"


def _parse_fact_sheet(sheet: dict) -> dict:
    title = _strip_tags((sheet.get("title") or {}).get("rendered") or "")
    content_html = (sheet.get("content") or {}).get("rendered") or ""
    intro = _intro_paragraph(content_html)
    birth_defects = _extract_h2_section(content_html, "birth defects")
    breastfeeding = _extract_h2_section(content_html, "Breastfeeding while taking")

    pregnancy_parts = [part for part in (intro, birth_defects) if part]
    pregnancy_summary = " ".join(pregnancy_parts)
    reference_url = sheet.get("link") or FACT_SHEETS_INDEX_URL

    return {
        "generic_name": title,
        "slug": sheet.get("slug"),
        "reference_url": reference_url,
        "last_modified": sheet.get("modified_gmt") or sheet.get("modified"),
        "intro_excerpt": intro[:500] + ("…" if len(intro) > 500 else ""),
        "pregnancy_summary": pregnancy_summary,
        "pregnancy_excerpt": pregnancy_summary[:500] + ("…" if len(pregnancy_summary) > 500 else ""),
        "breastfeeding_summary": breastfeeding,
        "breastfeeding_excerpt": breastfeeding[:500] + ("…" if len(breastfeeding) > 500 else ""),
        "pregnancy_severity": _classify_pregnancy_severity(pregnancy_summary),
        "breastfeeding_severity": _classify_breastfeeding_severity(breastfeeding),
        "source": ATTRIBUTION,
        # Prefer the drug-specific sheet as the patient-facing database link.
        "database_url": reference_url,
    }


def _fetch_sheet_by_slug(slug: str) -> dict | None:
    response = requests.get(
        REST_BASE,
        params={"slug": slug, "per_page": 1},
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    sheets = response.json()
    return sheets[0] if sheets else None


def _search_sheets(ingredient: str) -> dict | None:
    response = requests.get(
        REST_BASE,
        params={"search": ingredient, "per_page": 10},
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    return _pick_best_sheet(response.json(), ingredient)


def fetch_mothertobaby_record(ingredient: str) -> dict | None:
    """Fetch and parse a MotherToBaby fact sheet for a generic ingredient name."""
    key = ingredient.strip().lower()
    if not key:
        return None

    cache_key = f"mothertobaby:record:{key}"
    cached = get_cached(cache_key, source=CACHE_SOURCE)
    if cached is not None:
        return cached if cached.get("found") else None

    try:
        catalog_hit = lookup_mothertobaby_sheet(key)
        sheet = None
        if catalog_hit and catalog_hit.get("slug"):
            sheet = _fetch_sheet_by_slug(catalog_hit["slug"])

        if sheet is None:
            slug = _slugify_ingredient(key)
            sheet = _fetch_sheet_by_slug(f"{slug}-pregnancy") or _fetch_sheet_by_slug(slug)
        if sheet is None:
            sheet = _search_sheets(key)
        if sheet is None:
            set_cached(cache_key, CACHE_SOURCE, {"found": False})
            return None

        record = _parse_fact_sheet(sheet)
        # Prefer curated catalog URL when available (canonical English sheet).
        if catalog_hit and catalog_hit.get("url"):
            record["reference_url"] = catalog_hit["url"]
            record["database_url"] = catalog_hit["url"]
            record["catalog_display_name"] = catalog_hit.get("display_name")
            record["guideline_id"] = catalog_hit.get("guideline_id")
        record["found"] = True
        set_cached(cache_key, CACHE_SOURCE, record)
        return record
    except (requests.RequestException, ValueError, KeyError, IndexError):
        return None
