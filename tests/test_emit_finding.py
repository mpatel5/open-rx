"""Tests for evidence-at-emit-time finding emission."""

import pytest

from backend.models.finding import Evidence
from backend.services.findings.adapters import (
    adapt_allergy_report,
    adapt_contraindication_report,
    adapt_deprescribing_report,
    adapt_interaction_report,
    adapt_renal_dose_report,
    collect_pipeline_findings,
)
from backend.services.findings.emitter import (
    emit_allergy_finding,
    emit_catalog_rule_finding,
    emit_finding,
    emit_interaction_finding,
    emit_renal_adjustment,
    finding_to_legacy_dict,
)
from backend.services.findings.ranking import rank_findings
from backend.services.findings.validation import validate_finding
from backend.services.reports.evidence_metadata import EvidenceValidationError, validate_findings_catalog
from backend.services.reports.finding_catalog import build_findings_catalog_from_findings
from backend.reference_db import (
    load_contraindication_critical_catalog,
    load_deprescribing_rules_catalog,
)


def _valid_evidence(**overrides) -> Evidence:
    payload = {
        "source": "AGS Beers Criteria",
        "source_type": "guideline",
        "reference_url": "https://www.americangeriatrics.org/beers",
        "citation": "Avoid in older adults when possible.",
        "confidence": "moderate",
    }
    payload.update(overrides)
    return Evidence(**payload)


def test_valid_finding_emits():
    finding = emit_finding(
        category="deprescribing",
        severity="moderate",
        recommendation="Consider tapering zolpidem.",
        rationale="Beers list concern in older adults.",
        evidence=[_valid_evidence()],
        confidence="moderate",
        medications=["zolpidem"],
        rule_id="beers_zolpidem_elderly",
        engine="deprescribing",
        match_type="deprescribing_rule",
    )
    assert finding.category == "deprescribing"
    assert finding.evidence_domain == "Medication Safety"
    assert finding.evidence_source == "AGS Beers Criteria"
    assert not validate_finding(finding)


def test_emit_finding_accepts_explicit_provenance():
    finding = emit_finding(
        category="guideline_gap",
        severity="moderate",
        recommendation="Add ACE inhibitor for HFrEF.",
        rationale="Guideline-directed therapy gap.",
        evidence=[_valid_evidence(source="ACC/AHA HF guideline")],
        confidence="moderate",
        medications=["carvedilol"],
        rule_id="hf_ace_inhibitor_gap",
        engine="guidelines",
        match_type="guideline_optimizer_rule",
        evidence_domain="Guideline Optimization",
        evidence_source="ACC/AHA",
        evidence_document="2022 AHA/ACC/HFSA Heart Failure Guideline",
        evidence_version="2022",
        evidence_url="https://example.com/hf-guideline",
    )
    assert finding.evidence_domain == "Guideline Optimization"
    assert finding.evidence_source == "ACC/AHA"
    assert finding.evidence_document == "2022 AHA/ACC/HFSA Heart Failure Guideline"
    assert finding.evidence_version == "2022"
    assert finding.evidence_url == "https://example.com/hf-guideline"
    entry = finding.to_catalog_entry()
    assert entry["evidence_domain"] == "Guideline Optimization"
    assert entry["evidence_source"] == "ACC/AHA"


def test_allergy_emit_infers_dailymed_provenance():
    legacy = emit_allergy_finding({
        "allergy": "penicillin",
        "medication": "amoxicillin",
        "match_type": "ingredient",
        "matched_value": "amoxicillin",
        "severity": "high",
        "confidence": "high",
        "source": "RxNorm + FDA label",
        "reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=test-amox",
        "recommendation": "Patient reports 'penicillin'. RxNorm ingredient match on 'amoxicillin'.",
        "label_excerpt": "Contraindicated in patients with a history of hypersensitivity to penicillins.",
    })
    assert legacy["evidence_domain"] == "Medication Safety"
    assert legacy["evidence_source"] == "DailyMed"
    assert legacy["evidence_url"].startswith("https://dailymed")
    findings = adapt_allergy_report({"conflicts": [legacy], "cautions": []})
    assert findings[0].evidence_domain == "Medication Safety"
    assert findings[0].evidence_source == "DailyMed"
    assert not validate_finding(findings[0])



