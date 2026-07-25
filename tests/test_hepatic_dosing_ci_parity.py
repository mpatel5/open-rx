"""Tests — Clinical Intelligence hepatic dose-adjustment family (legacy producer removed)."""

from __future__ import annotations

import importlib
import inspect
import subprocess
from pathlib import Path

import pytest

from backend.models.finding import Evidence, Finding
from backend.services.dosing.calculators import calculate_child_pugh
from backend.services.intelligence.families.hepatic_dosing import (
    CONTRAINDICATION_OWNED_ACTIONS,
    evaluate_hepatic_dose_findings,
    is_contraindication_owned_hepatic_action,
    is_hepatic_dose_family_finding,
)
from backend.services.intelligence.stages.merge import merge_findings
from backend.services.policy.engine import PolicyEngine
from backend.services.reports.hepatic_dosing import _hepatic_adjustments
from tests.med_fixtures import test_med as _med


_CHILD_PUGH_B_PATIENT = {
    "conditions": ["cirrhosis"],
    "labs": {
        "bilirubin": 2.5,
        "albumin": 3.0,
        "inr": 1.8,
        "ascites_grade": "mild",
        "encephalopathy_grade": "none",
    },
}


def _adjustment_signature(adjustment: dict) -> tuple:
    return (
        adjustment.get("action"),
        adjustment.get("rule_id"),
        adjustment.get("child_pugh_class"),
        adjustment.get("hepatic_severity"),
        adjustment.get("medication"),
        adjustment.get("how_to_adjust"),
    )


def _ci_hepatic_adjustments(patient: dict, medications: list[dict]) -> list[dict]:
    _, hepatic_report, hepatic_override_report = evaluate_hepatic_dose_findings(
        patient=patient,
        medications=medications,
    )
    return _hepatic_adjustments({
        "hepatic": hepatic_report,
        "hepatic_override": hepatic_override_report,
    })


def _assert_ci_metadata(findings: list[Finding]):
    for finding in findings:
        assert finding.engine == "clinical_intelligence"
        assert (finding.extra or {}).get("producer") == "clinical_intelligence"
        assert (finding.extra or {}).get("finding_family") == "hepatic_dose"


def test_ci_parity_child_pugh_b_oxycodone_reduce_dose():
    patient = dict(_CHILD_PUGH_B_PATIENT)
    meds = [_med("Oxycodone 5 mg tablet", "oxycodone")]
    cp = calculate_child_pugh(patient)
    assert cp and cp["class"] == "B"

    findings, hepatic_report, override_report = evaluate_hepatic_dose_findings(
        patient=patient,
        medications=meds,
    )
    assert override_report["adjustment_count"] >= 1
    assert any(adj.get("rule_id") == "oxycodone_child_pugh_b" for adj in override_report["adjustments"])
    assert findings
    assert findings[0].extra.get("action") == "reduce_dose"
    _assert_ci_metadata(findings)


def test_ci_child_pugh_c_oxycodone_avoid_or_reduce_kept():
    patient = {
        "conditions": ["cirrhosis"],
        "labs": {
            "bilirubin": 4.0,
            "albumin": 2.5,
            "inr": 2.5,
            "ascites_grade": "moderate",
            "encephalopathy_grade": "grade 3",
        },
    }
    meds = [_med("Oxycodone 5 mg tablet", "oxycodone")]
    _, _, override_report = evaluate_hepatic_dose_findings(patient=patient, medications=meds)
    actions = [adj.get("action") for adj in override_report.get("adjustments") or []]
    assert "avoid_or_reduce" in actions
    assert "avoid" not in actions


def test_ci_rifampin_child_pugh_c_avoid_filtered_from_hepatic_family():
    patient = {
        "conditions": ["cirrhosis"],
        "labs": {
            "bilirubin": 4.0,
            "albumin": 2.5,
            "inr": 2.5,
            "ascites_grade": "moderate",
            "encephalopathy_grade": "grade 3",
        },
    }
    meds = [_med("Rifampin 600 mg daily", "rifampin")]
    findings, hepatic_report, override_report = evaluate_hepatic_dose_findings(
        patient=patient,
        medications=meds,
    )
    assert override_report["adjustment_count"] == 0
    assert hepatic_report["adjustment_count"] == 0
    assert not findings


def test_ci_missing_hepatic_labs_note():
    _, hepatic_report, override_report = evaluate_hepatic_dose_findings(
        patient={},
        medications=[_med("Oxycodone 5 mg tablet", "oxycodone")],
    )
    assert hepatic_report["adjustment_count"] == 0
    assert override_report["adjustment_count"] == 0
    assert "hepatic dose guidance" in (hepatic_report.get("note") or "").lower()


def test_ci_child_pugh_snapshot_on_label_block():
    patient = dict(_CHILD_PUGH_B_PATIENT)
    meds = [_med("Oxycodone 5 mg tablet", "oxycodone")]
    _, hepatic_report, override_report = evaluate_hepatic_dose_findings(
        patient=patient,
        medications=meds,
    )
    cp = hepatic_report.get("child_pugh") or override_report.get("child_pugh")
    assert cp and cp.get("class") == "B"


