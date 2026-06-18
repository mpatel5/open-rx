from backend.apis.dailymed import search_dailymed

def build_clinical_report(normalized_result: dict):
    report = []

    for med in normalized_result.get("medications", []):
        drug_name = med.get("generic_name") or med.get("raw_name")

        try:
            dailymed_result = search_dailymed(drug_name)

            report.append({
                "raw_name": med.get("raw_name"),
                "generic_name": drug_name,
                "rxcui": med.get("rxcui"),
                "safety_source": "DailyMed",
                "dailymed_results_found": len(dailymed_result.get("data", [])),
                "status": "clinical_lookup_complete"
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
        "clinical_report": report
    }
