"""Tests for Phase 1B evidence gate (report-only and enforce modes)."""

import os

from backend.models.clinical_contract import (
    ClinicalEvidence,
    ClinicalFinding,
    ClinicalRecommendation,
    PatientFactReference,
)
from backend.services.findings.clinical_bundle import build_clinical_analysis_bundle
from backend.services.findings.evidence_gate import apply_evidence_gate, validate_clinical_finding
from backend.services.findings.recommendation_wording import build_clinician_prompt


def _sample_finding(*, medline_only: bool = False) -> ClinicalFinding:
    source_type = "medlineplus" if medline_only else "dailymed_label"
    source_title = "MedlinePlus" if medline_only else "FDA DailyMed"
    evidence = ClinicalEvidence(
        id="ev_test",
        sourceType=source_type,
        sourceTitle=source_title,
        excerpt="Avoid use in severe renal impairment.",
        canonicalUrl="https://example.com/source",
        retrievedAt="2026-07-24T00:00:00+00:00",
    )
    fact = PatientFactReference(
        type="lab",
        id="lab:egfr",
        displayName="eGFR",
        observedValue="28",
    )
    recommendation = ClinicalRecommendation(
        id="rec_test",
        sourceAction="Avoid use below eGFR 30.",
        patientApplication="eGFR is 28.",
        clinicianPrompt=build_clinician_prompt("Avoid use below eGFR 30.", "eGFR is 28."),
        supportingEvidenceIds=["ev_test"],
        triggeringPatientFactIds=["lab:egfr"],
        recommendationType="avoid",
    )
    return ClinicalFinding(
        id="finding_test",
        analysisId="analysis_test",
        rank=1,
        severity="high",
        category="renal_contraindication",
        title="Test finding",
        summary="eGFR 28",
        reason="eGFR is 28",
        recommendation=recommendation,
        patientFacts=[fact],
        evidence=[evidence],
        provenanceStatus="verified",
        sourceAgreement="consistent",
    )


def test_validate_finding_passes_with_dailymed_and_patient_fact():
    failures = validate_clinical_finding(_sample_finding())
    assert failures == []


def test_validate_finding_rejects_medlineplus_only_treatment_change():
    failures = validate_clinical_finding(_sample_finding(medline_only=True))
    assert "medlineplus_only_for_clinician_treatment_change" in failures
    assert "missing_dailymed_or_guideline_evidence" in failures


def test_report_only_mode_keeps_suppressed_findings():
    finding = _sample_finding(medline_only=True)
    passed, report = apply_evidence_gate([finding], mode="report_only")
    assert len(passed) == 1
    assert report.would_suppress == 1
    assert report.mode == "report_only"


def test_enforce_mode_suppresses_failing_findings():
    finding = _sample_finding(medline_only=True)
    passed, report = apply_evidence_gate([finding], mode="enforce")
    assert passed == []
    assert report.would_suppress == 1


def test_build_clinical_analysis_bundle_from_catalog(monkeypatch):
    monkeypatch.delenv("OPENRX_EVIDENCE_GATE_MODE", raising=False)
    result = {
        "patient": {
            "name": "Test Patient",
            "age": 72,
            "conditions": ["type 2 diabetes"],
            "labs": {"egfr": 28},
        },
        "findings_catalog": {
            "CONTRA_METFORMIN": {
                "finding_id": "CONTRA_METFORMIN",
                "category": "contraindication",
                "finding_type": "contraindication",
                "headline": "Contraindicated",
                "medication": "metformin",
                "display_name": "Metformin 1000 mg",
                "clinical_reason": "eGFR is 28",
                "severity": "high",
                "recommendation": "Avoid metformin when eGFR is below 30.",
                "evidence": [{
                    "source": "FDA DailyMed",
                    "source_type": "label",
                    "reference_url": "https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=human&query=metformin",
                    "citation": "Metformin is contraindicated when eGFR is below 30.",
                    "retrieved_at": "2026-07-24T00:00:00+00:00",
                }],
            },
        },
    }
    bundle = build_clinical_analysis_bundle(result)
    assert bundle["analysis_version"]["analysisId"]
    assert bundle["evidence_gate"]["mode"] == "report_only"
    assert len(bundle["clinical_findings"]) == 1
    finding = bundle["clinical_findings"][0]
    assert finding["recommendation"]["clinicianPrompt"]
    assert finding["patientFacts"]
    assert finding["analysisId"] == bundle["analysis_version"]["analysisId"]


def test_build_frontend_summary_includes_clinical_bundle():
    from backend.api import build_frontend_summary

    result = {
        "patient": {"name": "Test", "age": 65, "conditions": [], "labs": {}},
        "medications": [],
        "executive_summary": {},
        "recommendation_registry": {"recommendations": []},
        "clinical_payload": {},
        "findings_catalog": {},
    }
    summary = build_frontend_summary(result)
    assert "analysis_version" in summary
    assert "clinical_findings" in summary
    assert "evidence_gate" in summary
    assert summary["evidence_gate"]["mode"] in {"report_only", "enforce"}
