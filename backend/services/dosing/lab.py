"""Lab enrichment helpers for dose adjustment reports."""

from backend.services.calculations import compute


def corrected_calcium(total_calcium_mg_dl: float, albumin_g_dl: float) -> float:
    """Albumin-corrected calcium via the calculation engine (Payne-type)."""
    result = compute(
        "corrected_calcium",
        {"calcium_mg_dl": total_calcium_mg_dl, "albumin_g_dl": albumin_g_dl},
    )
    return float(result["value"])


def enrich_electrolyte_labs(patient: dict) -> dict:
    labs = patient.get("labs") or {}
    if labs.get("corrected_calcium_source") or labs.get("calcium_for_rules") is not None:
        return patient

    patient = dict(patient)
    labs = dict(labs)

    calcium = labs.get("calcium")
    albumin = labs.get("albumin")
    if calcium is not None and albumin is not None and labs.get("corrected_calcium") is None:
        labs["corrected_calcium"] = corrected_calcium(calcium, albumin)
        labs["corrected_calcium_source"] = "payne_formula"

    if labs.get("ionized_calcium") is not None:
        labs["calcium_for_rules"] = labs["ionized_calcium"]
        labs["calcium_unit_note"] = "ionized mmol/L approx — rules use mg/dL thresholds; verify units"
    elif labs.get("corrected_calcium") is not None:
        labs["calcium_for_rules"] = labs["corrected_calcium"]
    elif calcium is not None:
        labs["calcium_for_rules"] = calcium

    patient["labs"] = labs
    return patient
