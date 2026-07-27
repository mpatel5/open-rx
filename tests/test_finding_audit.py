"""Audit trail metadata on canonical findings."""

from backend.models.finding import Evidence
from backend.services.findings.audit import build_audit_metadata, build_patient_context_used
from backend.services.findings.emitter import emit_catalog_rule_finding, emit_finding, finding_to_legacy_dict
from backend.services.reports.finding_catalog import build_findings_catalog_from_findings
from backend.reference_db import load_deprescribing_rules_catalog


def _valid_evidence(**overrides) -> Evidence:
    payload = {
        "source": "DailyMed",
        "source_type": "label",
        "reference_url": "https://dailymed.nlm.nih.gov/",
        "citation": "See prescribing information.",
        "confidence": "moderate",
    }
    payload.update(overrides)
    return Evidence(**payload)


def test_build_patient_context_used_merges_trigger_fields():
    context = build_patient_context_used(
        {"pregnant": True},
        extra={"matched_condition": "first_trimester", "matched_value": "warfarin"},
    )
    assert context["pregnant"] is True
    assert context["matched_condition"] == "first_trimester"
    assert context["matched_value"] == "warfarin"


def test_emit_finding_records_audit_metadata():
    finding = emit_finding(
        category="interaction",
        severity="high",
        recommendation="Review concurrent use.",
        rationale="Increased bleeding risk.",
        evidence=[_valid_evidence(retrieved_at="2026-06-27T12:00:00+00:00")],
        confidence="high",
        medication="warfarin",
        rule_id="interaction_warfarin_aspirin",
        engine="interactions",
        match_type="interaction",
        extra={"clinical_significance": "Increased bleeding risk."},
    )
    assert finding.audit
    assert finding.audit["rule_id"] == "interaction_warfarin_aspirin"
    assert finding.audit["engine"] == "interactions"
    assert finding.audit["emitted_at"]
    assert finding.audit["evidence_snapshot"]
    assert finding.audit["retrieved_at"] == "2026-06-27T12:00:00+00:00"
    assert finding.audit["recommendation_path"] == "interaction:interaction_warfarin_aspirin"


def test_emit_catalog_rule_finding_includes_source_version():
    catalog = load_deprescribing_rules_catalog()
    rule = {
        "rule_id": "beers_zolpidem_elderly",
        "recommendation": "Avoid in elderly patients.",
        "source": "AGS Beers Criteria",
        "reference_url": "https://geriatricscareonline.org/",
        "citation": "Avoid in elderly patients.",
        "last_reviewed": "2026-06-27",
        "evidence_level": "guideline",
    }
    legacy = emit_catalog_rule_finding(
        category="deprescribing",
        rule=rule,
        catalog=catalog,
        engine="deprescribing",
        match_type="deprescribing_rule",
        recommendation=rule["recommendation"],
        rationale="geriatric",
        medication="zolpidem",
        extra={"matched_condition": "geriatric", "matched_value": "zolpidem"},
    )
    audit = legacy["audit"]
    assert audit["source_version"] == catalog["catalog_version"]
    assert audit["patient_context_used"]["matched_condition"] == "geriatric"
    assert audit["recommendation_path"] == "deprescribing_rule:beers_zolpidem_elderly"


def test_deprescribing_audit_captures_rule_and_reason_path():
    rule = {
        "rule_id": "beers_zolpidem_elderly",
        "recommendation": "Avoid in older adults.",
        "reason": "Increased fall and delirium risk.",
        "source": "AGS Beers Criteria",
        "reference_url": "https://example.org/beers",
        "citation": "Beers criteria excerpt.",
        "last_reviewed": "2026-06-27",
        "confidence": "high",
    }
    catalog = {"rules": [rule], "catalog_version": "fixture", "evidence_defaults": {}}
    legacy = emit_catalog_rule_finding(
        category="deprescribing",
        rule=rule,
        catalog=catalog,
        engine="deprescribing",
        match_type="deprescribing_rule",
        recommendation=rule["recommendation"],
        rationale=rule["reason"],
        medications=["zolpidem"],
    )
    audit = legacy["audit"]
    assert audit["rule_id"] == "beers_zolpidem_elderly"
    assert audit["engine"] == "deprescribing"
    assert audit["source_version"] == catalog["catalog_version"]


def test_finding_to_legacy_dict_and_catalog_preserve_audit():
    finding = emit_finding(
        category="renal_dose",
        severity="moderate",
        recommendation="Reduce dose.",
        rationale="eGFR 25",
        evidence=[_valid_evidence()],
        confidence="moderate",
        medication="metformin",
        engine="renal_dosing",
        match_type="renal_dose",
        extra={"renal_value": 25, "metric_used": "egfr"},
    )
    legacy = finding_to_legacy_dict(finding)
    assert legacy["audit"]["engine"] == "renal_dosing"
    assert legacy["audit"]["patient_context_used"]["renal_value"] == 25

    entry = build_findings_catalog_from_findings([finding])[finding.resolved_finding_id()]
    assert entry["audit"]["engine"] == "renal_dosing"
