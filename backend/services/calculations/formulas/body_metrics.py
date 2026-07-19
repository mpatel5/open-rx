"""Body metrics: Mosteller BSA and CDC BMI."""

from __future__ import annotations

import math
from typing import Any

from backend.services.calculations.engine import (
    FormulaSpec,
    make_result,
    register,
    require_positive,
)


def compute_bsa_mosteller(inputs: dict[str, Any]) -> dict[str, Any]:
    fid = "bsa_mosteller"
    height_cm = require_positive(inputs, "height_cm", formula_id=fid)
    weight_kg = require_positive(inputs, "weight_kg", formula_id=fid)
    bsa = math.sqrt((height_cm * weight_kg) / 3600.0)
    return make_result(
        formula_id=fid,
        name="Body surface area (Mosteller)",
        value=round(bsa, 2),
        unit="m²",
        inputs_used={"height_cm": height_cm, "weight_kg": weight_kg},
        notes="BSA = √((height_cm × weight_kg) / 3600).",
    )


def compute_bmi(inputs: dict[str, Any]) -> dict[str, Any]:
    fid = "bmi"
    weight_kg = require_positive(inputs, "weight_kg", formula_id=fid)
    height_cm = require_positive(inputs, "height_cm", formula_id=fid)
    height_m = height_cm / 100.0
    bmi = weight_kg / (height_m * height_m)
    return make_result(
        formula_id=fid,
        name="Body mass index",
        value=round(bmi, 1),
        unit="kg/m²",
        inputs_used={"weight_kg": weight_kg, "height_cm": height_cm},
        notes="BMI = weight_kg / (height_m)² (CDC adult calculator).",
    )


register(
    FormulaSpec(
        formula_id="bsa_mosteller",
        name="BSA (Mosteller)",
        unit="m²",
        required=("height_cm", "weight_kg"),
        compute=compute_bsa_mosteller,
        description="Mosteller body surface area (N Engl J Med 1987).",
    )
)
register(
    FormulaSpec(
        formula_id="bmi",
        name="BMI",
        unit="kg/m²",
        required=("weight_kg", "height_cm"),
        compute=compute_bmi,
        description="CDC adult body mass index.",
    )
)
