import requests

BASE_URL = "https://api.fda.gov/drug/event.json"

def get_adverse_events(drug_name: str):
    query = f'patient.drug.medicinalproduct:"{drug_name}"'

    response = requests.get(
        BASE_URL,
        params={
            "search": query,
            "limit": 5
        },
        timeout=10
    )

    response.raise_for_status()
    return response.json()

def summarize_adverse_events(drug_name: str):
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
            "source": "openFDA"
        })

    return summaries