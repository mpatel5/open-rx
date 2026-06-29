from __future__ import annotations

import re
import xml.etree.ElementTree as ET

import requests

from backend.db_cache import get_cached, set_cached

BASE_URL = "https://dailymed.nlm.nih.gov/dailymed/services/v2"
HL7_NS = {"hl7": "urn:hl7-org:v3"}

# SPL section codes commonly containing hypersensitivity / contraindication language.
ALLERGY_RELEVANT_SECTION_CODES = {
    "34070-3",  # Contraindications
    "34071-1",  # Warnings
    "43685-7",  # Warnings and Precautions
    "34066-1",  # Boxed Warning
    "42229-5",  # Spl unclassified section (sometimes allergy text)
}

ALLERGY_SECTION_NAME_HINTS = (
    "contraindication",
    "warning",
    "hypersensitivity",
    "anaphylaxis",
    "allergic",
)


PREFERRED_FORMS = [
    "tablet",
    "capsule",
]

LESS_PREFERRED_FORMS = [
    "liquid",
    "solution",
    "suspension",
    "liquid filled",
]

COMBO_HINTS = [
    "menstrual",
    "cold",
    "flu",
    "sinus",
    "cough",
    "pm",
    "nighttime",
    "multi-symptom",
    "complete",
    "advil",
    "mini dye free",
]


def _tokens(value: str | None) -> set[str]:
    if not value:
        return set()

    cleaned = re.sub(r"[^a-z0-9]+", " ", value.lower())
    return {token for token in cleaned.split() if token}


def _normalize_title(title: str | None) -> str:
    return re.sub(r"\s+", " ", (title or "").lower()).strip()


def _score_label(drug_name: str, label: dict) -> int:
    title = _normalize_title(label.get("title"))
    query = drug_name.lower().strip()

    title_tokens = _tokens(title)
    query_tokens = _tokens(query)

    # Hard reject unrelated fallback results.
    if query not in title and not query_tokens.issubset(title_tokens):
        return -999

    score = 0

    # Best: title begins with generic name.
    if title.startswith(query):
        score += 120

    # Very good: ingredient appears in parentheses.
    if f"({query})" in title:
        score += 90

    # Good: exact token match.
    if query in title_tokens:
        score += 80

    if query_tokens and query_tokens.issubset(title_tokens):
        score += 50

    # Prefer ordinary oral forms.
    if any(form in title for form in PREFERRED_FORMS):
        score += 25

    # Penalize obvious combination products, but do not over-penalize
    # common OTC names like "Pain Reliever (Acetaminophen)".
    if " and " in title:
        score -= 50

    if "/" in title:
        score -= 40

    if "," in title:
        score -= 25

    if any(hint in title for hint in COMBO_HINTS):
        score -= 75

    # Penalize modified release only slightly.
    if any(term in title for term in ["extended release", " er "]):
        score -= 60

    if any(term in title for term in ["delayed release", " dr "]):
        score -= 6

    # Penalize less standard forms.
    if any(form in title for form in LESS_PREFERRED_FORMS):
        score -= 60

    return score

def _unique_by_title(labels: list[dict]) -> list[dict]:
    seen = set()
    unique = []

    for label in labels:
        title = _normalize_title(label.get("title"))

        if title in seen:
            continue

        seen.add(title)
        unique.append(label)

    return unique


def search_dailymed(drug_name: str):
    cache_key = f"dailymed:search:{drug_name.strip().lower()}"
    cached = get_cached(cache_key, source="DailyMed")
    if cached is not None:
        return cached

    url = f"{BASE_URL}/spls.json"

    request_attempts = [
        {"drug_name": drug_name, "pagesize": 25},
        {"drug_name": drug_name, "pagesize": 10},
        {"drug_name": drug_name, "pagesize": 5},
        {"query": drug_name, "pagesize": 10},
    ]

    data = None
    last_error = None

    for params in request_attempts:
        try:
            response = requests.get(url, params=params, timeout=10)
            response.raise_for_status()
            data = response.json()
            break
        except requests.RequestException as e:
            last_error = str(e)

    if data is None:
        result = {
            "primary_match": None,
            "alternative_matches": [],
            "error": last_error,
        }
        set_cached(cache_key, "DailyMed", result)
        return result

    results = data.get("data", [])

    if not results:
        result = {
            "primary_match": None,
            "alternative_matches": [],
        }
        set_cached(cache_key, "DailyMed", result)
        return result

    scored = []

    for label in results:
        score = _score_label(drug_name, label)

        if score <= 0:
            continue

        label_with_score = dict(label)
        label_with_score["match_score"] = score
        scored.append(label_with_score)

    if not scored:
        result = {
            "primary_match": None,
            "alternative_matches": [],
            "error": "No relevant DailyMed label found after scoring.",
        }
        set_cached(cache_key, "DailyMed", result)
        return result

    scored.sort(
        key=lambda label: (
            -label.get("match_score", 0),
            label.get("published_date") or "",
            label.get("title") or "",
            label.get("setid") or "",
        )
    )
    

    unique = _unique_by_title(scored)

    result = {
        "primary_match": unique[0],
        "alternative_matches": unique[1:5],
    }
    set_cached(cache_key, "DailyMed", result)
    return result


def _element_text(element: ET.Element) -> str:
    """Flatten all text nodes under an SPL section."""
    parts = [t.strip() for t in element.itertext() if t and t.strip()]
    return re.sub(r"\s+", " ", " ".join(parts)).strip()


def fetch_label_sections(setid: str) -> dict:
    """
    Download SPL XML from DailyMed and extract allergy-relevant sections.

    Returns contraindications, warnings, boxed warnings, and any section whose
    title mentions hypersensitivity or anaphylaxis.
    """
    cache_key = f"dailymed:sections:{setid}"
    cached = get_cached(cache_key, source="DailyMed")
    if cached is not None:
        return cached

    url = f"{BASE_URL}/spls/{setid}.xml"

    try:
        response = requests.get(url, timeout=20)
        response.raise_for_status()
        root = ET.fromstring(response.content)
    except (requests.RequestException, ET.ParseError) as exc:
        result = {"error": str(exc)}
        set_cached(cache_key, "DailyMed", result)
        return result

    sections = {
        "contraindications": [],
        "warnings": [],
        "boxed_warning": [],
        "hypersensitivity": [],
        "lactation": [],
    }

    for section in root.findall(".//hl7:section", HL7_NS):
        code_el = section.find("hl7:code", HL7_NS)
        title_el = section.find("hl7:title", HL7_NS)

        code = code_el.attrib.get("code") if code_el is not None else ""
        display = (code_el.attrib.get("displayName") if code_el is not None else "") or ""
        title = _element_text(title_el) if title_el is not None else display
        text = _element_text(section)

        if not text:
            continue

        title_lower = title.lower()
        display_lower = display.lower()

        if code == "34070-3" or "contraindication" in title_lower:
            sections["contraindications"].append(text)
        elif code == "34066-1" or "boxed warning" in title_lower:
            sections["boxed_warning"].append(text)
        elif code in {"34071-1", "43685-7"} or "warning" in title_lower:
            sections["warnings"].append(text)
        elif code in {"77290-5", "34080-2"} or any(
            hint in title_lower for hint in ("lactation", "nursing mothers", "breastfeeding")
        ):
            sections["lactation"].append(text)

        if any(hint in title_lower or hint in display_lower or hint in text[:200].lower()
               for hint in ALLERGY_SECTION_NAME_HINTS):
            sections["hypersensitivity"].append(text)

    set_cached(cache_key, "DailyMed", sections)
    return sections