"""Evidence-at-emit-time helpers for canonical clinical findings."""

from __future__ import annotations

from typing import Any

from backend.models.finding import DEFAULT_REFERENCE_URL, Evidence, Finding, normalize_confidence
from backend.services.findings.validation import validate_finding
from backend.services.reports.evidence_metadata import (
    EvidenceValidationError,
    build_evidence_metadata,
    evidence_list_from_rule,
    infer_confidence,
    infer_source_type,
    resolve_rule_evidence,
)


def evidence_from_rule(rule: dict, catalog: dict) -> list[Evidence]:
    """Build canonical Evidence objects from a curated rule and catalog defaults."""
    resolved = resolve_rule_evidence(rule, catalog)
    if not resolved.get("reference_url"):
        return []

    match_type = rule.get("match_type") or "curated_rule"
    source_type = infer_source_type({"match_type": match_type}, resolved)
    if source_type not in {"label", "retrieved", "curated", "guideline", "consensus", "calculator"}:
        source_type = "guideline"

    metadata = {
        **resolved,
        "source_type": source_type,
        "reference_url": resolved["reference_url"],
    }
    confidence = infer_confidence(metadata)
    if confidence not in {"high", "moderate", "low"}:
        confidence = "moderate"

    return [
        Evidence(
            source=resolved.get("source") or rule.get("guideline") or rule.get("source") or "Curated catalog",
            source_type=source_type,
            reference_url=resolved["reference_url"],
            citation=resolved.get("citation"),
            last_updated=resolved.get("last_reviewed"),
            confidence=confidence,
        )
    ]


def evidence_from_label(
    *,
    source: str,
    reference_url: str,
    citation: str | None = None,
    evidence_excerpt: str | None = None,
    confidence: str = "high",
) -> list[Evidence]:
    return [
        Evidence(
            source=source,
            source_type="label",
            reference_url=reference_url,
            citation=citation,
            evidence_excerpt=evidence_excerpt,
            confidence=normalize_confidence(confidence),
        )
    ]


def evidence_from_retrieved(
    *,
    source: str,
    reference_url: str,
    citation: str | None = None,
    evidence_excerpt: str | None = None,
    last_updated: str | None = None,
    confidence: str = "high",
) -> list[Evidence]:
    return [
        Evidence(
            source=source,
            source_type="retrieved",
            reference_url=reference_url,
            citation=citation,
            evidence_excerpt=evidence_excerpt,
            last_updated=last_updated,
            confidence=normalize_confidence(confidence),
        )
    ]


def emit_finding(
    *,
    category: str,
    severity: str,
    recommendation: str,
    rationale: str,
    evidence: list[Evidence],
    confidence: str,
    medication: str | None = None,
    medications: list[str] | None = None,
    rule_id: str | None = None,
    engine: str | None = None,
    patient_context: dict | None = None,
    potential_consequence: str | None = None,
    display_name: str | None = None,
    match_type: str | None = None,
    reference_url: str | None = None,
    legacy_finding_type: str | None = None,
    therapeutic_alternatives: list[dict] | None = None,
    extra: dict[str, Any] | None = None,
) -> Finding:
    finding = Finding(
        category=category,
        severity=severity,
        recommendation=recommendation,
        rationale=rationale,
        evidence=evidence,
        confidence=normalize_confidence(confidence),
        medication=medication,
        medications=medications,
        rule_id=rule_id,
        engine=engine,
        patient_context=patient_context,
        potential_consequence=potential_consequence,
        display_name=display_name,
        match_type=match_type,
        reference_url=reference_url,
        legacy_finding_type=legacy_finding_type,
        therapeutic_alternatives=therapeutic_alternatives or [],
        extra=extra or {},
    )
    errors = validate_finding(finding)
    if errors:
        raise EvidenceValidationError("; ".join(errors))
    return finding


