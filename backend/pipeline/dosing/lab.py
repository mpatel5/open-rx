"""Lab enrichment helpers for dose adjustment reports."""

NORMAL_ALBUMIN_G_DL = 4.0


def corrected_calcium(total_calcium_mg_dl: float, albumin_g_dl: float) -> float:
    """Payne formula: corrected Ca = measured Ca + 0.8 × (4.0 − albumin)."""
    return round(total_calcium_mg_dl + 0.8 * (NORMAL_ALBUMIN_G_DL - albumin_g_dl), 2)


def enrich_electrolyte_labs(patient: dict) -> dict:
    patient = dict(patient)
    labs = dict(patient.get("labs") or {})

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
