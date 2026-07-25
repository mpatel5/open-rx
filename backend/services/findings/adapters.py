"""Adapters from engine outputs to canonical Finding objects."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Evidence, Finding, normalize_confidence
from backend.services.findings.audit import audit_from_legacy
from backend.services.findings.explainability import explainability_kwargs
from backend.services.reports.hepatic_dosing import _hepatic_adjustments

DEFAULT_REFERENCE_URL = "https://dailymed.nlm.nih.gov/"


def _provenance_from_entry(entry: dict) -> dict[str, Any]:
    return {
        "evidence_domain": entry.get("evidence_domain"),
        "evidence_source": entry.get("evidence_source"),
        "evidence_document": entry.get("evidence_document"),
        "evidence_version": entry.get("evidence_version"),
        "evidence_url": entry.get("evidence_url"),
    }


def _finalize_finding(finding: Finding, entry: dict | None = None) -> Finding:
    """Attach explicit provenance from a legacy entry, then fill defaults."""
    if entry:
        for key, value in _provenance_from_entry(entry).items():
            if value and not getattr(finding, key, None):
                setattr(finding, key, value)
    return finding.apply_provenance_defaults()


def _source_type_from_match(match_type: str | None, fallback: str = "label") -> str:
    match = (match_type or "").lower()
    if match in {"lactmed_record", "mothertobaby_record", "guideline_rag"}:
        return "retrieved"
    if match in {"deprescribing_rule", "guideline_optimizer_rule", "curated_rule"}:
        return "guideline"
    if match in {
        "label_lactation",
        "label_contraindication",
        "dailymed_label",
        "dailymed_pregnancy",
    }:
        return "label"
    if fallback in {"label", "retrieved", "curated", "guideline", "consensus", "calculator"}:
        return fallback
    return "curated"


def _evidence_from_dict(
    item: dict,
    *,
    default_source: str,
    default_source_type: str = "label",
    fallback_url: str | None = None,
) -> Evidence:
    metadata = item.get("evidence_metadata") or {}
    reference_url = (
        item.get("reference_url")
        or metadata.get("reference_url")
        or fallback_url
        or DEFAULT_REFERENCE_URL
    )
    excerpt = (
        item.get("evidence_excerpt")
        or metadata.get("evidence_excerpt")
        or item.get("fda_dailymed_excerpt")
        or item.get("label_excerpt")
    )
    citation = (
        item.get("citation")
        or metadata.get("citation")
        or item.get("how_to_adjust")
        or excerpt
    )
    return Evidence(
        source=item.get("source") or metadata.get("source") or default_source,
        source_type=item.get("source_type") or metadata.get("source_type") or _source_type_from_match(
            item.get("type") or item.get("match_type"),
            default_source_type,
        ),
        reference_url=reference_url,
        citation=citation,
        evidence_excerpt=excerpt,
        retrieved_at=item.get("retrieved_at") or metadata.get("retrieved_at"),
        last_updated=item.get("last_updated") or metadata.get("last_updated") or metadata.get("last_reviewed"),
        confidence=item.get("confidence") or metadata.get("confidence") or "unknown",
        section=item.get("section") or metadata.get("section"),
    )


def _confidence_from_finding(item: dict, evidence: list[Evidence]) -> str:
    metadata = item.get("evidence_metadata") or {}
    if metadata.get("confidence"):
        return normalize_confidence(metadata["confidence"])
    for entry in evidence:
        if entry.confidence in {"high", "moderate", "low"}:
            return normalize_confidence(entry.confidence)
    return "moderate"


def _legacy_evidence_payloads(entry: dict) -> list[dict]:
    raw = entry.get("evidence")
    if isinstance(raw, list):
        return raw if raw else [entry]
    if isinstance(raw, dict):
        return [raw]
    return [entry]


def adapt_contraindication_report(report: dict | None) -> list[Finding]:
    findings: list[Finding] = []
    for entry in (report or {}).get("contraindications") or []:
        evidence_items = [
            _evidence_from_dict(
                item,
                default_source=entry.get("source") or "FDA label",
                default_source_type="label",
                fallback_url=entry.get("reference_url"),
            )
            for item in (entry.get("evidence") or [{}])
        ]
        matched = entry.get("matched_condition") or "contraindication"
        category = "pregnancy" if matched.startswith("pregnancy") or matched == "pregnancy" else "contraindication"
        findings.append(_finalize_finding(Finding(
            category=category,
            severity=entry.get("severity") or "high",
            recommendation=entry.get("recommendation") or "",
            rationale=entry.get("trigger_display") or matched.replace("_", " "),
            evidence=evidence_items,
            confidence=_confidence_from_finding(entry, evidence_items),
            medication=entry.get("medication"),
            display_name=entry.get("raw_name") or entry.get("medication"),
            rule_id=entry.get("rule_id"),
            engine="contraindications",
            match_type=entry.get("match_type") or "curated_rule",
            reference_url=entry.get("reference_url"),
            finding_id=entry.get("issue_id") or entry.get("finding_id"),
            legacy_finding_type="contraindication" if category == "contraindication" else "pregnancy_safety",
            extra={"evidence_metadata": entry.get("evidence_metadata")},
            **explainability_kwargs(entry),
            audit=audit_from_legacy(entry, engine="contraindications", evidence=evidence_items),
        ), entry))
    return findings


def adapt_renal_dose_report(dose_adjustment_report: dict | None) -> list[Finding]:
    renal = (dose_adjustment_report or {}).get("renal") or {}
    renal_function = renal.get("renal_function") or {}
    egfr = renal_function.get("egfr")
    findings: list[Finding] = []
    for adjustment in renal.get("adjustments") or []:
        evidence_items = [
            _evidence_from_dict(
                adjustment,
                default_source=adjustment.get("source") or "FDA renal dosing",
                default_source_type="label",
                fallback_url=adjustment.get("reference_url"),
            )
        ]
        rationale = f"eGFR {egfr:g}" if egfr is not None else "Renal impairment"
        findings.append(_finalize_finding(Finding(
            category="renal_dose",
            severity=adjustment.get("severity") or "moderate",
            recommendation=adjustment.get("how_to_adjust") or adjustment.get("recommendation") or adjustment.get("action") or "",
            rationale=rationale,
            evidence=evidence_items,
            confidence=_confidence_from_finding(adjustment, evidence_items),
            medication=adjustment.get("medication") or adjustment.get("matched_ingredient"),
            display_name=adjustment.get("raw_name") or adjustment.get("medication"),
            rule_id=adjustment.get("rule_id"),
            engine="renal_dosing",
            match_type="renal_dose",
            reference_url=adjustment.get("reference_url"),
            finding_id=adjustment.get("issue_id") or adjustment.get("finding_id"),
            legacy_finding_type="renal_impairment"
            if (adjustment.get("action") or "").lower() in {"contraindicated", "avoid"}
            else "renal_dose_adjustment",
            **explainability_kwargs(adjustment),
            audit=audit_from_legacy(adjustment, engine="renal_dosing", evidence=evidence_items),
        ), adjustment))
    return findings


def adapt_hepatic_dose_report(dose_adjustment_report: dict | None) -> list[Finding]:
    findings: list[Finding] = []
    for item in _hepatic_adjustments(dose_adjustment_report):
        evidence_items = [
            _evidence_from_dict(
                item,
                default_source=item.get("source") or item.get("guideline") or "Child-Pugh hepatic guidance",
                default_source_type="label" if item.get("reference_url") else "consensus",
                fallback_url=item.get("reference_url"),
            )
        ]
        rule_id = item.get("rule_id") or f"hepatic_{item.get('medication') or 'medication'}"
        findings.append(_finalize_finding(Finding(
            category="hepatic_dose",
            severity=item.get("severity") or "moderate",
            recommendation=item.get("how_to_adjust") or item.get("recommendation") or item.get("action") or "",
            rationale=item.get("child_pugh_class") or item.get("hepatic_severity") or "hepatic impairment",
            evidence=evidence_items,
            confidence=_confidence_from_finding(item, evidence_items),
            medication=item.get("medication") or item.get("matched_ingredient"),
            display_name=item.get("raw_name") or item.get("medication"),
            rule_id=rule_id,
            engine="hepatic_dosing",
            match_type=item.get("source_family") or "hepatic_dose",
            reference_url=item.get("reference_url"),
            finding_id=str(rule_id).upper(),
            extra={"child_pugh_class": item.get("child_pugh_class")},
            **explainability_kwargs(item),
            audit=audit_from_legacy(item, engine="hepatic_dosing", evidence=evidence_items),
        ), item))
    return findings


def adapt_pregnancy_dose_report(dose_adjustment_report: dict | None) -> list[Finding]:
    """Adapt pregnancy dose-adjustment block — NOT reproductive safety (pregnancy_report)."""
    pregnancy = (dose_adjustment_report or {}).get("pregnancy_dose") or {}
    trimester = pregnancy.get("pregnancy_trimester")
    findings: list[Finding] = []
    for adjustment in pregnancy.get("adjustments") or []:
        evidence_items = [
            _evidence_from_dict(
                adjustment,
                default_source=adjustment.get("source") or adjustment.get("guideline") or "Pregnancy dose guidance",
                default_source_type="label" if adjustment.get("reference_url") else "consensus",
                fallback_url=adjustment.get("reference_url"),
            )
        ]
        rule_id = adjustment.get("rule_id") or f"pregnancy_dose_{adjustment.get('medication') or 'medication'}"
        rationale = "pregnancy"
        if trimester is not None:
            rationale = f"pregnancy trimester {trimester}"
        elif adjustment.get("pregnancy_trimester") is not None:
            rationale = f"pregnancy trimester {adjustment.get('pregnancy_trimester')}"
        findings.append(_finalize_finding(Finding(
            category="pregnancy_dose",
            severity=adjustment.get("severity") or "moderate",
            recommendation=adjustment.get("how_to_adjust") or adjustment.get("recommendation") or adjustment.get("action") or "",
            rationale=rationale,
            evidence=evidence_items,
            confidence=_confidence_from_finding(adjustment, evidence_items),
            medication=adjustment.get("medication") or adjustment.get("matched_ingredient"),
            display_name=adjustment.get("raw_name") or adjustment.get("medication"),
            rule_id=rule_id,
            engine="pregnancy_dose_adjustment",
            match_type="pregnancy_dose_rule",
            reference_url=adjustment.get("reference_url"),
            finding_id=str(rule_id).upper(),
            legacy_finding_type="pregnancy_dose_adjustment",
            extra={"pregnancy_trimester": adjustment.get("pregnancy_trimester") or trimester},
            **explainability_kwargs(adjustment),
            audit=audit_from_legacy(adjustment, engine="pregnancy_dose_adjustment", evidence=evidence_items),
        ), adjustment))
    return findings


def adapt_pregnancy_report(report: dict | None) -> list[Finding]:
    """Reproductive safety findings — NOT pregnancy dose adjustments."""
    findings: list[Finding] = []
    for entry in (report or {}).get("findings") or []:
        evidence_items = [
            _evidence_from_dict(
                item if isinstance(item, dict) else entry,
                default_source=entry.get("source") or "Pregnancy safety",
                default_source_type=_source_type_from_match(entry.get("match_type"), "retrieved"),
                fallback_url=entry.get("reference_url"),
            )
            for item in _legacy_evidence_payloads(entry)
        ]
        # Deduplicate by reference URL while preserving order.
        deduped: list[Evidence] = []
        seen_urls: set[str] = set()
        for item in evidence_items:
            key = str(item.reference_url or "").lower()
            if key and key in seen_urls:
                continue
            if key:
                seen_urls.add(key)
            deduped.append(item)
        evidence_items = deduped or evidence_items
        rule_id = entry.get("rule_id") or f"pregnancy_{entry.get('medication') or 'medication'}"
        extra = {"evidence_metadata": entry.get("evidence_metadata")}
        if entry.get("dailymed"):
            extra["dailymed"] = entry["dailymed"]
        if entry.get("mothertobaby"):
            extra["mothertobaby"] = entry["mothertobaby"]
        findings.append(_finalize_finding(Finding(
            category="pregnancy",
            severity=entry.get("severity") or "moderate",
            recommendation=entry.get("recommendation") or "",
            rationale=entry.get("matched_condition") or "pregnancy",
            evidence=evidence_items,
            confidence=_confidence_from_finding(entry, evidence_items),
            medication=entry.get("medication"),
            display_name=entry.get("raw_name") or entry.get("medication"),
            rule_id=rule_id,
            engine="pregnancy_dosing",
            match_type=entry.get("match_type"),
            reference_url=entry.get("reference_url"),
            finding_id=str(rule_id).upper(),
            legacy_finding_type="pregnancy_safety",
            extra=extra,
            **explainability_kwargs(entry),
            audit=audit_from_legacy(entry, engine="pregnancy_dosing", evidence=evidence_items),
        ), entry))
    return findings


def adapt_lactation_report(report: dict | None) -> list[Finding]:
    findings: list[Finding] = []
    for entry in (report or {}).get("findings") or []:
        evidence_items = [
            _evidence_from_dict(
                item if isinstance(item, dict) else entry,
                default_source=entry.get("source") or "Lactation safety",
                default_source_type=_source_type_from_match(entry.get("match_type"), "retrieved"),
                fallback_url=entry.get("reference_url"),
            )
            for item in _legacy_evidence_payloads(entry)
        ]
        deduped: list[Evidence] = []
        seen_urls: set[str] = set()
        for item in evidence_items:
            key = str(item.reference_url or "").lower()
            if key and key in seen_urls:
                continue
            if key:
                seen_urls.add(key)
            deduped.append(item)
        evidence_items = deduped or evidence_items
        rule_id = entry.get("rule_id") or f"lactation_{entry.get('medication') or 'medication'}"
        extra = {"evidence_metadata": entry.get("evidence_metadata")}
        if entry.get("lactmed"):
            extra["lactmed"] = entry["lactmed"]
        if entry.get("mothertobaby"):
            extra["mothertobaby"] = entry["mothertobaby"]
        if entry.get("rag"):
            extra["rag"] = entry["rag"]
        if entry.get("supporting_sources"):
            extra["supporting_sources"] = entry["supporting_sources"]
        if entry.get("primary_source"):
            extra["primary_source"] = entry["primary_source"]
        if entry.get("guidance_theme"):
            extra["guidance_theme"] = entry["guidance_theme"]
        findings.append(_finalize_finding(Finding(
            category="lactation",
            severity=entry.get("severity") or "moderate",
            recommendation=entry.get("recommendation") or "",
            rationale=entry.get("matched_condition") or "breastfeeding",
            evidence=evidence_items,
            confidence=_confidence_from_finding(entry, evidence_items),
            medication=entry.get("medication"),
            display_name=entry.get("raw_name") or entry.get("medication"),
            rule_id=rule_id,
            engine="lactation",
            match_type=entry.get("match_type"),
            reference_url=entry.get("reference_url"),
            finding_id=str(rule_id).upper(),
            legacy_finding_type="lactation_safety",
            extra=extra,
            **explainability_kwargs(entry),
            audit=audit_from_legacy(entry, engine="lactation", evidence=evidence_items),
        ), entry))
    return findings


def adapt_deprescribing_report(report: dict | None) -> list[Finding]:
    findings: list[Finding] = []
    for entry in (report or {}).get("findings") or []:
        evidence_items = [
            _evidence_from_dict(
                entry,
                default_source=entry.get("source") or "Deprescribing catalog",
                default_source_type="guideline",
                fallback_url=entry.get("reference_url"),
            )
            for _ in (entry.get("evidence") or [entry])
        ]
        rule_id = entry.get("rule_id") or "deprescribing"
        meds = entry.get("matched_medications") or []
        findings.append(_finalize_finding(Finding(
            category="deprescribing",
            severity=entry.get("severity") or "moderate",
            recommendation=entry.get("recommendation") or "",
            rationale=entry.get("reason") or "",
            evidence=evidence_items,
            confidence=_confidence_from_finding(entry, evidence_items),
            medication=meds[0] if len(meds) == 1 else None,
            medications=meds or None,
            rule_id=rule_id,
            engine="deprescribing",
            match_type=entry.get("match_type") or "deprescribing_rule",
            reference_url=entry.get("reference_url"),
            finding_id=str(rule_id).upper(),
            legacy_finding_type="deprescribing",
            extra={
                "action": entry.get("action"),
                "evidence_metadata": entry.get("evidence_metadata"),
            },
            **explainability_kwargs(entry),
            audit=audit_from_legacy(entry, engine="deprescribing", evidence=evidence_items),
        ), entry))
    return findings


def adapt_geriatric_safety_report(report: dict | None) -> list[Finding]:
    findings: list[Finding] = []
    for entry in (report or {}).get("findings") or []:
        evidence_items = [
            _evidence_from_dict(
                entry,
                default_source=entry.get("source") or "Geriatric safety catalog",
                default_source_type="guideline" if entry.get("criterion") != "label" else "label",
                fallback_url=entry.get("reference_url"),
            )
            for _ in (entry.get("evidence") or [entry])
        ]
        rule_id = entry.get("rule_id") or "geriatric_safety"
        meds = entry.get("matched_medications") or []
        findings.append(_finalize_finding(Finding(
            category="geriatric_safety",
            severity=entry.get("severity") or "moderate",
            recommendation=entry.get("recommendation") or entry.get("how_to_adjust") or "",
            rationale=entry.get("reason") or entry.get("rationale") or "",
            evidence=evidence_items,
            confidence=_confidence_from_finding(entry, evidence_items),
            medication=meds[0] if len(meds) == 1 else entry.get("medication"),
            medications=meds or None,
            rule_id=rule_id,
            engine="geriatric_safety",
            match_type=entry.get("match_type") or "geriatric_safety_rule",
            reference_url=entry.get("reference_url"),
            finding_id=str(rule_id).upper(),
            legacy_finding_type="geriatric_safety",
            extra={
                "action": entry.get("action"),
                "criterion": entry.get("criterion"),
                "evidence_metadata": entry.get("evidence_metadata"),
            },
            **explainability_kwargs(entry),
            audit=audit_from_legacy(entry, engine="geriatric_safety", evidence=evidence_items),
        ), entry))
    return findings


def adapt_guideline_gap_report(report: dict | None) -> list[Finding]:
    findings: list[Finding] = []
    for entry in (report or {}).get("findings") or []:
        if entry.get("rule_type") == "deprescribing":
            continue
        rule_type = entry.get("rule_type") or "guideline_optimization"
        category = "guideline_gap" if rule_type == "guideline_gap" else "guideline_optimization"
        evidence_items = [
            _evidence_from_dict(
                item,
                default_source=entry.get("guideline") or entry.get("source") or "Guideline optimizer",
                default_source_type="retrieved" if item.get("source_url") else "guideline",
                fallback_url=entry.get("reference_url") or item.get("source_url"),
            )
            for item in _legacy_evidence_payloads(entry)
        ]
        rule_id = entry.get("rule_id") or "guideline"
        meds = entry.get("matched_medications") or []
        findings.append(_finalize_finding(Finding(
            category=category,
            severity=entry.get("severity") or "moderate",
            recommendation=entry.get("recommendation") or "",
            rationale=entry.get("reason") or "",
            evidence=evidence_items,
            confidence=_confidence_from_finding(entry, evidence_items),
            medication=meds[0] if len(meds) == 1 else None,
            medications=meds or None,
            rule_id=rule_id,
            engine="guidelines",
            match_type=entry.get("match_type") or "guideline_optimizer_rule",
            reference_url=entry.get("reference_url"),
            headline=entry.get("headline"),
            finding_id=str(rule_id).upper(),
            legacy_finding_type=category,
            extra={
                "guideline": entry.get("guideline"),
                "document_id": entry.get("document_id"),
                "route_id": entry.get("route_id"),
                "rule_type": rule_type,
                "evidence_metadata": entry.get("evidence_metadata"),
            },
            **explainability_kwargs(entry),
            audit=audit_from_legacy(entry, engine="guidelines", evidence=evidence_items),
        ), entry))
    return findings


def adapt_interaction_report(report: dict | None) -> list[Finding]:
    findings: list[Finding] = []
    seen_pairs: set[tuple[str, str]] = set()
    for entry in (report or {}).get("interactions") or []:
        drug1 = entry.get("drug1") or ""
        drug2 = entry.get("drug2") or ""
        pair = tuple(sorted([drug1.lower(), drug2.lower()]))
        if not pair[0] or pair in seen_pairs:
            continue
        seen_pairs.add(pair)
        evidence_items = [
            _evidence_from_dict(
                entry,
                default_source=entry.get("source") or "FDA label",
                default_source_type="label",
                fallback_url=entry.get("reference_url"),
            )
        ]
        findings.append(_finalize_finding(Finding(
            category="interaction",
            severity=entry.get("severity") or "moderate",
            recommendation=entry.get("recommendation") or entry.get("summary") or "Review the interaction.",
            rationale=entry.get("clinical_significance") or entry.get("summary") or f"Interacts with {drug2}",
            evidence=evidence_items,
            confidence=_confidence_from_finding(entry, evidence_items),
            medication=drug1,
            medications=[drug1, drug2],
            engine="interactions",
            match_type="interaction",
            reference_url=entry.get("reference_url"),
            finding_id=entry.get("issue_id") or entry.get("finding_id"),
            headline=entry.get("pair_label") or "Interaction",
            extra={
                "pair_label": entry.get("pair_label"),
                "drug1": drug1,
                "drug2": drug2,
            },
            **explainability_kwargs(entry),
            audit=audit_from_legacy(entry, engine="interactions", evidence=evidence_items),
        ), entry))
    return findings


def adapt_allergy_report(report: dict | None) -> list[Finding]:
    findings: list[Finding] = []

    def _append(entry: dict, *, caution: bool) -> None:
        evidence_items = [
            _evidence_from_dict(
                entry,
                default_source=entry.get("source") or "Allergy screen",
                default_source_type="label",
                fallback_url=entry.get("reference_url"),
            )
        ]
        for ref in entry.get("supporting_references") or []:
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
        findings.append(_finalize_finding(Finding(
            category="allergy",
            severity=entry.get("severity") or ("moderate" if caution else "high"),
            recommendation=entry.get("recommendation") or ("Use with caution." if caution else "Review allergy cross-reactivity."),
            rationale=entry.get("allergy") or "Documented allergy",
            evidence=evidence_items,
            confidence=_confidence_from_finding(entry, evidence_items),
            medication=entry.get("medication"),
            display_name=entry.get("raw_name") or entry.get("medication"),
            engine="allergies",
            match_type=entry.get("match_type") or ("allergy_caution" if caution else "allergy_conflict"),
            reference_url=entry.get("reference_url"),
            finding_id=entry.get("issue_id") or entry.get("finding_id"),
            legacy_finding_type="allergy_caution" if caution else "allergy_conflict",
            evidence_domain=entry.get("evidence_domain"),
            evidence_source=entry.get("evidence_source"),
            evidence_document=entry.get("evidence_document"),
            evidence_version=entry.get("evidence_version"),
            evidence_url=entry.get("evidence_url"),
            extra={
                "allergy_caution": caution,
                "supporting_references": entry.get("supporting_references") or [],
                "medlineplus_status": entry.get("medlineplus_status"),
                "section": entry.get("section"),
                "label_excerpt": entry.get("label_excerpt"),
            },
            **explainability_kwargs(entry),
            audit=audit_from_legacy(entry, engine="allergies", evidence=evidence_items),
        ), entry))

    for entry in (report or {}).get("conflicts") or []:
        _append(entry, caution=False)
    for entry in (report or {}).get("cautions") or []:
        _append(entry, caution=True)
    return findings


def adapt_medication_safety_report(report: dict | None) -> list[Finding]:
    """Convert deduplicated medication safety findings to canonical Finding objects."""
    findings: list[Finding] = []
    for med in (report or {}).get("medications") or []:
        for item in med.get("findings") or []:
            findings.append(Finding.from_legacy_medication_finding(
                item,
                medication=med.get("medication") or "",
                display_name=med.get("display_name"),
            ))
    return findings


def collect_pipeline_findings(
    *,
    medication_safety_report: dict | None = None,
    contraindication_report: dict | None = None,
    dose_adjustment_report: dict | None = None,
    allergy_report: dict | None = None,
    interaction_report: dict | None = None,
    lactation_report: dict | None = None,
    pregnancy_report: dict | None = None,
    deprescribing_report: dict | None = None,
    geriatric_safety_report: dict | None = None,
    guideline_report: dict | None = None,
    use_granular_med_safety: bool = False,
) -> list[Finding]:
    """
    Collect canonical findings from pipeline engine outputs.

    By default, contraindication/renal/allergy/interaction findings come from the
    deduplicated medication_safety_report. Set use_granular_med_safety=True to
    adapt each engine report directly (may duplicate until dedupe moves here).
    """
    findings: list[Finding] = []
    if use_granular_med_safety:
        findings.extend(adapt_contraindication_report(contraindication_report))
        findings.extend(adapt_renal_dose_report(dose_adjustment_report))
        findings.extend(adapt_allergy_report(allergy_report))
        findings.extend(adapt_interaction_report(interaction_report))
    else:
        findings.extend(adapt_medication_safety_report(medication_safety_report))

    findings.extend(adapt_hepatic_dose_report(dose_adjustment_report))
    findings.extend(adapt_lactation_report(lactation_report))
    findings.extend(adapt_pregnancy_report(pregnancy_report))
    findings.extend(adapt_deprescribing_report(deprescribing_report))
    findings.extend(adapt_geriatric_safety_report(geriatric_safety_report))
    findings.extend(adapt_guideline_gap_report(guideline_report))
    return findings
