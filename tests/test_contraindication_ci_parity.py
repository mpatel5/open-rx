"""Tests — Clinical Intelligence contraindication family (legacy producer removed)."""

from __future__ import annotations

import importlib
import inspect
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from backend.models.finding import Evidence, Finding
from backend.services.clinical.allergy_detection import detect_allergy_conflicts
from backend.services.intelligence.families.contraindications import (
    evaluate_contraindication_findings,
    is_contraindication_family_finding,
)
from backend.services.intelligence.stages.merge import merge_findings
from tests.test_contraindications import (
    HCTZ_ANURIA_LABEL,
    LISINOPRIL_LABEL,
    LOSARTAN_LABEL,
    METFORMIN_LABEL,
    PENICILLIN_LABEL,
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


def _ci_findings(*, patient: dict, medications: list[dict], label_sections=None):
    with patch(
        "backend.services.clinical.contraindication_detection._get_label_sections_for_med",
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


@patch("backend.services.clinical.contraindication_detection._get_label_sections_for_med")
def test_pregnancy_ace_label(mock_sections):
    mock_sections.return_value = LISINOPRIL_LABEL
    findings, report = _ci_findings(
        patient={"pregnant": True, "age": 28},
        medications=[LISINOPRIL_MED],
        label_sections=LISINOPRIL_LABEL,
    )
    assert report["contraindication_count"] >= 1
    assert any(f.match_type == "label_contraindication" for f in findings)
    assert findings[0].engine == "clinical_intelligence"


@patch("backend.services.clinical.contraindication_detection._get_label_sections_for_med")
def test_pregnancy_arb_requires_label(mock_sections):
    mock_sections.return_value = LOSARTAN_LABEL
    _, report = _ci_findings(
        patient={"pregnant": True, "age": 32},
        medications=[LOSARTAN_MED],
        label_sections=LOSARTAN_LABEL,
    )
    assert report["contraindication_count"] >= 1


@patch("backend.services.clinical.contraindication_detection._get_label_sections_for_med")
def test_renal_severe_metformin(mock_sections):
    mock_sections.return_value = METFORMIN_LABEL
    _, report = _ci_findings(
        patient={"labs": {"egfr": 22}},
        medications=[METFORMIN_MED],
        label_sections=METFORMIN_LABEL,
    )
    assert report["contraindication_count"] >= 1


@patch("backend.services.clinical.contraindication_detection._get_label_sections_for_med")
def test_anuria_thiazide_requires_label(mock_sections):
    mock_sections.return_value = HCTZ_ANURIA_LABEL
    _, report = _ci_findings(
        patient={"conditions": ["Anuria"]},
        medications=[HCTZ_MED],
        label_sections=HCTZ_ANURIA_LABEL,
    )
    assert report["contraindication_count"] >= 1


@patch("backend.services.clinical.contraindication_detection._get_label_sections_for_med")
def test_negative_not_pregnant(mock_sections):
    mock_sections.return_value = LISINOPRIL_LABEL
    _, report = _ci_findings(
        patient={"age": 45},
        medications=[LISINOPRIL_MED],
        label_sections=LISINOPRIL_LABEL,
    )
    assert report["contraindication_count"] == 0


@patch("backend.services.clinical.contraindication_detection._get_label_sections_for_med")
def test_negative_egfr_42_no_severe_renal(mock_sections):
    mock_sections.return_value = {}
    _, report = _ci_findings(
        patient={"labs": {"egfr": 42}},
        medications=[METFORMIN_MED],
    )
    assert report["contraindication_count"] == 0


@patch("backend.services.clinical.contraindication_detection._get_label_sections_for_med")
@patch("backend.services.clinical.allergy_detection._get_label_sections_for_med")
def test_allergy_only_case_emits_no_contraindication_family_finding(
    mock_allergy_sections,
    mock_contra_sections,
):
    mock_allergy_sections.return_value = PENICILLIN_LABEL
    mock_contra_sections.return_value = PENICILLIN_LABEL
    meds = [{
        "status": "found",
        "generic_name": "amoxicillin",
        "raw_name": "Amoxil",
        "related": {"IN": ["amoxicillin"]},
        "related_concepts": ["Penicillin Antibacterial"],
    }]
    patient = {"allergies": ["Penicillin"]}
    allergy_report = detect_allergy_conflicts(meds, patient["allergies"])
    assert allergy_report["allergy_conflict_count"] >= 1

    findings, report = _ci_findings(patient=patient, medications=meds, label_sections=PENICILLIN_LABEL)
    assert report["contraindication_count"] == 0
    assert not findings
    assert not any(f.category == "allergy" for f in findings)


def test_merge_replaces_legacy_contraindication_findings():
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

    source = inspect.getsource(generator.build_clinical_report)
    assert "detect_contraindications" not in source
    assert "check_contraindications" not in source
    assert "ci_result.contraindication_report" in source


def test_legacy_producer_module_removed():
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("backend.services.safety.contraindications")


def test_legacy_producer_import_count_zero():
    repo_root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [
            "rg",
            "-l",
            r"check_contraindications|backend\.services\.safety\.contraindications",
            "--glob",
            "*.py",
            str(repo_root / "backend"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    matches = [line for line in (result.stdout or "").splitlines() if line.strip()]
    assert matches == []


def test_ci_family_imports_neutral_detection_only():
    source = inspect.getsource(
        __import__(
            "backend.services.intelligence.families.contraindications",
            fromlist=["evaluate_contraindication_findings"],
        )
    )
    assert "clinical.contraindication_detection" in source
    assert "safety.contraindications" not in source
