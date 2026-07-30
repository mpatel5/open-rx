"""
Medication sig parsing — strength, frequency, route, estimated daily dose.
"""

from __future__ import annotations

import re

FREQUENCY_MULTIPLIERS = {
    "daily": 1,
    "qday": 1,
    "qd": 1,
    "every day": 1,
    "once daily": 1,
    "at bedtime": 1,
    "nightly": 1,
    "qhs": 1,
    "bid": 2,
    "twice daily": 2,
    "two times daily": 2,
    "every 12 hours": 2,
    "q12h": 2,
    "tid": 3,
    "three times daily": 3,
    "every 8 hours": 3,
    "q8h": 3,
    "qid": 4,
    "four times daily": 4,
    "every 6 hours": 4,
    "q6h": 4,
}


def parse_strength_mg(text: str) -> float | None:
    match = re.search(r"(\d+(?:\.\d+)?)\s*mg\b", text or "", re.IGNORECASE)
    if match:
        return float(match.group(1))
    return None


def parse_tablet_count(text: str) -> float:
    text = (text or "").lower()
    match = re.search(r"take\s+(\d+(?:\.\d+)?)\s+(?:tablet|tab|capsule|cap|pill)s?", text)
    if match:
        return float(match.group(1))
    if "one tablet" in text or "1 tablet" in text:
        return 1.0
    if "two tablets" in text or "2 tablets" in text:
        return 2.0
    return 1.0


def parse_frequency(text: str) -> str | None:
    lower = (text or "").lower()
    for pattern in sorted(FREQUENCY_MULTIPLIERS, key=len, reverse=True):
        if pattern in lower:
            if pattern in {"at bedtime", "nightly", "qhs"}:
                return "QHS"
            if pattern in {"daily", "once daily", "every day", "qday", "qd"}:
                return "daily"
            if pattern in {"bid", "twice daily", "two times daily", "every 12 hours", "q12h"}:
                return "BID"
            if pattern in {"tid", "three times daily", "every 8 hours", "q8h"}:
                return "TID"
            if pattern in {"qid", "four times daily", "every 6 hours", "q6h"}:
                return "QID"
    return None


def parse_route(text: str) -> str | None:
    lower = (text or "").lower()
    if "by mouth" in lower or " orally" in lower or " po " in f" {lower} ":
        return "PO"
    if "subcutaneous" in lower or " subq" in lower or " sc " in f" {lower} ":
        return "SC"
    if "intravenous" in lower or " iv " in f" {lower} ":
        return "IV"
    return None


def estimate_daily_dose_mg(strength_mg: float | None, frequency: str | None, units_per_dose: float = 1.0) -> float | None:
    if strength_mg is None or not frequency:
        return None
    multipliers = {"daily": 1, "QHS": 1, "BID": 2, "TID": 3, "QID": 4}
    if frequency not in multipliers:
        return None
    return round(strength_mg * units_per_dose * multipliers[frequency], 1)


def parse_medication_sig(drug_line: str, sig_lines: list[str] | None = None) -> dict:
    combined = drug_line or ""
    if sig_lines:
        combined = combined + " " + " ".join(sig_lines)

    strength = parse_strength_mg(drug_line) or parse_strength_mg(combined)
    frequency = parse_frequency(combined)
    route = parse_route(combined)
    units = parse_tablet_count(combined)
    daily = estimate_daily_dose_mg(strength, frequency, units)

    return {
        "drug_line": drug_line.strip() if drug_line else None,
        "sig_text": " ".join(sig_lines).strip() if sig_lines else None,
        "strength_mg": strength,
        "units_per_dose": units,
        "frequency": frequency,
        "route": route,
        "estimated_daily_dose_mg": daily,
    }


def get_med_sig(med: dict) -> dict:
    if med.get("sig"):
        return med["sig"]
    raw_name = med.get("raw_name") or med.get("generic_name") or ""
    return parse_medication_sig(raw_name)


def get_estimated_daily_dose_mg(med: dict) -> float | None:
    sig = get_med_sig(med)
    return sig.get("estimated_daily_dose_mg")
