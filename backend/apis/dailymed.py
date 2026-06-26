import re
import requests

BASE_URL = "https://dailymed.nlm.nih.gov/dailymed/services/v2"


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
        return {
            "primary_match": None,
            "alternative_matches": [],
            "error": last_error,
        }

    results = data.get("data", [])

    if not results:
        return {
            "primary_match": None,
            "alternative_matches": [],
        }

    scored = []

    for label in results:
        score = _score_label(drug_name, label)

        if score <= 0:
            continue

        label_with_score = dict(label)
        label_with_score["match_score"] = score
        scored.append(label_with_score)

    if not scored:
        return {
            "primary_match": None,
            "alternative_matches": [],
            "error": "No relevant DailyMed label found after scoring.",
        }

    scored.sort(
        key=lambda label: (
            -label.get("match_score", 0),
            label.get("published_date") or "",
            label.get("title") or "",
            label.get("setid") or "",
        )
    )
    

    unique = _unique_by_title(scored)

    return {
        "primary_match": unique[0],
        "alternative_matches": unique[1:5],
    }