def test_missing_evidence_fails():
    with pytest.raises(EvidenceValidationError, match="missing evidence"):
        emit_finding(
            category="deprescribing",
            severity="moderate",
            recommendation="Consider tapering zolpidem.",
            rationale="Beers list concern in older adults.",
            evidence=[],
            confidence="moderate",
            engine="deprescribing",
        )


def test_missing_citation_or_excerpt_fails():
    with pytest.raises(EvidenceValidationError, match="missing citation or evidence_excerpt"):
        emit_finding(
            category="deprescribing",
            severity="moderate",
            recommendation="Consider tapering zolpidem.",
            rationale="Beers list concern in older adults.",
            evidence=[Evidence(
                source="AGS Beers Criteria",
                source_type="guideline",
                reference_url="https://www.americangeriatrics.org/beers",
                confidence="moderate",
            )],
            confidence="moderate",
            engine="deprescribing",
        )


def test_missing_reference_url_fails():
    with pytest.raises(EvidenceValidationError, match="missing reference_url"):
        emit_finding(
            category="deprescribing",
            severity="moderate",
            recommendation="Consider tapering zolpidem.",
            rationale="Beers list concern in older adults.",
            evidence=[Evidence(
                source="AGS Beers Criteria",
                source_type="guideline",
                reference_url="",
                citation="Avoid in older adults when possible.",
                confidence="moderate",
            )],
            confidence="moderate",
            engine="deprescribing",
        )


def test_missing_recommendation_fails():
    with pytest.raises(EvidenceValidationError, match="missing recommendation"):
        emit_finding(
            category="deprescribing",
            severity="moderate",
            recommendation="",
            rationale="Beers list concern in older adults.",
            evidence=[_valid_evidence()],
            confidence="moderate",
            engine="deprescribing",
        )


def test_legacy_adapter_output_still_works():
    rule = {
        "rule_id": "beers_zolpidem_elderly",
        "recommendation": "Avoid in older adults.",
        "reason": "Increased fall and delirium risk.",
        "source": "AGS Beers Criteria",
        "reference_url": "https://example.org/beers",
        "citation": "Beers criteria excerpt.",
        "last_reviewed": "2026-06-27",
        "confidence": "high",
        "action": "deprescribe",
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
        legacy_fields={
            "rule_type": "deprescribing",
            "action": rule.get("action", "deprescribe"),
        },
        extra={"action": rule.get("action", "deprescribe"), "rule_type": "deprescribing"},
    )
    assert legacy["evidence_metadata"]["reference_url"].startswith("http")
    assert legacy["recommendation"]

    findings = adapt_deprescribing_report({"findings": [legacy]})
    assert len(findings) == 1
    assert findings[0].category == "deprescribing"
    assert not validate_finding(findings[0])


def test_finding_to_legacy_dict_preserves_evidence_metadata():
    finding = emit_finding(
        category="guideline_gap",
        severity="moderate",
        recommendation="Add ACE inhibitor for HFrEF.",
        rationale="Guideline-directed therapy gap.",
        evidence=[_valid_evidence(source="ACC/AHA HF guideline")],
        confidence="moderate",
        medications=["carvedilol"],
        rule_id="hf_ace_inhibitor_gap",
        engine="guidelines",
        match_type="guideline_optimizer_rule",
    )
    legacy = finding_to_legacy_dict(finding, legacy_fields={"rule_type": "guideline_gap"})
    assert legacy["evidence_metadata"]["reference_url"].startswith("http")
    assert legacy["evidence"]


