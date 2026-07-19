"""Hematology: absolute neutrophil count (ANC)."""

from __future__ import annotations

from typing import Any

from backend.services.calculations.engine import (
    FormulaSpec,
    CalculationError,
    make_result,
    optional_number,
    register,
    require_positive,
)


def compute_anc(inputs: dict[str, Any]) -> dict[str, Any]:
    """
    ANC = WBC × (neutrophil% + band%) / 100.

    ``wbc`` is expected in ×10³/µL (same as ×10⁹/L numerically).
    Result reported as cells/µL.
    """
    fid = "anc"
    wbc = require_positive(inputs, "wbc_10e3_per_ul", formula_id=fid)

    segs = optional_number(inputs, "neutrophil_percent", formula_id=fid)
    bands = optional_number(inputs, "band_percent", formula_id=fid)
    neut_frac = optional_number(inputs, "neutrophil_fraction", formula_id=fid)

    if neut_frac is not None:
        if neut_frac > 1.0:
            raise CalculationError(
                "neutrophil_fraction must be ≤ 1.0 (use neutrophil_percent for 0–100)",
                formula_id=fid,
                invalid=["neutrophil_fraction"],
            )
        fraction = neut_frac
        used = {"wbc_10e3_per_ul": wbc, "neutrophil_fraction": neut_frac}
        notes = "ANC = WBC (×10³/µL) × neutrophil_fraction × 1000 → cells/µL."
    else:
        if segs is None:
            raise CalculationError(
                "Missing required input: neutrophil_percent (or neutrophil_fraction)",
                formula_id=fid,
                missing=["neutrophil_percent"],
            )
        band_val = 0.0 if bands is None else bands
        if segs + band_val > 100.0:
            raise CalculationError(
                "neutrophil_percent + band_percent must be ≤ 100",
                formula_id=fid,
                invalid=["neutrophil_percent", "band_percent"],
            )
        fraction = (segs + band_val) / 100.0
        used = {
            "wbc_10e3_per_ul": wbc,
            "neutrophil_percent": segs,
            "band_percent": band_val,
        }
        notes = "ANC = WBC × (%neutrophils + %bands) / 100 × 1000 → cells/µL (CTCAE/CTEP)."

    anc_cells = wbc * fraction * 1000.0
    return make_result(
        formula_id=fid,
        name="Absolute neutrophil count",
        value=round(anc_cells, 0),
        unit="cells/µL",
        inputs_used=used,
        extras={"anc_10e3_per_ul": round(wbc * fraction, 2)},
        notes=notes,
    )


register(
    FormulaSpec(
        formula_id="anc",
        name="Absolute neutrophil count",
        unit="cells/µL",
        required=("wbc_10e3_per_ul",),
        optional=("neutrophil_percent", "band_percent", "neutrophil_fraction"),
        compute=compute_anc,
        description="ANC from WBC and neutrophil/band percentages (NCI CTEP/CTCAE).",
    )
)
