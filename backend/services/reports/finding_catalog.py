"""
OpenRx Module: Findings Catalog

Canonical finding objects stored once; all other reports use finding_ref.

HARDCODED
----------
• Catalog entry normalization and ref-only public report shaping

DYNAMIC
-------
• Built from live medication_safety_report at pipeline runtime
"""

from __future__ import annotations

from backend.models.finding import Finding
from backend.services.reports.clinical_text import truncate_excerpt
from backend.services.reports.evidence_metadata import (
    enrich_catalog_entry,
    validate_findings_catalog,
)

__all__ = [
    "build_findings_catalog",
    "build_findings_catalog_from_findings",
    "normalize_catalog_entry",
    "validate_findings_catalog",
]


def _collect_references(finding: dict) -> list[dict]:
    references: list[dict] = []
    seen_urls: set[str] = set()

    def add_url(url: str | None, *, source: str | None = None, ref_type: str = "label") -> None:
        if not url or url in seen_urls:
            return
        seen_urls.add(url)
        references.append({
            "type": ref_type,
            "url": url,
            "source": source,
        })

    add_url(finding.get("reference_url"), ref_type="label")
    for item in finding.get("evidence") or []:
        add_url(
            item.get("reference_url"),
            source=item.get("source"),
            ref_type=item.get("type") or "evidence",
        )
    for excerpt in finding.get("excerpt_display") or []:
        if excerpt:
            references.append({"type": "excerpt", "text": excerpt})
    return references


def normalize_catalog_entry(finding: dict, med: dict) -> dict:
    finding_id = finding.get("issue_id") or finding.get("finding_id") or ""
    entry = {
        "finding_id": finding_id,
        "medication": med.get("medication"),
        "display_name": med.get("display_name"),
        "finding_type": finding.get("finding_type"),
        "headline": finding.get("headline"),
        "clinical_reason": finding.get("clinical_reason") or "",
        "severity": finding.get("severity"),
        "priority": finding.get("priority"),
        "recommendation": finding.get("recommendation") or "",
        "evidence": finding.get("evidence") or [],
        "evidence_sources": finding.get("evidence_sources") or [],
        "references": _collect_references(finding),
    }
    if finding.get("pair_label"):
        entry["pair_label"] = finding["pair_label"]
    if finding.get("excerpt_display"):
        entry["excerpt_display"] = finding["excerpt_display"]
    if finding.get("therapeutic_alternatives"):
        entry["therapeutic_alternatives"] = finding["therapeutic_alternatives"]
    if finding.get("match_type"):
        entry["match_type"] = finding["match_type"]
    if finding.get("rule_id"):
        entry["rule_id"] = finding["rule_id"]
    if finding.get("supporting_references"):
        entry["supporting_references"] = finding["supporting_references"]
    if finding.get("medlineplus_status"):
        entry["medlineplus_status"] = finding["medlineplus_status"]
    return enrich_catalog_entry(entry)


def build_findings_catalog_from_findings(findings: list[Finding]) -> dict[str, dict]:
    catalog: dict[str, dict] = {}
    for finding in findings:
        entry = finding.to_catalog_entry()
        entry["references"] = _collect_references(entry)
        finding_id = entry.get("finding_id")
        if finding_id:
            catalog[finding_id] = entry
    return catalog


def build_findings_catalog(medication_safety_report: dict | None) -> dict[str, dict]:
    from backend.services.findings.adapters import adapt_medication_safety_report

    return build_findings_catalog_from_findings(
        adapt_medication_safety_report(medication_safety_report),
    )


def resolve_finding(findings_catalog: dict[str, dict], finding_ref: str) -> dict | None:
    return findings_catalog.get(finding_ref)


def build_ref_based_medication_report(medication_safety_report: dict | None) -> dict:
    med_report = medication_safety_report or {}
    medications = []
    for med in med_report.get("medications") or []:
        medications.append({
            "medication": med.get("medication"),
            "display_name": med.get("display_name"),
            "overall_severity": med.get("overall_severity"),
            "overall_priority": med.get("overall_priority"),
            "finding_count": med.get("finding_count"),
            "finding_refs": [
                finding.get("issue_id") or finding.get("finding_id")
                for finding in (med.get("findings") or [])
                if finding.get("issue_id") or finding.get("finding_id")
            ],
        })
    return {
        "title": med_report.get("title", "Medication Safety Summary"),
        "medication_count": med_report.get("medication_count", len(medications)),
        "finding_count": med_report.get("finding_count", 0),
        "overall_severity": med_report.get("overall_severity", "none"),
        "medications": medications,
        "priority_groups": med_report.get("priority_groups") or {},
    }


