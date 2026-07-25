"""Tests — Clinical Intelligence pregnancy dose-adjustment family (legacy producer removed)."""

from __future__ import annotations

import importlib
import inspect
import subprocess
from pathlib import Path

from backend.models.finding import Evidence, Finding
from backend.services.intelligence.families.pregnancy_dosing import (
    CONTRAINDICATION_OWNED_ACTIONS,
    EMPTY_PREGNANCY_DOSE_REPORT,
    evaluate_pregnancy_dose_findings,
    is_contraindication_owned_pregnancy_action,
    is_pregnancy_dose_family_finding,
    is_pregnancy_safety_finding,
)
from backend.services.intelligence.stages.merge import merge_findings
from backend.services.policy.engine import PolicyEngine
from tests.med_fixtures import test_med as _med


def _assert_ci_metadata(findings: list[Finding]):
    for finding in findings:
        assert finding.engine == "clinical_intelligence"
        assert finding.category == "pregnancy_dose"
        assert (finding.extra or {}).get("producer") == "clinical_intelligence"
        assert (finding.extra or {}).get("finding_family") == "pregnancy_dose"
        assert not is_pregnancy_safety_finding(finding)


def test_ci_warfarin_pregnancy_switch():
    patient = {"pregnant": True, "pregnancy_trimester": 1}
    meds = [_med("Warfarin 5 mg tablet", "warfarin")]
    findings, report = evaluate_pregnancy_dose_findings(patient=patient, medications=meds)
    assert report["adjustment_count"] == 1
    assert report["adjustments"][0]["rule_id"] == "warfarin_pregnancy_switch"
    assert findings[0].extra.get("action") == "switch_therapy"
    assert findings[0].match_type == "pregnancy_dose_rule"
    _assert_ci_metadata(findings)


def test_ci_levothyroxine_pregnancy_monitoring():
    patient = {"pregnant": True, "pregnancy_trimester": 2}
    meds = [_med("Levothyroxine 100 mcg daily", "levothyroxine")]
    findings, report = evaluate_pregnancy_dose_findings(patient=patient, medications=meds)
    assert report["adjustment_count"] == 1
    assert report["adjustments"][0]["rule_id"] == "levothyroxine_pregnancy_monitor"
    assert findings[0].extra.get("action") == "increase_monitoring"
    _assert_ci_metadata(findings)


def test_ci_insulin_pregnancy_titration():
    patient = {"pregnant": True}
    meds = [_med("Insulin glargine 20 units daily", "insulin glargine", extra_classes=["Insulin"])]
    findings, report = evaluate_pregnancy_dose_findings(patient=patient, medications=meds)
    assert report["adjustment_count"] == 1
    assert report["adjustments"][0]["rule_id"] == "insulin_pregnancy_titration"
    assert findings[0].extra.get("action") == "intensify_monitoring"
    _assert_ci_metadata(findings)


def test_ci_non_pregnant_zero_adjustments():
    _, report = evaluate_pregnancy_dose_findings(
        patient={"pregnant": False},
        medications=[_med("Warfarin 5 mg tablet", "warfarin")],
    )
    assert report["adjustment_count"] == 0
    assert "pregnancy is documented" in (report.get("note") or "").lower()


def test_ci_missing_pregnancy_flag_note():
    _, report = evaluate_pregnancy_dose_findings(
        patient={},
        medications=[_med("Warfarin 5 mg tablet", "warfarin")],
    )
    assert report["adjustment_count"] == 0


def test_pregnancy_report_distinct_from_dose_adjustment_block():
    """pregnancy_report (safety narrative) must not alias pregnancy_dose adjustments."""
    from backend.services.reports import generator

    clinical_source = inspect.getsource(generator.build_clinical_report)
    assert "pregnancy_dose_adjustment_report" in clinical_source
    assert "pregnancy_report" in clinical_source
    assert "public_pregnancy_report(pregnancy_report)" in clinical_source
    assert "EMPTY_PREGNANCY_DOSE_REPORT" not in clinical_source

    patient = {"pregnant": True, "pregnancy_trimester": 1}
    meds = [_med("Warfarin 5 mg tablet", "warfarin")]
    _, dose_block = evaluate_pregnancy_dose_findings(patient=patient, medications=meds)
    assert "adjustments" in dose_block
    assert dose_block["adjustment_count"] == 1
    assert dose_block is not EMPTY_PREGNANCY_DOSE_REPORT or dose_block["adjustment_count"] > 0


