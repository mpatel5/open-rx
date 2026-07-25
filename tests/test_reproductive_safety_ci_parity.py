"""Tests — Clinical Intelligence reproductive safety family (legacy producer removed)."""

from __future__ import annotations

import importlib
import inspect
import subprocess
from pathlib import Path
from unittest.mock import patch

from backend.models.finding import Evidence, Finding
from backend.services.intelligence.families.pregnancy_dosing import (
    is_pregnancy_dose_family_finding,
)
from backend.services.intelligence.families.reproductive_safety import (
    EMPTY_REPRODUCTIVE_SAFETY_REPORT,
    evaluate_reproductive_safety_findings,
    is_reproductive_safety_family_finding,
)
from backend.services.intelligence.legacy_adapter import LegacyClinicalAdapter, LegacyClinicalBundle
from backend.services.intelligence.stages.merge import merge_findings
from tests.med_fixtures import test_med as _med


def _assert_ci_metadata(findings: list[Finding]):
    for finding in findings:
        assert finding.engine == "clinical_intelligence"
        assert finding.category == "pregnancy"
        assert (finding.extra or {}).get("producer") == "clinical_intelligence"
        assert (finding.extra or {}).get("finding_family") == "reproductive_safety"
        assert not is_pregnancy_dose_family_finding(finding)


def test_ci_reproductive_safety_mothertobaby_finding():
    patient = {"pregnant": True}
    mtb = {
        "found": True,
        "pregnancy_summary": "ACE inhibitors are contraindicated in pregnancy.",
        "pregnancy_excerpt": "ACE inhibitors are contraindicated in pregnancy.",
        "pregnancy_severity": "high",
        "reference_url": "https://mothertobaby.org/fact-sheets/lisinopril-pregnancy/",
    }
    with patch(
        "backend.services.clinical.reproductive_safety_detection.retrieve_reproductive_evidence",
        return_value=None,
    ), patch(
        "backend.services.clinical.reproductive_safety_detection.fetch_mothertobaby_record",
        return_value=mtb,
    ), patch(
        "backend.services.clinical.reproductive_safety_detection._fetch_medlineplus_record",
        return_value=None,
    ), patch(
        "backend.services.clinical.reproductive_safety_detection._collect_dailymed_pregnancy_text",
        return_value=None,
    ):
        findings, report = evaluate_reproductive_safety_findings(
            patient=patient,
            medications=[_med("Lisinopril 10 mg", "lisinopril")],
        )
    assert report["pregnancy_dose_finding_count"] >= 1
    assert findings
    _assert_ci_metadata(findings)
    assert all(is_reproductive_safety_family_finding(f) for f in findings)


def test_reproductive_safety_distinct_from_pregnancy_dose():
    from backend.services.intelligence.families.pregnancy_dosing import evaluate_pregnancy_dose_findings

    patient = {"pregnant": True, "pregnancy_trimester": 1}
    meds = [_med("Warfarin 5 mg tablet", "warfarin")]
    dose_findings, dose_report = evaluate_pregnancy_dose_findings(patient=patient, medications=meds)
    mtb = {
        "found": True,
        "pregnancy_summary": "Warfarin can cause birth defects.",
        "pregnancy_excerpt": "Warfarin can cause birth defects.",
        "pregnancy_severity": "high",
        "reference_url": "https://mothertobaby.org/fact-sheets/warfarin/",
    }
    with patch(
        "backend.services.clinical.reproductive_safety_detection.retrieve_reproductive_evidence",
        return_value=None,
    ), patch(
        "backend.services.clinical.reproductive_safety_detection.fetch_mothertobaby_record",
        return_value=mtb,
    ), patch(
        "backend.services.clinical.reproductive_safety_detection._fetch_medlineplus_record",
        return_value=None,
    ), patch(
        "backend.services.clinical.reproductive_safety_detection._collect_dailymed_pregnancy_text",
        return_value=None,
    ):
        safety_findings, safety_report = evaluate_reproductive_safety_findings(
            patient=patient,
            medications=meds,
        )
    assert safety_report["pregnancy_dose_finding_count"] >= 1
    assert dose_report["adjustment_count"] == 1
    assert all(f.category == "pregnancy_dose" for f in dose_findings)
    assert all(f.category == "pregnancy" for f in safety_findings)
    assert all(not is_pregnancy_dose_family_finding(f) for f in safety_findings)
    assert all(is_reproductive_safety_family_finding(f) for f in safety_findings)


