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


# Dosage-form / packaging language that follows the product name in SPL titles.
_TITLE_FORM_CUT_RE = re.compile(
    r"\b(?:"
    r"tablet|capsule|injection|solution|suspension|cream|ointment|gel|"
    r"lotion|spray|patch|suppository|powder|aerosol|inhalation|film|"
    r"lozenge|gum|syrup|elixir|emulsion|implant|insert|kit|concentrate|"
    r"extended[\s-]?release|delayed[\s-]?release|immediate[\s-]?release|"
    r"chewable|orally\s+disintegrating|for\s+solution|for\s+suspension"
    r")\b.*$",
    re.I,
)
_TITLE_MFG_BRACKET_RE = re.compile(r"\s*\[[^\]]*\]\s*")
# Prefix typeahead only — avoid hammering DailyMed on single-letter scrolls.
_AUTOCOMPLETE_API_MIN_CHARS = 3


def _fetch_dailymed_spl_hits(drug_name: str, *, pagesize: int = 25) -> list[dict]:
    """Cached raw DailyMed SPL search rows (no relevance scoring)."""
    cleaned = (drug_name or "").strip()
    if not cleaned:
        return []

    cache_key = f"dailymed:spl_hits:v1:{cleaned.lower()}:{int(pagesize)}"
    cached = get_cached(cache_key, source="DailyMed")
    if cached is not None:
        return cached if isinstance(cached, list) else []

    url = f"{BASE_URL}/spls.json"
    try:
        response = requests.get(
            url,
            params={"drug_name": cleaned, "pagesize": pagesize},
            timeout=10,
        )
        response.raise_for_status()
        data = response.json().get("data") or []
        if not isinstance(data, list):
            data = []
    except (requests.RequestException, ValueError, TypeError):
        data = []

    set_cached(cache_key, "DailyMed", data)
    return data


def short_names_from_dailymed_title(title: str | None) -> list[str]:
    """Extract short medication name candidates from a DailyMed SPL title."""
    raw = re.sub(r"\s+", " ", (title or "").strip())
    if not raw:
        return []
    if "allergenic extract" in raw.lower():
        return []

    cleaned = _TITLE_MFG_BRACKET_RE.sub(" ", raw).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    candidates: list[str] = []

    paren = re.match(r"^([^(]+?)\s*\(([^)]+)\)\s*(.*)$", cleaned)
    if paren:
        brand = _TITLE_FORM_CUT_RE.sub("", paren.group(1)).strip(" ,;-")
        ingredient = _TITLE_FORM_CUT_RE.sub("", paren.group(2)).strip(" ,;-")
        if brand:
            candidates.append(brand)
        if ingredient:
            candidates.append(ingredient)
    else:
        base = _TITLE_FORM_CUT_RE.sub("", cleaned).strip(" ,;-")
        if base:
            candidates.append(base)

    out: list[str] = []
    seen: set[str] = set()
    for name in candidates:
        text = re.sub(r"\s+", " ", name).strip(" ,;-")
        if not text:
            continue
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(text)
    return out


def autocomplete_dailymed_api(query: str, *, limit: int = 8) -> list[dict]:
    """
    Live DailyMed typeahead when the local SPL bulk DB is missing or empty.

    Returns the same suggestion shape as ``spl_bulk_db.autocomplete_medication_names``
    with ``source: "dailymed_api"``. Results are cached via ``db_cache``.
    """
    from backend.services.med_name_normalize import (
        canonical_medication_key,
        normalize_medication_name,
    )

    token = canonical_medication_key(query) if (query or "").strip() else ""
    if not token:
        token = (query or "").strip().lower()
    if len(token) < _AUTOCOMPLETE_API_MIN_CHARS:
        return []

    limit = max(1, min(int(limit or 8), 40))
    hits = _fetch_dailymed_spl_hits(token, pagesize=25)
    if not hits:
        return []

    by_key: dict[str, dict] = {}
    for label in hits:
        for raw_name in short_names_from_dailymed_title(label.get("title")):
            if "," in raw_name or "/" in raw_name:
                continue
            if raw_name.count(" ") > 3:
                continue
            if not (3 <= len(raw_name) <= 40):
                continue

            result = normalize_medication_name(raw_name)
            display = result["display_name"]
            key = canonical_medication_key(display)
            if not key or not (3 <= len(key) <= 40):
                continue
            if not (key.startswith(token) or token in key):
                continue

            if key.startswith(token):
                score = 1.0 + min(len(token), 12) * 0.01
            else:
                score = 0.82

            prev = by_key.get(key)
            if prev is not None and float(prev.get("score") or 0) >= score:
                continue
            by_key[key] = {
                "name": display,
                "display_name": display,
                "source_name": result["source_name"],
                "normalized": result["normalized"],
                "normalization_reason": result["normalization_reason"],
                "score": round(score, 4),
                "source": "dailymed_api",
            }

    ranked = sorted(
        by_key.values(),
        key=lambda row: (-float(row["score"]), len(row["name"]), row["name"].lower()),
    )
    return ranked[:limit]


