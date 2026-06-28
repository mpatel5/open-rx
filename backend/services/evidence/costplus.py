import requests

COSTPLUS_URL = "https://api.costplusdrugs.com/pricelist/cpd"


def fetch_costplus_pricelist() -> list[dict]:
    response = requests.get(COSTPLUS_URL, timeout=30)
    response.raise_for_status()
    data = response.json()

    if isinstance(data, list):
        return data

    if isinstance(data, dict):
        return data.get("results") or data.get("data") or data.get("items") or []

    return []