def build_ref_based_safety_issue_report(findings_catalog: dict[str, dict]) -> dict:
    refs = sorted(findings_catalog.keys())
    overall = "none"
    if any(item.get("severity") == "high" for item in findings_catalog.values()):
        overall = "high"
    elif any(item.get("severity") == "moderate" for item in findings_catalog.values()):
        overall = "moderate"
    elif refs:
        overall = "low"

    return {
        "issue_count": len(refs),
        "overall_severity": overall,
        "finding_refs": refs,
    }


def high_priority_finding_refs(findings_catalog: dict[str, dict]) -> list[str]:
    refs = [
        finding_id
        for finding_id, finding in findings_catalog.items()
        if finding.get("priority") == "high"
    ]
    refs.sort(
        key=lambda finding_id: (
            findings_catalog[finding_id].get("display_name") or "",
            finding_id,
        ),
    )
    return refs


def _ref_only_entry(finding_ref: str, medication: str | None = None) -> dict:
    entry = {"finding_ref": finding_ref}
    if medication:
        entry["medication"] = medication
    return entry


def public_contraindication_report(
    contraindication_report: dict | None,
    findings_catalog: dict[str, dict] | None = None,
) -> dict:
    if not contraindication_report:
        return contraindication_report or {}

    report = dict(contraindication_report)
    entries = []
    for entry in report.get("contraindications") or []:
        ref = entry.get("unified_finding_ref") or entry.get("issue_id") or entry.get("finding_ref")
        if ref and (findings_catalog is None or ref in findings_catalog):
            entries.append(_ref_only_entry(ref, entry.get("medication")))
            continue

        pub = dict(entry)
        raw_excerpts = entry.get("raw_excerpts") or []
        if raw_excerpts:
            pub["excerpt_display"] = [
                truncate_excerpt(item) for item in raw_excerpts if truncate_excerpt(item)
            ]
        pub.pop("raw_excerpts", None)
        for key in ("recommendation", "summary", "trigger_display", "evidence"):
            pub.pop(key, None)
        if ref:
            pub["finding_ref"] = ref
        entries.append(pub)

    report["contraindications"] = entries
    return report


def slim_interaction_report(
    interaction_report: dict | None,
    findings_catalog: dict[str, dict] | None = None,
) -> dict:
    if not interaction_report:
        return interaction_report or {}

    report = dict(interaction_report)
    entries = []
    for entry in report.get("interactions") or []:
        ref = entry.get("unified_finding_ref") or entry.get("issue_id") or entry.get("finding_ref")
        if ref and (findings_catalog is None or ref in findings_catalog):
            slim = _ref_only_entry(ref)
            if entry.get("pair_label"):
                slim["pair_label"] = entry["pair_label"]
            if entry.get("drug1"):
                slim["drug1"] = entry["drug1"]
            if entry.get("drug2"):
                slim["drug2"] = entry["drug2"]
            entries.append(slim)
            continue

        pub = dict(entry)
        if ref:
            pub["finding_ref"] = ref
        for key in (
            "clinical_significance",
            "summary",
            "risk",
            "recommendation",
            "recommendation_steps",
            "evidence",
            "evidence_count",
        ):
            pub.pop(key, None)
        entries.append(pub)

    report["interactions"] = entries
    return report


def slim_dose_adjustment_with_refs(
    dose_adjustment_report: dict | None,
    findings_catalog: dict[str, dict] | None = None,
) -> dict:
    if not dose_adjustment_report:
        return dose_adjustment_report or {}

    report = dict(dose_adjustment_report)
    renal = dict(report.get("renal") or {})
    adjustments = []
    seen_refs: set[str] = set()
    for adjustment in renal.get("adjustments") or []:
        ref = (
            adjustment.get("unified_finding_ref")
            or adjustment.get("issue_id")
            or adjustment.get("finding_ref")
        )
        if ref:
            if ref in seen_refs:
                continue
            seen_refs.add(ref)
        medication = adjustment.get("medication") or adjustment.get("matched_ingredient")
        if ref and (findings_catalog is None or ref in findings_catalog):
            adjustments.append(_ref_only_entry(ref, medication))
            continue

        pub = dict(adjustment)
        if ref:
            pub["finding_ref"] = ref
        for key in (
            "how_to_adjust",
            "recommendation",
            "label_excerpt",
            "fda_dailymed_excerpt",
            "excerpt_display",
        ):
            pub.pop(key, None)
        adjustments.append(pub)

    renal["adjustments"] = adjustments
    renal["adjustment_count"] = len(adjustments)
    report["renal"] = renal
    return report
