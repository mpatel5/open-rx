from backend.apis.dailymed import search_dailymed
from backend.apis.openfda import summarize_reaction_frequency
from backend.pipeline.allergy_conflicts import check_allergy_conflicts
from backend.pipeline.combination_pills import suggest_combination_pills
from backend.pipeline.duplicate_therapy import check_duplicate_therapy
from backend.pipeline.interactions import check_interactions


STATUS_SUCCESS = "success"
STATUS_NOT_FOUND = "not_found"
STATUS_ERROR = "error"


def build_clinical_report(normalized_result: dict, patient: dict | None = None):
    patient = patient or {}
    medications = normalized_result.get("medications", [])

    interaction_report = check_interactions(medications)
    duplicate_therapy_report = check_duplicate_therapy(medications)
    allergy_report = check_allergy_conflicts(
        medications,
        patient.get("allergies", []),
    )
    combination_report = suggest_combination_pills(medications)

    report = []

    for med in medications:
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
                    "status": STATUS_NOT_FOUND,
                    "error": dailymed_result.get("error"),
                })
                continue

            report.append({
                "raw_name": med.get("raw_name"),
                "generic_name": drug_name,
                "rxcui": med.get("rxcui"),
                "safety_source": "DailyMed",
                "status": STATUS_SUCCESS,
                "setid": label.get("setid"),
                "title": label.get("title"),
                "published_date": label.get("published_date"),
                "match_score": label.get("match_score"),
                "openfda_safety_summary": adverse_events,
                "alternative_label_count": len(alternatives),
                "alternative_labels": [
                    {
                        "setid": item.get("setid"),
                        "title": item.get("title"),
                        "published_date": item.get("published_date"),
                        "match_score": item.get("match_score"),
                    }
                    for item in alternatives
                ],
            })

        except Exception as e:
            report.append({
                "raw_name": med.get("raw_name"),
                "generic_name": drug_name,
                "rxcui": med.get("rxcui"),
                "safety_source": "DailyMed",
                "status": STATUS_ERROR,
                "error": str(e),
            })

    return {
        "clinical_report": report,
        "interaction_report": interaction_report,
        "duplicate_therapy_report": duplicate_therapy_report,
        "allergy_report": allergy_report,
        "combination_report": combination_report,
    }
