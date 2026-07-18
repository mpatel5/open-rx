"""Electrolyte formulas: anion gap, corrected Na, osmolality, corrected calcium."""

from __future__ import annotations

from typing import Any

from backend.services.calculations.engine import (
    FormulaSpec,
    make_result,
    optional_number,
    register,
    require_non_negative,
    require_positive,
)

# Payne-type albumin correction (factor 0.8, normal albumin 4.0 g/dL)
_PAYNE_NORMAL_ALBUMIN = 4.0
_PAYNE_FACTOR = 0.8

# Katz correction for hyperglycemia: +1.6 mEq/L Na per 100 mg/dL glucose above 100
_NA_CORRECTION_PER_100 = 1.6
_GLUCOSE_BASELINE = 100.0


def compute_anion_gap(inputs: dict[str, Any]) -> dict[str, Any]:
    fid = "anion_gap"
    sodium = require_non_negative(inputs, "sodium_meq_l", formula_id=fid)
    chloride = require_non_negative(inputs, "chloride_meq_l", formula_id=fid)
    bicarb = require_non_negative(inputs, "bicarbonate_meq_l", formula_id=fid)
    potassium = optional_number(inputs, "potassium_meq_l", formula_id=fid)

    if potassium is not None:
        gap = (sodium + potassium) - (chloride + bicarb)
        used = {
            "sodium_meq_l": sodium,
            "potassium_meq_l": potassium,
            "chloride_meq_l": chloride,
            "bicarbonate_meq_l": bicarb,
        }
        notes = "Anion gap = (Na + K) − (Cl + HCO₃)."
    else:
        gap = sodium - (chloride + bicarb)
        used = {
            "sodium_meq_l": sodium,
            "chloride_meq_l": chloride,
            "bicarbonate_meq_l": bicarb,
        }
        notes = "Anion gap = Na − (Cl + HCO₃) (without potassium)."

    return make_result(
        formula_id=fid,
        name="Anion gap",
        value=round(gap, 1),
        unit="mEq/L",
        inputs_used=used,
        notes=notes,
    )


def compute_corrected_sodium(inputs: dict[str, Any]) -> dict[str, Any]:
    """Correct measured sodium for hyperglycemia (Katz / common clinical form)."""
    fid = "corrected_sodium"
    sodium = require_non_negative(inputs, "sodium_meq_l", formula_id=fid)
    glucose = require_positive(inputs, "glucose_mg_dl", formula_id=fid)
    correction = _NA_CORRECTION_PER_100 * ((glucose - _GLUCOSE_BASELINE) / 100.0)
    corrected = sodium + correction
    return make_result(
        formula_id=fid,
        name="Corrected sodium (hyperglycemia)",
        value=round(corrected, 1),
        unit="mEq/L",
        inputs_used={"sodium_meq_l": sodium, "glucose_mg_dl": glucose},
        notes=(
            "Corrected Na = measured Na + 1.6 × ((glucose − 100) / 100) "
            "(Katz-style factor commonly cited for hyperglycemia)."
        ),
    )


def compute_serum_osmolality(inputs: dict[str, Any]) -> dict[str, Any]:
    fid = "serum_osmolality"
    sodium = require_non_negative(inputs, "sodium_meq_l", formula_id=fid)
    glucose = require_non_negative(inputs, "glucose_mg_dl", formula_id=fid)
    bun = require_non_negative(inputs, "bun_mg_dl", formula_id=fid)
    ethanol = optional_number(inputs, "ethanol_mg_dl", formula_id=fid)

    osm = 2.0 * sodium + (glucose / 18.0) + (bun / 2.8)
    used = {
        "sodium_meq_l": sodium,
        "glucose_mg_dl": glucose,
        "bun_mg_dl": bun,
    }
    notes = "Calculated osm = 2×Na + glucose/18 + BUN/2.8 (US conventional units)."
    if ethanol is not None:
        osm += ethanol / 4.6
        used["ethanol_mg_dl"] = ethanol
        notes += " Includes ethanol/4.6 when provided."

    return make_result(
        formula_id=fid,
        name="Calculated serum osmolality",
        value=round(osm, 1),
        unit="mOsm/kg",
        inputs_used=used,
        notes=notes,
    )


def compute_corrected_calcium(inputs: dict[str, Any]) -> dict[str, Any]:
    fid = "corrected_calcium"
    calcium = require_non_negative(inputs, "calcium_mg_dl", formula_id=fid)
    albumin = require_non_negative(inputs, "albumin_g_dl", formula_id=fid)
    corrected = calcium + _PAYNE_FACTOR * (_PAYNE_NORMAL_ALBUMIN - albumin)
    return make_result(
        formula_id=fid,
        name="Albumin-corrected calcium",
        value=round(corrected, 2),
        unit="mg/dL",
        inputs_used={"calcium_mg_dl": calcium, "albumin_g_dl": albumin},
        notes=(
            f"Corrected Ca = total Ca + {_PAYNE_FACTOR} × "
            f"({_PAYNE_NORMAL_ALBUMIN} − albumin) (Payne-type correction)."
        ),
    )


register(
    FormulaSpec(
        formula_id="anion_gap",
        name="Anion gap",
        unit="mEq/L",
        required=("sodium_meq_l", "chloride_meq_l", "bicarbonate_meq_l"),
        optional=("potassium_meq_l",),
        compute=compute_anion_gap,
    )
)
register(
    FormulaSpec(
        formula_id="corrected_sodium",
        name="Corrected sodium (hyperglycemia)",
        unit="mEq/L",
        required=("sodium_meq_l", "glucose_mg_dl"),
        compute=compute_corrected_sodium,
    )
)
register(
    FormulaSpec(
        formula_id="serum_osmolality",
        name="Calculated serum osmolality",
        unit="mOsm/kg",
        required=("sodium_meq_l", "glucose_mg_dl", "bun_mg_dl"),
        optional=("ethanol_mg_dl",),
        compute=compute_serum_osmolality,
    )
)
register(
    FormulaSpec(
        formula_id="corrected_calcium",
        name="Albumin-corrected calcium",
        unit="mg/dL",
        required=("calcium_mg_dl", "albumin_g_dl"),
        compute=compute_corrected_calcium,
    )
)
