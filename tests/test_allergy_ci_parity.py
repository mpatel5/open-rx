"""Tests — Clinical Intelligence allergy family (legacy producer removed)."""

from __future__ import annotations

import importlib
import inspect
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from backend.models.finding import Evidence, Finding
from backend.services.intelligence.families.allergies import evaluate_allergy_findings
from backend.services.intelligence.stages.merge import merge_findings
from tests.test_allergy_conflicts import (
    AMOXICILLIN_LABEL,
    AMOXICILLIN_MEDLINEPLUS,
    CEPHALEXIN_LABEL,
    LABETALOL_LABEL,
)


def _ci_allergy_findings(
    *,
    patient: dict,
    medications: list[dict],
    dailymed_cache: dict | None = None,
    label_sections_cache: dict | None = None,
):
    return evaluate_allergy_findings(
        patient=patient,
        medications=medications,
        dailymed_cache=dailymed_cache,
        label_sections_cache=label_sections_cache,
    )


def _finding_signature(finding) -> tuple:
    extra = finding.extra or {}
    return (
        finding.severity,
        (finding.medication or "").lower(),
        finding.match_type,
        finding.rationale,
        bool(extra.get("allergy_caution")),
        finding.recommendation,
        finding.evidence_source,
    )


@patch("backend.services.evidence.medlineplus.fetch_medlineplus_drug", return_value=None)
@patch("backend.pipeline.cache.get_openfda_label_sections")
@patch("backend.services.clinical.allergy_detection._get_label_sections_for_med")
def test_ingredient_allergy_label(mock_sections, mock_openfda, _mock_mp):
    mock_sections.return_value = CEPHALEXIN_LABEL
    mock_openfda.return_value = {}
    patient = {"allergies": ["Penicillin"]}
    medications = [{
        "status": "found",
        "generic_name": "cephalexin",
        "raw_name": "Keflex",
        "rxcui": "197381",
        "related": {"IN": ["cephalexin"]},
        "related_concepts": ["Cephalosporin Antibacterial", "Drug Hypersensitivity"],
    }]
    with patch(
        "backend.services.clinical.allergy_detection._expand_allergy_via_rxnorm",
        return_value=({"penicillin"}, {"penicillin", "penicillins"}, set()),
    ):
        findings, report = _ci_allergy_findings(patient=patient, medications=medications)
    assert report["allergy_conflict_count"] >= 1
    assert findings
    assert findings[0].engine == "clinical_intelligence"
    assert (findings[0].extra or {}).get("producer") == "clinical_intelligence"
    assert findings[0].evidence_source == "DailyMed"


@patch(
    "backend.services.evidence.medlineplus.fetch_medlineplus_drug",
    return_value=AMOXICILLIN_MEDLINEPLUS,
)
@patch("backend.pipeline.cache.get_openfda_label_sections")
@patch("backend.services.clinical.allergy_detection._get_label_sections_for_med")
def test_cross_reactivity_medlineplus(mock_sections, mock_openfda, _mock_mp):
    mock_sections.return_value = AMOXICILLIN_LABEL
    mock_openfda.return_value = {}
    patient = {"allergies": ["Penicillin"]}
    medications = [{
        "status": "found",
        "generic_name": "amoxicillin",
        "raw_name": "Amoxil",
        "rxcui": "723",
        "related": {"IN": ["amoxicillin"]},
        "related_concepts": ["Penicillin Antibacterial", "Drug Hypersensitivity"],
    }]
    with patch(
        "backend.services.clinical.allergy_detection._expand_allergy_via_rxnorm",
        return_value=({"penicillin"}, {"penicillin", "penicillins"}, set()),
    ):
        findings, report = _ci_allergy_findings(patient=patient, medications=medications)
    assert report["allergy_conflict_count"] >= 1
    assert findings[0].evidence_source == "DailyMed"
    assert (findings[0].extra or {}).get("medlineplus_status") == "supports"


