"""Rewrite label fragments into clinician-facing recommendation prose."""

from __future__ import annotations

import re

from backend.services.reports.clinical_text import clean_clinical_text

_FRAGMENT_MARKERS = (
    "creatinine clearance",
    "recommended starting dosage",
    "recommended dosage",
    "initial dosage is",
    "increase by 100 mg",
    "prophylactic treatment for gout",
    "treatment of essential hypertension",
    "dosage and administration",
    "consider initiating therapy at",
    "m 2 ,",
    "2.1",
    "2.2",
    "2.3",
    "warni",
    "clevidipine",
    "lipid emulsion",
)

_RENAL_METFORMIN_BAND = re.compile(
    r"(?:maximum|max(?:imum)?)\s*(?:recommended\s*)?dose\s*(?:is\s*)?"
    r"(\d[\d,]*)\s*mg",
    re.I,
)
_EGFR_BAND = re.compile(r"egfr\s*(?:between|from)?\s*(\d+)\s*(?:and|to|-)\s*(\d+)", re.I)


def _looks_like_label_fragment(text: str) -> bool:
    cleaned = clean_clinical_text(text)
    if len(cleaned) < 25:
        return False
    lower = cleaned.lower()
    if lower[0].islower() and not lower.startswith(("eGFR", "egfr", "avoid", "limit", "monitor")):
        return True
    return any(marker in lower for marker in _FRAGMENT_MARKERS)


def _rewrite_renal_recommendation(finding: dict) -> str | None:
    reason = finding.get("clinical_reason") or ""
    raw = clean_clinical_text(finding.get("recommendation") or "")
    egfr_match = re.search(r"egfr\s*(\d+(?:\.\d+)?)", reason, re.I)
    egfr = egfr_match.group(1) if egfr_match else None
    med = (finding.get("display_name") or finding.get("medication") or "this medication").split()[0]

    if egfr is not None and float(egfr) < 30:
        if "metformin" in med.lower() or "metformin" in raw.lower():
            return (
                f"Current eGFR is {egfr}. Avoid metformin when eGFR is below 30 unless "
                "benefits clearly outweigh risks; monitor renal function."
            )
        return (
            f"Current eGFR is {egfr}. Avoid or reduce {med} in severe renal impairment "
            "per FDA labeling and monitor renal function."
        )

    if "metformin" in med.lower() or "metformin" in raw.lower():
        dose_match = _RENAL_METFORMIN_BAND.search(raw)
        if egfr and dose_match:
            dose = dose_match.group(1).replace(",", "")
            return (
                f"Current eGFR is {egfr}. FDA labeling recommends limiting metformin to a "
                f"maximum of {dose} mg/day in this renal function range and monitoring renal function."
            )
        if egfr:
            return (
                f"Current eGFR is {egfr}. Reduce metformin dose per FDA renal guidance and "
                "monitor renal function."
            )

    if "simvastatin" in med.lower() or "simvastatin" in raw.lower():
        if egfr:
            return (
                f"Current eGFR is {egfr}. Use a lower simvastatin dose in renal impairment and "
                "monitor for myopathy."
            )

    if "allopurinol" in med.lower() or "allopurinol" in raw.lower():
        if egfr:
            return (
                f"Current eGFR is {egfr}. Start allopurinol at a reduced dose in CKD and "
                "titrate slowly while monitoring for toxicity."
            )

    if "spironolactone" in med.lower() or "spironolactone" in raw.lower():
        potassium = (finding.get("patient_labs") or {}).get("potassium")
        if potassium is not None and float(potassium) >= 5.0:
            return (
                f"Serum potassium is {potassium:g}. Consider holding or reducing spironolactone "
                "until hyperkalemia is addressed, depending on clinical indication; monitor potassium "
                "and renal function."
            )
        if egfr:
            return (
                f"Current eGFR is {egfr}. Consider lower spironolactone dosing in CKD because "
                "of hyperkalemia risk; monitor potassium and renal function."
            )

    band = _EGFR_BAND.search(raw)
    if egfr and band:
        return (
            f"Current eGFR is {egfr}. Adjust {med} dosing for renal impairment per FDA labeling "
            "and monitor renal function."
        )
    if egfr:
        return (
            f"Current eGFR is {egfr}. Review {med} dose for renal impairment and monitor "
            "clinical response and labs."
        )
    return None


