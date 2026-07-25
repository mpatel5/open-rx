"""Tests — Clinical Intelligence duplicate therapy family (legacy producer removed)."""

from __future__ import annotations

import importlib
import inspect

import pytest

from backend.services.intelligence.families.duplicate_therapy import evaluate_duplicate_therapy_report


def _ci_report(medications: list[dict]) -> dict:
    return evaluate_duplicate_therapy_report(medications=medications)


def _duplicate_signature(report: dict) -> list[tuple]:
    rows: list[tuple] = []
    for entry in report.get("duplicates") or []:
        rows.append((
            entry.get("reason"),
            entry.get("severity"),
            (entry.get("generic1") or "").lower(),
            (entry.get("generic2") or "").lower(),
            tuple(entry.get("shared_ingredients") or []),
            tuple(entry.get("shared_therapeutic_classes") or []),
            entry.get("recommendation"),
            entry.get("clinical_effect"),
        ))
    return sorted(rows)


def test_same_ingredient_brand_generic():
    medications = [
        {
            "status": "found",
            "raw_name": "Lisinopril 10 mg",
            "generic_name": "lisinopril",
            "related": {"IN": ["lisinopril"]},
        },
        {
            "status": "found",
            "raw_name": "Zestril 20 mg",
            "generic_name": "lisinopril",
            "related": {"IN": ["lisinopril"]},
        },
    ]
    ci = _ci_report(medications)
    assert ci["duplicate_therapy_count"] == 1
    dup = ci["duplicates"][0]
    assert dup["reason"] == "same_active_ingredient"
    assert dup["producer"] == "clinical_intelligence"
    assert dup["finding_family"] == "duplicate_therapy"


def test_statin_class_overlap():
    medications = [
        {
            "status": "found",
            "raw_name": "Atorvastatin 80 mg daily",
            "generic_name": "atorvastatin",
            "related": {"IN": ["atorvastatin"]},
            "related_concepts": ["HMG-CoA Reductase Inhibitors (Statins)"],
        },
        {
            "status": "found",
            "raw_name": "Simvastatin 40 mg daily",
            "generic_name": "simvastatin",
            "related": {"IN": ["simvastatin"]},
            "related_concepts": ["HMG-CoA Reductase Inhibitors (Statins)"],
        },
    ]
    ci = _ci_report(medications)
    assert ci["duplicate_therapy_count"] == 1
    dup = ci["duplicates"][0]
    assert dup["reason"] == "same_therapeutic_class"
    assert "Duplicate HMG-CoA reductase inhibitor" in dup["recommendation"]
    assert dup["producer"] == "clinical_intelligence"


def test_ace_inhibitor_class_overlap():
    medications = [
        {
            "status": "found",
            "raw_name": "Lisinopril 10 mg",
            "generic_name": "lisinopril",
            "related": {"IN": ["lisinopril"]},
            "related_concepts": ["ACE Inhibitors"],
        },
        {
            "status": "found",
            "raw_name": "Enalapril 5 mg",
            "generic_name": "enalapril",
            "related": {"IN": ["enalapril"]},
            "related_concepts": ["ACE Inhibitors"],
        },
    ]
    ci = _ci_report(medications)
    assert ci["duplicate_therapy_count"] == 1
    assert _duplicate_signature(ci)


def test_negative_control():
    medications = [
        {
            "status": "found",
            "raw_name": "Metformin 500 mg",
            "generic_name": "metformin",
            "related": {"IN": ["metformin"]},
            "related_concepts": ["Biguanides"],
        },
        {
            "status": "found",
            "raw_name": "Lisinopril 10 mg",
            "generic_name": "lisinopril",
            "related": {"IN": ["lisinopril"]},
            "related_concepts": ["ACE Inhibitors"],
        },
    ]
    assert _ci_report(medications)["duplicate_therapy_count"] == 0


def test_skips_unresolved_medications():
    medications = [
        {"status": "not_found", "raw_name": "Unknown A"},
        {
            "status": "found",
            "raw_name": "Atorvastatin 80 mg",
            "generic_name": "atorvastatin",
            "related": {"IN": ["atorvastatin"]},
            "related_concepts": ["HMG-CoA Reductase Inhibitors (Statins)"],
        },
    ]
    assert _ci_report(medications)["duplicate_therapy_count"] == 0


def test_generator_does_not_import_legacy_duplicate_producer():
    from backend.services.reports import generator

    source = inspect.getsource(generator.build_clinical_report)
    assert "check_duplicate_therapy" not in source
    assert "ci_result.duplicate_therapy_report" in source


def test_legacy_producer_module_removed():
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("backend.services.safety.duplicate_therapy")


def test_legacy_producer_import_count_zero():
    import subprocess
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [
            "rg",
            "-l",
            r"check_duplicate_therapy|backend\.services\.safety\.duplicate_therapy",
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