def test_contraindication_catalog_rule_emits():
    catalog = load_contraindication_critical_catalog()
    rule = {
        "rule_id": "test_label_rule",
        "trigger_id": "pregnancy",
        "severity": "high",
        "recommendation": "Contraindicated during pregnancy.",
        "source": "FDA DailyMed drug labeling",
        "reference_url": "https://dailymed.nlm.nih.gov/",
        "citation": "Contraindicated during pregnancy.",
        "last_reviewed": "2026-06-27",
        "evidence_level": "label",
    }
    legacy = emit_catalog_rule_finding(
        category="pregnancy",
        rule=rule,
        catalog=catalog,
        engine="contraindications",
        match_type="curated_rule",
        recommendation=rule["recommendation"],
        rationale="Pregnancy",
        medication="lisinopril",
        legacy_fields={"matched_condition": "pregnancy", "trigger_display": "Pregnancy"},
        extra={"matched_condition": "pregnancy"},
    )
    findings = adapt_contraindication_report({"contraindications": [legacy]})
    assert findings[0].category == "pregnancy"
    assert not validate_finding(findings[0])


def test_renal_adjustment_emits():
    legacy = emit_renal_adjustment({
        "rule_id": "metformin_egfr_band",
        "medication": "metformin",
        "metric_used": "egfr",
        "renal_value": 28,
        "action": "contraindicated",
        "how_to_adjust": "Discontinue metformin when eGFR is below 30.",
        "reference_url": "https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=human&query=metformin",
        "severity": "high",
    }, source_family="label_renal")
    renal = adapt_renal_dose_report({
        "renal": {
            "renal_function": {"egfr": 28},
            "adjustments": [legacy],
        },
    })
    assert renal[0].category == "renal_dose"
    assert not validate_finding(renal[0])


def test_allergy_conflict_emits():
    legacy = emit_allergy_finding({
        "allergy": "penicillin",
        "medication": "amoxicillin",
        "match_type": "ingredient",
        "matched_value": "amoxicillin",
        "severity": "high",
        "confidence": "high",
        "source": "RxNorm + FDA label",
        "reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=test-amox",
        "recommendation": "Patient reports 'penicillin'. RxNorm ingredient match on 'amoxicillin'.",
        "label_excerpt": "Contraindicated in patients with a history of hypersensitivity to penicillins.",
    })
    findings = adapt_allergy_report({"conflicts": [legacy], "cautions": []})
    assert findings[0].category == "allergy"
    assert findings[0].evidence_domain == "Medication Safety"
    assert findings[0].evidence_source == "DailyMed"
    assert not validate_finding(findings[0])


def test_interaction_pair_emits():
    legacy = emit_interaction_finding({
        "drug1": "warfarin",
        "drug2": "ibuprofen",
        "severity": "high",
        "pair_label": "Warfarin + ibuprofen",
        "clinical_significance": "Increased bleeding risk.",
        "summary": "Increased bleeding risk.",
        "reference_url": "https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=all&query=warfarin",
        "source": "openFDA drug label API",
        "recommendation": "Monitor INR closely.",
        "evidence_summary": "Concurrent use may increase bleeding risk.",
    }, pair_matches=[{
        "full_evidence": "Concurrent use of warfarin and NSAIDs may increase bleeding risk.",
        "evidence_summary": "Concurrent use may increase bleeding risk.",
    }])
    findings = adapt_interaction_report({"interactions": [legacy]})
    assert findings[0].category == "interaction"
    assert findings[0].evidence_domain == "Medication Safety"
    assert findings[0].evidence_source == "DailyMed"
    assert not validate_finding(findings[0])


def test_pipeline_catalog_passes_after_emit_time_migration():
    catalog = build_findings_catalog_from_findings(rank_findings(collect_pipeline_findings(
        medication_safety_report={
            "medications": [{
                "medication": "metformin",
                "display_name": "Metformin 1000 mg",
                "findings": [{
                    "finding_type": "renal_impairment",
                    "severity": "high",
                    "recommendation": "Stop metformin.",
                    "clinical_reason": "eGFR 28",
                    "reference_url": "https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=human&query=metformin",
                    "evidence": [{
                        "source": "FDA label",
                        "type": "renal_dose",
                        "reference_url": "https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=human&query=metformin",
                        "citation": "Contraindicated when eGFR below 30.",
                    }],
                }],
            }],
        },
        dose_adjustment_report={"hepatic": {"adjustments": []}, "hepatic_override": {"adjustments": []}},
        lactation_report={"findings": []},
        pregnancy_report={"findings": []},
        deprescribing_report={"findings": []},
        guideline_report={"findings": []},
    )))
    validate_findings_catalog(catalog)
