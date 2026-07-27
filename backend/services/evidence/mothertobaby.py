"""
OpenRx Module: MotherToBaby Fact Sheets

RETRIEVED
---------
• MotherToBaby pregnancy and breastfeeding exposure fact sheets via WordPress REST API
• https://mothertobaby.org/fact-sheets/

INDEX SEED
----------
• data/reference/mothertobaby/fact_sheets.json — URL list used only to seed the
  guideline RAG crawler. Patient-facing findings prefer RAG hits, then this API.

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
# MotherToBaby's edge blocks bare Python-urllib user agents (HTTP 403).
REQUEST_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (compatible; OpenRx/1.0; +https://github.com/open-rx; "
        "clinical safety evidence retrieval)"
    ),
    "Accept": "application/json, text/html;q=0.9,*/*;q=0.8",
}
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
    # Treat slash / hyphen / underscore as spaces so TMP-SMX naming variants match.
    text = re.sub(r"[/_\-]+", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


@lru_cache(maxsize=1)
def load_mothertobaby_catalog() -> dict:
    """Load MotherToBaby fact-sheet URL seed list (RAG crawl only)."""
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
    """Return seed-list sheet metadata for an ingredient/brand/class name."""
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


def resolve_mothertobaby_reference(ingredient: str) -> dict | None:
    """
    Resolve a MotherToBaby fact-sheet link for reproductive Source rows.

    Live API excerpts are preferred when available; the static catalog URL is
    always used as a fallback so medications are not left with DailyMed-only
    provenance when the WordPress API is slow or unavailable.
    """
    name = str(ingredient or "").strip()
    if not name:
        return None

    record = fetch_mothertobaby_record(name)
    sheet = lookup_mothertobaby_sheet(name)
    url = None
    title = name
    if record:
        url = record.get("reference_url") or record.get("database_url")
        title = str(record.get("generic_name") or title).strip() or title
    if not url and sheet:
        url = sheet.get("url")
        title = str(
            sheet.get("display_name") or sheet.get("sheet_title") or title
        ).strip() or title
    if not url:
        return None

    pregnancy_excerpt = ""
    if record:
        pregnancy_excerpt = str(
            record.get("pregnancy_excerpt")
            or record.get("pregnancy_summary")
            or record.get("breastfeeding_excerpt")
            or ""
        ).strip()

    return {
        "reference_url": url,
        "database_url": url,
        "display_name": title,
        "pregnancy_excerpt": pregnancy_excerpt,
        "record": record,
        "catalog_sheet": sheet,
    }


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


def _extract_h2_sections(raw_html: str) -> list[tuple[str, str]]:
    """Return [(heading, body_text), ...] for each H2 block on the sheet."""
    pattern = (
        r"<h2[^>]*>(.*?)</h2>"
        r"(.*?)(?=<h2|<div class=\"pdfprnt|$)"
    )
    sections: list[tuple[str, str]] = []
    for match in re.finditer(pattern, raw_html, re.IGNORECASE | re.DOTALL):
        heading = _strip_tags(match.group(1))
        body = _strip_tags(match.group(2))
        if heading or body:
            sections.append((heading, body))
    return sections


def _intro_paragraph(raw_html: str) -> str:
    match = re.search(r"<p[^>]*>(.*?)</p>", raw_html, re.IGNORECASE | re.DOTALL)
    if not match:
        return ""
    return _strip_tags(match.group(1))


_BREASTFEEDING_HEADING_CUES = (
    "breastfeed",
    "breast milk",
    "breastmilk",
    "nursing",
    "lactation",
)

# Soft first-trimester / birth-defects FAQ headings — demote when stronger
# pregnancy-complication sections exist on the same sheet.
_SOFT_BIRTH_DEFECT_HEADING_CUES = (
    "birth defect",
    "increase the chance of birth defects",
)

_STRONG_PREGNANCY_SECTION_CUES = (
    "amniotic",
    "after the first trimester",
    "other pregnancy",
    "pregnancy-related",
    "pregnancy related",
    "miscarriage",
    "stillbirth",
    "fetal death",
    "fetal harm",
    "lung development",
    "kidney",
    "talk with your healthcare provider",
    "talk to your healthcare provider",
)


def _is_breastfeeding_section(heading: str, body: str = "") -> bool:
    blob = f"{heading} {body}".lower()
    return any(cue in blob for cue in _BREASTFEEDING_HEADING_CUES)


def _pregnancy_sections_from_html(raw_html: str) -> list[tuple[str, str]]:
    """Pregnancy FAQ sections only (exclude breastfeeding blocks)."""
    return [
        (heading, body)
        for heading, body in _extract_h2_sections(raw_html)
        if not _is_breastfeeding_section(heading, body)
    ]


def _select_mothertobaby_pregnancy_excerpt(
    intro: str,
    sections: list[tuple[str, str]],
    *,
    max_length: int = 500,
) -> tuple[str, str]:
    """
    Build pregnancy_summary and a strength-preferred pregnancy_excerpt.

    Prefer amniotic-fluid / after-first-trimester / fetal-harm sections over
    soft “does taking X increase birth defects / not known” FAQ answers when
    both exist on the same page.
    """
    from backend.services.clinical.pregnancy_copy_strength import (
        pregnancy_copy_strength,
        select_strongest_pregnancy_excerpt,
    )

    parts: list[str] = []
    if intro:
        parts.append(intro)
    for _heading, body in sections:
        if body:
            parts.append(body)
    pregnancy_summary = " ".join(parts)

    # Score each section body; demote classic soft birth-defects FAQ openers.
    ranked: list[tuple[int, str]] = []
    for heading, body in sections:
        if not body:
            continue
        score = pregnancy_copy_strength(body)
        heading_l = heading.lower()
        body_l = body.lower()
        if any(cue in heading_l for cue in _SOFT_BIRTH_DEFECT_HEADING_CUES):
            if "not known" in body_l or "it's not known" in body_l or "it is not known" in body_l:
                score = min(score, 15)
        if any(cue in f"{heading_l} {body_l}" for cue in _STRONG_PREGNANCY_SECTION_CUES):
            score = max(score, pregnancy_copy_strength(body) + 5)
        ranked.append((score, body))

    if ranked:
        ranked.sort(key=lambda row: row[0], reverse=True)
        best_body = ranked[0][1]
        if ranked[0][0] >= 40 or pregnancy_copy_strength(best_body) > pregnancy_copy_strength(
            intro or ""
        ):
            excerpt_src = best_body
        else:
            excerpt_src = pregnancy_summary
    else:
        excerpt_src = pregnancy_summary

    pregnancy_excerpt = select_strongest_pregnancy_excerpt(
        excerpt_src,
        max_length=max_length,
    )
    if not pregnancy_excerpt and pregnancy_summary:
        pregnancy_excerpt = select_strongest_pregnancy_excerpt(
            pregnancy_summary,
            max_length=max_length,
        )
    return pregnancy_summary, pregnancy_excerpt


def _title_matches_ingredient(title: str, ingredient: str) -> bool:
    title_norm = _normalize_alias(title)
    ingredient_norm = _normalize_alias(ingredient)
    if not title_norm or not ingredient_norm:
        return False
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


# Severities that warrant adaptive pregnancy follow-ups / findings.
_PREGNANCY_CONCERN_SEVERITIES = frozenset(
    {
        "high",
        "moderate",
        "caution",
        "warning",
        "contraindication",
    }
)

_PREGNANCY_CONCERN_PHRASES = (
    "contraindicated",
    "should not be used during pregnancy",
    "avoid use during pregnancy",
    "do not use during pregnancy",
    "not recommended in pregnancy",
    "not recommended during pregnancy",
    "birth defects",
    "miscarriage",
    "teratogen",
    "embryofetal",
    "embryo-fetal",
    "increase the chance",
    "kernicterus",
    "serious adverse",
    "fetal",
    "congenital malformation",
    "amniotic fluid",
    "fetal death",
    "after the first trimester",
)


def _classify_pregnancy_severity(summary: str) -> str:
    lower = summary.lower()
    if any(
        phrase in lower
        for phrase in (
            "contraindicated",
            "should not be used during pregnancy",
            "avoid use during pregnancy",
            "do not use during pregnancy",
            "fetal death",
            "amniotic fluid",
            "after the first trimester",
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


def mothertobaby_indicates_pregnancy_concern(record: dict | None) -> bool:
    """
    True when a MotherToBaby fact sheet supports pregnancy caution.

    Used by adaptive intake (alongside DailyMed) and findings. Either source
    alone is enough to fire pregnancy concern — agreement is not required.
    """
    if not isinstance(record, dict):
        return False
    if record.get("found") is False:
        return False

    severity = str(record.get("pregnancy_severity") or "").strip().lower()
    if severity in _PREGNANCY_CONCERN_SEVERITIES:
        return True

    text = " ".join(
        str(record.get(key) or "")
        for key in ("pregnancy_summary", "pregnancy_excerpt", "intro_excerpt")
    ).lower()
    if not text.strip():
        return False
    # Reassuring-only sheets should not trigger adaptive pregnancy follow-ups.
    if severity == "low" and (
        "unlikely to increase" in text or "not known to increase" in text
    ):
        return False
    return any(phrase in text for phrase in _PREGNANCY_CONCERN_PHRASES)


def mothertobaby_supporting_ref(record: dict | None) -> dict | None:
    """Provenance payload for adaptive questions when MTB contributed concern."""
    if not isinstance(record, dict) or record.get("found") is False:
        return None
    url = record.get("reference_url") or record.get("database_url")
    title = record.get("generic_name")
    if not url and not title:
        return None
    return {
        "source": "MotherToBaby",
        "title": title,
        "url": url,
        "role": "supporting_validation",
        "pregnancy_severity": record.get("pregnancy_severity"),
    }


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
    pregnancy_sections = _pregnancy_sections_from_html(content_html)
    # Keep legacy single-section extract for breastfeeding.
    breastfeeding = _extract_h2_section(content_html, "Breastfeeding while taking")
    if not breastfeeding:
        for heading, body in _extract_h2_sections(content_html):
            if _is_breastfeeding_section(heading, body):
                breastfeeding = body
                break

    pregnancy_summary, pregnancy_excerpt = _select_mothertobaby_pregnancy_excerpt(
        intro,
        pregnancy_sections,
    )
    reference_url = sheet.get("link") or FACT_SHEETS_INDEX_URL

    return {
        "generic_name": title,
        "slug": sheet.get("slug"),
        "reference_url": reference_url,
        "last_modified": sheet.get("modified_gmt") or sheet.get("modified"),
        "intro_excerpt": intro[:500] + ("…" if len(intro) > 500 else ""),
        "pregnancy_summary": pregnancy_summary,
        "pregnancy_excerpt": pregnancy_excerpt,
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
        headers=REQUEST_HEADERS,
    )
    response.raise_for_status()
    sheets = response.json()
    return sheets[0] if sheets else None


def _search_sheets(ingredient: str) -> dict | None:
    response = requests.get(
        REST_BASE,
        params={"search": ingredient, "per_page": 10},
        timeout=REQUEST_TIMEOUT,
        headers=REQUEST_HEADERS,
    )
    response.raise_for_status()
    return _pick_best_sheet(response.json(), ingredient)


def fetch_mothertobaby_record(ingredient: str) -> dict | None:
    """Fetch and parse a MotherToBaby fact sheet for a generic ingredient name."""
    key = ingredient.strip().lower()
    if not key:
        return None

    # v3: strength-preferred pregnancy_excerpt (amniotic / after-T1 over soft FAQ).
    cache_key = f"mothertobaby:record:v3:{key}"
    cached = get_cached(cache_key, source=CACHE_SOURCE)
    if cached is not None:
        return cached if cached.get("found") else None

    try:
        # Resolve via live API. Seed catalog supplies slug aliases only — URLs
        # still come from the WordPress response, not the static JSON.
        slug = _slugify_ingredient(key)
        sheet = _fetch_sheet_by_slug(f"{slug}-pregnancy") or _fetch_sheet_by_slug(slug)
        if sheet is None:
            catalog_sheet = lookup_mothertobaby_sheet(key)
            catalog_slug = (catalog_sheet or {}).get("slug")
            if catalog_slug:
                sheet = _fetch_sheet_by_slug(str(catalog_slug))
        if sheet is None:
            sheet = _search_sheets(key)
        if sheet is None:
            set_cached(cache_key, CACHE_SOURCE, {"found": False})
            return None

        record = _parse_fact_sheet(sheet)
        record["found"] = True
        set_cached(cache_key, CACHE_SOURCE, record)
        return record
    except (requests.RequestException, ValueError, KeyError, IndexError):
        return None
