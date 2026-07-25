"""Lactation medication guidance finding family — sole producer for lactation findings.

Medication prohibited for the patient → contraindications family (filtered from output).

Medication may be used, but breastfeeding must change, pause, or be monitored → this family.

Does NOT own pregnancy dosing or reproductive safety (category pregnancy).
"""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding
from backend.models.finding_explanation import FindingExplanation
from backend.services.findings.adapters import adapt_lactation_report
from backend.services.clinical.allergy_detection import _normalize
from backend.services.safety.lactation import check_lactation_safety

EMPTY_LACTATION_REPORT: dict[str, Any] = {
    "lactation_finding_count": 0,
    "overall_severity": "none",
    "findings": [],
    "patient_triggers_evaluated": [],
    "coverage_note": (
        "Lactation safety checks apply when breastfeeding is documented on the patient profile."
    ),
}

SOURCE_PRIORITY = {
    "lactmed_record": 4,
    "mothertobaby_record": 3,
    "label_lactation": 2,
    "guideline_rag": 1,
}

REVIEW_MARKERS = (
    "limited data",
    "insufficient data",
    "unknown if",
    "not known",
    "uncertain",
    "not established",
)


def is_lactation_guidance_family_finding(finding: Finding) -> bool:
    if finding.category == "lactation":
        return True
    if finding.engine in {"lactation", "lactation_guidance"}:
        return True
    legacy_type = str((finding.extra or {}).get("legacy_finding_type") or finding.legacy_finding_type or "")
    if legacy_type == "lactation_safety":
        return True
    extra_family = str((finding.extra or {}).get("finding_family") or "")
    return extra_family == "lactation_guidance"


def is_medication_prohibited_lactation_entry(entry: dict[str, Any]) -> bool:
    """Absolute medication contraindication without breastfeeding-management context."""
    text = " ".join(
        str(entry.get(key) or "")
        for key in ("recommendation", "label_excerpt")
    ).lower()
    if any(token in text for token in ("breastfeed", "breast milk", "nursing", "human milk", "lactation")):
        return False
    return any(token in text for token in ("do not use", "contraindicated", "avoid use of"))


def classify_guidance_theme(entry: dict[str, Any]) -> str:
    blob = " ".join(
        str(entry.get(key) or "")
        for key in ("recommendation", "label_excerpt")
    ).lower()
    lactmed = entry.get("lactmed") or {}
    if isinstance(lactmed, dict):
        blob = f"{blob} {lactmed.get('summary_of_use') or ''} {lactmed.get('summary_excerpt') or ''}".lower()

    if any(token in blob for token in ("interrupt breast", "temporarily discontinue breast", "pause breast")):
        return "interrupt_breastfeeding"
    if any(token in blob for token in ("avoid breast", "discontinue breast", "not breastfeed")):
        return "avoid_breastfeeding"
    if "milk supply" in blob:
        return "monitor_milk_supply"
    if any(token in blob for token in ("monitor the infant", "monitor infant", "observe the infant", "watch the infant")):
        return "monitor_infant"
    if any(token in blob for token in ("before breast", "after breast", "timing", "feed", "nursing")):
        return "timing_feeds"
    if any(token in blob for token in ("monitor", "caution", "limited data", "insufficient data")):
        return "monitor_general"
    return "general_review"


def classify_guidance_scope(entry: dict[str, Any]) -> str:
    if is_medication_prohibited_lactation_entry(entry):
        return "medication_prohibited"
    return "breastfeeding_management"


def needs_review_interpretation(entry: dict[str, Any]) -> bool:
    text = (entry.get("recommendation") or "").lower()
    if any(marker in text for marker in REVIEW_MARKERS):
        return True
    if entry.get("match_type") == "label_lactation" and not entry.get("lactmed") and len(text) < 140:
        return True
    return False


def _severity_rank(severity: str | None) -> int:
    return {"high": 3, "moderate": 2, "low": 1}.get(str(severity or "low"), 1)


def _source_rank(match_type: str | None) -> int:
    return SOURCE_PRIORITY.get(str(match_type or ""), 0)


def _filter_lactation_entries(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        entry
        for entry in entries
        if classify_guidance_scope(entry) != "medication_prohibited"
    ]


