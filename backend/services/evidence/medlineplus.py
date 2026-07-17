"""
OpenRx Module: MedlinePlus Connect (patient drug education links)

RETRIEVED
---------
• MedlinePlus Connect Web Service — medication matches by RxCUI or drug name
• https://connect.medlineplus.gov/service
• Docs: https://medlineplus.gov/medlineplus-connect/web-service/

NOTES
-----
• Free NLM API; no API key. Rate limit: 100 requests/minute/IP; cache 12–24h.
• Drug responses include title + URL (+ HTML summary). ASHP consumer drug text
  is copyrighted — we link to MedlinePlus pages and do not ingest summary text
  into answer grounding.
"""

from __future__ import annotations

import html
import re
from typing import Any
from urllib.parse import urlparse, urlunparse

import requests

from backend.db_cache import get_cached, set_cached

CONNECT_BASE = "https://connect.medlineplus.gov/service"
RXNORM_CS = "2.16.840.1.113883.6.88"
NDC_CS = "2.16.840.1.113883.6.69"
ATTRIBUTION = "MedlinePlus, U.S. National Library of Medicine"
CACHE_SOURCE = "MedlinePlus"
REQUEST_TIMEOUT = 15

REQUEST_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (compatible; OpenRx/1.0; +https://github.com/open-rx; "
        "patient education evidence retrieval)"
    ),
    "Accept": "application/json",
}


def _strip_tags(text: str) -> str:
    cleaned = re.sub(r"(?is)<script.*?>.*?</script>", " ", text)
    cleaned = re.sub(r"(?is)<style.*?>.*?</style>", " ", cleaned)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = html.unescape(cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _normalize_name(value: str | None) -> str:
    text = (value or "").strip().lower()
    text = text.replace("®", "").replace("©", "").replace("™", "")
    return re.sub(r"\s+", " ", text)


def _clean_medlineplus_url(url: str) -> str:
    """Drop Connect UTM params; keep a stable patient-facing URL."""
    parsed = urlparse(str(url or "").strip())
    if not parsed.scheme or not parsed.netloc:
        return ""
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))


def _entry_title(entry: dict) -> str:
    title = entry.get("title")
    if isinstance(title, dict):
        return str(title.get("_value") or "").strip()
    return str(title or "").strip()


def _entry_link(entry: dict) -> str:
    links = entry.get("link") or []
    if isinstance(links, dict):
        links = [links]
    for link in links:
        if not isinstance(link, dict):
            continue
        href = _clean_medlineplus_url(str(link.get("href") or ""))
        if href:
            return href
    return ""


def _entry_summary_plain(entry: dict) -> str:
    summary = entry.get("summary")
    if isinstance(summary, dict):
        raw = str(summary.get("_value") or "")
    else:
        raw = str(summary or "")
    return _strip_tags(raw)


def _is_druginfo_meds_url(url: str) -> bool:
    return "/druginfo/meds/" in (url or "").lower()


def _score_entry(entry: dict, *, drug_name: str) -> int:
    title = _normalize_name(_entry_title(entry))
    url = _entry_link(entry)
    query = _normalize_name(drug_name)
    if not title or not url:
        return -999

    score = 0
    if _is_druginfo_meds_url(url):
        score += 100
    elif "/druginfo/" in url.lower():
        score += 40
    else:
        # Health topic pages are weaker matches for medication Q&A.
        score -= 20

    if query and title == query:
        score += 80
    elif query and (query in title or title in query):
        score += 40
    elif query:
        q_tokens = set(query.split())
        t_tokens = set(title.split())
        if q_tokens and q_tokens.issubset(t_tokens):
            score += 25

    return score


def _parse_feed_entries(payload: dict) -> list[dict]:
    feed = payload.get("feed") if isinstance(payload, dict) else None
    if not isinstance(feed, dict):
        return []
    entries = feed.get("entry") or []
    if isinstance(entries, dict):
        entries = [entries]
    return [e for e in entries if isinstance(e, dict)]


def _pick_best_entry(entries: list[dict], *, drug_name: str) -> dict | None:
    ranked: list[tuple[int, dict]] = []
    for entry in entries:
        score = _score_entry(entry, drug_name=drug_name)
        if score < 0:
            continue
        ranked.append((score, entry))
    if not ranked:
        return None
    ranked.sort(key=lambda item: item[0], reverse=True)
    return ranked[0][1]


