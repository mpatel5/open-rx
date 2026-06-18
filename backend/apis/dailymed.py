import requests

BASE_URL = "https://dailymed.nlm.nih.gov/dailymed/services/v2"

def search_dailymed(drug_name: str):
    url = f"{BASE_URL}/spls.json"
    params = {"drug_name": drug_name}

    response = requests.get(url, params=params, timeout=10)
    response.raise_for_status()

    return response.json()