def _element_text(element: ET.Element) -> str:
    """Flatten all text nodes under an SPL section."""
    parts = [t.strip() for t in element.itertext() if t and t.strip()]
    return re.sub(r"\s+", " ", " ".join(parts)).strip()


def fetch_label_sections(setid: str) -> dict:
    """
    Download SPL XML from DailyMed and extract clinical label sections.

    Always includes allergy-relevant sections (contraindications, warnings,
    boxed warnings, hypersensitivity, lactation). Also captures monitoring-
    relevant sections used by the adaptive intake engine: Dosage and
    Administration, Use in Specific Populations, and Laboratory Tests.
    """
    # v2: includes dosage / specific populations / laboratory tests for monitoring.
    cache_key = f"dailymed:sections:v2:{setid}"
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
        "dosage_and_administration": [],
        "use_in_specific_populations": [],
        "laboratory_tests": [],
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
        elif code == "34068-7" or "dosage" in title_lower or "administration" in title_lower:
            sections["dosage_and_administration"].append(text)
        elif code == "43684-0" or "specific population" in title_lower:
            sections["use_in_specific_populations"].append(text)
        elif code == "34075-2" or "laboratory test" in title_lower:
            sections["laboratory_tests"].append(text)

        if any(hint in title_lower or hint in display_lower or hint in text[:200].lower()
               for hint in ALLERGY_SECTION_NAME_HINTS):
            sections["hypersensitivity"].append(text)

    set_cached(cache_key, "DailyMed", sections)
    return sections

def dailymed_drug_info_url(setid: str | None) -> str | None:
    """Canonical patient/clinician-facing DailyMed label URL for a SPL setid."""
    cleaned = str(setid or "").strip()
    if not cleaned or cleaned.lower() in {"none", "null"}:
        return None
    # Fixture / placeholder setids are not linkable on DailyMed.
    if cleaned.startswith("fixture") or "/fixture/" in cleaned:
        return None
    return f"https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid={cleaned}"


# LOINC / SPL section codes used by DailyMed printer-friendly anchors (#section-{code}).
DAILYMED_SECTION_CODES: dict[str, tuple[str, str]] = {
    "boxed_warning": ("34066-1", "Boxed Warning"),
    "indications": ("34067-9", "Indications and Usage"),
    "dosage_and_administration": ("34068-7", "Dosage and Administration"),
    "how_supplied": ("34069-5", "How Supplied / Storage and Handling"),
    "contraindications": ("34070-3", "Contraindications"),
    "warnings": ("34071-1", "Warnings"),
    "warnings_and_precautions": ("43685-7", "Warnings and Precautions"),
    "drug_interactions": ("34073-7", "Drug Interactions"),
    "adverse_reactions": ("34084-4", "Adverse Reactions"),
    "overdosage": ("34088-5", "Overdosage"),
    "pregnancy": ("42228-7", "Pregnancy"),
    "lactation": ("34080-2", "Nursing Mothers"),
    "use_in_specific_populations": ("43684-0", "Use in Specific Populations"),
    "laboratory_tests": ("34075-2", "Laboratory Tests"),
    # Patient-facing labeling often holds missed-dose / with-food guidance absent
    # from the clinician Dosage and Administration section.
    "information_for_patients": ("34076-0", "Information for Patients"),
    "patient_package_insert": ("42230-3", "Patient Package Insert"),
    "medication_guide": ("42231-1", "Medication Guide"),
}

# Prefer keeping these patient-Q&A cues when truncating long SPL sections.
_QA_KEEP_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"if you miss(?:ed)? (?:a )?dose", re.I),
    re.compile(r"as soon as you remember", re.I),
    re.compile(r"with or without food|empty stomach|with food|without food", re.I),
    re.compile(r"do not crush|do not chew|do not split|\bscored\b", re.I),
    re.compile(r"store (?:at|in|away)|room temperature|refrigerat", re.I),
    re.compile(r"took too much|overdose|poison control", re.I),
)


