"""Data Consistency Engine — the 'we have data, but it disagrees' layer.

This is the complement to the Data Completeness Engine. Completeness answers
"do we have the data?"; consistency answers "does the data we have agree with
itself?". Both are data-quality signals distinct from evidence-based findings,
and both flow into every report and note renderer identically.

Detects three conflict classes:
  1. Duplicate medication with differing doses (e.g. Metformin 500 + 1000 mg).
  2. Conflicting lab values for the same analyte (e.g. eGFR 28 vs 72).
  3. Medication present without a documented indication.
"""

from __future__ import annotations

import re

# Conservative indication map: only drugs with a clear, near-singular indication.
# Keys are generic tokens; values are condition keywords that justify the drug.
_INDICATION_KEYWORDS = {
    "metformin": ("diabetes", "dm", "prediabetes"),
    "insulin": ("diabetes", "dm"),
    "glipizide": ("diabetes", "dm"),
    "empagliflozin": ("diabetes", "heart failure", "ckd", "kidney"),
    "warfarin": ("atrial fibrillation", "afib", "clot", "dvt", "pe", "embolism", "valve", "thrombo"),
    "apixaban": ("atrial fibrillation", "afib", "clot", "dvt", "pe", "embolism", "thrombo"),
    "rivaroxaban": ("atrial fibrillation", "afib", "clot", "dvt", "pe", "embolism", "thrombo"),
    "allopurinol": ("gout", "hyperuricemia", "urate"),
    "levothyroxine": ("hypothyroid", "thyroid", "hashimoto"),
    "carbidopa": ("parkinson",),
    "donepezil": ("dementia", "alzheimer"),
    "finasteride": ("bph", "prostate", "hair"),
    "tamsulosin": ("bph", "prostate", "urinary"),
}

# Per-analyte thresholds that make two values *clinically* contradictory
# (crossing these implies different management), used to grade severity.
_LAB_CONFLICT_THRESHOLDS = {
    "egfr": 15.0,
    "creatinine": 0.5,
    "potassium": 0.6,
    "inr": 0.7,
    "sodium": 6.0,
    "calcium": 1.0,
}


def _generic(med: dict) -> str:
    token = (med.get("generic_name") or med.get("raw_name") or "").strip().lower()
    return token.split()[0] if token else ""


def _strength_mg(med: dict) -> float | None:
    sig = med.get("sig") or {}
    if sig.get("strength_mg") is not None:
        try:
            return float(sig["strength_mg"])
        except (TypeError, ValueError):
            pass
    raw = med.get("raw_name") or med.get("generic_name") or ""
    match = re.search(r"(\d+(?:\.\d+)?)\s*mg\b", raw, re.IGNORECASE)
    return float(match.group(1)) if match else None


def _dose_text(med: dict) -> str:
    raw = (med.get("raw_name") or med.get("generic_name") or "").strip()
    parts = raw.split(maxsplit=1)
    return parts[1] if len(parts) > 1 else raw


def _detect_duplicate_doses(medications: list[dict]) -> list[dict]:
    active = [m for m in medications if m.get("status") in (None, "found")]
    by_generic: dict[str, list[dict]] = {}
    for med in active:
        token = _generic(med)
        if token:
            by_generic.setdefault(token, []).append(med)

    conflicts: list[dict] = []
    for token, meds in by_generic.items():
        if len(meds) < 2:
            continue
        strengths = {_strength_mg(m) for m in meds}
        doses = [_dose_text(m) for m in meds]
        distinct_strengths = {s for s in strengths if s is not None}
        # Flag when the same drug appears more than once, calling out the doses.
        differing = len(distinct_strengths) > 1 or len(set(doses)) > 1
        conflicts.append({
            "type": "duplicate_dose",
            "medication": token.title(),
            "doses": doses,
            "severity": "high" if differing else "moderate",
            "issue": (
                f"{token.title()} appears {len(meds)} times with differing doses "
                f"({', '.join(doses)})"
                if differing
                else f"{token.title()} appears {len(meds)} times"
            ),
            "recommendation": (
                f"Reconcile {token.title()} — confirm the intended single dose and "
                "remove the duplicate order."
            ),
        })
    return conflicts


def _format_lab_observation(obs: dict) -> str:
    try:
        value = f"{float(obs['value']):g}"
    except (TypeError, ValueError, KeyError):
        value = str(obs.get("value"))
    date = obs.get("date")
    return f"{value} on {date}" if date else value


