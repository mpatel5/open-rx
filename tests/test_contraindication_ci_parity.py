"""Parity tests — Clinical Intelligence contraindication family sole producer."""

from __future__ import annotations

import inspect
from unittest.mock import patch

from backend.services.findings.adapters import adapt_contraindication_report
from backend.services.intelligence.families.contraindications import (
    evaluate_contraindication_findings,
    is_contraindication_family_finding,
)
from backend.services.intelligence.stages.merge import merge_findings
from backend.services.safety.contraindications import check_contraindications
from tests.test_contraindications import (
    LISINOPRIL_LABEL,
    METFORMIN_LABEL,
)

LISINOPRIL_MED = {
    "status": "found",
    "generic_name": "lisinopril",
    "raw_name": "Lisinopril 20 mg",
    "rxcui": "29046",
    "related": {"IN": ["lisinopril"]},
    "related_concepts": ["ACE Inhibitor"],
}

LOSARTAN_MED = {
    "status": "found",
    "generic_name": "losartan",
    "raw_name": "Losartan 50 mg",
    "related": {"IN": ["losartan"]},
    "related_concepts": ["Angiotensin II Receptor Antagonist"],
}

HCTZ_MED = {
    "status": "found",
    "generic_name": "hydrochlorothiazide",
    "raw_name": "HCTZ 25 mg",
    "related": {"IN": ["hydrochlorothiazide"]},
    "related_concepts": ["Thiazide Diuretic"],
}

METFORMIN_MED = {
    "status": "found",
    "generic_name": "metformin",
    "raw_name": "Metformin 500 mg",
    "rxcui": "6809",
    "related": {"IN": ["metformin"]},
}


def _legacy_findings(*, patient: dict, medications: list[dict], label_sections=None):
    with patch(
        "backend.services.safety.contraindications._get_label_sections_for_med",
        return_value=label_sections or {},
    ):
        report = check_contraindications(medications, patient)
    return adapt_contraindication_report(report), report


def _ci_findings(*, patient: dict, medications: list[dict], label_sections=None):
    with patch(
        "backend.services.safety.contraindications._get_label_sections_for_med",
        return_value=label_sections or {},
    ):
        return evaluate_contraindication_findings(patient=patient, medications=medications)


def _parity_signature(finding) -> tuple:
    return (
        finding.category,
        finding.severity,
        (finding.medication or "").lower(),
        finding.match_type,
        finding.rationale,
        finding.recommendation,
    )


def assert_contraindication_parity(*, patient: dict, medications: list[dict], label_sections=None):
    legacy_findings, legacy_report = _legacy_findings(
        patient=patient,
        medications=medications,
        label_sections=label_sections,
    )
    ci_findings, ci_report = _ci_findings(
        patient=patient,
        medications=medications,
        label_sections=label_sections,
    )
    assert legacy_report["contraindication_count"] == ci_report["contraindication_count"]
    assert sorted(_parity_signature(f) for f in legacy_findings) == sorted(
        _parity_signature(f) for f in ci_findings
    )
    for finding in ci_findings:
        assert finding.engine == "clinical_intelligence"
        assert (finding.extra or {}).get("producer") == "clinical_intelligence"
        assert (finding.extra or {}).get("finding_family") == "contraindication"


@patch("backend.services.safety.contraindications._get_label_sections_for_med")
def test_ci_parity_pregnancy_ace_label(mock_sections):
    mock_sections.return_value = LISINOPRIL_LABEL
    assert_contraindication_parity(
        patient={"pregnant": True, "age": 28},
        medications=[LISINOPRIL_MED],
    )
    findings, _ = _ci_findings(
        patient={"pregnant": True, "age": 28},
        medications=[LISINOPRIL_MED],
        label_sections=LISINOPRIL_LABEL,
    )
    assert any(f.finding_id == "crit_ace_inhibitor_pregnancy" for f in findings)


@patch("backend.services.safety.contraindications._get_label_sections_for_med")
def test_ci_parity_pregnancy_arb_curated(mock_sections):
    mock_sections.return_value = {}
    assert_contraindication_parity(
        patient={"pregnant": True, "age": 32},
        medications=[LOSARTAN_MED],
    )


@patch("backend.services.safety.contraindications._get_label_sections_for_med")
def test_ci_parity_renal_severe_metformin(mock_sections):
    mock_sections.return_value = METFORMIN_LABEL
    assert_contraindication_parity(
        patient={"labs": {"egfr": 22}},
        medications=[METFORMIN_MED],
    )


@patch("backend.services.safety.contraindications._get_label_sections_for_med")
def test_ci_parity_anuria_thiazide(mock_sections):
    mock_sections.return_value = {}
    assert_contraindication_parity(
        patient={"conditions": ["Anuria"]},
        medications=[HCTZ_MED],
    )


@patch("backend.services.safety.contraindications._get_label_sections_for_med")
def test_ci_parity_negative_not_pregnant(mock_sections):
    mock_sections.return_value = LISINOPRIL_LABEL
    assert_contraindication_parity(
        patient={"age": 45},
        medications=[LISINOPRIL_MED],
    )
    _, report = _ci_findings(patient={"age": 45}, medications=[LISINOPRIL_MED], label_sections=LISINOPRIL_LABEL)
    assert report["contraindication_count"] == 0


@patch("backend.services.safety.contraindications._get_label_sections_for_med")
def test_ci_parity_negative_egfr_42_no_severe_renal(mock_sections):
    mock_sections.return_value = {}
    assert_contraindication_parity(
        patient={"labs": {"egfr": 42}},
        medications=[METFORMIN_MED],
    )


def test_merge_replaces_legacy_contraindication_findings():
    from backend.models.finding import Evidence, Finding

    evidence = [Evidence(source="FDA label", source_type="label", reference_url="https://example.com")]
    legacy = Finding(
        category="contraindication",
        severity="high",
        recommendation="Avoid",
        rationale="Anuria",
        evidence=evidence,
        confidence="high",
        medication="hydrochlorothiazide",
        finding_id="legacy-contra-1",
        engine="contraindications",
    )
    ci = Finding(
        category="contraindication",
        severity="high",
        recommendation="Avoid",
        rationale="Anuria",
        evidence=evidence,
        confidence="high",
        medication="hydrochlorothiazide",
        finding_id="crit_thiazide_anuria",
        engine="clinical_intelligence",
        extra={"finding_family": "contraindication", "producer": "clinical_intelligence"},
    )
    merged = merge_findings(
        legacy_findings=[legacy],
        governed_findings=[],
        contraindication_findings=[ci],
    )
    assert len(merged) == 1
    assert merged[0].engine == "clinical_intelligence"
    assert is_contraindication_family_finding(legacy)
    assert not is_contraindication_family_finding(
        Finding(
            category="pregnancy",
            severity="moderate",
            recommendation="Monitor",
            rationale="dose",
            evidence=evidence,
            confidence="moderate",
            engine="pregnancy_dosing",
        )
    )


def test_generator_does_not_import_legacy_contraindication_producer():
    from backend.services.reports import generator

    source = inspect.getsource(generator._run_regimen_safety_checks)
    assert "check_contraindications" not in source
    assert "contraindication_report" not in source
