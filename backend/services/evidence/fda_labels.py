"""
Fetch DailyMed SPL label sections for dose rules and clinical override references.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET

import requests

from backend.services.evidence.dailymed import search_dailymed
from backend.db_cache import get_cached, set_cached

BASE_URL = "https://dailymed.nlm.nih.gov/dailymed/services/v2"
HL7_NS = {"hl7": "urn:hl7-org:v3"}

SECTION_CODES = {
    "34068-7": "dosage",
    "43687-3": "dosage",
    "88829-7": "renal_dose",
    "88830-5": "hepatic_dose",
    "34073-7": "drug_interactions",
    "34070-3": "contraindications",
    "34071-1": "warnings",
    "43685-7": "warnings",
    "88828-9": "geriatric_use",
    "34082-8": "specific_populations",
    "77290-5": "lactation",
    "34080-2": "lactation",
}

DOSING_KEYWORDS = (
    "renal", "creatinine", "hepatic", "liver", "dialysis", "mg/kg",
    "clearance", "egfr", "gfr", "impairment",
)


def _element_text(element: ET.Element) -> str:
    parts = [t.strip() for t in element.itertext() if t and t.strip()]
    return re.sub(r"\s+", " ", " ".join(parts)).strip()


def fetch_label_sections(setid: str, max_chars_per_section: int = 4000) -> dict[str, str]:
    """Return labeled SPL sections keyed by section type."""
    cache_key = f"dailymed:sections:{setid}"
    cached = get_cached(cache_key, source="DailyMed")
    if cached is not None:
        return cached.get("sections") or {}

    url = f"{BASE_URL}/spls/{setid}.xml"
    try:
        response = requests.get(url, timeout=20)
        response.raise_for_status()
        root = ET.fromstring(response.content)
    except (requests.RequestException, ET.ParseError):
        set_cached(cache_key, "DailyMed", {"sections": {}})
        return {}

    sections: dict[str, str] = {}
    for section in root.findall(".//hl7:section", HL7_NS):
        code_el = section.find("hl7:code", HL7_NS)
        title_el = section.find("hl7:title", HL7_NS)
        code = code_el.attrib.get("code") if code_el is not None else ""
        title = _element_text(title_el) if title_el is not None else ""
        text = _element_text(section)
        if not text:
            continue

        section_key = SECTION_CODES.get(code)
        title_lower = title.lower()

        if not section_key:
            if "drug interaction" in title_lower:
                section_key = "drug_interactions"
            elif "contraindication" in title_lower:
                section_key = "contraindications"
            elif "warning" in title_lower or "precaution" in title_lower:
                section_key = "warnings"
            elif "geriatric" in title_lower:
                section_key = "geriatric_use"
            elif "lactation" in title_lower or "nursing" in title_lower or "breastfeed" in title_lower:
                section_key = "lactation"
            elif "specific population" in title_lower or "renal impairment" in title_lower:
                section_key = "specific_populations"
            elif "dosage" in title_lower or "dose" in title_lower:
                section_key = "dosage"

        if not section_key:
            continue

        if section_key == "dosage" and not (
            code in {"34068-7", "43687-3", "88829-7", "88830-5"}
            or any(k in text.lower() for k in DOSING_KEYWORDS)
        ):
            continue

        chunk = f"[{title or code}] {text}"[:max_chars_per_section]
        if section_key in sections:
            sections[section_key] = (sections[section_key] + "\n\n" + chunk)[:max_chars_per_section]
        else:
            sections[section_key] = chunk

    set_cached(cache_key, "DailyMed", {"sections": sections})
    return sections


def fetch_dosing_excerpt(setid: str, max_chars: int = 6000) -> str | None:
    sections = fetch_label_sections(setid)
    chunks = []
    for key in ("dosage", "renal_dose", "hepatic_dose", "specific_populations"):
        if sections.get(key):
            chunks.append(sections[key])
    excerpt = "\n\n".join(chunks)[:max_chars] if chunks else None

    cache_key = f"dailymed:dosing:{setid}"
    set_cached(cache_key, "DailyMed", {"excerpt": excerpt})
    return excerpt


def fetch_ingredient_dosing_document(ingredient: str) -> dict | None:
    """Resolve DailyMed label and pull dosing + override-relevant SPL sections."""
    cache_key = f"dailymed:ingredient_dosing_doc:{ingredient.lower()}"
    cached = get_cached(cache_key, source="DailyMed")
    if cached is not None:
        return cached if cached.get("ingredient") else None

    result = search_dailymed(ingredient)
    label = result.get("primary_match")
    if not label:
        set_cached(cache_key, "DailyMed", {})
        return None

    setid = label.get("setid")
    sections = fetch_label_sections(setid) if setid else {}
    excerpt = fetch_dosing_excerpt(setid) if setid else None
    from backend.services.evidence.dailymed import normalize_dailymed_reference_url
    doc = {
        "ingredient": ingredient.lower(),
        "setid": setid,
        "title": label.get("title"),
        "reference_url": normalize_dailymed_reference_url(
            setid=setid,
            ingredient=ingredient,
        ),
        "dosing_excerpt": excerpt,
        "label_sections": sections,
        "source": "dailymed_spl",
    }
    set_cached(cache_key, "DailyMed", doc)
    return doc
