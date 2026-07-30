"""Hepatic dose cards formatted like renal dosing (current dose, Child-Pugh, recommendation)."""

from __future__ import annotations

import re

from backend.services.normalization.sig_parser import get_med_sig
from backend.services.reports.hepatic_dosing import _hepatic_adjustments, child_pugh_snapshot

_LABEL_BOILERPLATE = re.compile(
    r"\b(DOSAGE|ADMINISTRATION|PRECAUTIONS|WARNINGS|CONTRAINDICATIONS|"
    r"Because of the extensive|Prophylactic treatment|Recommended initial)\b",
    re.I,
)

_DRUG_HEPATIC_GUIDANCE = {
    "simvastatin": {
        "recommended": "Avoid or use lowest effective dose in Child-Pugh B cirrhosis",
        "monitor": "Monitor for myopathy and liver function",
    },
    "atorvastatin": {
        "recommended": "Use lowest effective dose; avoid in decompensated cirrhosis",
        "monitor": "Monitor LFTs and muscle symptoms",
    },
    "spironolactone": {
        "recommended": "Use cautiously; initiate low dose and titrate slowly in cirrhosis",
        "monitor": "Monitor potassium and renal function",
    },
    "zolpidem": {
        "recommended": "Reduce dose to 5 mg at bedtime in hepatic impairment",
        "monitor": "Monitor for sedation and falls",
    },
    "glipizide": {
        "recommended": "Use cautiously; prefer lower dose and avoid in severe hepatic disease",
        "monitor": "Monitor glucose and for hypoglycemia",
    },
    "allopurinol": {
        "recommended": "Reduce dose based on hepatic and renal function",
        "monitor": "Monitor liver and kidney function tests",
    },
}


def _normalize(value: str | None) -> str:
    return (value or "").strip().lower()


def _sanitize_label_text(text: str | None) -> str:
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if not cleaned or len(cleaned) > 140 or _LABEL_BOILERPLATE.search(cleaned):
        return ""
    if cleaned.endswith(".") is False and len(cleaned) > 80:
        return ""
    return cleaned


def _current_dose_display(med: dict, adjustment: dict) -> str | None:
    sig = adjustment.get("sig") or get_med_sig(med)
    if sig.get("sig_text"):
        return sig["sig_text"]
    if sig.get("drug_line"):
        return sig["drug_line"]
    return med.get("raw_name") or med.get("generic_name")


def _drug_guidance(med_key: str) -> dict:
    for key, guidance in _DRUG_HEPATIC_GUIDANCE.items():
        if key in med_key:
            return guidance
    return {}


def _hepatic_recommendation(adjustment: dict, child_pugh: dict | None) -> str:
    med_key = _normalize(adjustment.get("medication") or adjustment.get("matched_ingredient"))
    guidance = _drug_guidance(med_key)
    if guidance.get("recommended"):
        return guidance["recommended"]

    action = (adjustment.get("action") or "").lower()
    how = _sanitize_label_text(
        adjustment.get("how_to_adjust") or adjustment.get("recommendation") or "",
    )
    cp_class = adjustment.get("child_pugh_class") or (child_pugh or {}).get("class") or ""

    if action in {"avoid", "contraindicated", "do_not_use"}:
        return "Avoid use in significant hepatic impairment"
    if how:
        return how
    if action in {"reduce_dose", "limit_dose"}:
        return "Reduce dose and monitor closely"
    if cp_class in {"B", "C"}:
        return "Use cautiously with dose reduction and close monitoring"
    return "Review dose in hepatic impairment"


def _hepatic_reason(adjustment: dict, child_pugh: dict | None) -> str:
    cp_class = adjustment.get("child_pugh_class") or (child_pugh or {}).get("class")
    if cp_class:
        return f"Child-Pugh class {cp_class} — reduced hepatic metabolism and clearance"
    return adjustment.get("hepatic_severity") or "Hepatic impairment affects drug handling"


def _monitoring_for_hepatic(adjustment: dict) -> str:
    med_key = _normalize(adjustment.get("medication") or adjustment.get("matched_ingredient"))
    guidance = _drug_guidance(med_key)
    if guidance.get("monitor"):
        return guidance["monitor"]

    action = (adjustment.get("action") or "").lower()
    if action in {"avoid", "contraindicated"}:
        return "Monitor for toxicity and clinical decompensation"
    return "Monitor for adverse effects and dose-related toxicity"


def build_hepatic_cards(
    dose_adjustment_report: dict | None,
    medications: list[dict] | None = None,
) -> list[dict]:
    adjustments = _hepatic_adjustments(dose_adjustment_report)
    if not adjustments:
        return []

    child_pugh = child_pugh_snapshot(dose_adjustment_report)
    med_lookup = {
        _normalize(m.get("generic_name") or m.get("raw_name")): m
        for m in (medications or [])
        if m.get("status") in (None, "found")
    }

    cards: list[dict] = []
    for adj in adjustments:
        med_key = _normalize(adj.get("medication") or adj.get("matched_ingredient"))
        med = med_lookup.get(med_key) or {}
        cards.append({
            "medication": adj.get("medication"),
            "display_name": med.get("raw_name") or adj.get("medication"),
            "current_dose": _current_dose_display(med, adj),
            "child_pugh_class": adj.get("child_pugh_class") or (child_pugh or {}).get("class"),
            "child_pugh_score": adj.get("child_pugh_score") or (child_pugh or {}).get("score"),
            "recommended": _hepatic_recommendation(adj, child_pugh),
            "monitor": _monitoring_for_hepatic(adj),
            "reason": _hepatic_reason(adj, child_pugh),
            "severity": adj.get("severity", "moderate"),
            "evidence": adj.get("guideline") or adj.get("source") or "Child-Pugh hepatic guidance",
        })
    return cards


def hepatic_card_for_medication(
    dose_adjustment_report: dict | None,
    medication: str,
    medications: list[dict] | None = None,
) -> dict | None:
    token = _normalize(medication)
    for card in build_hepatic_cards(dose_adjustment_report, medications):
        if token in _normalize(card.get("medication")) or token in _normalize(card.get("display_name")):
            return card
    return None