@patch("backend.services.evidence.medlineplus.fetch_medlineplus_drug", return_value=None)
@patch("backend.pipeline.cache.get_openfda_label_sections")
@patch("backend.services.clinical.allergy_detection._get_label_sections_for_med")
def test_direct_ingredient_match(mock_sections, mock_openfda, _mock_mp):
    mock_sections.return_value = {}
    mock_openfda.return_value = {}
    patient = {"allergies": ["Amoxicillin"]}
    medications = [{
        "status": "found",
        "generic_name": "amoxicillin",
        "raw_name": "Amoxil",
        "rxcui": "723",
        "related": {"IN": ["amoxicillin"]},
        "related_concepts": ["Penicillin Antibacterial"],
    }]
    with patch(
        "backend.services.clinical.allergy_detection._expand_allergy_via_rxnorm",
        return_value=({"amoxicillin"}, {"amoxicillin", "penicillin", "penicillins"}, set()),
    ):
        findings, report = _ci_allergy_findings(patient=patient, medications=medications)
    assert report["allergy_conflict_count"] >= 1
    assert any(f.match_type in {"ingredient", "ingredient_rxcui"} for f in findings)


@patch("backend.services.evidence.medlineplus.fetch_medlineplus_drug", return_value=None)
@patch("backend.pipeline.cache.get_openfda_label_sections")
@patch("backend.services.clinical.allergy_detection._get_label_sections_for_med")
def test_negative_control(mock_sections, mock_openfda, _mock_mp):
    mock_sections.return_value = LABETALOL_LABEL
    mock_openfda.return_value = {}
    patient = {"allergies": ["Penicillin G Sodium"]}
    medications = [{
        "status": "found",
        "generic_name": "labetalol",
        "raw_name": "Labetalol Hydrochloride 200 mg",
        "rxcui": "6185",
        "related": {"IN": ["labetalol"]},
        "related_concepts": ["Beta-Adrenergic Blocker", "Drug Hypersensitivity"],
        "ingredient_rxcuis": ["6185"],
    }]
    with patch(
        "backend.services.clinical.allergy_detection._expand_allergy_via_rxnorm",
        return_value=(
            {"penicillin"},
            {"penicillin", "penicillins", "penicillin antibacterial"},
            {"7980"},
        ),
    ):
        findings, report = _ci_allergy_findings(patient=patient, medications=medications)
    assert report["allergy_conflict_count"] == 0
    assert not findings


def test_empty_allergies():
    patient = {"allergies": []}
    medications = [{
        "status": "found",
        "generic_name": "aspirin",
        "raw_name": "Aspirin",
        "related": {"IN": ["aspirin"]},
    }]
    findings, report = _ci_allergy_findings(patient=patient, medications=medications)
    assert report["allergy_conflict_count"] == 0
    assert report["allergy_caution_count"] == 0
    assert not findings


def test_merge_replaces_legacy_allergy_findings():
    evidence = [Evidence(source="DailyMed", source_type="label", reference_url="https://example.com")]
    legacy = Finding(
        category="allergy",
        severity="high",
        recommendation="Review allergy cross-reactivity.",
        rationale="Penicillin",
        evidence=evidence,
        confidence="high",
        medication="Keflex",
        finding_id="legacy-allergy-1",
    )
    ci = Finding(
        category="allergy",
        severity="high",
        recommendation="Review allergy cross-reactivity.",
        rationale="Penicillin",
        evidence=evidence,
        confidence="high",
        medication="Keflex",
        finding_id="ci-allergy-1",
        engine="clinical_intelligence",
    )
    merged = merge_findings(
        legacy_findings=[legacy],
        governed_findings=[],
        allergy_findings=[ci],
    )
    assert len(merged) == 1
    assert merged[0].finding_id == "ci-allergy-1"
    assert merged[0].engine == "clinical_intelligence"


def test_generator_does_not_import_legacy_allergy_producer():
    from backend.services.reports import generator

    source = inspect.getsource(generator.build_clinical_report)
    assert "detect_allergy_conflicts" not in source
    assert "check_allergy_conflicts" not in source
    assert "ci_result.allergy_report" in source


def test_legacy_producer_module_removed():
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("backend.services.safety.allergies")


def test_legacy_producer_import_count_zero():
    repo_root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [
            "rg",
            "-l",
            r"check_allergy_conflicts|backend\.services\.safety\.allergies",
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
            "backend.services.intelligence.families.allergies",
            fromlist=["evaluate_allergy_findings"],
        )
    )
    assert "clinical.allergy_detection" in source
    assert "safety.allergies" not in source
