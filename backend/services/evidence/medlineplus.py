"""
OpenRx Module: MedlinePlus Connect (patient drug education links)

RETRIEVED
---------
• MedlinePlus Connect Web Service — medication matches by RxCUI or drug name
• https://connect.medlineplus.gov/service
• Docs: https://medlineplus.gov/medlineplus-connect/web-service/
• Drug-page HTML pregnancy sections (IMPORTANT WARNING / precautions) for
  reproductive-safety comparison — Connect summaries often omit pregnancy text

NOTES
-----
• Free NLM API; no API key. Rate limit: 100 requests/minute/IP; cache 12–24h.
• Drug responses include title + URL (+ HTML summary). ASHP consumer drug text
  is copyrighted — we link to MedlinePlus pages and do not ingest summary text
  into LLM answer grounding. Pregnancy excerpts are used only for finding
  display-copy ranking and evidence metadata.
"""

from __future__ import annotations

import html
import re
from typing import Any
from urllib.parse import urlparse, urlunparse

import requests

from backend.db_cache import get_cached, set_cached
from backend.services.evidence.topic_cache import (
    CACHE_OUTCOME_NOT_FOUND,
    CACHE_OUTCOME_PERMANENT_FETCH_FAILURE,
    CACHE_OUTCOME_SUCCESS_NO_RELEVANT_CONTENT,
    CACHE_OUTCOME_SUCCESS_WITH_CONTENT,
    CACHE_OUTCOME_TEMPORARY_FETCH_FAILURE,
    is_content_cache_hit,
    is_negative_cache_hit,
    read_topic_cache,
    write_topic_cache,
)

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

# Cues used when collecting pregnancy-relevant spans from a drug page.
_PREGNANCY_PAGE_CUES = (
    "pregnan",
    "fetal",
    "fetus",
    "birth defect",
    "teratogen",
    "trimester",
    "embryo",
    "miscarriage",
    "congenital",
    "kernicterus",
)

_ADMINISTRATION_PAGE_CUES = (
    "with food",
    "without food",
    "empty stomach",
    "upset stomach",
    "take with",
    "before meals",
    "after meals",
    "with meals",
    "with milk",
    "dietary instruction",
    "low-sodium",
    "low-salt",
    "potassium-rich",
    "high-protein diet",
)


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


def _block_has_pregnancy_cue(text: str) -> bool:
    lower = (text or "").lower()
    return any(cue in lower for cue in _PREGNANCY_PAGE_CUES)


def _block_has_administration_cue(text: str) -> bool:
    lower = (text or "").lower()
    return any(cue in lower for cue in _ADMINISTRATION_PAGE_CUES)


def extract_medlineplus_administration_text(raw_html: str) -> dict[str, str]:
    """
    Pull food / meal / stomach / diet counseling from a MedlinePlus druginfo page.

    Patient-facing pages often include clearer take-with-food guidance than the
    FDA SPL sections we parse locally.
    """
    parts: list[str] = []
    html_text = raw_html or ""

    for pattern in (
        r"<p\b[^>]*>(.*?)</p>",
        r"<li\b[^>]*>(.*?)</li>",
    ):
        for match in re.finditer(pattern, html_text, flags=re.IGNORECASE | re.DOTALL):
            block = _strip_tags(match.group(1))
            if not block or len(block) < 20:
                continue
            if not _block_has_administration_cue(block):
                continue
            if any(block == existing or block in existing for existing in parts):
                continue
            parts.append(block)

    # Prefer the clearest take-with-food sentence first.
    def _rank(text: str) -> tuple[int, int]:
        lower = text.lower()
        take_with = 2 if re.search(r"take .+ with (food|milk)", lower) else 0
        food_only = 1 if "food" in lower or "meal" in lower or "stomach" in lower else 0
        return (take_with, food_only)

    parts.sort(key=_rank, reverse=True)
    administration_summary = " ".join(parts).strip()
    administration_excerpt = parts[0].strip() if parts else ""
    return {
        "administration_summary": administration_summary,
        "administration_excerpt": administration_excerpt,
    }


