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
        return None

    drug_words = set(drug_name.lower().replace("-", " ").split())

    best_match = None
    best_score = -1

    for label in results:
        title = label.get("title", "").lower()

        score = 0

        for word in drug_words:
            if word in title:
                score += 1

        # Penalize obvious combination products
        if " and " in title:
            score -= 2
        if "/" in title:
            score -= 2

        # Prefer titles that start with the drug name
        if title.startswith(drug_name.lower()):
            score += 3

        if score > best_score:
            best_score = score
            best_match = label

    return best_match