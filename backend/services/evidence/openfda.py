"""
OpenRx Module: openFDA Evidence

HARDCODED
----------
• FAERS noise filters (_NOISE_REACTION_PATTERNS, _PROCEDURE_NOISE_PATTERNS)
• Reaction category and serious-event keyword lists
• Clinician bucket logic in summarize_reactions_for_clinician()

DYNAMIC
-------
• Live FAERS adverse-event counts (cached)
• openFDA drug label section fetch (cached)
"""

import requests
from collections import Counter

from backend.db_cache import get_cached, set_cached

BASE_URL = "https://api.fda.gov/drug/event.json"
OPENFDA_LABEL_URL = "https://api.fda.gov/drug/label.json"


def _normalize_drug_name(drug_name: str) -> str:
    return drug_name.strip().lower()


def fetch_label_sections(ingredient: str) -> dict:
    """
    Fetch FDA label sections used by interaction and allergy checks.

    Cached in SQLite (openFDA source, 14-day TTL).
    """
    ingredient = ingredient.strip()
    if not ingredient:
        return {}

    cache_key = f"openfda:label_sections:{_normalize_drug_name(ingredient)}"
    cached = get_cached(cache_key, source="openFDA")
    if cached is not None:
        return cached

    query = f'openfda.generic_name:"{ingredient}"'
    params = {"search": query, "limit": 1}

    try:
        response = requests.get(OPENFDA_LABEL_URL, params=params, timeout=10)

        if response.status_code == 404:
            result: dict = {}
            set_cached(cache_key, "openFDA", result)
            return result

        response.raise_for_status()
        data = response.json()
        results = data.get("results", [])

        if not results:
            result = {}
            set_cached(cache_key, "openFDA", result)
            return result

        label = results[0]
        result = {
            "drug_interactions": label.get("drug_interactions", []),
            "warnings": label.get("warnings", []),
            "boxed_warning": label.get("boxed_warning", []),
            "contraindications": label.get("contraindications", []),
        }
        set_cached(cache_key, "openFDA", result)
        return result

    except requests.RequestException:
        return {}


def get_adverse_events(drug_name: str) -> dict:
    query_name = drug_name.strip()
    cache_key = f"openfda:adverse_events:{_normalize_drug_name(query_name)}"

    cached = get_cached(cache_key, source="openFDA")
    if cached is not None:
        return cached

    query = f'patient.drug.medicinalproduct:"{query_name}"'

    try:
        response = requests.get(
            BASE_URL,
            params={
                "search": query,
                "limit": 5,
            },
            timeout=10,
        )

        if response.status_code == 404:
            result = {"results": []}
            set_cached(cache_key, "openFDA", result)
            return result

        response.raise_for_status()
        result = response.json()
        set_cached(cache_key, "openFDA", result)
        return result

    except requests.RequestException:
        return {"results": []}


def summarize_adverse_events(drug_name: str) -> list[dict]:
    data = get_adverse_events(drug_name)

    summaries = []

    for event in data.get("results", []):
        patient = event.get("patient", {})

        reactions = [
            r.get("reactionmeddrapt")
            for r in patient.get("reaction", [])
            if r.get("reactionmeddrapt")
        ]

        drugs = [
            d.get("medicinalproduct")
            for d in patient.get("drug", [])
            if d.get("medicinalproduct")
        ]

        summaries.append({
            "queried_drug": drug_name,
            "serious": event.get("serious"),
            "reactions": reactions,
            "drugs_in_report": drugs,
            "source": "openFDA",
        })

    return summaries


def summarize_reaction_frequency(drug_name: str) -> list[dict]:
    cache_key = f"openfda:reaction_frequency:{_normalize_drug_name(drug_name)}"

    cached = get_cached(cache_key, source="openFDA")
    if cached is not None:
        return cached

    reports = summarize_adverse_events(drug_name)

    reaction_counter = Counter()

    for report in reports:
        for reaction in report.get("reactions", []):
            reaction_counter[reaction] += 1

    result = [
        {
            "reaction": reaction,
            "count": count,
        }
        for reaction, count in reaction_counter.most_common(10)
    ]

    set_cached(cache_key, "openFDA", result)
    return result


