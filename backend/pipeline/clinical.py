from backend.apis.dailymed import search_dailymed
from backend.apis.openfda import summarize_reaction_frequency
from backend.pipeline.interactions import check_interactions


def build_clinical_report(normalized_result: dict):
    report = []

    med_names = [
        med.get("generic_name") or med.get("raw_name")
        for med in normalized_result.get("medications", [])
    ]

    interaction_report = check_interactions(med_names)

    for med in normalized_result.get("medications", []):
        drug_name = med.get("generic_name") or med.get("raw_name")

        try:
            dailymed_result = search_dailymed(drug_name)

            label = dailymed_result.get("primary_match")
            alternatives = dailymed_result.get("alternative_matches", [])
            adverse_events = summarize_reaction_frequency(drug_name)

            if label is None:
                report.append({
                    "raw_name": med.get("raw_name"),
                    "generic_name": drug_name,
                    "rxcui": med.get("rxcui"),
                    "safety_source": "DailyMed",
                    "status": "no_label_found"
                })
                continue

            report.append({
                "raw_name": med.get("raw_name"),
                "generic_name": drug_name,
                "rxcui": med.get("rxcui"),
                "safety_source": "DailyMed",
                "status": "clinical_lookup_complete",
                "setid": label.get("setid"),
                "title": label.get("title"),
                "published_date": label.get("published_date"),
                "openfda_safety_summary": adverse_events,
                "alternative_label_count": len(alternatives),
                "alternative_labels": [
                    {
                        "setid": item.get("setid"),
                        "title": item.get("title"),
                        "published_date": item.get("published_date")
                    }
                    for item in alternatives
                ]
            })

        except Exception as e:
            report.append({
                "raw_name": med.get("raw_name"),
                "generic_name": drug_name,
                "rxcui": med.get("rxcui"),
                "safety_source": "DailyMed",
                "status": "clinical_lookup_failed",
                "error": str(e)
            })

    return {
        "clinical_report": report,
        "interaction_report": interaction_report
        }