def test_ci_evidence_provenance_child_pugh_override():
    patient = dict(_CHILD_PUGH_B_PATIENT)
    meds = [_med("Oxycodone 5 mg tablet", "oxycodone")]
    findings, _, override_report = evaluate_hepatic_dose_findings(
        patient=patient,
        medications=meds,
    )
    assert findings[0].evidence
    adj = override_report["adjustments"][0]
    assert adj.get("rule_id") == "oxycodone_child_pugh_b"
    assert adj.get("guideline")


def test_ci_morphine_child_pugh_b_c_reduce_dose():
    patient = dict(_CHILD_PUGH_B_PATIENT)
    meds = [_med("Morphine 15 mg tablet", "morphine")]
    _, _, override_report = evaluate_hepatic_dose_findings(patient=patient, medications=meds)
    assert override_report["adjustment_count"] >= 1
    assert override_report["adjustments"][0]["action"] == "reduce_dose"


def test_ci_negative_no_hepatic_meds():
    patient = dict(_CHILD_PUGH_B_PATIENT)
    meds = [_med("Lisinopril 10 mg daily", "lisinopril")]
    findings, hepatic_report, override_report = evaluate_hepatic_dose_findings(
        patient=patient,
        medications=meds,
    )
    assert not findings
    assert hepatic_report["adjustment_count"] == 0
    assert override_report["adjustment_count"] == 0


def test_policy_preserves_and_ranks_hepatic_findings():
    patient = dict(_CHILD_PUGH_B_PATIENT)
    meds = [_med("Oxycodone 5 mg tablet", "oxycodone")]
    findings, _, _ = evaluate_hepatic_dose_findings(patient=patient, medications=meds)
    ranked = PolicyEngine().apply(findings).findings
    assert len(ranked) >= 1
    assert ranked[0].severity in {"high", "moderate", "low"}


def test_merge_replaces_legacy_hepatic_findings():
    evidence = [Evidence(source="FDA label", source_type="label", reference_url="https://dailymed.nlm.nih.gov/")]
    legacy = Finding(
        category="hepatic_dose",
        severity="moderate",
        recommendation="Reduce dose",
        rationale="Child-Pugh B",
        evidence=evidence,
        confidence="high",
        medication="oxycodone",
        finding_id="legacy-hepatic-1",
        engine="hepatic_dosing",
    )
    ci = Finding(
        category="hepatic_dose",
        severity="moderate",
        recommendation="Reduce dose",
        rationale="Child-Pugh B",
        evidence=evidence,
        confidence="high",
        medication="oxycodone",
        finding_id="hepatic-oxycodone-b",
        engine="clinical_intelligence",
        extra={"finding_family": "hepatic_dose", "producer": "clinical_intelligence"},
    )
    merged = merge_findings(
        legacy_findings=[legacy],
        governed_findings=[],
        hepatic_dose_findings=[ci],
    )
    assert len(merged) == 1
    assert merged[0].engine == "clinical_intelligence"
    assert is_hepatic_dose_family_finding(legacy)


def test_generator_stubs_hepatic_before_legacy_adapter():
    from backend.services.reports import generator

    source = inspect.getsource(generator.build_clinical_report)
    assert "EMPTY_HEPATIC_DOSE_REPORT" in source
    assert "EMPTY_HEPATIC_OVERRIDE_REPORT" in source
    assert "hepatic_dose_report" in source
    assert "hepatic_override_report" in source


def test_contraindication_owned_actions_constant():
    assert "avoid" in CONTRAINDICATION_OWNED_ACTIONS
    assert "avoid_or_reduce" not in CONTRAINDICATION_OWNED_ACTIONS


def test_ci_family_imports_neutral_detection_only():
    source = inspect.getsource(
        __import__(
            "backend.services.intelligence.families.hepatic_dosing",
            fromlist=["evaluate_hepatic_dose_findings"],
        )
    )
    assert "clinical.hepatic_dosing_detection" in source
    assert "dosing.adjustments" not in source
    assert "dosing.label_engine" not in source
    assert "dosing.override_engine" not in source


def test_legacy_adjustments_producer_removed():
    adjustments = importlib.import_module("backend.services.dosing.adjustments")
    assert not hasattr(adjustments, "build_hepatic_dose_report")
    assert not hasattr(adjustments, "build_hepatic_override_report")


def test_legacy_producer_import_count_zero():
    repo_root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [
            "rg",
            "-l",
            (
                r"dosing\.adjustments import.*build_hepatic|"
                r"from backend\.services\.dosing\.adjustments import.*build_hepatic"
            ),
            "--glob",
            "*.py",
            str(repo_root),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    matches = [line for line in (result.stdout or "").splitlines() if line.strip()]
    assert matches == []
