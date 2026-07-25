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
from backend.services.dosing.calculators import run_risk_calculators
from backend.services.normalization.sig_parser import parse_medication_sig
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
    ("patient", "medications", "risk_calculators", "expected_rule_ids"),
    [
        (
            {"age": 72},
            [_med("Zolpidem 10 mg tablet", "zolpidem")],
            None,
            {"beers_benzodiazepine_elderly", "beers_zolpidem_elderly"},
        ),
        (
            {"age": 58, "conditions": ["coronary artery disease"]},
            [_med("Aspirin 81 mg tablet", "aspirin")],
            None,
            {"start_statin_ascvd"},
        ),
        (
            {"age": 76, "conditions": ["atrial fibrillation"], "sex": "female"},
            [_med("Metoprolol 50 mg tablet", "metoprolol")],
            "computed",
            {"start_anticoag_af"},
        ),
    ],
    ids=[
        "zolpidem_elderly",
        "start_statin_ascvd",
        "start_anticoag_af",
    ],
)
def test_ci_deprescribing_report_matches_representative_cases(
    patient,
    medications,
    risk_calculators,
    expected_rule_ids,
):
    if risk_calculators == "computed":
        risk_calculators = run_risk_calculators(patient, medications)

    _, ci_report = evaluate_deprescribing_findings(
        patient=patient,
        medications=medications,
        risk_calculators=risk_calculators,
    )
    rule_ids = {entry.get("rule_id") for entry in ci_report.get("findings") or []}
    assert expected_rule_ids <= rule_ids


def test_ci_deprescribing_duplicate_sedating_prn_case():
    patient = {"age": 72}
    zolpidem = _med("Zolpidem 10 mg tablet", "zolpidem")
    zolpidem["sig"] = parse_medication_sig(
        "Zolpidem 10 mg tablet",
        ["Take 1 tablet by mouth at bedtime as needed for sleep"],
    )
    diphen = _med("Diphenhydramine 25 mg capsule", "diphenhydramine")
    diphen["sig"] = parse_medication_sig(
        "Diphenhydramine 25 mg capsule",
        ["Take 1 capsule by mouth at bedtime as needed"],
    )
    _, report = evaluate_deprescribing_findings(
        patient=patient,
        medications=[zolpidem, diphen],
    )
    rule_ids = {entry.get("rule_id") for entry in report.get("findings") or []}
    assert "stopp_duplicate_sedating_prn" in rule_ids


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
