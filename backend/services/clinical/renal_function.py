"""
Neutral renal function utilities for Clinical Intelligence.

CKD-EPI eGFR, Cockcroft-Gault CrCl, renal-band matching, dialysis-state
matching, cross-metric fallback, and missing-lab detection.

No finding emission.
"""

from __future__ import annotations

from backend.services.knowledge.renal_dosing_rules import MISSING_RENAL_LABS_NOTE

__all__ = [
    "MISSING_RENAL_LABS_NOTE",
    "enrich_patient_renal_labs",
    "has_renal_labs",
    "pick_renal_band",
    "renal_values",
    "resolve_renal_metric",
]


def enrich_patient_renal_labs(patient: dict) -> dict:
    from backend.services.dosing.calculators import enrich_patient_renal_labs as _enrich

    return _enrich(patient)


def renal_values(patient: dict) -> dict:
    labs = patient.get("labs") or {}
    return {
        "egfr": labs.get("egfr"),
        "crcl": labs.get("crcl"),
        "egfr_source": labs.get("egfr_source"),
        "creatinine_mg_dl": labs.get("creatinine"),
    }


def has_renal_labs(patient: dict | None) -> bool:
    patient = patient or {}
    renal = renal_values(patient)
    return (
        renal.get("egfr") is not None
        or renal.get("crcl") is not None
        or bool(patient.get("on_dialysis"))
    )


def pick_renal_band(bands: list[dict], value: float) -> dict:
    for band in bands:
        min_val = band.get("min")
        max_val = band.get("max")
        if min_val is not None and value < min_val:
            continue
        if max_val is not None and value > max_val:
            continue
        return band
    return bands[-1]


def resolve_renal_metric(
    renal: dict,
    *,
    preferred_metric: str = "egfr",
) -> tuple[float | None, str]:
    """Resolve renal metric with cross-metric fallback (eGFR ↔ CrCl)."""
    metric = preferred_metric
    metric_value = renal["egfr"] if metric == "egfr" else renal["crcl"]
    if metric_value is None:
        fallback = renal["crcl"] if metric == "egfr" else renal["egfr"]
        if fallback is None:
            return None, metric
        metric_value = fallback
        metric = "crcl" if metric == "egfr" else "egfr"
    return metric_value, metric
