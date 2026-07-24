"""Tests for Phase 1B canonical clinical contracts."""

from backend.models.clinical_contract import (
    ClinicalEvidence,
    ClinicalFinding,
    ClinicalRecommendation,
    PatientFactReference,
)
from backend.services.findings.recommendation_wording import build_clinician_prompt
from backend.services.findings.source_strength_policy import map_source_strength_to_severity


def test_map_source_strength_contraindicated_is_high():
    from backend.services.knowledge.policy_loader import active_clinical_policy_snapshot
    assert active_clinical_policy_snapshot() is not None
    assert map_source_strength_to_severity("contraindicated") == "high"
    assert map_source_strength_to_severity(None, source_language="Boxed warning for bleeding") == "high"


def test_map_source_strength_not_recommended_is_medium():
    assert map_source_strength_to_severity("not recommended") == "medium"


def test_map_source_strength_falls_back_to_legacy_severity():
    assert map_source_strength_to_severity(None, fallback_severity="major") == "high"
    assert map_source_strength_to_severity(None, fallback_severity="low") == "low"


def test_build_clinician_prompt_from_source_and_patient_application():
    prompt = build_clinician_prompt(
        "Metformin is contraindicated when eGFR is below 30 mL/min/1.73m2.",
        "eGFR is 28 for this patient.",
    )
    assert "contraindicated" in prompt.lower() or "not recommended" in prompt.lower()
    assert "eGFR is 28" in prompt
    assert "review" in prompt.lower()


def test_clinical_finding_serializes_contract_fields():
    evidence = ClinicalEvidence(
        id="ev_1",
        sourceType="dailymed_label",
        sourceTitle="FDA DailyMed",
        excerpt="Avoid use below eGFR 30.",
        canonicalUrl="https://dailymed.nlm.nih.gov/",
        retrievedAt="2026-07-24T00:00:00+00:00",
    )
    fact = PatientFactReference(
        type="lab",
        id="lab:egfr",
        displayName="eGFR",
        observedValue="28",
    )
    recommendation = ClinicalRecommendation(
        id="rec_1",
        sourceAction="Avoid below eGFR 30.",
        patientApplication="eGFR is 28.",
        clinicianPrompt=build_clinician_prompt("Avoid below eGFR 30.", "eGFR is 28."),
        supportingEvidenceIds=["ev_1"],
        triggeringPatientFactIds=["lab:egfr"],
        recommendationType="avoid",
    )
    finding = ClinicalFinding(
        id="crit_metformin_egfr30",
        analysisId="analysis-123",
        rank=1,
        severity="high",
        category="renal_contraindication",
        title="Renal contraindication",
        summary="eGFR below threshold",
        reason="eGFR is 28",
        recommendation=recommendation,
        patientFacts=[fact],
        evidence=[evidence],
        provenanceStatus="verified",
        sourceAgreement="consistent",
    )
    payload = finding.to_dict()
    assert payload["analysisId"] == "analysis-123"
    assert payload["recommendation"]["clinicianPrompt"]
    assert payload["patientFacts"][0]["id"] == "lab:egfr"
    assert payload["evidence"][0]["sourceType"] == "dailymed_label"
