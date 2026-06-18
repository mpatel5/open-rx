import requests

BASE_URL = "https://dailymed.nlm.nih.gov/dailymed/services/v2"


def search_dailymed(drug_name: str):
    url = f"{BASE_URL}/spls.json"
    params = {"drug_name": drug_name, "pagesize": 10}

    response = requests.get(url, params=params, timeout=10)
    response.raise_for_status()
    data = response.json()

    results = data.get("data", [])
    if not results:
        return {
            "primary_match": None,
            "alternative_matches": []
        }

    drug_words = set(drug_name.lower().replace("-", " ").split())

    scored = []

    for label in results:
        title = label.get("title", "").lower()
        score = 0

        for word in drug_words:
            if word in title:
                score += 1

        if " and " in title:
            score -= 2
        if "/" in title:
            score -= 2

        if title.startswith(drug_name.lower()):
            score += 3

        scored.append((score, label))

    scored.sort(key=lambda x: x[0], reverse=True)

    primary_match = scored[0][1]
    alternative_matches = [label for score, label in scored[1:5]]

    return {
        "primary_match": primary_match,
        "alternative_matches": alternative_matches
    }