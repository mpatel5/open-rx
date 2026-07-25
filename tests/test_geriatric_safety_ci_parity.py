"""Tests — Clinical Intelligence geriatric safety family (legacy producer removed)."""

from __future__ import annotations

import importlib
import inspect
import subprocess
from pathlib import Path

from backend.models.finding import Evidence, Finding
from backend.services.intelligence.families.geriatric_safety import (
    EMPTY_GERIATRIC_SAFETY_REPORT,
    evaluate_geriatric_safety_findings,
    is_geriatric_safety_family_finding,
)
from backend.services.intelligence.legacy_adapter import LegacyClinicalAdapter, LegacyClinicalBundle
from backend.services.intelligence.stages.merge import merge_findings
from backend.services.intelligence.families.deprescribing import build_deprescribing_report
from tests.med_fixtures import test_med as _med


def _assert_ci_metadata(findings: list[Finding]):
    for finding in findings:
        assert finding.engine == "clinical_intelligence"
        assert finding.category == "geriatric_safety"
        assert (finding.extra or {}).get("producer") == "clinical_intelligence"
        assert (finding.extra or {}).get("finding_family") == "geriatric_safety"


def test_ci_long_acting_benzodiazepine_finding():
    findings, report = evaluate_geriatric_safety_findings(
        patient={"age": 72},
        medications=[_med("Diazepam 5 mg tablet", "diazepam")],
    )
    rule_ids = {item["rule_id"] for item in report["findings"]}
    assert "geriatric_beers_long_acting_benzodiazepine" in rule_ids
    assert findings
    _assert_ci_metadata(findings)
    assert all(is_geriatric_safety_family_finding(f) for f in findings)


def test_deprescribing_does_not_own_geriatric_safety_findings():
    patient = {"age": 72}
    meds = [_med("Diazepam 5 mg tablet", "diazepam")]
    geriatric_findings, _ = evaluate_geriatric_safety_findings(patient=patient, medications=meds)
    deprescribing_report = build_deprescribing_report(
        patient=patient,
        medications=meds,
    )
    assert geriatric_findings
    assert all(is_geriatric_safety_family_finding(f) for f in geriatric_findings)
    assert all(not is_geriatric_safety_family_finding(f) for f in deprescribing_report.get("findings", []))


def test_generator_reads_geriatric_safety_from_ci():
    from backend.services.reports import generator

    source = inspect.getsource(generator.build_clinical_report)
    assert "ci_result.geriatric_safety_report" in source
    assert "build_geriatric_safety_report" not in source


def test_legacy_adapter_emits_no_geriatric_safety_findings():
    output = LegacyClinicalAdapter().produce_findings(
        LegacyClinicalBundle(
            guideline_report={"findings": []},
            dose_adjustment_report={},
            patient={},
            medications=[],
        )
    )
    for finding in output.legacy_findings:
        assert not is_geriatric_safety_family_finding(finding)


def test_ci_family_imports_neutral_detection_only():
    source = inspect.getsource(
        __import__(
            "backend.services.intelligence.families.geriatric_safety",
            fromlist=["evaluate_geriatric_safety_findings"],
        )
    )
    assert "clinical.geriatric_detection" in source
    assert "safety.geriatric_safety" not in source
    assert "optimization.deprescribing" not in source


def test_safety_package_absent():
    repo_root = Path(__file__).resolve().parents[1]
    assert not (repo_root / "backend/services/safety").exists()


def test_legacy_producer_import_count_zero():
    repo_root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [
            "rg",
            "-n",
            r"safety\.geriatric_safety|from backend\.services\.safety",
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


def test_single_build_geriatric_safety_report_implementation():
    detection = importlib.import_module("backend.services.clinical.geriatric_detection")
    assert hasattr(detection, "build_geriatric_safety_report")
    repo_root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [
            "rg",
            "-l",
            r"def build_geriatric_safety_report",
            "--glob",
            "*.py",
            str(repo_root / "backend"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    matches = sorted(line for line in (result.stdout or "").splitlines() if line.strip())
    assert matches == [str(repo_root / "backend/services/clinical/geriatric_detection.py")]


def test_merge_replaces_legacy_geriatric_safety_findings():
    evidence = [Evidence(source="AGS Beers", source_type="curated", reference_url="https://example.test/")]
    legacy = Finding(
        category="geriatric_safety",
        severity="high",
        recommendation="Avoid long-acting benzodiazepines",
        rationale="geriatric",
        evidence=evidence,
        confidence="high",
        medication="diazepam",
        finding_id="legacy-geriatric-safety-1",
        engine="geriatric_safety",
        legacy_finding_type="geriatric_safety",
    )
    ci = Finding(
        category="geriatric_safety",
        severity="high",
        recommendation="Avoid long-acting benzodiazepines",
        rationale="geriatric",
        evidence=evidence,
        confidence="high",
        medication="diazepam",
        finding_id="GERIATRIC_BEERS_LONG_ACTING_BENZODIAZEPINE",
        engine="clinical_intelligence",
        extra={"finding_family": "geriatric_safety", "producer": "clinical_intelligence"},
    )
    merged = merge_findings(
        legacy_findings=[legacy],
        governed_findings=[],
        geriatric_safety_findings=[ci],
    )
    assert len(merged) == 1
    assert merged[0].engine == "clinical_intelligence"
    assert is_geriatric_safety_family_finding(legacy)


def test_empty_geriatric_safety_report_shape():
    assert EMPTY_GERIATRIC_SAFETY_REPORT["geriatric_safety_finding_count"] == 0
    assert EMPTY_GERIATRIC_SAFETY_REPORT["findings"] == []
