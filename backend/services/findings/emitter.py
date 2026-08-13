"""Evidence-at-emit-time helpers for canonical clinical findings."""

from __future__ import annotations

import re
from typing import Any

from backend.models.finding import DEFAULT_REFERENCE_URL, Evidence, Finding, normalize_confidence
from backend.services.findings.audit import build_audit_metadata
from backend.services.findings.explainability import explainability_from_source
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


def evidence_from_rag(rag: dict | None, *, source_label: str | None = None) -> list[Evidence]:
    """Build canonical Evidence from a retrieved guideline chunk."""
    if not rag:
        return []
    reference_url = rag.get("source_url") or rag.get("reference_url")
    if not reference_url or not str(reference_url).startswith("http"):
        return []
    citation = rag.get("recommendation_hint") or rag.get("excerpt_display") or rag.get("citation")
    excerpt = rag.get("excerpt_display") or rag.get("text")
    source = source_label or rag.get("document_title") or rag.get("society") or "Guideline retrieval"
    return evidence_from_retrieved(
        source=source,
        reference_url=reference_url,
        citation=citation,
        evidence_excerpt=excerpt,
        confidence="moderate",
    )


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
    monitoring: str | None = None,
    follow_up: str | None = None,
    display_name: str | None = None,
    match_type: str | None = None,
    reference_url: str | None = None,
    headline: str | None = None,
    legacy_finding_type: str | None = None,
    therapeutic_alternatives: list[dict] | None = None,
    audit: dict[str, Any] | None = None,
    retrieval: dict[str, Any] | None = None,
    catalog: dict[str, Any] | None = None,
    legacy_fields: dict[str, Any] | None = None,
    extra: dict[str, Any] | None = None,
    evidence_domain: str | None = None,
    evidence_source: str | None = None,
    evidence_document: str | None = None,
    evidence_version: str | None = None,
    evidence_url: str | None = None,
) -> Finding:
    extra_payload = extra or {}
    audit_payload = audit or build_audit_metadata(
        rule_id=rule_id,
        engine=engine,
        match_type=match_type,
        evidence=evidence,
        patient_context=patient_context,
        extra=extra_payload,
        legacy_fields=legacy_fields,
        catalog=catalog,
        retrieval=retrieval,
    )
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
        monitoring=monitoring,
        follow_up=follow_up,
        display_name=display_name,
        match_type=match_type,
        reference_url=reference_url,
        headline=headline,
        legacy_finding_type=legacy_finding_type,
        therapeutic_alternatives=therapeutic_alternatives or [],
        audit=audit_payload,
        extra=extra_payload,
        evidence_domain=evidence_domain,
        evidence_source=evidence_source,
        evidence_document=evidence_document,
        evidence_version=evidence_version,
        evidence_url=evidence_url,
    )
    finding.apply_provenance_defaults()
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
        payload["alternatives"] = finding.therapeutic_alternatives
    if finding.potential_consequence:
        payload["potential_consequence"] = finding.potential_consequence
    if finding.monitoring:
        payload["monitoring"] = finding.monitoring
    if finding.follow_up:
        payload["follow_up"] = finding.follow_up
    if finding.audit:
        payload["audit"] = finding.audit
    if finding.engine:
        payload["engine"] = finding.engine
    if finding.headline:
        payload["headline"] = finding.headline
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
    if finding.extra.get("supporting_references"):
        payload["supporting_references"] = finding.extra["supporting_references"]
    if finding.extra.get("medlineplus_status"):
        payload["medlineplus_status"] = finding.extra["medlineplus_status"]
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
    if finding.extra.get("trigger_display"):
        payload["trigger_display"] = finding.extra["trigger_display"]
    if finding.extra.get("allergy"):
        payload["allergy"] = finding.extra["allergy"]
    if finding.extra.get("pair_label"):
        payload["pair_label"] = finding.extra["pair_label"]
    if finding.extra.get("clinical_significance"):
        payload["clinical_significance"] = finding.extra["clinical_significance"]
    if finding.extra.get("summary"):
        payload["summary"] = finding.extra["summary"]
    if finding.extra.get("risk"):
        payload["risk"] = finding.extra["risk"]
    if finding.extra.get("drug1"):
        payload["drug1"] = finding.extra["drug1"]
    if finding.extra.get("drug2"):
        payload["drug2"] = finding.extra["drug2"]
    if finding.extra.get("drug1_aliases"):
        payload["drug1_aliases"] = finding.extra["drug1_aliases"]
    if finding.extra.get("drug2_aliases"):
        payload["drug2_aliases"] = finding.extra["drug2_aliases"]
    if finding.extra.get("ingredients"):
        payload["ingredients"] = finding.extra["ingredients"]
    if finding.extra.get("recommendation_steps"):
        payload["recommendation_steps"] = finding.extra["recommendation_steps"]
    if finding.extra.get("evidence_summary"):
        payload["evidence_summary"] = finding.extra["evidence_summary"]
    if finding.extra.get("metric_used"):
        payload["metric_used"] = finding.extra["metric_used"]
    if finding.extra.get("renal_value") is not None:
        payload["renal_value"] = finding.extra["renal_value"]
    if finding.extra.get("dialysis_type"):
        payload["dialysis_type"] = finding.extra["dialysis_type"]
    if finding.extra.get("matched_ingredient"):
        payload["matched_ingredient"] = finding.extra["matched_ingredient"]
    if finding.extra.get("resolved_allergen_terms"):
        payload["resolved_allergen_terms"] = finding.extra["resolved_allergen_terms"]
    provenance = finding.resolved_provenance()
    for key in (
        "evidence_domain",
        "evidence_source",
        "evidence_document",
        "evidence_version",
        "evidence_url",
    ):
        value = provenance.get(key)
        if value:
            payload[key] = value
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
    patient_context: dict | None = None,
    extra: dict[str, Any] | None = None,
    legacy_fields: dict[str, Any] | None = None,
    retrieved_evidence: list[Evidence] | None = None,
    retrieval_audit: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Emit a curated-rule finding and return the legacy dict for engine reports."""
    resolved = resolve_rule_evidence(rule, catalog)
    evidence = retrieved_evidence or evidence_from_rule(rule, catalog)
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
    explainability = explainability_from_source(rule)
    if legacy_fields:
        explainability = {
            **explainability,
            **{
                key: value
                for key, value in explainability_from_source(legacy_fields).items()
                if key not in explainability or not explainability.get(key)
            },
        }
    merged_extra = dict(extra or {})
    if rule.get("headline") and "headline" not in merged_extra:
        merged_extra["headline"] = rule.get("headline")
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
        headline=(legacy_fields or {}).get("headline") or rule.get("headline"),
        legacy_finding_type=legacy_finding_type,
        therapeutic_alternatives=explainability.get("therapeutic_alternatives"),
        potential_consequence=explainability.get("potential_consequence"),
        monitoring=explainability.get("monitoring"),
        follow_up=explainability.get("follow_up"),
        patient_context=patient_context,
        catalog=catalog,
        legacy_fields=legacy_fields,
        extra=merged_extra,
        retrieval=retrieval_audit,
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
    excerpt = (
        adjustment.get("label_excerpt")
        or adjustment.get("fda_dailymed_excerpt")
        or adjustment.get("evidence_excerpt")
    )
    citation = (
        adjustment.get("how_to_adjust")
        or adjustment.get("recommendation")
        or adjustment.get("action")
        or excerpt
    )
    evidence = [
        Evidence(
            source=source,
            source_type=source_type,
            reference_url=reference_url,
            citation=citation,
            evidence_excerpt=excerpt,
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
        **{
            key: value
            for key, value in explainability_from_source(adjustment).items()
            if key in {"potential_consequence", "monitoring", "follow_up", "therapeutic_alternatives"}
        },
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
        legacy_fields=dict(adjustment),
    )
    legacy = finding_to_legacy_dict(finding, legacy_fields=dict(adjustment))
    legacy.update({key: value for key, value in adjustment.items() if key not in {"evidence_metadata"}})
    legacy["evidence"] = finding.evidence_dicts()
    legacy["evidence_metadata"] = build_evidence_metadata(legacy)
    if source_family:
        legacy["source_family"] = source_family
    return legacy


def emit_geriatric_adjustment(
    adjustment: dict,
    *,
    source_family: str | None = None,
) -> dict[str, Any]:
    """Validate a geriatric label dose finding at emit time and return the legacy adjustment dict."""
    reference_url = adjustment.get("reference_url") or DEFAULT_REFERENCE_URL
    source = adjustment.get("source") or adjustment.get("guideline") or "FDA geriatric use"
    source_type = "label" if adjustment.get("reference_url") or adjustment.get("label_parsed_from_fda") else "consensus"
    citation = adjustment.get("how_to_adjust") or adjustment.get("recommendation") or adjustment.get("action")
    dose_check = adjustment.get("dose_check") or {}
    rationale = dose_check.get("note") or adjustment.get("max_recommended_dose") or "geriatric dose limit"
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
        category="geriatric_safety",
        severity=adjustment.get("severity", "moderate"),
        recommendation=citation or "",
        rationale=rationale,
        evidence=evidence,
        confidence="high" if source_type == "label" else "moderate",
        medication=adjustment.get("medication") or adjustment.get("matched_ingredient"),
        display_name=adjustment.get("raw_name") or adjustment.get("medication"),
        rule_id=adjustment.get("rule_id"),
        engine="geriatric_safety",
        match_type=source_family or adjustment.get("source_family") or "geriatric_label",
        reference_url=reference_url,
        legacy_finding_type="geriatric_safety",
        **{
            key: value
            for key, value in explainability_from_source(adjustment).items()
            if key in {"potential_consequence", "monitoring", "follow_up", "therapeutic_alternatives"}
        },
        extra={
            "criterion": "label",
            "family": adjustment.get("family"),
            "how_to_adjust": adjustment.get("how_to_adjust"),
            "max_recommended_dose": adjustment.get("max_recommended_dose"),
            "dose_check": dose_check,
            "action": adjustment.get("action"),
            "source_family": source_family or adjustment.get("source_family"),
        },
        legacy_fields=dict(adjustment),
    )
    legacy = finding_to_legacy_dict(finding, legacy_fields=dict(adjustment))
    legacy.update({key: value for key, value in adjustment.items() if key not in {"evidence_metadata"}})
    legacy["evidence"] = finding.evidence_dicts()
    legacy["evidence_metadata"] = build_evidence_metadata(legacy)
    legacy["criterion"] = "label"
    if source_family:
        legacy["source_family"] = source_family
    return legacy


def emit_renal_adjustment(
    adjustment: dict,
    *,
    source_family: str | None = None,
) -> dict[str, Any]:
    """Validate a renal dose adjustment at emit time and return the legacy adjustment dict."""
    reference_url = adjustment.get("reference_url") or DEFAULT_REFERENCE_URL
    source = adjustment.get("source") or adjustment.get("guideline") or "FDA renal dosing"
    citation = adjustment.get("how_to_adjust") or adjustment.get("recommendation") or adjustment.get("action")
    renal_value = adjustment.get("renal_value")
    metric = adjustment.get("metric_used") or "egfr"
    if renal_value is not None:
        rationale = f"{metric} {renal_value:g}"
    elif adjustment.get("dialysis_type"):
        rationale = f"dialysis ({adjustment['dialysis_type']})"
    else:
        rationale = "renal impairment"
    evidence = [
        Evidence(
            source=source,
            source_type="label" if adjustment.get("reference_url") else "consensus",
            reference_url=reference_url,
            citation=citation,
            evidence_excerpt=adjustment.get("label_excerpt"),
            confidence="high" if adjustment.get("reference_url") else "moderate",
        )
    ]
    action = (adjustment.get("action") or "").lower()
    legacy_type = (
        "renal_impairment"
        if action in {"contraindicated", "avoid", "avoid_or_tdm"}
        else "renal_dose_adjustment"
    )
    finding = emit_finding(
        category="renal_dose",
        severity=adjustment.get("severity", "moderate"),
        recommendation=citation or "",
        rationale=rationale,
        evidence=evidence,
        confidence="high" if adjustment.get("reference_url") else "moderate",
        medication=adjustment.get("medication") or adjustment.get("matched_ingredient"),
        display_name=adjustment.get("raw_name") or adjustment.get("medication"),
        rule_id=adjustment.get("rule_id"),
        engine="renal_dosing",
        match_type=source_family or adjustment.get("source_family") or "renal_dose",
        reference_url=reference_url,
        legacy_finding_type=legacy_type,
        **{
            key: value
            for key, value in explainability_from_source(adjustment).items()
            if key in {"potential_consequence", "monitoring", "follow_up", "therapeutic_alternatives"}
        },
        extra={
            "family": adjustment.get("family"),
            "how_to_adjust": adjustment.get("how_to_adjust"),
            "source_family": source_family or adjustment.get("source_family"),
            "action": adjustment.get("action"),
            "metric_used": adjustment.get("metric_used"),
            "renal_value": adjustment.get("renal_value"),
            "dialysis_type": adjustment.get("dialysis_type"),
            "matched_ingredient": adjustment.get("matched_ingredient"),
        },
        legacy_fields=dict(adjustment),
    )
    legacy = finding_to_legacy_dict(finding, legacy_fields=dict(adjustment))
    legacy.update({key: value for key, value in adjustment.items() if key not in {"evidence_metadata"}})
    legacy["evidence"] = finding.evidence_dicts()
    legacy["evidence_metadata"] = build_evidence_metadata(legacy)
    if source_family:
        legacy["source_family"] = source_family
    return legacy


def emit_allergy_finding(entry: dict, *, caution: bool = False) -> dict[str, Any]:
    """Validate an allergy conflict/caution at emit time."""
    from backend.models.evidence_domains import EvidenceDomain, EvidenceSource

    reference_url = entry.get("reference_url") or DEFAULT_REFERENCE_URL
    recommendation = entry.get("recommendation") or ""
    label_excerpt = entry.get("label_excerpt")
    if not isinstance(label_excerpt, str) or not label_excerpt.strip():
        evidence_field = entry.get("evidence")
        label_excerpt = evidence_field if isinstance(evidence_field, str) else None
    source = entry.get("source") or "Allergy screen"
    match_type = entry.get("match_type") or ("allergy_caution" if caution else "allergy_conflict")
    source_type = "curated" if "catalog" in source.lower() else "label"
    if match_type == "openfda_label":
        source_type = "label"
    if match_type == "medlineplus_allergy" or "medlineplus" in source.lower():
        source_type = "retrieved"
    section = entry.get("section")
    identity_mechanism = entry.get("identity_mechanism") or (
        entry.get("matched_value")
        if match_type in {"ingredient", "ingredient_rxcui"} and label_excerpt
        else None
    )
    explicit_source = str(entry.get("evidence_source") or "").strip()
    medlineplus_primary = (
        explicit_source.lower() == "medlineplus"
        or match_type == "medlineplus_allergy"
        or (
            "medlineplus" in source.lower()
            and match_type == "medlineplus_allergy"
        )
    )
    # Primary: DailyMed when present; MedlinePlus-only findings keep MedlinePlus primary.
    if medlineplus_primary:
        primary_source = "MedlinePlus"
        primary_source_type = "retrieved"
        provenance_source = EvidenceSource.MEDLINEPLUS
    elif label_excerpt and (
        "dailymed" in source.lower()
        or "fda" in source.lower()
        or match_type in {"ingredient", "ingredient_rxcui", "dailymed_label"}
    ):
        primary_source = "FDA DailyMed SPL"
        primary_source_type = "label"
        provenance_source = EvidenceSource.DAILYMED
    else:
        primary_source = source
        primary_source_type = source_type
        provenance_source = (
            EvidenceSource.MEDLINEPLUS
            if "medlineplus" in primary_source.lower()
            else EvidenceSource.DAILYMED
        )
    evidence_items = [
        Evidence(
            source=primary_source,
            source_type=primary_source_type,
            reference_url=reference_url,
            citation=recommendation,
            evidence_excerpt=label_excerpt,
            confidence=normalize_confidence(entry.get("confidence") or ("moderate" if caution else "high")),
            section=section,
            role="primary" if medlineplus_primary else None,
        )
    ]
    if identity_mechanism and primary_source != "RxNorm ingredient identity":
        evidence_items.append(
            Evidence(
                source="RxNorm ingredient identity",
                source_type="curated",
                reference_url=reference_url,
                citation=(
                    f"Same-ingredient identity: allergen matches medication "
                    f"ingredient '{identity_mechanism}'."
                ),
                evidence_excerpt=None,
                confidence="high",
                section="Ingredient identity",
            )
        )
    # MedlinePlus supporting patient education when DailyMed (or identity) is primary.
    supporting_references = list(entry.get("supporting_references") or [])
    if medlineplus_primary:
        supporting_references = []
    for ref in supporting_references:
        if not isinstance(ref, dict):
            continue
        ref_url = ref.get("url") or ref.get("reference_url")
        if not ref_url:
            continue
        evidence_items.append(
            Evidence(
                source=ref.get("source") or "MedlinePlus",
                source_type="retrieved",
                reference_url=ref_url,
                citation=ref.get("title") or "Patient drug information",
                evidence_excerpt=ref.get("excerpt"),
                confidence="moderate",
                section=ref.get("section") or "Patient drug information",
                role=ref.get("role") or "patient_education",
                document_title=ref.get("title") or ref.get("document_title"),
            )
        )
    medlineplus_status = entry.get("medlineplus_status") or (
        "supports" if supporting_references or medlineplus_primary else "unavailable"
    )
    finding = emit_finding(
        category="allergy",
        severity=entry.get("severity") or ("moderate" if caution else "high"),
        recommendation=recommendation,
        rationale=entry.get("allergy") or "Documented allergy",
        evidence=evidence_items,
        confidence=normalize_confidence(entry.get("confidence") or ("moderate" if caution else "high")),
        medication=entry.get("medication"),
        display_name=entry.get("raw_name") or entry.get("medication"),
        rule_id=entry.get("rule_id"),
        engine="allergies",
        match_type=match_type,
        reference_url=reference_url,
        evidence_domain=entry.get("evidence_domain") or EvidenceDomain.MEDICATION_SAFETY,
        evidence_source=provenance_source,
        evidence_url=entry.get("evidence_url") or reference_url,
        legacy_finding_type="allergy_caution" if caution else "allergy_conflict",
        **{
            key: value
            for key, value in explainability_from_source(entry).items()
            if key in {"potential_consequence", "monitoring", "follow_up", "therapeutic_alternatives"}
        },
        extra={
            "allergy": entry.get("allergy"),
            "matched_value": entry.get("matched_value"),
            "resolved_allergen_terms": entry.get("resolved_allergen_terms"),
            "section": section,
            "label_excerpt": label_excerpt,
            "allergy_caution": caution,
            "identity_mechanism": identity_mechanism,
            "supporting_references": supporting_references,
            "medlineplus_status": medlineplus_status,
        },
        legacy_fields=dict(entry),
    )
    legacy = finding_to_legacy_dict(finding, legacy_fields=dict(entry))
    legacy.update({key: value for key, value in entry.items() if key not in {"evidence_metadata"}})
    legacy["evidence"] = finding.evidence_dicts()
    legacy["evidence_metadata"] = build_evidence_metadata(legacy)
    legacy["supporting_references"] = supporting_references
    legacy["medlineplus_status"] = medlineplus_status
    # Domain stays Medication Safety; primary source is DailyMed or MedlinePlus (OR path).
    legacy["evidence_source"] = provenance_source
    legacy["evidence_domain"] = EvidenceDomain.MEDICATION_SAFETY
    return legacy


def emit_interaction_finding(
    interaction: dict,
    *,
    pair_matches: list[dict] | None = None,
) -> dict[str, Any]:
    """Validate an interaction pair finding at emit time."""
    pair_matches = pair_matches or []
    reference_url = interaction.get("reference_url") or DEFAULT_REFERENCE_URL
    recommendation = interaction.get("recommendation") or interaction.get("summary") or "Review the interaction."
    # Prefer clinically meaningful label sentences over bare Examples lists.
    ranked_matches = sorted(
        pair_matches,
        key=lambda item: (
            1 if str(item.get("full_evidence") or "").lower().startswith("examples") else 0,
            -int(item.get("match_quality") or 0),
        ),
    )
    top_match = ranked_matches[0] if ranked_matches else {}
    excerpt = top_match.get("full_evidence") or top_match.get("evidence_summary")
    if isinstance(excerpt, str) and re.match(r"^examples?\b", excerpt.strip(), re.I):
        for candidate in ranked_matches[1:]:
            alt = candidate.get("full_evidence") or candidate.get("evidence_summary")
            if isinstance(alt, str) and alt.strip() and not re.match(r"^examples?\b", alt.strip(), re.I):
                excerpt = alt
                top_match = candidate
                break
    summary = interaction.get("evidence_summary") or top_match.get("evidence_summary")
    section = top_match.get("section")
    source = interaction.get("source") or "FDA DailyMed"
    lower = source.lower()
    if any(
        token in lower
        for token in (
            "openfda",
            "fda label",
            "pharmacist-curated",
            "pharmacist curated",
            "lexicomp",
            "uptodate",
            "curated interaction",
        )
    ):
        source = "FDA DailyMed"
    elif "dailymed" in (reference_url or "").lower():
        source = "FDA DailyMed"
    finding = emit_finding(
        category="interaction",
        severity=interaction.get("severity", "moderate"),
        recommendation=recommendation,
        rationale=interaction.get("clinical_significance") or interaction.get("summary") or recommendation,
        evidence=[
            Evidence(
                source=source,
                source_type="label",
                reference_url=reference_url,
                citation=summary or recommendation,
                evidence_excerpt=excerpt,
                confidence="high" if interaction.get("severity") == "high" else "moderate",
                section=section,
            )
        ],
        confidence="high" if interaction.get("severity") == "high" else "moderate",
        medication=interaction.get("drug1"),
        medications=[interaction.get("drug1"), interaction.get("drug2")],
        engine="interactions",
        match_type="interaction",
        reference_url=reference_url,
        headline=interaction.get("pair_label") or "Interaction",
        **{
            key: value
            for key, value in explainability_from_source(interaction).items()
            if key in {"potential_consequence", "monitoring", "follow_up", "therapeutic_alternatives"}
        },
        extra={
            "pair_label": interaction.get("pair_label"),
            "clinical_significance": interaction.get("clinical_significance"),
            "summary": interaction.get("summary"),
            "risk": interaction.get("risk"),
            "drug1": interaction.get("drug1"),
            "drug2": interaction.get("drug2"),
            "drug1_aliases": interaction.get("drug1_aliases"),
            "drug2_aliases": interaction.get("drug2_aliases"),
            "ingredients": interaction.get("ingredients"),
            "recommendation_steps": interaction.get("recommendation_steps"),
            "evidence_summary": summary,
        },
        legacy_fields=dict(interaction),
    )
    legacy = finding_to_legacy_dict(finding, legacy_fields=dict(interaction))
    legacy.update({key: value for key, value in interaction.items() if key not in {"evidence_metadata"}})
    legacy["evidence"] = finding.evidence_dicts()
    legacy["evidence_metadata"] = build_evidence_metadata(legacy)
    return legacy
