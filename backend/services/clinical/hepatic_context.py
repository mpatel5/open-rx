"""
Neutral hepatic function utilities for Clinical Intelligence.

Child-Pugh evaluation, hepatic severity estimation, and lab/context normalization.

No finding emission.
"""

from __future__ import annotations

from backend.clinical_config import hepatic_severity_config
from backend.services.knowledge.hepatic_dosing_rules import (
    MISSING_CHILD_PUGH_NOTE,
    MISSING_HEPATIC_LABS_NOTE,
    SKIPPED_HEPATIC_SEVERITIES,
)

__all__ = [
    "MISSING_CHILD_PUGH_NOTE",
    "MISSING_HEPATIC_LABS_NOTE",
    "calculate_child_pugh",
    "child_pugh_severity_from_class",
    "child_pugh_snapshot",
    "estimate_hepatic_severity",
    "resolve_hepatic_severity",
]


def _score_lab_value(value: float, rules: list[dict]) -> int:
    score = 0
    for rule in rules:
        if "min" in rule and value >= rule["min"]:
            score = max(score, int(rule["points"]))
        if "max_exclusive" in rule and value < rule["max_exclusive"]:
            score = max(score, int(rule["points"]))
    return score


def estimate_hepatic_severity(patient: dict) -> tuple[str | None, dict]:
    cfg = hepatic_severity_config()
    labs = patient.get("labs") or {}
    bilirubin, albumin, inr = labs.get("bilirubin"), labs.get("albumin"), labs.get("inr")
    if bilirubin is None and albumin is None and inr is None:
        return None, {}
    score, details = 0, {}
    if bilirubin is not None:
        details["bilirubin_mg_dl"] = bilirubin
        score += _score_lab_value(bilirubin, cfg.get("bilirubin_mg_dl") or [])
    if albumin is not None:
        details["albumin_g_dl"] = albumin
        for rule in cfg.get("albumin_g_dl") or []:
            if albumin < rule.get("max_exclusive", 0):
                score += int(rule["points"])
                break
    if inr is not None:
        details["inr"] = inr
        score += _score_lab_value(inr, cfg.get("inr") or [])
    if score >= cfg.get("severe_min_score", 4):
        return "severe", details
    if score >= cfg.get("moderate_min_score", 2):
        return "moderate", details
    if score >= cfg.get("mild_min_score", 1):
        return "mild", details
    return "none", details


def child_pugh_severity_from_class(child_pugh_class: str | None) -> str | None:
    mapping = {"A": "mild", "B": "moderate", "C": "severe"}
    if not child_pugh_class:
        return None
    return mapping.get(child_pugh_class.upper())


def calculate_child_pugh(patient: dict) -> dict | None:
    from backend.services.dosing.calculators import calculate_child_pugh as _calculate

    return _calculate(patient)


def resolve_hepatic_severity(patient: dict) -> tuple[str | None, dict]:
    """Prefer Child-Pugh class when available; otherwise bilirubin/albumin/INR heuristic."""
    cp = calculate_child_pugh(patient)
    if cp and cp.get("class"):
        details = {
            "child_pugh_score": cp.get("score"),
            "child_pugh_class": cp.get("class"),
            **(cp.get("components") or {}),
        }
        return child_pugh_severity_from_class(cp["class"]), details
    return estimate_hepatic_severity(patient)


def child_pugh_snapshot(patient: dict) -> dict | None:
    cp = calculate_child_pugh(patient)
    if not cp or not cp.get("class"):
        return None
    return {
        "score": cp.get("score"),
        "class": cp.get("class"),
        "components": cp.get("components"),
    }


def hepatic_severity_actionable(severity: str | None) -> bool:
    return severity is not None and severity not in SKIPPED_HEPATIC_SEVERITIES
