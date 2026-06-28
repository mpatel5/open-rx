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