def finding_to_legacy_dict(
    finding: Finding,
    *,
    legacy_fields: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Convert a canonical Finding back to legacy engine/report dict shape."""
    payload: dict[str, Any] = {
        "rule_id": finding.rule_id,
        "severity": finding.severity,
        "recommendation": finding.recommendation,
        "reason": finding.rationale,
        "source": finding.evidence[0].source if finding.evidence else None,
        "reference_url": finding.reference_url,
        "match_type": finding.match_type,
        "evidence": finding.evidence_dicts(),
    }
    if finding.medication:
        payload["medication"] = finding.medication
    if finding.display_name:
        payload["raw_name"] = finding.display_name
    if finding.medications:
        payload["matched_medications"] = list(finding.medications)
    if finding.therapeutic_alternatives:
        payload["therapeutic_alternatives"] = finding.therapeutic_alternatives
    if finding.extra.get("action"):
        payload["action"] = finding.extra["action"]
    if finding.extra.get("rule_type"):
        payload["rule_type"] = finding.extra["rule_type"]
    if finding.extra.get("guideline"):
        payload["guideline"] = finding.extra["guideline"]
    if finding.extra.get("document_id"):
        payload["document_id"] = finding.extra["document_id"]
    if finding.extra.get("route_id"):
        payload["route_id"] = finding.extra["route_id"]
    if finding.extra.get("matched_condition"):
        payload["matched_condition"] = finding.extra["matched_condition"]
    if finding.extra.get("matched_value"):
        payload["matched_value"] = finding.extra["matched_value"]
    if finding.extra.get("dose_suggestions"):
        payload["dose_suggestions"] = finding.extra["dose_suggestions"]
    if finding.extra.get("section"):
        payload["section"] = finding.extra["section"]
    if finding.extra.get("label_excerpt"):
        payload["label_excerpt"] = finding.extra["label_excerpt"]
    if finding.extra.get("lactmed"):
        payload["lactmed"] = finding.extra["lactmed"]
    if finding.extra.get("mothertobaby"):
        payload["mothertobaby"] = finding.extra["mothertobaby"]
    if finding.extra.get("recommendation_ref"):
        payload["recommendation_ref"] = finding.extra["recommendation_ref"]
    if finding.extra.get("child_pugh_class"):
        payload["child_pugh_class"] = finding.extra["child_pugh_class"]
    if finding.extra.get("child_pugh_score") is not None:
        payload["child_pugh_score"] = finding.extra["child_pugh_score"]
    if finding.extra.get("hepatic_severity"):
        payload["hepatic_severity"] = finding.extra["hepatic_severity"]
    if finding.extra.get("lab_summary"):
        payload["lab_summary"] = finding.extra["lab_summary"]
    if finding.extra.get("family"):
        payload["family"] = finding.extra["family"]
    if finding.extra.get("how_to_adjust"):
        payload["how_to_adjust"] = finding.extra["how_to_adjust"]
    if finding.extra.get("source_family"):
        payload["source_family"] = finding.extra["source_family"]
    if legacy_fields:
        payload.update(legacy_fields)

    if not payload.get("reference_url"):
        for item in finding.evidence:
            if item.reference_url:
                payload["reference_url"] = item.reference_url
                break

    payload["evidence_metadata"] = build_evidence_metadata(payload)
    return payload


def emit_catalog_rule_finding(
    *,
    category: str,
    rule: dict,
    catalog: dict,
    engine: str,
    match_type: str,
    recommendation: str,
    rationale: str,
    severity: str | None = None,
    medication: str | None = None,
    medications: list[str] | None = None,
    display_name: str | None = None,
    legacy_finding_type: str | None = None,
    extra: dict[str, Any] | None = None,
    legacy_fields: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Emit a curated-rule finding and return the legacy dict for engine reports."""
    resolved = resolve_rule_evidence(rule, catalog)
    evidence = evidence_from_rule(rule, catalog)
    metadata = build_evidence_metadata(
        {
            "match_type": match_type,
            "recommendation": recommendation,
            "reference_url": resolved.get("reference_url"),
            "evidence": evidence_list_from_rule(rule, catalog),
            "source": resolved.get("source"),
        },
        resolved,
    )
    finding = emit_finding(
        category=category,
        severity=severity or rule.get("severity", "moderate"),
        recommendation=recommendation,
        rationale=rationale,
        evidence=evidence,
        confidence=normalize_confidence(metadata.get("confidence")),
        medication=medication,
        medications=medications,
        rule_id=rule.get("rule_id"),
        engine=engine,
        match_type=match_type,
        reference_url=resolved.get("reference_url"),
        display_name=display_name,
        legacy_finding_type=legacy_finding_type,
        extra=extra or {},
    )
    return finding_to_legacy_dict(finding, legacy_fields=legacy_fields)


def emit_hepatic_adjustment(
    adjustment: dict,
    *,
    source_family: str | None = None,
) -> dict[str, Any]:
    """Validate a hepatic dose adjustment at emit time and return the legacy adjustment dict."""
    reference_url = adjustment.get("reference_url") or DEFAULT_REFERENCE_URL
    source = adjustment.get("source") or adjustment.get("guideline") or "Child-Pugh hepatic guidance"
    source_type = "label" if adjustment.get("reference_url") else "consensus"
    citation = adjustment.get("how_to_adjust") or adjustment.get("recommendation") or adjustment.get("action")
    evidence = [
        Evidence(
            source=source,
            source_type=source_type,
            reference_url=reference_url,
            citation=citation,
            evidence_excerpt=adjustment.get("label_excerpt"),
            confidence="high" if source_type == "label" else "moderate",
        )
    ]
    finding = emit_finding(
        category="hepatic_dose",
        severity=adjustment.get("severity", "moderate"),
        recommendation=citation or "",
        rationale=adjustment.get("child_pugh_class") or adjustment.get("hepatic_severity") or "hepatic impairment",
        evidence=evidence,
        confidence="high" if source_type == "label" else "moderate",
        medication=adjustment.get("medication") or adjustment.get("matched_ingredient"),
        display_name=adjustment.get("raw_name") or adjustment.get("medication"),
        rule_id=adjustment.get("rule_id"),
        engine="hepatic_dosing",
        match_type=source_family or adjustment.get("source_family") or "hepatic_dose",
        reference_url=reference_url,
        extra={
            "child_pugh_class": adjustment.get("child_pugh_class"),
            "child_pugh_score": adjustment.get("child_pugh_score"),
            "hepatic_severity": adjustment.get("hepatic_severity"),
            "lab_summary": adjustment.get("lab_summary"),
            "family": adjustment.get("family"),
            "how_to_adjust": adjustment.get("how_to_adjust"),
            "source_family": source_family or adjustment.get("source_family"),
            "action": adjustment.get("action"),
        },
    )
    legacy = finding_to_legacy_dict(finding, legacy_fields=dict(adjustment))
    legacy.update({key: value for key, value in adjustment.items() if key not in {"evidence_metadata"}})
    legacy["evidence"] = finding.evidence_dicts()
    legacy["evidence_metadata"] = build_evidence_metadata(legacy)
    if source_family:
        legacy["source_family"] = source_family
    return legacy