_REACTION_CATEGORIES: dict[str, tuple[str, ...]] = {
    "GI": (
        "nausea", "vomiting", "diarrhea", "abdominal", "constipation",
        "dyspepsia", "gastrointestinal", "pancreatitis",
    ),
    "Metabolic / endocrine": (
        "hypoglycemia", "hyperglycemia", "lactic acidosis", "diabetes",
        "weight increased", "weight decreased", "hyperkalemia", "hyponatraemia",
    ),
    "Renal": ("renal", "kidney", "acute kidney", "nephro"),
    "Cardiovascular": (
        "hypotension", "hypertension", "arrhythmia", "atrial fibrillation",
        "heart failure", "myocardial infarction", "cardiac",
    ),
    "Bleeding": ("haemorrhage", "hemorrhage", "bleeding", "anaemia", "anemia"),
    "Neurologic": ("dizziness", "headache", "somnolence", "seizure", "syncope"),
    "Infection": ("infection", "sepsis", "pneumonia", "urinary tract infection"),
    "Dermatologic": ("rash", "pruritus", "urticaria", "erythema"),
}


_NOISE_REACTION_PATTERNS = (
    "medication residue",
    "product residue",
    "gait disturbance",
    "balance disorder",
    "product quality issue",
    "device issue",
    "packaging issue",
    "label issue",
    "prescription label",
    "product substitution",
    "product storage error",
    "product dispensing error",
    "incorrect dose administered",
    "wrong technique in product usage",
    "gingival recession",
    "bone graft",
    "intramedullary rod",
    "rod insertion",
    "transfusion",
    "arthroplasty",
    "fracture repair",
    "implant insertion",
    "surgical procedure",
    "catheter insertion",
    "bone cement",
    "dental procedure",
    "orthopedic procedure",
)

_PROCEDURE_NOISE_PATTERNS = (
    "graft",
    "insertion",
    "recession",
    "transfusion",
    "fixation",
    "arthroplasty",
    "implant",
    "procedure",
    "surgery",
    "repair",
    "catheter",
    "prosthesis",
)

_BOXED_WARNING_THEMES = (
    "lactic acidosis",
    "angioedema",
    "anaphylaxis",
    "fetal",
    "pregnancy",
    "suicide",
    "hepatotoxicity",
    "liver failure",
    "rhabdomyolysis",
    "stevens-johnson",
    "toxic epidermal",
    "myocardial infarction",
    "cardiac arrest",
    "respiratory depression",
    "hypoglycemia",
    "hyperkalemia",
)

_SERIOUS_REACTION_KEYWORDS = (
    "death", "fatal", "completed suicide",
    "myocardial infarction", "cardiac arrest", "stroke",
    "lactic acidosis", "anaphylaxis", "angioedema",
    "acute kidney", "renal failure", "liver failure", "hepatic failure",
    "respiratory failure", "sepsis", "pneumonia",
    "hypoglycemia", "hyperkalemia", "bleeding", "hemorrhage", "haemorrhage",
    "rhabdomyolysis", "stevens-johnson", "toxic epidermal",
    "qt prolongation", "torsade",
)


def _is_noise_reaction(reaction: str) -> bool:
    lower = reaction.lower()
    return any(pattern in lower for pattern in _NOISE_REACTION_PATTERNS)


def _reaction_category(reaction: str) -> str | None:
    lower = reaction.lower()
    for category, keywords in _REACTION_CATEGORIES.items():
        if any(keyword in lower for keyword in keywords):
            return category
    return None


def _reaction_clinical_score(reaction: str, count: int) -> int:
    lower = reaction.lower()
    score = count * 10
    if _is_noise_reaction(reaction):
        return -100
    category = _reaction_category(reaction)
    if category:
        score += 20
    if any(keyword in lower for keyword in _SERIOUS_REACTION_KEYWORDS):
        score += 40
    return score


def _is_noise_reaction(reaction: str) -> bool:
    lower = reaction.lower()
    return any(pattern in lower for pattern in _NOISE_REACTION_PATTERNS)


def _is_procedure_noise(reaction: str) -> bool:
    lower = reaction.lower()
    return any(pattern in lower for pattern in _PROCEDURE_NOISE_PATTERNS)