def test_generator_reads_reproductive_safety_from_ci():
    from backend.services.reports import generator

    clinical_source = inspect.getsource(generator.build_clinical_report)
    secondary_source = inspect.getsource(generator._run_secondary_clinical_checks)
    assert "ci_result.reproductive_safety_report" in clinical_source
    assert "check_pregnancy_dosing" not in secondary_source
    assert "build_reproductive_safety_report" not in secondary_source


def test_legacy_adapter_emits_no_reproductive_safety_findings():
    output = LegacyClinicalAdapter().produce_findings(
        LegacyClinicalBundle(
            deprescribing_report={"findings": []},
            geriatric_safety_report={"findings": []},
            guideline_report={"findings": []},
            dose_adjustment_report={},
            patient={},
            medications=[],
        )
    )
    for finding in output.legacy_findings:
        assert not is_reproductive_safety_family_finding(finding)


def test_ci_family_imports_neutral_detection_only():
    source = inspect.getsource(
        __import__(
            "backend.services.intelligence.families.reproductive_safety",
            fromlist=["evaluate_reproductive_safety_findings"],
        )
    )
    assert "clinical.reproductive_safety_detection" in source
    assert "safety.pregnancy_dosing" not in source


def test_legacy_producer_module_absent():
    repo_root = Path(__file__).resolve().parents[1]
    assert not (repo_root / "backend/services/safety/pregnancy_dosing.py").exists()


def test_legacy_producer_import_count_zero():
    repo_root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [
            "rg",
            "-n",
            r"check_pregnancy_dosing|from backend\.services\.safety\.pregnancy_dosing",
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


def test_merge_replaces_legacy_reproductive_safety_findings():
    evidence = [Evidence(source="MotherToBaby", source_type="retrieved", reference_url="https://example.test/")]
    legacy = Finding(
        category="pregnancy",
        severity="high",
        recommendation="Avoid in pregnancy",
        rationale="pregnancy",
        evidence=evidence,
        confidence="high",
        medication="lisinopril",
        finding_id="legacy-reproductive-safety-1",
        engine="pregnancy_dosing",
        legacy_finding_type="pregnancy_safety",
    )
    ci = Finding(
        category="pregnancy",
        severity="high",
        recommendation="Avoid in pregnancy",
        rationale="pregnancy",
        evidence=evidence,
        confidence="high",
        medication="lisinopril",
        finding_id="LISINOPRIL_PREGNANCY",
        engine="clinical_intelligence",
        extra={"finding_family": "reproductive_safety", "producer": "clinical_intelligence"},
    )
    merged = merge_findings(
        legacy_findings=[legacy],
        governed_findings=[],
        reproductive_safety_findings=[ci],
    )
    assert len(merged) == 1
    assert merged[0].engine == "clinical_intelligence"
    assert is_reproductive_safety_family_finding(legacy)


def test_empty_reproductive_safety_report_shape():
    assert EMPTY_REPRODUCTIVE_SAFETY_REPORT["pregnancy_dose_finding_count"] == 0
    assert EMPTY_REPRODUCTIVE_SAFETY_REPORT["findings"] == []


def test_detection_module_exports_build_report():
    detection = importlib.import_module("backend.services.clinical.reproductive_safety_detection")
    assert hasattr(detection, "build_reproductive_safety_report")
    assert hasattr(detection, "medlineplus_indicates_pregnancy_concern")
