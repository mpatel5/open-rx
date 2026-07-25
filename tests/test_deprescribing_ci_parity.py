"""Clinical Intelligence deprescribing producer parity and ownership tests."""

from __future__ import annotations

import importlib
import inspect
from typing import Any

import pytest

from backend.models.finding import Finding
from backend.services.intelligence.families.deprescribing import (
    evaluate_deprescribing_findings,
    is_deprescribing_family_finding,
)
from backend.services.optimization.deprescribing import build_deprescribing_report as build_legacy_deprescribing_report
from backend.services.dosing.calculators import run_risk_calculators
from tests.med_fixtures import test_med as _med

_FORBIDDEN_IMPORT_MARKERS = (
    "optimization.deprescribing",
    "clinical.geriatric_detection",
    "clinical.interaction_detection",
    "clinical.duplicate_therapy_detection",
    "clinical.contraindication_detection",
    "clinical.renal_dosing_detection",
    "clinical.hepatic_dosing_detection",
    "intelligence.families.geriatric_safety",
    "intelligence.families.interactions",
)


def _normalize_deprescribing_report(report: dict[str, Any]) -> dict[str, Any]:
    findings = []
    for entry in report.get("findings") or []:
        findings.append(
            {
                "rule_id": entry.get("rule_id"),
                "severity": entry.get("severity"),
                "action": entry.get("action"),
                "reason": entry.get("reason"),
                "recommendation": entry.get("recommendation"),
                "matched_medications": sorted(entry.get("matched_medications") or []),
            }
        )
    findings.sort(key=lambda item: (item["rule_id"], tuple(item["matched_medications"])))
    return {
        "deprescribing_finding_count": report.get("deprescribing_finding_count"),
        "overall_severity": report.get("overall_severity"),
        "findings": findings,
    }


def _assert_ci_metadata(findings: list[Finding]) -> None:
    for finding in findings:
        assert finding.engine == "clinical_intelligence"
        assert finding.category == "deprescribing"
        assert (finding.extra or {}).get("producer") == "clinical_intelligence"
        assert (finding.extra or {}).get("finding_family") == "deprescribing"
        assert is_deprescribing_family_finding(finding)


@pytest.mark.parametrize(
    ("patient", "medications", "risk_calculators"),
    [
        (
            {"age": 72},
            [_med("Zolpidem 10 mg tablet", "zolpidem")],
            None,
        ),
        (
            {"age": 72},
            [
                _med("Zolpidem 10 mg tablet", "zolpidem"),
                _med("Diphenhydramine 25 mg capsule", "diphenhydramine"),
            ],
            None,
        ),
        (
            {"age": 58, "conditions": ["coronary artery disease"]},
            [_med("Aspirin 81 mg tablet", "aspirin")],
            None,
        ),
        (
            {"age": 76, "conditions": ["atrial fibrillation"], "sex": "female"},
            [_med("Metoprolol 50 mg tablet", "metoprolol")],
            "computed",
        ),
    ],
    ids=[
        "zolpidem_elderly",
        "duplicate_sedating_prn",
        "start_statin_ascvd",
        "start_anticoag_af",
    ],
)
def test_ci_deprescribing_report_matches_legacy(patient, medications, risk_calculators):
    if risk_calculators == "computed":
        risk_calculators = run_risk_calculators(patient, medications)

    legacy_report = build_legacy_deprescribing_report(
        medications,
        patient,
        risk_calculators=risk_calculators,
    )
    _, ci_report = evaluate_deprescribing_findings(
        patient=patient,
        medications=medications,
        risk_calculators=risk_calculators,
    )
    assert _normalize_deprescribing_report(ci_report) == _normalize_deprescribing_report(legacy_report)


def test_empty_synthesis_produces_empty_report():
    _, report = evaluate_deprescribing_findings(
        patient={"age": 40},
        medications=[_med("Lisinopril 10 mg", "lisinopril")],
        upstream_findings=[],
        duplicate_therapy_report={"duplicates": []},
    )
    assert report["deprescribing_finding_count"] == 0
    assert report["findings"] == []


def test_every_recommendation_documents_upstream_or_independence():
    findings, _ = evaluate_deprescribing_findings(
        patient={"age": 72},
        medications=[_med("Zolpidem 10 mg tablet", "zolpidem")],
    )
    assert findings
    for finding in findings:
        extra = finding.extra or {}
        supporting_ids = extra.get("supporting_finding_ids") or []
        independence_reason = extra.get("independence_reason")
        assert supporting_ids or independence_reason


def test_ci_producer_import_boundary():
    source = inspect.getsource(
        importlib.import_module("backend.services.intelligence.families.deprescribing")
    )
    for marker in _FORBIDDEN_IMPORT_MARKERS:
        assert marker not in source, marker


def test_ci_producer_consumes_synthesis_output(monkeypatch):
    calls: list[str] = []

    def _record_synthesis(context):
        calls.append("synthesize")
        from backend.services.clinical.deprescribing_synthesis import synthesize_deprescribing_candidates as original

        return original(context)

    def _record_production(context, synthesis, **kwargs):
        calls.append("production")
        from backend.services.clinical.deprescribing_production import build_deprescribing_production as original

        return original(context, synthesis, **kwargs)

    monkeypatch.setattr(
        "backend.services.intelligence.families.deprescribing.synthesize_deprescribing_candidates",
        _record_synthesis,
    )
    monkeypatch.setattr(
        "backend.services.intelligence.families.deprescribing.build_deprescribing_production",
        _record_production,
    )
    evaluate_deprescribing_findings(
        patient={"age": 72},
        medications=[_med("Zolpidem 10 mg tablet", "zolpidem")],
    )
    assert calls == ["synthesize", "production"]
