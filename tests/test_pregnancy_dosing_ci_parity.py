"""Tests — Clinical Intelligence pregnancy dose-adjustment family (legacy producer removed)."""

from __future__ import annotations

import importlib
import inspect
import subprocess
from pathlib import Path
from unittest.mock import patch

from backend.models.finding import Evidence, Finding
from backend.services.findings.adapters import adapt_pregnancy_report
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
from backend.services.safety.pregnancy_dosing import check_pregnancy_dosing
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


def test_safety_findings_not_pregnancy_dose_family():
    patient = {"pregnant": True}
    mtb = {
        "found": True,
        "pregnancy_summary": "ACE inhibitors are contraindicated in pregnancy.",
        "pregnancy_excerpt": "ACE inhibitors are contraindicated in pregnancy.",
        "pregnancy_severity": "high",
        "reference_url": "https://mothertobaby.org/fact-sheets/lisinopril-pregnancy/",
    }
    with patch(
        "backend.services.safety.pregnancy_dosing.retrieve_reproductive_evidence",
        return_value=None,
    ), patch(
        "backend.services.safety.pregnancy_dosing.fetch_mothertobaby_record",
        return_value=mtb,
    ), patch(
        "backend.services.safety.pregnancy_dosing._fetch_medlineplus_record",
        return_value=None,
    ), patch(
        "backend.services.safety.pregnancy_dosing._collect_dailymed_pregnancy_text",
        return_value=None,
    ):
        safety_report = check_pregnancy_dosing([_med("Lisinopril 10 mg", "lisinopril")], patient)
    safety_findings = adapt_pregnancy_report(safety_report)
    assert safety_findings
    assert all(f.category == "pregnancy" for f in safety_findings)
    assert all(not is_pregnancy_dose_family_finding(f) for f in safety_findings)
    assert all(is_pregnancy_safety_finding(f) for f in safety_findings)


def test_dose_and_safety_paths_remain_separate_for_warfarin():
    patient = {"pregnant": True, "pregnancy_trimester": 1}
    meds = [_med("Warfarin 5 mg tablet", "warfarin")]
    dose_findings, dose_report = evaluate_pregnancy_dose_findings(patient=patient, medications=meds)
    assert dose_report["adjustment_count"] == 1
    mtb = {
        "found": True,
        "pregnancy_summary": "Warfarin can cause birth defects.",
        "pregnancy_excerpt": "Warfarin can cause birth defects.",
        "pregnancy_severity": "high",
        "reference_url": "https://mothertobaby.org/fact-sheets/warfarin/",
    }
    with patch(
        "backend.services.safety.pregnancy_dosing.retrieve_reproductive_evidence",
        return_value=None,
    ), patch(
        "backend.services.safety.pregnancy_dosing.fetch_mothertobaby_record",
        return_value=mtb,
    ), patch(
        "backend.services.safety.pregnancy_dosing._fetch_medlineplus_record",
        return_value=None,
    ), patch(
        "backend.services.safety.pregnancy_dosing._collect_dailymed_pregnancy_text",
        return_value=None,
    ):
        safety_report = check_pregnancy_dosing(meds, patient)
    safety_findings = adapt_pregnancy_report(safety_report)
    assert safety_findings
    assert dose_findings
    assert all(f.category == "pregnancy_dose" for f in dose_findings)
    assert all(f.category == "pregnancy" for f in safety_findings)


def test_pregnancy_report_distinct_from_dose_adjustment_block():
    """pregnancy_report (safety narrative) must not alias pregnancy_dose adjustments."""
    from backend.services.reports import generator

    clinical_source = inspect.getsource(generator.build_clinical_report)
    assert "pregnancy_dose_adjustment_report" in clinical_source
    assert "pregnancy_dose_report" in clinical_source
    assert "public_pregnancy_report(pregnancy_dose_report)" in clinical_source
    assert '"pregnancy_dose": dict(EMPTY_PREGNANCY_DOSE_REPORT)' in clinical_source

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


def test_generator_stubs_pregnancy_dose_block_not_safety_report():
    from backend.services.reports import generator

    clinical_source = inspect.getsource(generator.build_clinical_report)
    secondary_source = inspect.getsource(generator._run_secondary_clinical_checks)
    assert "EMPTY_PREGNANCY_DOSE_REPORT" in clinical_source
    assert '"pregnancy_dose": dict(EMPTY_PREGNANCY_DOSE_REPORT)' in clinical_source
    assert "pregnancy_dose_adjustment_report" in clinical_source
    assert "check_pregnancy_dosing" in secondary_source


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


def test_pregnancy_safety_producer_untouched():
    safety = importlib.import_module("backend.services.safety.pregnancy_dosing")
    assert hasattr(safety, "check_pregnancy_dosing")