def _is_clinically_relevant_reaction(reaction: str) -> bool:
    if not reaction or _is_noise_reaction(reaction):
        return False
    if _is_procedure_noise(reaction):
        return False
    if _reaction_category(reaction):
        return True
    lower = reaction.lower()
    return any(keyword in lower for keyword in _SERIOUS_REACTION_KEYWORDS)


def _reaction_entry(reaction: str, count: int) -> dict:
    lower = reaction.lower()
    tags: list[str] = []
    category = _reaction_category(reaction)
    if count >= 3:
        tags.append("frequent")
    if category:
        tags.append("clinically_significant")
    if any(keyword in lower for keyword in _SERIOUS_REACTION_KEYWORDS):
        tags.append("serious")
    if any(theme in lower for theme in _BOXED_WARNING_THEMES):
        tags.append("boxed_warning_related")
    return {
        "reaction": reaction,
        "count": count,
        "tags": tags,
        "category": category,
    }


def summarize_reactions_for_clinician(reactions: list[dict]) -> dict:
    """Rank FAERS reactions into clinician-facing buckets."""
    if not reactions:
        return {
            "source": "openFDA FAERS",
            "note": "No adverse event reports retrieved for this drug.",
            "most_common": [],
            "most_serious": [],
            "clinically_important": [],
            "boxed_warning_related": [],
            "highlighted_reactions": [],
            "clinical_categories": [],
        }

    relevant = [
        item for item in reactions
        if _is_clinically_relevant_reaction(item.get("reaction") or "")
    ]

    most_common = [
        _reaction_entry(item["reaction"], int(item.get("count") or 0))
        for item in sorted(
            relevant,
            key=lambda row: int(row.get("count") or 0),
            reverse=True,
        )[:3]
    ]

    serious_pool = [
        item for item in relevant
        if any(
            keyword in (item.get("reaction") or "").lower()
            for keyword in _SERIOUS_REACTION_KEYWORDS
        )
    ]
    most_serious = [
        _reaction_entry(item["reaction"], int(item.get("count") or 0))
        for item in sorted(
            serious_pool,
            key=lambda row: _reaction_clinical_score(
                row.get("reaction") or "",
                int(row.get("count") or 0),
            ),
            reverse=True,
        )[:3]
    ]

    boxed_pool = [
        item for item in relevant
        if any(
            theme in (item.get("reaction") or "").lower()
            for theme in _BOXED_WARNING_THEMES
        )
    ]
    boxed_warning_related = [
        _reaction_entry(item["reaction"], int(item.get("count") or 0))
        for item in sorted(
            boxed_pool,
            key=lambda row: _reaction_clinical_score(
                row.get("reaction") or "",
                int(row.get("count") or 0),
            ),
            reverse=True,
        )[:3]
    ]

    used = {
        item["reaction"]
        for bucket in (most_common, most_serious, boxed_warning_related)
        for item in bucket
    }
    clinically_important = [
        _reaction_entry(item["reaction"], int(item.get("count") or 0))
        for item in sorted(
            relevant,
            key=lambda row: _reaction_clinical_score(
                row.get("reaction") or "",
                int(row.get("count") or 0),
            ),
            reverse=True,
        )
        if item.get("reaction") not in used
    ][:5]

    highlighted: list[dict] = []
    seen_reactions: set[str] = set()
    for bucket in (most_serious, most_common, boxed_warning_related, clinically_important):
        for item in bucket:
            if item["reaction"] in seen_reactions:
                continue
            highlighted.append(item)
            seen_reactions.add(item["reaction"])
            if len(highlighted) >= 5:
                break
        if len(highlighted) >= 5:
            break

    categorized: dict[str, list[str]] = {}
    for item in highlighted + clinically_important + most_common:
        category = item.get("category")
        if not category:
            continue
        categorized.setdefault(category, [])
        if item["reaction"] not in categorized[category]:
            categorized[category].append(item["reaction"])

    return {
        "source": "openFDA FAERS",
        "note": (
            "Spontaneous reports ranked for clinical relevance; "
            "association does not prove causality."
        ),
        "most_common": most_common,
        "most_serious": most_serious,
        "clinically_important": clinically_important,
        "boxed_warning_related": boxed_warning_related,
        "highlighted_reactions": highlighted,
        "clinical_categories": [
            {"category": category, "reactions": names[:5]}
            for category, names in sorted(categorized.items())
        ],
    }