def test_policy_preserves_pregnancy_dose_findings():
    patient = {"pregnant": True}
    meds = [_med("Warfarin 5 mg tablet", "warfarin")]
    findings, _ = evaluate_pregnancy_dose_findings(patient=patient, medications=meds)
    ranked = PolicyEngine().apply(findings).findings
    assert len(ranked) == 1


def test_merge_replaces_legacy_pregnancy_dose_findings():
    evidence = [Evidence(source="ACOG", source_type="consensus", reference_url="https://www.acog.org/")]
    legacy = Finding(
        category="pregnancy_dose",
        severity="high",
        recommendation="Switch to LMWH",
        rationale="pregnancy trimester 1",
        evidence=evidence,
        confidence="high",
        medication="warfarin",
        finding_id="legacy-pregnancy-dose-1",
        engine="pregnancy_dose_adjustment",
        legacy_finding_type="pregnancy_dose_adjustment",
    )
    ci = Finding(
        category="pregnancy_dose",
        severity="high",
        recommendation="Switch to LMWH",
        rationale="pregnancy trimester 1",
        evidence=evidence,
        confidence="high",
        medication="warfarin",
        finding_id="WARFARIN_PREGNANCY_SWITCH",
        engine="clinical_intelligence",
        extra={"finding_family": "pregnancy_dose", "producer": "clinical_intelligence"},
    )
    merged = merge_findings(
        legacy_findings=[legacy],
        governed_findings=[],
        pregnancy_dose_findings=[ci],
    )
    assert len(merged) == 1
    assert merged[0].engine == "clinical_intelligence"
    assert is_pregnancy_dose_family_finding(legacy)


def test_generator_reads_pregnancy_dose_from_ci():
    from backend.services.reports import generator

    clinical_source = inspect.getsource(generator.build_clinical_report)
    secondary_source = inspect.getsource(generator._run_secondary_clinical_checks)
    assert "ci_result.pregnancy_dose_adjustment_report" in clinical_source
    assert "check_pregnancy_dosing" not in secondary_source
    assert "build_reproductive_safety_report" not in secondary_source
    assert "EMPTY_PREGNANCY_DOSE_REPORT" not in clinical_source


def test_empty_pregnancy_dose_report_shape():
    assert EMPTY_PREGNANCY_DOSE_REPORT["adjustment_count"] == 0
    assert EMPTY_PREGNANCY_DOSE_REPORT["adjustments"] == []


def test_contraindication_owned_actions_constant():
    assert "avoid" in CONTRAINDICATION_OWNED_ACTIONS
    assert "switch_therapy" not in CONTRAINDICATION_OWNED_ACTIONS


def test_ci_family_imports_neutral_detection_only():
    source = inspect.getsource(
        __import__(
            "backend.services.intelligence.families.pregnancy_dosing",
            fromlist=["evaluate_pregnancy_dose_findings"],
        )
    )
    assert "clinical.pregnancy_dosing_detection" in source
    assert "dosing.adjustments" not in source
    assert "dosing.override_engine" not in source
    assert "safety.pregnancy_dosing" not in source


def test_legacy_adjustments_producer_removed():
    adjustments = importlib.import_module("backend.services.dosing.adjustments")
    assert not hasattr(adjustments, "build_pregnancy_dose_report")


def test_legacy_producer_import_count_zero():
    repo_root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [
            "rg",
            "-l",
            (
                r"dosing\.adjustments import.*build_pregnancy|"
                r"from backend\.services\.dosing\.adjustments import.*build_pregnancy"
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


def test_override_eval_pregnancy_is_delegate_only():
    override_engine = importlib.import_module("backend.services.dosing.override_engine")
    source = inspect.getsource(override_engine._eval_pregnancy)
    assert "clinical.pregnancy_dosing_detection" in source
    assert "evaluate_pregnancy_override_adjustments" in source
