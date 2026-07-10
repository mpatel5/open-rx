"""Data Completeness Engine.

Aggregates regimen-aware data requirements into a single completeness picture,
scored by clinical domain (Demographics, Medications, Diagnoses, Labs, Allergies)
so the headline percentage reflects the whole record rather than labs alone.

Feeds the report's Data Completeness section and the confidence/reliability band
on MOS and individual recommendations.
"""

from __future__ import annotations

from backend.services.data_availability.patient_data import (
    breastfeeding_status,
    pregnancy_status,
)

# Missing data item -> clinical analyses that cannot be fully performed without it.
_BLOCKS = {
    "creatinine": "Renal dosing",
    "egfr": "Renal dosing",
    "potassium": "Hyperkalemia risk",
    "inr": "Anticoagulation monitoring",
    "pregnancy": "Pregnancy safety",
    "breastfeeding": "Lactation safety",
}

# Items whose absence should hold overall confidence to "low" regardless of pct.
_CRITICAL_KEYS = {"creatinine", "egfr", "potassium", "inr"}

# Clinical weighting: missing labs matter far more than a missing demographic field,
# so the headline completeness reflects clinical impact rather than a raw field count.
_DOMAIN_WEIGHTS = {
    "Labs": 0.50,
    "Medications": 0.20,
    "Diagnoses": 0.15,
    "Demographics": 0.10,
    "Allergies": 0.05,
}


def _confidence_from(pct: float, missing_keys: set[str]) -> str:
    if missing_keys & _CRITICAL_KEYS:
        return "low"
    if pct >= 90:
        return "high"
    if pct >= 70:
        return "moderate"
    return "low"


def _reliability_from(pct: float, missing_keys: set[str]) -> str:
    """How much trust to place in the optimization output overall."""
    if pct >= 80 and not (missing_keys & _CRITICAL_KEYS):
        return "high"
    if pct >= 55:
        return "moderate"
    return "low"


def build_data_completeness_report(
    medications: list[dict] | None,
    patient: dict | None,
    lab_assessment: dict | None,
) -> dict:
    """Summarize record completeness for the loaded regimen, scored by domain."""
    lab_assessment = lab_assessment or {}
    patient = patient or {}
    medications = medications or []

    present: list[dict] = []
    missing: list[dict] = []
    missing_keys: set[str] = set()
    blocked: list[str] = []
    domains: list[dict] = []

    def _domain(name: str, pct: float | None, status: str) -> None:
        domains.append({"domain": name, "pct": pct, "status": status})

    # ── Demographics ──────────────────────────────────────────────────────────
    demo_fields = [patient.get("age") is not None, bool(patient.get("sex"))]
    demo_pct = round(100.0 * sum(demo_fields) / len(demo_fields), 0)
    _domain("Demographics", demo_pct, "complete" if demo_pct == 100 else "partial")

    # ── Medications ───────────────────────────────────────────────────────────
    has_meds = any(m.get("status") in (None, "found") for m in medications)
    _domain("Medications", 100.0 if has_meds else 0.0, "complete" if has_meds else "missing")

    # ── Diagnoses ─────────────────────────────────────────────────────────────
    has_dx = bool(patient.get("conditions"))
    _domain("Diagnoses", 100.0 if has_dx else 0.0, "complete" if has_dx else "unknown")

    # ── Labs (regimen-aware) ──────────────────────────────────────────────────
    documented = list(lab_assessment.get("documented_labs") or [])
    computed = list(lab_assessment.get("computed_labs") or [])
    for item in documented:
        present.append({"label": item.get("label") or item.get("lab"), "domain": "Labs"})
    for item in computed:
        present.append({"label": f"{item.get('label')} (calculated)", "domain": "Labs"})

    lab_missing = list(lab_assessment.get("missing_labs") or [])
    for item in lab_missing:
        key = item.get("lab")
        missing_keys.add(key)
        missing.append({
            "key": key,
            "label": item.get("label") or key,
            "domain": "Labs",
            "reason": item.get("reason"),
            "recommendation": f"Obtain {item.get('label') or key} before finalizing related dosing.",
        })
        block = _BLOCKS.get(key)
        if block and block not in blocked:
            blocked.append(block)

    lab_present_count = len(documented) + len(computed)
    lab_total = lab_present_count + len(lab_missing)
    lab_pct = round(100.0 * lab_present_count / lab_total, 0) if lab_total else 100.0
    _domain("Labs", lab_pct, "complete" if not lab_missing else ("missing" if lab_present_count == 0 else "partial"))

    # ── Demographic safety flags (only when clinically applicable) ─────────────
    preg = pregnancy_status(patient)
    if preg in ("pregnant", "not_pregnant"):
        present.append({"label": "Pregnancy status", "domain": "Demographics"})
    elif preg == "unknown":
        missing_keys.add("pregnancy")
        missing.append({
            "key": "pregnancy",
            "label": "Pregnancy status",
            "domain": "Demographics",
            "reason": "Pregnancy status not documented; pregnancy-specific guidance was not performed.",
            "recommendation": "Confirm pregnancy status before applying pregnancy-specific medication guidance.",
        })
        blocked.append(_BLOCKS["pregnancy"])

    bf = breastfeeding_status(patient)
    if bf in ("breastfeeding", "not_breastfeeding"):
        present.append({"label": "Breastfeeding status", "domain": "Demographics"})
    elif bf == "unknown":
        missing_keys.add("breastfeeding")
        missing.append({
            "key": "breastfeeding",
            "label": "Breastfeeding status",
            "domain": "Demographics",
            "reason": "Breastfeeding status not documented; lactation-specific guidance was not performed.",
            "recommendation": "Confirm breastfeeding status before applying lactation-specific guidance.",
        })
        blocked.append(_BLOCKS["breastfeeding"])

    # ── Allergies ─────────────────────────────────────────────────────────────
    allergies = patient.get("allergies")
    allergies_documented = allergies is not None and (
        len(allergies) > 0 or patient.get("allergies_reviewed")
    )
    if allergies_documented:
        _domain("Allergies", 100.0, "complete")
    else:
        _domain("Allergies", 0.0, "unknown")
        missing.append({
            "key": "allergies",
            "label": "Drug allergy verification",
            "domain": "Allergies",
            "reason": "No allergy list documented; allergy-based checks may be incomplete.",
            "recommendation": "Verify and document drug allergies.",
        })

    # ── Overall (clinically weighted mean of domain scores) ───────────────────
    for domain in domains:
        domain["weight"] = _DOMAIN_WEIGHTS.get(domain["domain"])
    weighted = [
        (d["pct"], _DOMAIN_WEIGHTS[d["domain"]])
        for d in domains
        if d["pct"] is not None and d["domain"] in _DOMAIN_WEIGHTS
    ]
    total_weight = sum(w for _, w in weighted)
    completeness_pct = (
        round(sum(pct * w for pct, w in weighted) / total_weight, 0)
        if total_weight
        else 100.0
    )
    confidence_level = _confidence_from(completeness_pct, missing_keys)
    reliability = _reliability_from(completeness_pct, missing_keys)

    if missing:
        next_step = (
            "Obtain missing laboratory and demographic information before "
            "implementing medication changes."
        )
    else:
        next_step = "Record is sufficiently complete for regimen review."

    return {
        "completeness_pct": completeness_pct,
        "confidence_level": confidence_level,
        "reliability": reliability,
        "critical_labs_missing": bool(missing_keys & _CRITICAL_KEYS),
        "domains": domains,
        "present": present,
        "missing": missing,
        "blocked_analyses": blocked,
        "recommended_next_step": next_step,
        "complete": not missing,
    }
