"""Hepatic scores: Child–Pugh, MELD(-Na), R ratio (DILI)."""

from __future__ import annotations

import math
from typing import Any

from backend.services.calculations.engine import (
    FormulaSpec,
    CalculationError,
    creatinine_mg_dl,
    make_result,
    register,
    require_non_negative,
    require_positive,
)


def _bilirubin_points(bilirubin: float) -> int:
    if bilirubin < 2.0:
        return 1
    if bilirubin <= 3.0:
        return 2
    return 3


def _albumin_points(albumin: float) -> int:
    if albumin > 3.5:
        return 1
    if albumin >= 2.8:
        return 2
    return 3


def _inr_points(inr: float) -> int:
    if inr < 1.7:
        return 1
    if inr <= 2.3:
        return 2
    return 3


def _ascites_points(grade: str) -> int:
    ascites = (grade or "").strip().lower()
    if ascites in {"none", "absent", "0"}:
        return 1
    if ascites in {"mild", "slight", "1", "controlled"}:
        return 2
    if ascites in {"moderate", "severe", "2", "3", "refractory", "tense"}:
        return 3
    raise CalculationError(
        "Invalid ascites_grade (use none/mild/moderate|severe)",
        formula_id="child_pugh",
        invalid=["ascites_grade"],
    )


def _encephalopathy_points(grade: str) -> int:
    enceph = (grade or "").strip().lower()
    if enceph in {"none", "absent", "0"}:
        return 1
    if enceph in {"grade 1", "grade 2", "1", "2", "mild", "moderate"}:
        return 2
    if enceph in {"grade 3", "grade 4", "3", "4", "severe"}:
        return 3
    raise CalculationError(
        "Invalid encephalopathy_grade (use none/grade 1–2/grade 3–4)",
        formula_id="child_pugh",
        invalid=["encephalopathy_grade"],
    )


def child_pugh_class_from_score(score: int) -> str:
    if score <= 6:
        return "A"
    if score <= 9:
        return "B"
    return "C"


def compute_child_pugh(inputs: dict[str, Any]) -> dict[str, Any]:
    fid = "child_pugh"
    bilirubin = require_non_negative(inputs, "bilirubin_mg_dl", formula_id=fid)
    albumin = require_non_negative(inputs, "albumin_g_dl", formula_id=fid)
    inr = require_positive(inputs, "inr", formula_id=fid)
    ascites_grade = inputs.get("ascites_grade")
    encephalopathy_grade = inputs.get("encephalopathy_grade")
    if ascites_grade is None or str(ascites_grade).strip() == "":
        raise CalculationError(
            "Missing required input: ascites_grade",
            formula_id=fid,
            missing=["ascites_grade"],
        )
    if encephalopathy_grade is None or str(encephalopathy_grade).strip() == "":
        raise CalculationError(
            "Missing required input: encephalopathy_grade",
            formula_id=fid,
            missing=["encephalopathy_grade"],
        )

    components = {
        "bilirubin": _bilirubin_points(bilirubin),
        "albumin": _albumin_points(albumin),
        "inr": _inr_points(inr),
        "ascites": _ascites_points(str(ascites_grade)),
        "encephalopathy": _encephalopathy_points(str(encephalopathy_grade)),
    }
    score = sum(components.values())
    child_class = child_pugh_class_from_score(score)
    return make_result(
        formula_id=fid,
        name="Child–Pugh score",
        value=score,
        unit="points",
        inputs_used={
            "bilirubin_mg_dl": bilirubin,
            "albumin_g_dl": albumin,
            "inr": inr,
            "ascites_grade": ascites_grade,
            "encephalopathy_grade": encephalopathy_grade,
        },
        extras={"class": child_class, "components": components},
        notes="Class A: 5–6; B: 7–9; C: 10–15 (Pugh 1973 / StatPearls).",
    )


def _meld_lab_floor(value: float) -> float:
    return max(value, 1.0)


