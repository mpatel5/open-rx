"""Calculation engine — registry, validation, and result envelope.

Public entry point: ``compute(name, inputs)``.
Deterministic pure math only; no LLM involvement.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from backend.services.calculations.sources import citations_for

InputSpec = dict[str, Any]
ComputeFn = Callable[[dict[str, Any]], dict[str, Any]]


class CalculationError(ValueError):
    """Raised when required inputs are missing or mathematically invalid."""

    def __init__(
        self,
        message: str,
        *,
        formula_id: str,
        missing: list[str] | None = None,
        invalid: list[str] | None = None,
    ) -> None:
        super().__init__(message)
        self.formula_id = formula_id
        self.missing = list(missing or [])
        self.invalid = list(invalid or [])

    def as_dict(self) -> dict[str, Any]:
        return {
            "error": str(self),
            "formula_id": self.formula_id,
            "missing": self.missing,
            "invalid": self.invalid,
        }


@dataclass(frozen=True)
class FormulaSpec:
    formula_id: str
    name: str
    unit: str | None
    required: tuple[str, ...]
    compute: ComputeFn = field(repr=False)
    optional: tuple[str, ...] = ()
    description: str = ""


_REGISTRY: dict[str, FormulaSpec] = {}


def register(spec: FormulaSpec) -> FormulaSpec:
    if spec.formula_id in _REGISTRY:
        raise ValueError(f"Duplicate formula_id: {spec.formula_id}")
    _REGISTRY[spec.formula_id] = spec
    return spec


def list_formulas() -> list[dict[str, Any]]:
    return [
        {
            "formula_id": s.formula_id,
            "name": s.name,
            "unit": s.unit,
            "required": list(s.required),
            "optional": list(s.optional),
            "description": s.description,
            "citations": citations_for(s.formula_id),
        }
        for s in sorted(_REGISTRY.values(), key=lambda x: x.formula_id)
    ]


def get_formula(formula_id: str) -> FormulaSpec | None:
    return _REGISTRY.get(formula_id)


def _require_number(inputs: dict[str, Any], key: str, *, formula_id: str, allow_zero: bool = False) -> float:
    if key not in inputs or inputs[key] is None:
        raise CalculationError(
            f"Missing required input: {key}",
            formula_id=formula_id,
            missing=[key],
        )
    try:
        value = float(inputs[key])
    except (TypeError, ValueError) as exc:
        raise CalculationError(
            f"Invalid numeric input: {key}",
            formula_id=formula_id,
            invalid=[key],
        ) from exc
    if value != value:  # NaN
        raise CalculationError(
            f"Invalid numeric input: {key}",
            formula_id=formula_id,
            invalid=[key],
        )
    if not allow_zero and value == 0:
        raise CalculationError(
            f"Input {key} must be non-zero",
            formula_id=formula_id,
            invalid=[key],
        )
    if value < 0 and key not in {"ascites_grade", "encephalopathy_grade"}:
        # Negative labs/demographics are invalid for clinical formulas here.
        raise CalculationError(
            f"Input {key} must be non-negative",
            formula_id=formula_id,
            invalid=[key],
        )
    return value


def require_positive(inputs: dict[str, Any], key: str, *, formula_id: str) -> float:
    value = _require_number(inputs, key, formula_id=formula_id, allow_zero=False)
    if value <= 0:
        raise CalculationError(
            f"Input {key} must be > 0",
            formula_id=formula_id,
            invalid=[key],
        )
    return value


def require_non_negative(inputs: dict[str, Any], key: str, *, formula_id: str) -> float:
    return _require_number(inputs, key, formula_id=formula_id, allow_zero=True)


def optional_number(inputs: dict[str, Any], key: str, *, formula_id: str) -> float | None:
    if key not in inputs or inputs[key] is None:
        return None
    return _require_number(inputs, key, formula_id=formula_id, allow_zero=True)


def require_sex(inputs: dict[str, Any], *, formula_id: str) -> str:
    raw = inputs.get("sex")
    if raw is None or str(raw).strip() == "":
        raise CalculationError(
            "Missing required input: sex",
            formula_id=formula_id,
            missing=["sex"],
        )
    sex = str(raw).strip().lower()
    if sex in {"m", "male", "man"}:
        return "male"
    if sex in {"f", "female", "woman"}:
        return "female"
    raise CalculationError(
        "Invalid sex (expected male/female)",
        formula_id=formula_id,
        invalid=["sex"],
    )


def creatinine_mg_dl(inputs: dict[str, Any], *, formula_id: str) -> float:
    """Accept creatinine_mg_dl or creatinine_umol_l (÷ 88.4)."""
    if inputs.get("creatinine_mg_dl") is not None:
        return require_positive(inputs, "creatinine_mg_dl", formula_id=formula_id)
    if inputs.get("creatinine_umol_l") is not None:
        umol = require_positive(inputs, "creatinine_umol_l", formula_id=formula_id)
        return umol / 88.4
    if inputs.get("creatinine") is not None:
        return require_positive(inputs, "creatinine", formula_id=formula_id)
    raise CalculationError(
        "Missing required input: creatinine_mg_dl (or creatinine_umol_l)",
        formula_id=formula_id,
        missing=["creatinine_mg_dl"],
    )


def make_result(
    *,
    formula_id: str,
    name: str,
    value: Any,
    unit: str | None,
    inputs_used: dict[str, Any],
    notes: str | None = None,
    extras: dict[str, Any] | None = None,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "name": name,
        "value": value,
        "unit": unit,
        "inputs_used": inputs_used,
        "formula_id": formula_id,
        "citations": citations_for(formula_id),
        "ok": True,
    }
    if notes:
        result["notes"] = notes
    if extras:
        result["extras"] = extras
    return result


def compute(name: str, inputs: dict[str, Any] | None = None) -> dict[str, Any]:
    """
    Run a registered clinical formula.

    Raises CalculationError on missing/invalid inputs.
    """
    # Ensure formula modules are loaded (registers on import).
    from backend.services.calculations import formulas as _formulas  # noqa: F401

    spec = _REGISTRY.get(name)
    if spec is None:
        raise CalculationError(
            f"Unknown formula: {name}",
            formula_id=name,
            invalid=["name"],
        )
    payload = dict(inputs or {})
    missing = [key for key in spec.required if payload.get(key) is None]
    # Creatinine formulas accept alternate unit keys.
    if name in {"ckd_epi_2021_egfr", "cockcroft_gault_crcl", "meld"} and "creatinine_mg_dl" in missing:
        if payload.get("creatinine") is not None or payload.get("creatinine_umol_l") is not None:
            missing = [k for k in missing if k != "creatinine_mg_dl"]
    if missing:
        raise CalculationError(
            f"Missing required inputs: {', '.join(missing)}",
            formula_id=name,
            missing=missing,
        )
    return spec.compute(payload)


def try_compute(name: str, inputs: dict[str, Any] | None = None) -> dict[str, Any]:
    """Like compute(), but returns ``{ok: False, ...}`` instead of raising."""
    try:
        return compute(name, inputs)
    except CalculationError as exc:
        return {
            "name": name,
            "value": None,
            "unit": None,
            "inputs_used": dict(inputs or {}),
            "formula_id": exc.formula_id,
            "citations": citations_for(exc.formula_id),
            "ok": False,
            "notes": str(exc),
            "error": exc.as_dict(),
        }
