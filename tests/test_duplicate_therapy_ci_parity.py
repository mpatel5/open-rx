"""Parity tests — Clinical Intelligence duplicate therapy family sole producer."""

from __future__ import annotations

import inspect

from backend.services.intelligence.families.duplicate_therapy import evaluate_duplicate_therapy_report
from backend.services.safety.duplicate_therapy import check_duplicate_therapy


def _legacy_report(medications: list[dict]) -> dict:
    return check_duplicate_therapy(medications)


def _ci_report(medications: list[dict]) -> dict:
    return evaluate_duplicate_therapy_report(medications=medications)


def _parity_signature(report: dict) -> list[tuple]:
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


def assert_duplicate_therapy_parity(*, medications: list[dict]) -> None:
    legacy = _legacy_report(medications)
    ci = _ci_report(medications)
    assert legacy["duplicate_therapy_count"] == ci["duplicate_therapy_count"]
    assert _parity_signature(legacy) == _parity_signature(ci)
    for entry in ci.get("duplicates") or []:
        assert entry.get("producer") == "clinical_intelligence"
        assert entry.get("finding_family") == "duplicate_therapy"


def test_ci_parity_same_ingredient_brand_generic():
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
    assert_duplicate_therapy_parity(medications=medications)


def test_ci_parity_statin_class_overlap():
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
    assert_duplicate_therapy_parity(medications=medications)
    ci = _ci_report(medications)
    dup = ci["duplicates"][0]
    assert dup["reason"] == "same_therapeutic_class"
    assert "Duplicate HMG-CoA reductase inhibitor" in dup["recommendation"]


def test_ci_parity_ace_inhibitor_class_overlap():
    medications = [
        {
            "status": "found",
            "raw_name": "Lisinopril 10 mg",
            "generic_name": "lisinopril",
            "related": {"IN": ["lisinopril"]},
            "related_concepts": ["Angiotensin Converting Enzyme Inhibitors"],
        },
        {
            "status": "found",
            "raw_name": "Enalapril 5 mg",
            "generic_name": "enalapril",
            "related": {"IN": ["enalapril"]},
            "related_concepts": ["Angiotensin Converting Enzyme Inhibitors"],
        },
    ]
    assert_duplicate_therapy_parity(medications=medications)


def test_ci_parity_negative_control():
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
            "related_concepts": ["Angiotensin Converting Enzyme Inhibitors"],
        },
    ]
    assert_duplicate_therapy_parity(medications=medications)
    assert _ci_report(medications)["duplicate_therapy_count"] == 0


def test_ci_parity_skips_unresolved_medications():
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
    assert_duplicate_therapy_parity(medications=medications)
    assert _ci_report(medications)["duplicate_therapy_count"] == 0


def test_generator_does_not_import_legacy_duplicate_producer():
    from backend.services.reports import generator

    source = inspect.getsource(generator._run_regimen_safety_checks)
    assert "check_duplicate_therapy" not in source
    assert "duplicate_therapy_report" not in source
