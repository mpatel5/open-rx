"""Clinical evidence summaries for clinician-facing report output."""

from __future__ import annotations

from backend.services.reports.clinical_text import clean_clinical_text, truncate_excerpt


def _first_sentence(text: str) -> str:
    cleaned = clean_clinical_text(text)
    if not cleaned:
        return ""
    for separator in (". ", "; "):
        if separator in cleaned:
            return cleaned.split(separator, 1)[0].strip().rstrip(".") + "."
    return cleaned if cleaned.endswith(".") else f"{cleaned}."


def clinical_evidence_summary(finding: dict) -> str:
    """Return a complete clinical sentence instead of a truncated label excerpt."""
    finding_type = finding.get("finding_type") or finding.get("issue_type") or ""
    recommendation = clean_clinical_text(finding.get("recommendation") or "")
    reason = clean_clinical_text(finding.get("clinical_reason") or finding.get("reason") or "")
    headline = finding.get("headline") or ""
    pair_label = finding.get("pair_label") or ""
    sources = finding.get("evidence_sources") or []

    if finding_type == "interaction":
        theme = reason or recommendation
        if pair_label and theme:
            return f"{pair_label}: {_first_sentence(theme)}"
        if pair_label:
            return f"{pair_label} interaction requires clinical review."
        if theme:
            return _first_sentence(theme)
        return "Interaction requires clinical review before continuing both medications."

    if finding_type in {"renal_impairment", "renal_dose_adjustment"}:
        if recommendation and reason:
            return f"{reason}: {_first_sentence(recommendation)}"
        if recommendation:
            return _first_sentence(recommendation)
        if reason:
            return f"Renal function concern ({reason.rstrip('.')})."

    if finding_type in {"allergy_conflict", "allergy_caution"}:
        if reason and recommendation:
            return f"Allergy to {reason.rstrip('.')}: {_first_sentence(recommendation)}"
        if recommendation:
            return _first_sentence(recommendation)

    if headline == "Contraindicated" and recommendation:
        if reason:
            return f"Contraindicated ({reason.rstrip('.')}): {_first_sentence(recommendation)}"
        return _first_sentence(recommendation)

    if recommendation:
        summary = _first_sentence(recommendation)
        if len(summary) >= 40:
            return summary

    for item in finding.get("evidence") or []:
        citation = clean_clinical_text(item.get("citation") or "")
        if citation and len(citation) >= 30:
            source = item.get("source") or (sources[0] if sources else "Clinical reference")
            return f"{source}: {_first_sentence(citation)}"

    excerpts = finding.get("excerpt_display") or []
    if excerpts:
        source = sources[0] if sources else "FDA label"
        return f"{source}: {_first_sentence(excerpts[0])}"

    if reason:
        return _first_sentence(reason)

    return truncate_excerpt(recommendation or headline, max_length=220) or "Clinical review recommended."
