"""
OpenRx Module: LactMed® (NCBI Bookshelf)

RETRIEVED
---------
• Drugs and Lactation Database (LactMed®) via NCBI E-utilities + Bookshelf
• https://www.ncbi.nlm.nih.gov/books/NBK501922/

DYNAMIC
-------
• Ingredient lookup at runtime when breastfeeding is documented
"""

from __future__ import annotations

import html
import re

import requests

from backend.db_cache import get_cached, set_cached

EUTILS_BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
LACTMED_BOOK_URL = "https://www.ncbi.nlm.nih.gov/books/NBK501922/"
LACTMED_ATTRIBUTION = (
    "Drugs and Lactation Database (LactMed®), National Institute of Child Health and "
    "Human Development, NCBI Bookshelf"
)
CACHE_SOURCE = "LactMed"
REQUEST_TIMEOUT = 20


def _strip_tags(text: str) -> str:
    cleaned = re.sub(r"(?is)<script.*?>.*?</script>", " ", text)
    cleaned = re.sub(r"(?is)<style.*?>.*?</style>", " ", cleaned)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = html.unescape(cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _extract_h3_section(raw_html: str, heading: str) -> str:
    pattern = rf"<h3[^>]*>\s*{re.escape(heading)}\s*</h3>(.*?)(?=<h3|<h2|<div id=\"LM293\.References\"|$)"
    match = re.search(pattern, raw_html, re.IGNORECASE | re.DOTALL)
    if not match:
        return ""
    return _strip_tags(match.group(1))


def _parse_alternate_drugs(section_text: str) -> list[str]:
    if not section_text:
        return []
    text = section_text
    text = re.sub(r"^\([^)]+\)\s*", "", text)
    parts = re.split(r",|\band\b", text)
    drugs = []
    for part in parts:
        name = part.strip(" .")
        if name and len(name) > 2:
            drugs.append(name)
    return drugs


def _classify_summary_severity(summary: str) -> str:
    lower = summary.lower()
    if "not an absolute contraindication" in lower or "may be used" in lower:
        return "moderate"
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
    if any(word in lower for word in ("monitor", "caution", "dehydration", "premature", "toxicity")):
        return "moderate"
    return "low"


def _parse_lactmed_html(raw_html: str, *, accession_id: str, title: str) -> dict:
    summary = _extract_h3_section(raw_html, "Summary of Use during Lactation")
    alternate_section = _extract_h3_section(raw_html, "Alternate Drugs to Consider")
    revision_match = re.search(r"Last Revision:\s*([^.<]+)", raw_html, re.IGNORECASE)
    rid_match = re.search(
        r"relative infant dosage[^\d]*(\d+(?:\.\d+)?)\s*%",
        summary,
        re.IGNORECASE,
    )

    return {
        "generic_name": title,
        "accession_id": accession_id,
        "reference_url": f"https://www.ncbi.nlm.nih.gov/books/{accession_id}/",
        "last_revision": revision_match.group(1).strip() if revision_match else None,
        "summary_of_use": summary,
        "summary_excerpt": summary[:500] + ("…" if len(summary) > 500 else ""),
        "alternate_drugs": _parse_alternate_drugs(alternate_section),
        "relative_infant_dose_percent": float(rid_match.group(1)) if rid_match else None,
        "severity": _classify_summary_severity(summary),
        "source": LACTMED_ATTRIBUTION,
        "database_url": LACTMED_BOOK_URL,
    }


def _esearch_lactmed_chapter_id(ingredient: str) -> str | None:
    params = {
        "db": "books",
        "term": f"{ingredient}[title] AND lactmed[book]",
        "retmax": 1,
        "retmode": "json",
    }
    response = requests.get(f"{EUTILS_BASE}/esearch.fcgi", params=params, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    ids = (response.json().get("esearchresult") or {}).get("idlist") or []
    return ids[0] if ids else None


def _esummary_accession(chapter_id: str) -> tuple[str | None, str | None]:
    params = {"db": "books", "id": chapter_id, "retmode": "json"}
    response = requests.get(f"{EUTILS_BASE}/esummary.fcgi", params=params, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    result = (response.json().get("result") or {}).get(chapter_id) or {}
    return result.get("accessionid"), result.get("title")


def fetch_lactmed_record(ingredient: str) -> dict | None:
    """Fetch and parse a LactMed monograph for a generic ingredient name."""
    key = ingredient.strip().lower()
    if not key:
        return None

    cache_key = f"lactmed:record:{key}"
    cached = get_cached(cache_key, source=CACHE_SOURCE)
    if cached is not None:
        return cached if cached.get("found") else None

    try:
        chapter_id = _esearch_lactmed_chapter_id(key)
        if not chapter_id:
            set_cached(cache_key, CACHE_SOURCE, {"found": False})
            return None

        accession_id, title = _esummary_accession(chapter_id)
        if not accession_id:
            set_cached(cache_key, CACHE_SOURCE, {"found": False})
            return None

        page = requests.get(
            f"https://www.ncbi.nlm.nih.gov/books/{accession_id}/",
            params={"report": "print"},
            timeout=REQUEST_TIMEOUT,
        )
        page.raise_for_status()
        record = _parse_lactmed_html(page.text, accession_id=accession_id, title=title or key.title())
        if not (record.get("summary_of_use") or "").strip():
            # Challenge/interstitial pages parse to an empty monograph; don't cache or emit them.
            return None
        record["found"] = True
        set_cached(cache_key, CACHE_SOURCE, record)
        return record
    except (requests.RequestException, ValueError, KeyError):
        return None


def lactmed_alternatives_as_suggestions(record: dict) -> list[dict]:
    suggestions = []
    for drug in record.get("alternate_drugs") or []:
        suggestions.append({
            "alternative": drug,
            "suggestion": f"LactMed lists {drug} as an alternate drug to consider while breastfeeding.",
            "context": "lactmed",
            "reference_url": record.get("reference_url"),
        })
    return suggestions