def _merge_supporting_sources(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sources: list[dict[str, Any]] = []
    seen: set[tuple] = set()
    for item in items:
        key = (
            item.get("match_type"),
            item.get("rule_id"),
            item.get("source"),
        )
        if key in seen:
            continue
        seen.add(key)
        sources.append({
            "match_type": item.get("match_type"),
            "source": item.get("source"),
            "rule_id": item.get("rule_id"),
            "reference_url": item.get("reference_url"),
        })
    return sources


def consolidate_lactation_findings(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge same medication + guidance theme from multiple sources into one finding."""
    filtered = _filter_lactation_entries(entries)
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for entry in filtered:
        med = _normalize(entry.get("medication"))
        theme = classify_guidance_theme(entry)
        grouped.setdefault((med, theme), []).append(entry)

    consolidated: list[dict[str, Any]] = []
    for items in grouped.values():
        if len(items) == 1:
            consolidated.append(items[0])
            continue
        primary = max(
            items,
            key=lambda item: (_source_rank(item.get("match_type")), _severity_rank(item.get("severity"))),
        )
        merged = dict(primary)
        merged["supporting_sources"] = _merge_supporting_sources(items)
        merged["primary_source"] = primary.get("match_type")
        merged["guidance_theme"] = classify_guidance_theme(primary)
        consolidated.append(merged)
    return consolidated


def _overall_severity(findings: list[dict[str, Any]]) -> str:
    if not findings:
        return "none"
    return max(findings, key=lambda item: _severity_rank(item.get("severity"))).get("severity", "high")


def _finalize_lactation_report(report: dict[str, Any]) -> dict[str, Any]:
    findings = consolidate_lactation_findings(list(report.get("findings") or []))
    return {
        **report,
        "findings": findings,
        "lactation_finding_count": len(findings),
        "overall_severity": _overall_severity(findings),
    }


def evaluate_lactation_guidance_findings(
    *,
    patient: dict[str, Any],
    medications: list[dict[str, Any]],
    dailymed_cache: dict[str, Any] | None = None,
    label_sections_cache: dict[str, Any] | None = None,
) -> tuple[list[Finding], dict[str, Any]]:
    """
    Produce lactation guidance findings through Clinical Intelligence.

    This is the only authorized runtime producer for lactation guidance findings.
    """
    raw_report = check_lactation_safety(
        medications,
        patient,
        dailymed_cache=dailymed_cache,
        label_sections_cache=label_sections_cache,
    )
    report = _finalize_lactation_report(raw_report)
    findings = adapt_lactation_report(report)
    enriched: list[Finding] = []
    for entry, finding in zip(report.get("findings") or [], findings):
        extra = dict(finding.extra or {})
        theme = classify_guidance_theme(entry)
        scope = classify_guidance_scope(entry)
        extra["guidance_theme"] = theme
        extra["guidance_scope"] = scope
        extra.setdefault("primary_source", entry.get("primary_source") or entry.get("match_type"))
        if entry.get("supporting_sources"):
            extra["supporting_sources"] = entry.get("supporting_sources")
        if entry.get("lactmed"):
            extra.setdefault("relative_infant_dose_percent", (entry["lactmed"] or {}).get("relative_infant_dose_percent"))
        if entry.get("rag"):
            extra.setdefault("rag", entry.get("rag"))
        if needs_review_interpretation(entry):
            extra["clinical_interpretation"] = "review"
            extra.setdefault(
                "why",
                "Lactation source guidance is narrative or conflicting; review before applying a precise directive.",
            )
        explanation = FindingExplanation(
            why=extra.get("why") or finding.recommendation,
            reasoning_steps=(
                "Normalize breastfeeding context",
                "Resolve lactation knowledge (RAG, DailyMed, LactMed, MotherToBaby)",
                "Match medication to lactation evidence",
                "Normalize breastfeeding-management recommendation",
            ),
        )
        extra.update(explanation.to_extra())
        extra["finding_family"] = "lactation_guidance"
        extra["producer"] = "clinical_intelligence"
        extra.setdefault("matched_condition", entry.get("matched_condition") or "breastfeeding")
        extra.setdefault("rule_id", entry.get("rule_id"))
        extra.setdefault("match_type", entry.get("match_type"))
        extra.setdefault("reference_url", entry.get("reference_url"))
        finding.extra = extra
        finding.engine = "clinical_intelligence"
        enriched.append(finding)
    return enriched, report


def evaluate_lactation_guidance_report(
    *,
    patient: dict[str, Any],
    medications: list[dict[str, Any]],
    dailymed_cache: dict[str, Any] | None = None,
    label_sections_cache: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return lactation_report dict for downstream report consumers."""
    _, report = evaluate_lactation_guidance_findings(
        patient=patient,
        medications=medications,
        dailymed_cache=dailymed_cache,
        label_sections_cache=label_sections_cache,
    )
    return report
