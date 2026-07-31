"""Calculate patient-derived values from specifications."""

from __future__ import annotations

from typing import Any

from backend.services.dosing.calculators import (
    calculate_ascvd_risk,
    enrich_patient_renal_labs,
    run_risk_calculators,
)


def calculate_patient_values(
    *,
    patient: dict[str, Any],
    medications: list[dict[str, Any]],
    patient_for_calculators: dict[str, Any] | None = None,
    ascvd_result: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """
    Pure calculation stage.

    Uses calculator specifications already present on the patient envelope.
    Does not query the Knowledge Layer at runtime.
    """
    calculators_patient = patient_for_calculators or enrich_patient_renal_labs(dict(patient))
    ascvd = ascvd_result or calculate_ascvd_risk(calculators_patient, medications)
    risk_calculators = run_risk_calculators(
        calculators_patient,
        medications,
        ascvd_result=ascvd,
    )
    calculated = {
        "ascvd": ascvd,
        "risk_calculators": risk_calculators,
        "renal_labs": {
            key: calculators_patient.get("labs", {}).get(key)
            for key in ("egfr", "creatinine", "bun")
        },
    }
    return calculators_patient, ascvd, calculated