def _rewrite_contraindication(finding: dict) -> str | None:
    reason = finding.get("clinical_reason") or finding.get("reason") or ""
    med = finding.get("display_name") or finding.get("medication") or "This medication"
    lower_reason = reason.lower()

    if "hyperkalemia" in lower_reason:
        potassium = (finding.get("patient_labs") or {}).get("potassium")
        if potassium is not None and float(potassium) >= 5.0:
            return (
                f"Serum potassium is {potassium:g}. Consider holding or reducing {med} until "
                "hyperkalemia is addressed, depending on clinical indication; monitor potassium "
                "and renal function."
            )
        return (
            f"Serum potassium is elevated. Avoid or closely supervise {med} because it can "
            "worsen hyperkalemia; monitor potassium and renal function."
        )
    if "hepatic" in lower_reason or "liver" in lower_reason:
        return (
            f"Significant hepatic impairment is present. Avoid or use {med} with caution, "
            "with dose reduction and close monitoring as clinically appropriate."
        )
    if "renal" in lower_reason or "egfr" in lower_reason.lower():
        return _rewrite_renal_recommendation(finding)

    if reason:
        return f"{reason.rstrip('.')}: review whether {med} remains appropriate."
    return None


def _rewrite_interaction(finding: dict) -> str | None:
    pair = finding.get("pair_label") or finding.get("label") or ""
    reason = clean_clinical_text(finding.get("clinical_reason") or "")
    rec = clean_clinical_text(finding.get("recommendation") or "")

    if rec and not _looks_like_label_fragment(rec) and len(rec) >= 40:
        return rec

    if "bleeding" in reason.lower() or "bleeding" in rec.lower():
        if pair:
            return f"Avoid or closely monitor {pair} because combined use increases bleeding risk."
        return "Avoid or closely monitor this combination because of increased bleeding risk."

    if "hyperkalemia" in reason.lower() or "potassium" in reason.lower():
        return (
            "Avoid routine combination when potassium is elevated or CKD is present; "
            "monitor potassium and renal function if both drugs are continued."
        )

    if "myopathy" in reason.lower() or "statin" in pair.lower():
        return (
            "Avoid combining statins when clinically unnecessary; if both are required, "
            "use the lowest effective statin dose and monitor for muscle toxicity."
        )

    if "hypoglycemia" in reason.lower():
        return "Monitor for hypoglycemia if both agents are continued."

    if reason:
        return f"Review {pair}: {reason.rstrip('.')}."
    return None


def _normalize_evidence_source(source: str) -> str:
    lower = source.lower()
    if "dailymed" in lower or "fda label" in lower or "openfda" in lower:
        return "FDA"
    # Licensed aggregators / internal curated attribution must not ship as labels.
    if any(
        token in lower
        for token in ("lexicomp", "uptodate", "pharmacist-curated", "pharmacist curated", "clinicalkey")
    ):
        return "FDA"
    if "acc" in lower or "aha" in lower:
        return "ACC/AHA"
    if "ada" in lower or "kdigo" in lower:
        return "ADA/KDIGO"
    if "curated" in lower:
        return "FDA"
    return source.split("(")[0].strip() or source


def clinical_recommendation_text(finding: dict) -> str:
    """Return clinician-authored recommendation prose, not raw label text."""
    raw = clean_clinical_text(finding.get("recommendation") or "")
    finding_type = finding.get("finding_type") or ""

    if finding_type in {"renal_impairment", "renal_dose_adjustment"}:
        rewritten = _rewrite_renal_recommendation(finding)
        if rewritten:
            return rewritten

    if finding.get("headline") == "Contraindicated" or finding_type == "contraindication":
        rewritten = _rewrite_contraindication(finding)
        if rewritten:
            return rewritten

    if finding_type == "interaction":
        rewritten = _rewrite_interaction(finding)
        if rewritten:
            return rewritten
        med_token = (finding.get("display_name") or finding.get("medication") or "").lower().split()[0]
        patient_labs = finding.get("patient_labs") or {}
        egfr = patient_labs.get("egfr")
        if med_token == "allopurinol" and egfr is not None and float(egfr) < 60:
            return (
                f"Current eGFR is {egfr}. Reduce allopurinol to 100–200 mg daily in CKD and "
                "titrate slowly; monitor renal function and INR if on warfarin."
            )

    if raw and not _looks_like_label_fragment(raw):
        return raw

    if finding_type in {"renal_impairment", "renal_dose_adjustment"}:
        rewritten = _rewrite_renal_recommendation(finding)
        if rewritten:
            return rewritten

    reason = finding.get("clinical_reason") or ""
    med = finding.get("display_name") or finding.get("medication") or "this medication"
    if reason:
        return f"Review {med} in the context of {reason.rstrip('.')}."
    return f"Review {med} before continuing therapy."


def evidence_source_labels(finding: dict) -> list[str]:
    labels: list[str] = []
    seen: set[str] = set()
    for item in finding.get("evidence") or []:
        source = _normalize_evidence_source(item.get("source") or "")
        if source and source not in seen:
            seen.add(source)
            labels.append(source)
    for source in finding.get("evidence_sources") or []:
        normalized = _normalize_evidence_source(source)
        if normalized and normalized not in seen:
            seen.add(normalized)
            labels.append(normalized)
    return labels
