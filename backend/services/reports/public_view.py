"""
OpenRx Module: Public Report View

HARDCODED
----------
• Excerpt truncation limits (via clinical_text.py)
• Guideline optimization scaffold copy

DYNAMIC
-------
• DailyMed labels, FAERS summaries, calculator panel from live pipeline data

NOT ENABLED
-----------
• Guideline optimization (status: not_enabled in public_guideline_report)
"""

from backend.services.dosing.calculator_report import format_risk_calculator_panel
from backend.services.evidence.openfda import summarize_reactions_for_clinician
from backend.services.reports.clinical_text import truncate_excerpt


def _label_confidence(match_score: int | float | None) -> str:
    if match_score is None:
        return "moderate"
    if match_score >= 80:
        return "high"
    if match_score >= 50:
        return "moderate"
    return "low"


def public_clinical_entry(
    med: dict,
    drug_name: str,
    label: dict | None,
    adverse_events_raw: list[dict],
    *,
    status: str,
    error: str | None = None,
) -> tuple[dict, dict | None]:
    """Return (public entry, developer detail entry)."""
    if status != "success" or not label:
        public = {
            "raw_name": med.get("raw_name"),
            "generic_name": drug_name,
            "rxcui": med.get("rxcui"),
            "status": status,
        }
        if error:
            public["error"] = error
        return public, None

    match_score = label.get("match_score")
    public = {
        "raw_name": med.get("raw_name"),
        "generic_name": drug_name,
        "rxcui": med.get("rxcui"),
        "status": status,
        "selected_label": {
            "title": label.get("title"),
            "source": "DailyMed",
            "confidence": _label_confidence(match_score),
        },
        "adverse_event_summary": summarize_reactions_for_clinician(adverse_events_raw),
    }

    detail = {
        "raw_name": med.get("raw_name"),
        "generic_name": drug_name,
        "setid": label.get("setid"),
        "published_date": label.get("published_date"),
        "match_score": match_score,
        "openfda_reactions_raw": adverse_events_raw,
    }
    return public, detail


def public_dose_adjustment_report(dose_adjustment_report: dict | None) -> dict:
    """Clinician-facing renal dose report with truncated label excerpts."""
    if not dose_adjustment_report:
        return dose_adjustment_report or {}

    report = dict(dose_adjustment_report)
    renal = dict(report.get("renal") or {})
    adjustments = []
    for adjustment in renal.get("adjustments") or []:
        pub = dict(adjustment)
        reference_url = pub.get("reference_url")
        for key in ("label_excerpt", "fda_dailymed_excerpt"):
            full = pub.pop(key, None)
            if full and not pub.get("excerpt_display"):
                pub["excerpt_display"] = truncate_excerpt(full)
        if reference_url:
            pub["reference_url"] = reference_url
        adjustments.append(pub)
    renal["adjustments"] = adjustments
    report["renal"] = renal
    return report


def public_guideline_report(guideline_report: dict) -> dict:
    evidence = []
    for item in guideline_report.get("guideline_evidence") or []:
        if item.get("error"):
            evidence.append({"error": item["error"]})
            continue
        text = item.get("text") or ""
        evidence.append({
            "document_title": item.get("document_title"),
            "category": item.get("category"),
            "source_url": item.get("source_url"),
            "similarity": item.get("similarity"),
            "excerpt_display": truncate_excerpt(text),
        })

    return {
        "status": "not_enabled",
        "message": "Society guideline optimization is not enabled in this MVP build.",
        "guideline_finding_count": guideline_report.get("guideline_finding_count", 0),
        "overall_severity": guideline_report.get("overall_severity", "none"),
        "findings": guideline_report.get("findings") or [],
        "assessment_gaps": guideline_report.get("assessment_gaps") or [],
        "guideline_evidence": evidence,
        "risk_calculators": format_risk_calculator_panel(
            guideline_report.get("risk_calculators"),
        ),
        "guideline_optimization": {
            "status": "not_enabled",
            "message": (
                "Guideline-directed therapy comparison (ADA, ACC/AHA, KDIGO, and related "
                "bundles) will attach to the unified safety report when enabled."
            ),
            "planned_sources": [
                "ADA",
                "ACC/AHA",
                "KDIGO",
                "GOLD",
                "GINA",
                "IDSA",
                "AHA heart failure",
                "Atrial fibrillation",
            ],
        },
        "conditions_evaluated": guideline_report.get("conditions_evaluated", 0),
    }