def truncate_qa_section_text(text: str, max_chars: int = 900) -> str:
    """
    Truncate SPL section text for medication Q&A context.

    Keeps a short head for section identity, and when present, also keeps
    windows around common patient-administration cues (missed dose, food, etc.)
    that often appear far below the section lead-in.
    """
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    if not cleaned:
        return ""
    if max_chars <= 0 or len(cleaned) <= max_chars:
        return cleaned

    spans: list[tuple[int, int]] = []
    for pattern in _QA_KEEP_PATTERNS:
        for match in pattern.finditer(cleaned):
            start = max(0, match.start() - 100)
            end = min(len(cleaned), match.end() + 280)
            spans.append((start, end))

    if not spans:
        return cleaned[:max_chars]

    spans.sort()
    merged: list[list[int]] = []
    for start, end in spans:
        if merged and start <= merged[-1][1] + 40:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])

    body = " ... ".join(cleaned[start:end].strip() for start, end in merged)
    if len(body) >= max_chars - 20:
        return body[:max_chars]

    head_budget = min(220, max(80, max_chars // 4))
    head = cleaned[:head_budget].rstrip()
    combined = f"{head} ... {body}" if not body.startswith(head[:40]) else body
    return combined[:max_chars]


def dailymed_section_url(setid: str | None, section_key: str | None = None) -> str | None:
    """
    Link to a specific SPL label, optionally scrolled to a section.

    Uses the printer-friendly DailyMed view, which supports #section-{LOINC} anchors.
    Falls back to the drugInfo page when no section is known.
    """
    cleaned = str(setid or "").strip()
    if not cleaned or cleaned.lower() in {"none", "null"}:
        return None
    if cleaned.startswith("fixture") or "/fixture/" in cleaned:
        return None

    meta = DAILYMED_SECTION_CODES.get(str(section_key or "").strip())
    if meta:
        code, _label = meta
        return (
            "https://dailymed.nlm.nih.gov/dailymed/fda/fdaDrugXsl.cfm"
            f"?setid={cleaned}&type=display#section-{code}"
        )
    return dailymed_drug_info_url(cleaned)


def dailymed_section_label(section_key: str | None) -> str | None:
    meta = DAILYMED_SECTION_CODES.get(str(section_key or "").strip())
    return meta[1] if meta else None


def extract_setid_from_url(url: str | None) -> str | None:
    match = re.search(r"setid=([0-9a-fA-F-]{36})", str(url or ""), re.IGNORECASE)
    return match.group(1) if match else None


_LOINC_TO_SECTION_KEY = {code: key for key, (code, _label) in DAILYMED_SECTION_CODES.items()}


def fetch_medication_qa_sections(setid: str, *, max_chars: int = 900) -> dict[str, str]:
    """
    Extract SPL sections used for patient medication Q&A (not allergy-only subset).

    Returns keys aligned with medication_question label_excerpts
    (e.g. dosage_and_administration, pregnancy, patient_package_insert).
    """
    cleaned = str(setid or "").strip()
    if not cleaned:
        return {}

    # v2: includes patient labeling (PPI / MedGuide) + cue-aware truncation.
    cache_key = f"dailymed:mq_sections:v2:{cleaned}"
    cached = get_cached(cache_key, source="DailyMed")
    if cached is not None:
        return cached if isinstance(cached, dict) else {}

    url = f"{BASE_URL}/spls/{cleaned}.xml"
    try:
        response = requests.get(url, timeout=20)
        response.raise_for_status()
        root = ET.fromstring(response.content)
    except (requests.RequestException, ET.ParseError):
        set_cached(cache_key, "DailyMed", {})
        return {}

    collected: dict[str, list[str]] = {}
    for section in root.findall(".//hl7:section", HL7_NS):
        code_el = section.find("hl7:code", HL7_NS)
        title_el = section.find("hl7:title", HL7_NS)
        code = code_el.attrib.get("code") if code_el is not None else ""
        display = (code_el.attrib.get("displayName") if code_el is not None else "") or ""
        title = _element_text(title_el) if title_el is not None else display
        text = _element_text(section)
        if not text:
            continue

        section_key = _LOINC_TO_SECTION_KEY.get(code)
        title_lower = title.lower()
        display_lower = display.lower()
        if not section_key:
            if "indication" in title_lower:
                section_key = "indications"
            elif "dosage" in title_lower or "administration" in title_lower:
                section_key = "dosage_and_administration"
            elif "drug interaction" in title_lower:
                section_key = "drug_interactions"
            elif "adverse reaction" in title_lower:
                section_key = "adverse_reactions"
            elif "pregnancy" in title_lower:
                section_key = "pregnancy"
            elif "nursing" in title_lower or "lactation" in title_lower:
                section_key = "lactation"
            elif "contraindication" in title_lower:
                section_key = "contraindications"
            elif "boxed warning" in title_lower:
                section_key = "boxed_warning"
            elif "medication guide" in title_lower or "medication guide" in display_lower:
                section_key = "medication_guide"
            elif (
                "patient package" in title_lower
                or "patient package" in display_lower
                or "patient information" in title_lower
                or "spl patient package insert" in display_lower
            ):
                section_key = "patient_package_insert"
            elif (
                "information for patient" in title_lower
                or "patient counseling" in title_lower
                or "information for patients" in display_lower
            ):
                section_key = "information_for_patients"
            elif "warning" in title_lower or "precaution" in title_lower:
                section_key = "warnings"

        if not section_key:
            continue

        collected.setdefault(section_key, []).append(text)

    sections = {
        key: truncate_qa_section_text("\n\n".join(parts), max_chars)
        for key, parts in collected.items()
    }

    set_cached(cache_key, "DailyMed", sections)
    return sections


def fetch_spl_document_title(setid: str) -> str | None:
    cleaned = str(setid or "").strip()
    if not cleaned:
        return None
    cache_key = f"dailymed:spl_title:v1:{cleaned}"
    cached = get_cached(cache_key, source="DailyMed")
    if cached is not None:
        return cached or None

    url = f"{BASE_URL}/spls/{cleaned}.xml"
    try:
        response = requests.get(url, timeout=20)
        response.raise_for_status()
        root = ET.fromstring(response.content)
    except (requests.RequestException, ET.ParseError):
        set_cached(cache_key, "DailyMed", "")
        return None

    title_el = root.find("hl7:title", HL7_NS)
    title = _element_text(title_el) if title_el is not None else ""
    set_cached(cache_key, "DailyMed", title)
    return title or None


def dailymed_search_url(ingredient: str) -> str:
    query = (ingredient or "").strip().replace(" ", "+")
    return f"https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=all&query={query}"


def normalize_dailymed_reference_url(
    *,
    setid: str | None = None,
    reference_url: str | None = None,
    ingredient: str | None = None,
) -> str:
    """Prefer a setid drugInfo page. Rewrite fixture/search placeholders when possible."""
    setid_url = dailymed_drug_info_url(setid)
    if setid_url:
        return setid_url

    url = str(reference_url or "").strip()
    if url and "dailymed.nlm.nih.gov" in url and "/fixture/" not in url:
        if "drugInfo.cfm?setid=" in url:
            return url
        match = re.search(r"setid=([0-9a-fA-F-]{36})", url)
        if match:
            return dailymed_drug_info_url(match.group(1)) or url
        if "search.cfm" in url:
            return url

    if ingredient:
        try:
            from backend.dose_rule_db import load_dose_documents
            docs = load_dose_documents()
            doc = docs.get((ingredient or "").strip().lower())
            if doc:
                resolved = dailymed_drug_info_url(doc.get("setid"))
                if resolved:
                    return resolved
                nested = str(doc.get("reference_url") or "")
                if nested and "/fixture/" not in nested and "dailymed.nlm.nih.gov" in nested:
                    if "drugInfo.cfm?setid=" in nested:
                        return nested
        except Exception:
            pass
        return dailymed_search_url(ingredient)

    return url or "https://dailymed.nlm.nih.gov/dailymed/"


def _label_text_for_rag(doc: dict) -> str:
    parts: list[str] = []
    title = doc.get("title") or doc.get("ingredient")
    if title:
        parts.append(str(title))
    if doc.get("dosing_excerpt"):
        parts.append(str(doc["dosing_excerpt"]))
    sections = doc.get("label_sections") or {}
    if isinstance(sections, str):
        try:
            import json
            sections = json.loads(sections)
        except Exception:
            sections = {}
    if isinstance(sections, dict):
        for key, value in sections.items():
            if key.startswith("_"):
                continue
            if isinstance(value, list):
                text = " ".join(str(item) for item in value if item)
            else:
                text = str(value or "")
            if text.strip():
                parts.append(f"{key.replace('_', ' ').title()}: {text}")
    return re.sub(r"\s+", " ", "\n\n".join(parts)).strip()


def dailymed_rag_sources() -> list[dict]:
    """
    Build guideline-crawler sources from local DailyMed dose documents.

    Each source uses the drug-specific drugInfo.cfm?setid=… URL so RAG evidence
    links open the correct label page.
    """
    try:
        from backend.dose_rule_db import load_dose_documents
        docs = load_dose_documents()
    except Exception:
        return []

    sources: list[dict] = []
    for ingredient, doc in sorted(docs.items()):
        if not isinstance(doc, dict):
            continue
        setid = doc.get("setid")
        url = dailymed_drug_info_url(setid)
        if not url:
            continue
        text = _label_text_for_rag({**doc, "ingredient": ingredient})
        if len(text) < 80:
            continue
        title = doc.get("title") or ingredient
        sources.append({
            "url": url,
            "title": f"FDA DailyMed: {title}",
            "category": "FDA Label",
            "guideline_id": f"dailymed_{(setid or ingredient).replace('-', '_')[:48]}",
            "raw_text": text,
        })
    return sources
