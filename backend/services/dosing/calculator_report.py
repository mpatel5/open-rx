"""
OpenRx Module: Calculator Report (Display)

HARDCODED
----------
• CALCULATOR_TITLES, MISSING_INPUT_LABELS, DEFAULT_CALCULATOR_ORDER
• Panel membership (Wells/MELD/Child-Pugh/NIHSS shown as scaffolds only)

DYNAMIC
-------
• Calculator results from engine_defaults.py + calculators.py when inputs exist
"""

from __future__ import annotations

MISSING_INPUT_LABELS = {
    "age": "Age",
    "sex": "Sex",
    "serum creatinine": "Serum creatinine",
    "creatinine": "Serum creatinine",
    "weight": "Weight",
    "total cholesterol": "Total cholesterol",
    "hdl": "HDL cholesterol",
    "systolic bp": "Systolic blood pressure",
    "systolic blood pressure": "Systolic blood pressure",
    "bilirubin": "Total bilirubin",
    "albumin": "Albumin",
    "inr": "INR",
    "sodium": "Serum sodium",
    "ascites_grade": "Ascites grade",
    "encephalopathy_grade": "Encephalopathy grade",
    "clinical_probability_items": "Wells clinical criteria",
    "neurologic_exam_items": "NIHSS neurologic exam items",
}

CALCULATOR_TITLES = {
    "ckd_epi_egfr": "CKD-EPI eGFR",
    "ascvd_ten_year": "ASCVD 10-year risk",
    "cha2ds2_vasc": "CHA₂DS₂-VASc",
    "has_bled": "HAS-BLED",
    "wells_pe": "Wells PE",
    "wells_dvt": "Wells DVT",
    "meld_na": "MELD-Na",
    "child_pugh": "Child-Pugh",
    "nih_stroke_scale": "NIH Stroke Scale",
    "cockcroft_gault_crcl": "Cockcroft-Gault CrCl",
}

DEFAULT_CALCULATOR_ORDER = (
    "ckd_epi_egfr",
    "ascvd_ten_year",
    "cha2ds2_vasc",
    "has_bled",
    "wells_pe",
    "wells_dvt",
    "meld_na",
    "child_pugh",
    "nih_stroke_scale",
    "cockcroft_gault_crcl",
)


def _display_missing(label: str) -> str:
    return MISSING_INPUT_LABELS.get(label.lower(), label.replace("_", " ").title())


def _calculator_has_value(result: dict) -> bool:
    for key in (
        "ten_year_risk_percent",
        "score",
        "egfr_ml_min_1_73m2",
        "crcl_ml_min",
    ):
        if result.get(key) is not None:
            return True
    return False


def _calculator_values(result: dict) -> dict:
    values = {}
    if result.get("ten_year_risk_percent") is not None:
        values["ten_year_risk_percent"] = result["ten_year_risk_percent"]
        if result.get("risk_category"):
            values["risk_category"] = result["risk_category"]
    if result.get("score") is not None:
        values["score"] = result["score"]
        if result.get("risk_category"):
            values["risk_category"] = result["risk_category"]
    if result.get("egfr_ml_min_1_73m2") is not None:
        values["egfr_ml_min_1_73m2"] = result["egfr_ml_min_1_73m2"]
        if result.get("ckd_stage"):
            values["ckd_stage"] = result["ckd_stage"]
    if result.get("crcl_ml_min") is not None:
        values["crcl_ml_min"] = result["crcl_ml_min"]
    if result.get("recommendation"):
        values["recommendation"] = result["recommendation"]
    return values


def format_calculator_result(calc_id: str, result: dict | None) -> dict:
    title = CALCULATOR_TITLES.get(calc_id, calc_id.replace("_", " ").title())

    if result is None:
        return {
            "id": calc_id,
            "title": title,
            "status": "not_applicable",
            "status_display": "Not applicable",
            "message": "Not applicable for this patient context.",
        }

    display_title = result.get("calculator") or title
    if _calculator_has_value(result):
        return {
            "id": calc_id,
            "title": display_title,
            "status": "calculated",
            "status_display": "Calculated",
            "values": _calculator_values(result),
            "reference_url": result.get("reference_url"),
        }

    missing = [_display_missing(item) for item in (result.get("missing_inputs") or [])]
    note = result.get("note") or ""
    if not missing and note.lower().startswith("cannot calculate"):
        missing = [
            part.strip()
            for part in note.split("without:", 1)[-1].split(",")
            if part.strip()
        ]
        missing = [_display_missing(item) for item in missing]

    return {
        "id": calc_id,
        "title": display_title,
        "status": "cannot_calculate",
        "status_display": "Cannot calculate",
        "missing_inputs": missing,
        "message": (
            f"Cannot calculate — missing: {', '.join(missing)}."
            if missing
            else (note or "Required inputs are not available.")
        ),
        "reference_url": result.get("reference_url"),
    }


def format_risk_calculator_panel(risk_calculators: dict | None) -> list[dict]:
    risk_calculators = risk_calculators or {}
    panel = [
        format_calculator_result(calc_id, risk_calculators.get(calc_id))
        for calc_id in DEFAULT_CALCULATOR_ORDER
    ]
    return [item for item in panel if item.get("status") != "not_applicable"]