def extract_medlineplus_pregnancy_text(raw_html: str) -> dict[str, str]:
    """
    Pull pregnancy-relevant plain text from a MedlinePlus druginfo HTML page.

    Prefer the IMPORTANT WARNING / #section-warning block (ACEI boxed-style
    language), then pregnancy mentions in precautions / list items.
    """
    from backend.services.clinical.pregnancy_copy_strength import (
        select_strongest_pregnancy_excerpt,
    )

    parts: list[str] = []
    html_text = raw_html or ""

    warning = re.search(
        r'id=["\']section-warning["\'][^>]*>(.*?)</div>',
        html_text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if warning:
        warning_text = _strip_tags(warning.group(1))
        if warning_text and _block_has_pregnancy_cue(warning_text):
            parts.append(warning_text)

    for pattern in (
        r"<p\b[^>]*>(.*?)</p>",
        r"<li\b[^>]*>(.*?)</li>",
    ):
        for match in re.finditer(pattern, html_text, flags=re.IGNORECASE | re.DOTALL):
            block = _strip_tags(match.group(1))
            if not block or len(block) < 20:
                continue
            if not _block_has_pregnancy_cue(block):
                continue
            # Skip near-duplicates of the warning block already captured.
            if parts and block in parts[0]:
                continue
            if any(block == existing or block in existing for existing in parts):
                continue
            parts.append(block)

    pregnancy_summary = " ".join(parts).strip()
    pregnancy_excerpt = (
        select_strongest_pregnancy_excerpt(pregnancy_summary, max_length=500)
        if pregnancy_summary
        else ""
    )
    return {
        "pregnancy_summary": pregnancy_summary,
        "pregnancy_excerpt": pregnancy_excerpt,
    }


def _is_medlineplus_health_topic_url(url: str) -> bool:
    cleaned = _clean_medlineplus_url(url).lower()
    if not cleaned or "medlineplus.gov" not in cleaned:
        return False
    if _is_druginfo_meds_url(cleaned):
        return False
    return cleaned.endswith(".html")


def _fetch_medlineplus_page_html(url: str) -> str | None:
    cleaned = _clean_medlineplus_url(url)
    if not cleaned:
        return None
    response = requests.get(
        cleaned,
        headers={
            **REQUEST_HEADERS,
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
        },
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    return response.text if response.text else None


def _fetch_drug_page_html(url: str) -> str | None:
    cleaned = _clean_medlineplus_url(url)
    if not cleaned or not _is_druginfo_meds_url(cleaned):
        return None
    return _fetch_medlineplus_page_html(cleaned)


def enrich_medlineplus_pregnancy(record: dict[str, Any] | None) -> dict[str, Any] | None:
    """
    Attach pregnancy_summary / pregnancy_excerpt from the drug page HTML.

    Connect feed summaries are often indication-only and lack pregnancy
    warnings; reproductive-safety comparison needs the page text.
    """
    if not isinstance(record, dict) or not record.get("found", True):
        return record
    if record.get("pregnancy_excerpt") or record.get("pregnancy_summary"):
        return record

    url = str(record.get("reference_url") or record.get("database_url") or "")
    cleaned = _clean_medlineplus_url(url)
    if not cleaned or not _is_druginfo_meds_url(cleaned):
        return record

    cache_key = f"medlineplus:pregnancy:v1:{cleaned}"
    cached = get_cached(cache_key, source=CACHE_SOURCE)
    if isinstance(cached, dict) and (
        "pregnancy_summary" in cached or "pregnancy_excerpt" in cached
    ):
        enriched = dict(record)
        enriched.update({
            "pregnancy_summary": cached.get("pregnancy_summary") or "",
            "pregnancy_excerpt": cached.get("pregnancy_excerpt") or "",
        })
        return enriched

    try:
        page_html = _fetch_drug_page_html(cleaned)
    except (requests.RequestException, ValueError, TypeError):
        page_html = None
    if not page_html:
        empty = {"pregnancy_summary": "", "pregnancy_excerpt": ""}
        set_cached(cache_key, CACHE_SOURCE, empty)
        return {**record, **empty}

    fields = extract_medlineplus_pregnancy_text(page_html)
    set_cached(cache_key, CACHE_SOURCE, fields)
    return {**record, **fields}


def enrich_medlineplus_administration(record: dict[str, Any] | None) -> dict[str, Any] | None:
    """Attach food / meal / stomach counseling from the drug page HTML."""
    if not isinstance(record, dict) or not record.get("found", True):
        return record
    if record.get("administration_excerpt") or record.get("administration_summary"):
        return record

    url = str(record.get("reference_url") or record.get("database_url") or "")
    cleaned = _clean_medlineplus_url(url)
    if not cleaned or not _is_druginfo_meds_url(cleaned):
        return record

    cache_key = f"medlineplus:administration:v1:{cleaned}"
    cached = get_cached(cache_key, source=CACHE_SOURCE)
    if isinstance(cached, dict) and (
        "administration_summary" in cached or "administration_excerpt" in cached
    ):
        enriched = dict(record)
        enriched.update({
            "administration_summary": cached.get("administration_summary") or "",
            "administration_excerpt": cached.get("administration_excerpt") or "",
        })
        return enriched

    try:
        page_html = _fetch_drug_page_html(cleaned)
    except (requests.RequestException, ValueError, TypeError):
        page_html = None
    if not page_html:
        empty = {"administration_summary": "", "administration_excerpt": ""}
        set_cached(cache_key, CACHE_SOURCE, empty)
        return {**record, **empty}

    fields = extract_medlineplus_administration_text(page_html)
    set_cached(cache_key, CACHE_SOURCE, fields)
    return {**record, **fields}


def extract_medlineplus_matching_text(
    raw_html: str,
    patterns: tuple[re.Pattern[str], ...],
) -> dict[str, str]:
    """Pull paragraphs from a MedlinePlus page that match topic patterns."""
    if not patterns:
        return {"topic_summary": "", "topic_excerpt": ""}

    parts: list[str] = []
    html_text = raw_html or ""

    for pattern in (
        r"<p\b[^>]*>(.*?)</p>",
        r"<li\b[^>]*>(.*?)</li>",
    ):
        for match in re.finditer(pattern, html_text, flags=re.IGNORECASE | re.DOTALL):
            block = _strip_tags(match.group(1))
            if not block or len(block) < 20:
                continue
            if not any(p.search(block) for p in patterns):
                continue
            if any(block == existing or block in existing for existing in parts):
                continue
            parts.append(block)

    topic_summary = " ".join(parts).strip()
    topic_excerpt = parts[0].strip() if parts else ""
    return {
        "topic_summary": topic_summary,
        "topic_excerpt": topic_excerpt,
    }


def _topic_fields_have_text(fields: dict[str, Any] | None) -> bool:
    if not isinstance(fields, dict):
        return False
    return bool(
        str(fields.get("topic_excerpt") or fields.get("topic_summary") or "").strip()
    )


def _attach_topic_cache_fields(
    record: dict[str, Any],
    *,
    cached: dict[str, Any] | None,
    fields: dict[str, str] | None = None,
) -> dict[str, Any]:
    enriched = dict(record)
    if fields:
        enriched.update(fields)
    if isinstance(cached, dict):
        enriched["topic_cache_status"] = cached.get("cache_status")
        enriched["topic_retrieved_at"] = cached.get("retrieved_at")
        enriched["topic_source_url"] = cached.get("source_url") or enriched.get("reference_url")
    return enriched


def enrich_medlineplus_topic(
    record: dict[str, Any] | None,
    *,
    patterns: tuple[re.Pattern[str], ...],
    cache_suffix: str,
) -> dict[str, Any] | None:
    """Attach topic_summary / topic_excerpt from drug page HTML for a question topic."""
    if not isinstance(record, dict) or not record.get("found", True):
        return record
    if not patterns:
        return record
    if _topic_fields_have_text(record) and record.get("topic_cache_status"):
        return record

    url = str(record.get("reference_url") or record.get("database_url") or "")
    cleaned = _clean_medlineplus_url(url)
    if not cleaned or not _is_druginfo_meds_url(cleaned):
        return record

    cache_key = f"medlineplus:topic:{cache_suffix}:v3:{cleaned}"
    cached = read_topic_cache(cache_key, source=CACHE_SOURCE)
    if is_content_cache_hit(cached):
        return _attach_topic_cache_fields(
            record,
            cached=cached,
            fields={
                "topic_summary": str(cached.get("topic_summary") or "").strip(),
                "topic_excerpt": str(cached.get("topic_excerpt") or "").strip(),
            },
        )
    if is_negative_cache_hit(cached):
        return _attach_topic_cache_fields(
            record,
            cached=cached,
            fields={"topic_summary": "", "topic_excerpt": ""},
        )

    try:
        page_html = _fetch_drug_page_html(cleaned)
    except (requests.RequestException, ValueError, TypeError):
        page_html = None

    if not page_html:
        failure = write_topic_cache(
            cache_key,
            source=CACHE_SOURCE,
            outcome=CACHE_OUTCOME_TEMPORARY_FETCH_FAILURE,
            source_url=cleaned,
        )
        return _attach_topic_cache_fields(
            record,
            cached=failure,
            fields={"topic_summary": "", "topic_excerpt": ""},
        )

    fields = extract_medlineplus_matching_text(page_html, patterns)
    if _topic_fields_have_text(fields):
        cached = write_topic_cache(
            cache_key,
            source=CACHE_SOURCE,
            outcome=CACHE_OUTCOME_SUCCESS_WITH_CONTENT,
            source_url=cleaned,
            topic_summary=str(fields.get("topic_summary") or "").strip(),
            topic_excerpt=str(fields.get("topic_excerpt") or "").strip(),
        )
        return _attach_topic_cache_fields(record, cached=cached, fields=fields)

    cached = write_topic_cache(
        cache_key,
        source=CACHE_SOURCE,
        outcome=CACHE_OUTCOME_SUCCESS_NO_RELEVANT_CONTENT,
        source_url=cleaned,
    )
    return _attach_topic_cache_fields(
        record,
        cached=cached,
        fields={"topic_summary": "", "topic_excerpt": ""},
    )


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


def _extract_side_effects_section_html(raw_html: str) -> str:
    html_text = raw_html or ""
    match = re.search(
        r'id=["\']section-side-effects["\'][^>]*>(.*)',
        html_text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if not match:
        return ""
    block = match.group(1)
  # Stop before the next major section on the drug page.
    stop = re.search(
        r'<h2\b[^>]*>\s*What should I know about storage',
        block,
        flags=re.IGNORECASE,
    )
    if stop:
        block = block[: stop.start()]
    return block


def _list_items_from_html(block: str) -> list[str]:
    items: list[str] = []
    for match in re.finditer(r"<li\b[^>]*>(.*?)</li>", block, flags=re.IGNORECASE | re.DOTALL):
        text = _strip_tags(match.group(1))
        if not text:
            continue
        if any(text == existing or text in existing for existing in items):
            continue
        items.append(text)
    return items


def _symptom_option_id(label: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", str(label or "").lower()).strip("_")
    return slug[:48] or "symptom"


def extract_medlineplus_side_effects_text(raw_html: str) -> dict[str, Any]:
    """Pull common and serious side-effect bullets from a MedlinePlus druginfo page."""
    block = _extract_side_effects_section_html(raw_html)
    if not block:
        return {
            "side_effects_summary": "",
            "side_effects_excerpt": "",
            "side_effect_items": [],
            "serious_side_effect_items": [],
        }

    serious_split = re.search(
        r"some side effects can be serious",
        block,
        flags=re.IGNORECASE,
    )
    if serious_split:
        common_block = block[: serious_split.start()]
        serious_block = block[serious_split.start() :]
    else:
        common_block = block
        serious_block = ""

    common_items = _list_items_from_html(common_block)
    serious_items = _list_items_from_html(serious_block)
    all_items = [*common_items, *serious_items]
    summary = _strip_tags(block)
    excerpt = " ".join(all_items[:4]).strip()
    return {
        "side_effects_summary": summary,
        "side_effects_excerpt": excerpt,
        "side_effect_items": common_items,
        "serious_side_effect_items": serious_items,
    }


def enrich_medlineplus_side_effects(record: dict[str, Any] | None) -> dict[str, Any] | None:
    """Attach side-effect bullets and excerpts from the patient drug page."""
    if not isinstance(record, dict) or not record.get("found", True):
        return record
    if record.get("side_effects_excerpt") or record.get("side_effect_items"):
        return record

    url = str(record.get("reference_url") or record.get("database_url") or "")
    cleaned = _clean_medlineplus_url(url)
    if not cleaned or not _is_druginfo_meds_url(cleaned):
        return record

    cache_key = f"medlineplus:side_effects:v1:{cleaned}"
    cached = get_cached(cache_key, source=CACHE_SOURCE)
    if isinstance(cached, dict) and "side_effect_items" in cached:
        enriched = dict(record)
        enriched.update(cached)
        return enriched

    try:
        page_html = _fetch_drug_page_html(cleaned)
    except (requests.RequestException, ValueError, TypeError):
        page_html = None
    if not page_html:
        empty = {
            "side_effects_summary": "",
            "side_effects_excerpt": "",
            "side_effect_items": [],
            "serious_side_effect_items": [],
        }
        set_cached(cache_key, CACHE_SOURCE, empty)
        return {**record, **empty}

    fields = extract_medlineplus_side_effects_text(page_html)
    set_cached(cache_key, CACHE_SOURCE, fields)
    return {**record, **fields}


def extract_medlineplus_health_topic_sections(raw_html: str) -> dict[str, Any]:
    """Extract patient-facing section headings from a MedlinePlus health topic page."""
    html_text = raw_html or ""
    title_match = re.search(
        r"<h1[^>]*>(.*?)</h1>",
        html_text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    title = _strip_tags(title_match.group(1)) if title_match else ""

    learn_topics: list[str] = []
    for match in re.finditer(
        r"<h2\b[^>]*>(.*?)</h2>",
        html_text,
        flags=re.IGNORECASE | re.DOTALL,
    ):
        heading = _strip_tags(match.group(1))
        if not heading:
            continue
        normalized = re.sub(r"\s+", " ", heading).strip()
        if normalized.lower() in {"on this page", "start here", "summary"}:
            continue
        if any(normalized == existing for existing in learn_topics):
            continue
        learn_topics.append(normalized)

    return {
        "title": title,
        "learn_topics": learn_topics,
    }


def fetch_medlineplus_health_topic(topic_url: str) -> dict[str, Any] | None:
    """
  Resolve a governed MedlinePlus health-topic page for patient education.

  Used only for education display — never for clinical detection or severity.
    """
    cleaned = _clean_medlineplus_url(str(topic_url or "").strip())
    if not cleaned or not _is_medlineplus_health_topic_url(cleaned):
        return None

    cache_key = f"medlineplus:health_topic:v1:{cleaned}"
    cached = get_cached(cache_key, source=CACHE_SOURCE)
    if isinstance(cached, dict) and cached.get("found") is False:
        return None
    if isinstance(cached, dict) and cached.get("found"):
        return cached

    try:
        page_html = _fetch_medlineplus_page_html(cleaned)
    except (requests.RequestException, ValueError, TypeError):
        return None

    if not page_html:
        set_cached(cache_key, CACHE_SOURCE, {"found": False})
        return None

    fields = extract_medlineplus_health_topic_sections(page_html)
    record = {
        "found": True,
        "source": CACHE_SOURCE,
        "publisher": "MedlinePlus",
        "publisher_attribution": ATTRIBUTION,
        "title": fields.get("title") or "",
        "topic_url": cleaned,
        "learn_topics": list(fields.get("learn_topics") or []),
        "source_method": "medlineplus_api",
    }
    set_cached(cache_key, CACHE_SOURCE, record)
    return record


def side_effect_symptom_options(
    record: dict[str, Any] | None,
    *,
    limit: int = 10,
) -> list[dict[str, str]]:
    """Patient-facing symptom chips from MedlinePlus side-effect bullets."""
    if not isinstance(record, dict):
        return []

    seen: set[str] = set()
    options: list[dict[str, str]] = []

    def _add(label: str, *, serious: bool = False) -> None:
        clean = re.sub(r"\s+", " ", str(label or "")).strip(" .;")
        if not clean:
            return
        option_id = _symptom_option_id(clean)
        if option_id in seen:
            return
        seen.add(option_id)
        display = clean[0].upper() + clean[1:] if clean else clean
        option = {"id": option_id, "label": display}
        if serious:
            option["serious"] = True
        options.append(option)

    for item in record.get("side_effect_items") or []:
        _add(str(item))
        if len(options) >= limit:
            break
    for item in record.get("serious_side_effect_items") or []:
        _add(str(item), serious=True)
        if len(options) >= limit:
            break
    return options[:limit]