def compute_meld(inputs: dict[str, Any]) -> dict[str, Any]:
    """
    OPTN MELD and optional MELD-Na.

    Classic MELD:
      10 × (0.957×ln(Cr) + 0.378×ln(Bili) + 1.120×ln(INR) + 0.643)
    Creatinine capped at 4.0; dialysis → creatinine = 4.0.
    Labs floored at 1.0 before ln.
    """
    fid = "meld"
    bilirubin = require_positive(inputs, "bilirubin_mg_dl", formula_id=fid)
    inr = require_positive(inputs, "inr", formula_id=fid)
    creatinine = creatinine_mg_dl(inputs, formula_id=fid)
    dialysis = bool(inputs.get("dialysis") or inputs.get("on_dialysis"))

    if dialysis:
        creatinine = 4.0
    creatinine = min(creatinine, 4.0)

    bili_f = _meld_lab_floor(bilirubin)
    inr_f = _meld_lab_floor(inr)
    cr_f = _meld_lab_floor(creatinine)

    meld_raw = 10.0 * (
        0.957 * math.log(cr_f)
        + 0.378 * math.log(bili_f)
        + 1.120 * math.log(inr_f)
        + 0.643
    )
    meld = int(round(meld_raw))
    meld = max(6, min(meld, 40))

    extras: dict[str, Any] = {
        "meld": meld,
        "meld_raw": round(meld_raw, 2),
        "dialysis": dialysis,
    }
    used: dict[str, Any] = {
        "bilirubin_mg_dl": bilirubin,
        "inr": inr,
        "creatinine_mg_dl": creatinine if not dialysis else 4.0,
        "dialysis": dialysis,
    }

    sodium = inputs.get("sodium_meq_l")
    value: Any = meld
    notes = "OPTN MELD (classic). Labs floored at 1.0; creatinine capped at 4.0; score bounded 6–40."

    if sodium is not None:
        na = require_non_negative(inputs, "sodium_meq_l", formula_id=fid)
        na_bound = min(137.0, max(125.0, na))
        used["sodium_meq_l"] = na
        extras["sodium_bounded"] = na_bound
        if meld > 11:
            meld_na = meld + 1.32 * (137.0 - na_bound) - 0.033 * meld * (137.0 - na_bound)
            meld_na_i = int(round(meld_na))
            meld_na_i = max(6, min(meld_na_i, 40))
        else:
            meld_na_i = meld
        extras["meld_na"] = meld_na_i
        value = meld_na_i
        notes = (
            "OPTN MELD-Na when sodium provided. "
            "MELD-Na adjustment applied when MELD > 11; Na bounded 125–137."
        )

    return make_result(
        formula_id=fid,
        name="MELD score",
        value=value,
        unit="points",
        inputs_used=used,
        extras=extras,
        notes=notes,
    )


def compute_r_ratio(inputs: dict[str, Any]) -> dict[str, Any]:
    """
    DILI R ratio = (ALT / ULN_ALT) / (ALP / ULN_ALP).

    Pattern from definition:
      R ≥ 5 hepatocellular; R ≤ 2 cholestatic; otherwise mixed.
    """
    fid = "r_ratio"
    alt = require_positive(inputs, "alt_u_l", formula_id=fid)
    alp = require_positive(inputs, "alp_u_l", formula_id=fid)
    alt_uln = require_positive(inputs, "alt_uln_u_l", formula_id=fid)
    alp_uln = require_positive(inputs, "alp_uln_u_l", formula_id=fid)

    alt_ratio = alt / alt_uln
    alp_ratio = alp / alp_uln
    r = alt_ratio / alp_ratio

    if r >= 5.0:
        pattern = "hepatocellular"
    elif r <= 2.0:
        pattern = "cholestatic"
    else:
        pattern = "mixed"

    return make_result(
        formula_id=fid,
        name="R ratio (DILI)",
        value=round(r, 2),
        unit="ratio",
        inputs_used={
            "alt_u_l": alt,
            "alp_u_l": alp,
            "alt_uln_u_l": alt_uln,
            "alp_uln_u_l": alp_uln,
        },
        extras={
            "alt_uln_ratio": round(alt_ratio, 2),
            "alp_uln_ratio": round(alp_ratio, 2),
            "pattern": pattern,
        },
        notes="R = (ALT/ULN) ÷ (ALP/ULN). Pattern: ≥5 hepatocellular, ≤2 cholestatic, else mixed.",
    )


register(
    FormulaSpec(
        formula_id="child_pugh",
        name="Child–Pugh score",
        unit="points",
        required=("bilirubin_mg_dl", "albumin_g_dl", "inr", "ascites_grade", "encephalopathy_grade"),
        compute=compute_child_pugh,
    )
)
register(
    FormulaSpec(
        formula_id="meld",
        name="MELD / MELD-Na",
        unit="points",
        required=("bilirubin_mg_dl", "inr", "creatinine_mg_dl"),
        optional=("sodium_meq_l", "dialysis", "creatinine_umol_l", "creatinine"),
        compute=compute_meld,
    )
)
register(
    FormulaSpec(
        formula_id="r_ratio",
        name="R ratio (DILI)",
        unit="ratio",
        required=("alt_u_l", "alp_u_l", "alt_uln_u_l", "alp_uln_u_l"),
        compute=compute_r_ratio,
    )
)
