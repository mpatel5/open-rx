"""Tests for evidence-at-emit-time finding emission."""

import pytest

from backend.models.finding import Evidence
from backend.services.findings.adapters import adapt_deprescribing_report
from backend.services.findings.emitter import (
    emit_catalog_rule_finding,
    emit_finding,
    evidence_from_rule,
    finding_to_legacy_dict,
)
from backend.services.findings.validation import validate_finding
from backend.services.reports.evidence_metadata import EvidenceValidationError
from backend.reference_db import load_deprescribing_rules_catalog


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
    assert not validate_finding(finding)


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
    catalog = load_deprescribing_rules_catalog()
    rule = next(item for item in catalog["rules"] if item["rule_id"] == "beers_zolpidem_elderly")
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