def _detect_conflicting_labs(patient: dict) -> list[dict]:
    observations = patient.get("lab_observations") or []
    by_lab: dict[str, list[dict]] = {}
    for obs in observations:
        lab = (obs.get("lab") or "").lower()
        if not lab or obs.get("value") is None:
            continue
        by_lab.setdefault(lab, []).append(obs)

    conflicts: list[dict] = []
    for lab, obs_list in by_lab.items():
        numeric: list[float] = []
        for obs in obs_list:
            try:
                numeric.append(float(obs["value"]))
            except (TypeError, ValueError):
                continue
        distinct = sorted(set(numeric))
        if len(distinct) < 2:
            continue
        spread = distinct[-1] - distinct[0]
        threshold = _LAB_CONFLICT_THRESHOLDS.get(lab)
        severity = "high" if threshold is not None and spread >= threshold else "moderate"
        label = obs_list[0].get("label") or lab.upper()
        # Prefer one display row per value(+date) so serial labs show when drawn.
        display_rows: list[str] = []
        seen: set[tuple] = set()
        for obs in obs_list:
            try:
                value = float(obs["value"])
            except (TypeError, ValueError):
                continue
            key = (value, obs.get("date"))
            if key in seen:
                continue
            seen.add(key)
            display_rows.append(_format_lab_observation(obs))
        dated = any(obs.get("date") for obs in obs_list)
        if dated:
            issue = (
                f"{label} has discordant values over time "
                f"({', '.join(display_rows)})"
            )
            recommendation = (
                f"Confirm which {label} is current before dosing; "
                "do not mix readings from different dates."
            )
        else:
            issue = (
                f"{label} has conflicting values "
                f"({', '.join(f'{v:g}' for v in distinct)}) in the record"
            )
            recommendation = (
                f"Verify the correct {label} value before dosing; "
                "do not assume either reading."
            )
        conflicts.append({
            "type": "conflicting_lab",
            "lab": lab,
            "label": label,
            "values": distinct,
            "dates": [obs.get("date") for obs in obs_list if obs.get("date")],
            "severity": severity,
            "issue": issue,
            "recommendation": recommendation,
        })
    return conflicts


def _detect_unindicated_meds(medications: list[dict], patient: dict) -> list[dict]:
    conditions_blob = " ".join(
        str(c).lower() for c in (patient.get("conditions") or [])
    )
    if not conditions_blob:
        # With no diagnoses documented at all, "no indication" is a completeness
        # problem, not a consistency conflict — don't double-report it here.
        return []
    active = [m for m in medications if m.get("status") in (None, "found")]
    conflicts: list[dict] = []
    for med in active:
        token = _generic(med)
        keywords = _INDICATION_KEYWORDS.get(token)
        if not keywords:
            continue
        if any(kw in conditions_blob for kw in keywords):
            continue
        conflicts.append({
            "type": "unindicated_medication",
            "medication": token.title(),
            "severity": "moderate",
            "issue": f"{token.title()} is prescribed but no matching diagnosis is documented",
            "recommendation": (
                f"Confirm the indication for {token.title()} or document the diagnosis."
            ),
        })
    return conflicts


def conflicted_critical_labs(patient: dict | None) -> dict[str, list[float]]:
    """Map of lab key -> distinct values for clinically contradictory readings.

    Only high-severity conflicts (spread crosses the per-analyte management
    threshold) are returned: those are the ones that must block a definitive
    dose-change recommendation until the true value is verified. Minor
    discrepancies do not gate action.
    """
    return {
        conflict["lab"]: conflict["values"]
        for conflict in _detect_conflicting_labs(patient or {})
        if conflict.get("severity") == "high"
    }


def build_consistency_report(
    medications: list[dict] | None,
    patient: dict | None,
    lab_assessment: dict | None = None,
) -> dict:
    """Return internal data-quality conflicts distinct from evidence findings."""
    medications = medications or []
    patient = patient or {}

    conflicts: list[dict] = []
    conflicts.extend(_detect_duplicate_doses(medications))
    conflicts.extend(_detect_conflicting_labs(patient))
    conflicts.extend(_detect_unindicated_meds(medications, patient))

    counts = {"high": 0, "moderate": 0}
    for c in conflicts:
        counts[c.get("severity", "moderate")] = counts.get(c.get("severity", "moderate"), 0) + 1

    return {
        "conflicts": conflicts,
        "conflict_count": len(conflicts),
        "high_severity_count": counts.get("high", 0),
        "has_conflicts": bool(conflicts),
    }
