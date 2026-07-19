"""Renal formulas: 2021 CKD-EPI eGFR, Cockcroft–Gault CrCl, absolute eGFR."""

from __future__ import annotations

from typing import Any

from backend.services.calculations.engine import (
    FormulaSpec,
    creatinine_mg_dl,
    make_result,
    register,
    require_non_negative,
    require_positive,
    require_sex,
)

# 2021 CKD-EPI creatinine equation (race-free) — Inker et al. / NKF
_CKD_EPI_BASE = 142.0
_CKD_EPI_AGE = 0.9938
_CKD_EPI_HIGH = -1.2
_CKD_EPI = {
    "female": {"kappa": 0.7, "alpha": -0.241, "sex_factor": 1.012},
    "male": {"kappa": 0.9, "alpha": -0.302, "sex_factor": 1.0},
}

_CKD_STAGES = (
    (15, "G5"),
    (30, "G4"),
    (45, "G3b"),
    (60, "G3"),
    (90, "G2"),
    (None, "G1"),
)


def _ckd_stage(egfr: float) -> str:
    for limit, stage in _CKD_STAGES:
        if limit is None or egfr < limit:
            return stage
    return "G1"


def compute_ckd_epi_2021(inputs: dict[str, Any]) -> dict[str, Any]:
    fid = "ckd_epi_2021_egfr"
    scr = creatinine_mg_dl(inputs, formula_id=fid)
    age = require_non_negative(inputs, "age", formula_id=fid)
    sex = require_sex(inputs, formula_id=fid)
    cfg = _CKD_EPI[sex]
    ratio = scr / cfg["kappa"]
    egfr = (
        _CKD_EPI_BASE
        * (min(ratio, 1.0) ** cfg["alpha"])
        * (max(ratio, 1.0) ** _CKD_EPI_HIGH)
        * (_CKD_EPI_AGE ** age)
        * cfg["sex_factor"]
    )
    egfr_r = round(egfr, 1)
    return make_result(
        formula_id=fid,
        name="2021 CKD-EPI eGFR (race-free)",
        value=egfr_r,
        unit="mL/min/1.73 m²",
        inputs_used={"creatinine_mg_dl": scr, "age": age, "sex": sex},
        extras={"ckd_stage": _ckd_stage(egfr_r)},
        notes="Indexed to 1.73 m² BSA. Race coefficient removed (Inker 2021).",
    )


def compute_cockcroft_gault(inputs: dict[str, Any]) -> dict[str, Any]:
    fid = "cockcroft_gault_crcl"
    scr = creatinine_mg_dl(inputs, formula_id=fid)
    age = require_non_negative(inputs, "age", formula_id=fid)
    weight_kg = require_positive(inputs, "weight_kg", formula_id=fid)
    sex = require_sex(inputs, formula_id=fid)
    sex_factor = 0.85 if sex == "female" else 1.0
    crcl = ((140.0 - age) * weight_kg * sex_factor) / (72.0 * scr)
    return make_result(
        formula_id=fid,
        name="Cockcroft–Gault creatinine clearance",
        value=round(crcl, 1),
        unit="mL/min",
        inputs_used={
            "creatinine_mg_dl": scr,
            "age": age,
            "weight_kg": weight_kg,
            "sex": sex,
        },
        notes="Uses actual body weight as provided; ideal/adjusted body weight not applied.",
    )


def compute_absolute_egfr(inputs: dict[str, Any]) -> dict[str, Any]:
    """Convert BSA-indexed eGFR to absolute (non-normalized) eGFR."""
    fid = "absolute_egfr"
    egfr = require_positive(inputs, "egfr_indexed", formula_id=fid)
    bsa = require_positive(inputs, "bsa_m2", formula_id=fid)
    absolute = egfr * (bsa / 1.73)
    return make_result(
        formula_id=fid,
        name="Absolute eGFR (BSA-adjusted)",
        value=round(absolute, 1),
        unit="mL/min",
        inputs_used={"egfr_indexed": egfr, "bsa_m2": bsa},
        notes="absolute_eGFR = indexed_eGFR × (BSA / 1.73). Used when dosing needs non–BSA-normalized GFR.",
    )


register(
    FormulaSpec(
        formula_id="ckd_epi_2021_egfr",
        name="2021 CKD-EPI eGFR (race-free)",
        unit="mL/min/1.73 m²",
        required=("creatinine_mg_dl", "age", "sex"),
        optional=("creatinine_umol_l", "creatinine"),
        compute=compute_ckd_epi_2021,
        description="Race-free 2021 CKD-EPI creatinine equation (Inker / NKF).",
    )
)
register(
    FormulaSpec(
        formula_id="cockcroft_gault_crcl",
        name="Cockcroft–Gault CrCl",
        unit="mL/min",
        required=("creatinine_mg_dl", "age", "weight_kg", "sex"),
        optional=("creatinine_umol_l", "creatinine"),
        compute=compute_cockcroft_gault,
        description="Cockcroft–Gault creatinine clearance (Nephron 1976).",
    )
)
register(
    FormulaSpec(
        formula_id="absolute_egfr",
        name="Absolute eGFR",
        unit="mL/min",
        required=("egfr_indexed", "bsa_m2"),
        compute=compute_absolute_egfr,
        description="Indexed eGFR de-normalized by patient BSA.",
    )
)