def _connect_request(*, code_system: str, code: str | None, drug_name: str) -> dict | None:
    params: dict[str, str] = {
        "mainSearchCriteria.v.cs": code_system,
        "informationRecipient.languageCode.c": "en",
        "knowledgeResponseType": "application/json",
    }
    cleaned_code = str(code or "").strip()
    cleaned_name = str(drug_name or "").strip()
    if cleaned_code:
        params["mainSearchCriteria.v.c"] = cleaned_code
    if cleaned_name:
        params["mainSearchCriteria.v.dn"] = cleaned_name
    if not cleaned_code and not cleaned_name:
        return None

    response = requests.get(
        CONNECT_BASE,
        params=params,
        headers=REQUEST_HEADERS,
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    payload = response.json()
    return payload if isinstance(payload, dict) else None


def _record_from_entry(
    entry: dict,
    *,
    drug_name: str,
    rxcui: str | None,
) -> dict[str, Any] | None:
    title = _entry_title(entry)
    url = _entry_link(entry)
    if not title or not url:
        return None
    # Keep a short plain snippet for UI metadata only — never for LLM grounding.
    snippet = _entry_summary_plain(entry)
    if len(snippet) > 280:
        snippet = snippet[:277].rstrip() + "…"
    return {
        "found": True,
        "title": title,
        "document_title": title,
        "reference_url": url,
        "database_url": url,
        "rxcui": str(rxcui).strip() if rxcui else None,
        "query_name": drug_name,
        "summary_excerpt": snippet or None,
        "source": ATTRIBUTION,
        "is_drug_page": _is_druginfo_meds_url(url),
    }


def _resolve_rxcui(drug_name: str) -> str | None:
    try:
        from backend.services.normalization.rxnorm import lookup_drug_name

        result = lookup_drug_name(drug_name, log_label="MedlinePlus", full_metadata=False)
        if result.get("status") != "found":
            return None
        # Prefer ingredient RxCUI when available — Connect matches best on IN.
        ingredients = result.get("ingredient_rxcuis") or []
        if ingredients:
            return str(ingredients[0])
        rxcui = result.get("rxcui")
        return str(rxcui) if rxcui else None
    except Exception:
        return None


def fetch_medlineplus_drug(
    drug_name: str,
    *,
    rxcui: str | None = None,
) -> dict[str, Any] | None:
    """
    Resolve a medication to a MedlinePlus patient drug page via Connect.

    Prefers RxCUI lookup; falls back to English name-only (NDC code system
    marker required by Connect when no code is sent).
    """
    name = str(drug_name or "").strip()
    if not name and not rxcui:
        return None

    resolved_rxcui = str(rxcui or "").strip() or None
    if not resolved_rxcui and name:
        resolved_rxcui = _resolve_rxcui(name)

    cache_key = (
        f"medlineplus:drug:rxcui:{resolved_rxcui}"
        if resolved_rxcui
        else f"medlineplus:drug:name:{_normalize_name(name)}"
    )
    cached = get_cached(cache_key, source=CACHE_SOURCE)
    if cached is not None:
        return cached if cached.get("found") else None

    try:
        payload = None
        if resolved_rxcui:
            payload = _connect_request(
                code_system=RXNORM_CS,
                code=resolved_rxcui,
                drug_name=name,
            )
        if payload is None or not _parse_feed_entries(payload):
            # Name-only English requests must use an NDC/RXNORM code system flag.
            payload = _connect_request(
                code_system=NDC_CS,
                code=None,
                drug_name=name,
            )

        entries = _parse_feed_entries(payload or {})
        best = _pick_best_entry(entries, drug_name=name)
        if not best:
            set_cached(cache_key, CACHE_SOURCE, {"found": False})
            return None

        record = _record_from_entry(best, drug_name=name, rxcui=resolved_rxcui)
        if not record:
            set_cached(cache_key, CACHE_SOURCE, {"found": False})
            return None

        set_cached(cache_key, CACHE_SOURCE, record)
        return record
    except (requests.RequestException, ValueError, TypeError, KeyError):
        return None
