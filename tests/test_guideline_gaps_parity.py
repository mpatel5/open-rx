"""Parity tests — CI Guideline Gaps vs legacy optimizer reference path."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from backend.services.evidence.condition_router import resolve_active_routes
from backend.services.intelligence.families.guideline_gaps import (
    build_guideline_gaps_report_from_production,
    evaluate_guideline_gaps_findings,
)
from backend.services.knowledge.guideline_gaps_parity import (
    compare_guideline_gaps_parity,
    legacy_reference_findings,
)


def _warfarin_med(**kwargs) -> dict:
    return {
        "status": "found",
        "generic_name": "warfarin",
        "raw_name": "Warfarin 5 mg",
        "related": {"IN": ["warfarin"]},
        "related_concepts": ["Vitamin K Antagonist"],
        **kwargs,
    }


def _demo_meds() -> list[dict]:
    return [
        _warfarin_med(),
        {
            "status": "found",
            "generic_name": "clopidogrel",
            "raw_name": "Clopidogrel 75 mg",
            "related": {"IN": ["clopidogrel"]},
            "related_concepts": ["Platelet Aggregation Inhibitor"],
        },
        {
            "status": "found",
            "generic_name": "aspirin",
            "raw_name": "Aspirin 81 mg",
            "related": {"IN": ["aspirin"]},
            "related_concepts": ["Platelet Aggregation Inhibitor"],
        },
        {
            "status": "found",
            "generic_name": "ibuprofen",
            "raw_name": "Ibuprofen 400 mg",
            "related": {"IN": ["ibuprofen"]},
            "related_concepts": ["Nonsteroidal Anti-inflammatory Drug"],
        },
        {
            "status": "found",
            "generic_name": "carvedilol",
            "raw_name": "Carvedilol 6.25 mg",
            "related": {"IN": ["carvedilol"]},
            "related_concepts": ["Beta-Adrenergic Blocker"],
        },
        {
            "status": "found",
            "generic_name": "lisinopril",
            "raw_name": "Lisinopril 20 mg",
            "related": {"IN": ["lisinopril"]},
            "related_concepts": ["ACE Inhibitor"],
        },
        {
            "status": "found",
            "generic_name": "spironolactone",
            "raw_name": "Spironolactone 25 mg",
            "related": {"IN": ["spironolactone"]},
            "related_concepts": ["Aldosterone Antagonist"],
        },
        {
            "status": "found",
            "generic_name": "metformin",
            "raw_name": "Metformin 1000 mg",
            "related": {"IN": ["metformin"]},
        },
    ]


def _parity(
    *,
    patient: dict,
    medications: list[dict],
    risk_calculators: dict | None = None,
) -> dict:
    conditions = patient.get("conditions") or []
    routes = resolve_active_routes(conditions, patient)
    with patch(
        "backend.services.clinical.guideline_gaps_production.retrieve_for_patient",
        return_value={"guideline_evidence": [], "routes": routes, "routing_mode": "condition_routed"},
    ):
        legacy = legacy_reference_findings(
            medications=medications,
            patient=patient,
            conditions=conditions,
            active_routes=routes,
            risk_calculators=risk_calculators,
        )
        ci_findings, _ = evaluate_guideline_gaps_findings(
            patient=patient,
            medications=medications,
            active_routes=routes,
            risk_calculators=risk_calculators,
        )
    return compare_guideline_gaps_parity(legacy_findings=legacy, ci_findings=ci_findings)


def test_ci_matches_legacy_hyperkalemia_raas_triple():
    patient = {
        "age": 72,
        "conditions": ["Hypertension", "Chronic kidney disease stage 3"],
        "labs": {"potassium": 5.2, "egfr": 48},
    }
    medications = [
        {
            "status": "found",
            "generic_name": "lisinopril",
            "related": {"IN": ["lisinopril"]},
            "related_concepts": ["ACE Inhibitor"],
        },
        {
            "status": "found",
            "generic_name": "spironolactone",
            "related": {"IN": ["spironolactone"]},
            "related_concepts": ["Aldosterone Antagonist"],
        },
    ]
    result = _parity(patient=patient, medications=medications)
    assert result["parity"] is True
    assert "hyperkalemia_raas_triple" in result["ci_rule_ids"]


def test_ci_matches_legacy_af_and_hf_demo_regimen():
    conditions = [
        "Atrial fibrillation (persistent)",
        "Heart failure with reduced ejection fraction",
        "Type 2 diabetes mellitus",
        "Chronic kidney disease stage 3",
    ]
    patient = {
        "age": 76,
        "sex": "female",
        "conditions": conditions,
        "labs": {"potassium": 4.8, "egfr": 42},
        "vitals": {"systolic_bp": 142},
    }
    risk_calculators = {"cha2ds2_vasc": {"score": 3}}
    result = _parity(
        patient=patient,
        medications=_demo_meds(),
        risk_calculators=risk_calculators,
    )
    assert result["parity"] is True
    assert result["legacy_count"] == result["ci_count"]
    assert result["legacy_count"] > 0


def test_ci_preserves_provenance_and_report_structure():
    conditions = ["Heart failure with reduced ejection fraction"]
    patient = {"age": 76, "conditions": conditions, "labs": {"egfr": 42}}
    routes = resolve_active_routes(conditions, patient)
    with patch(
        "backend.services.clinical.guideline_gaps_production.retrieve_for_patient",
        return_value={"guideline_evidence": [], "routes": routes, "routing_mode": "condition_routed"},
    ):
        ci_findings, ci_report = evaluate_guideline_gaps_findings(
            patient=patient,
            medications=_demo_meds(),
            active_routes=routes,
            risk_calculators={},
        )

    assert ci_report["metadata"]["producer"] == "clinical_intelligence"
    assert "guideline_finding_count" in ci_report
    assert "overall_severity" in ci_report
    assert "guideline_optimizer" in ci_report
    assert "guideline_recommendations" in ci_report
    assert ci_report["guideline_finding_count"] == len(ci_report["findings"])
    assert all(finding.engine == "clinical_intelligence" for finding in ci_findings)
    assert all((finding.extra or {}).get("producer") == "clinical_intelligence" for finding in ci_findings)
    assert all((finding.extra or {}).get("finding_family") == "guideline_gaps" for finding in ci_findings)


def test_ci_report_includes_therapeutic_alternatives_when_legacy_did():
    from backend.services.intelligence.families.clinical_recommendations import evaluate_clinical_recommendations
    from backend.services.recommendations.apply import apply_recommendations_to_report_findings

    conditions = ["Atrial fibrillation (persistent)", "Heart failure with reduced ejection fraction"]
    patient = {
        "age": 76,
        "sex": "female",
        "conditions": conditions,
        "labs": {"egfr": 42},
        "vitals": {"systolic_bp": 142},
    }
    routes = resolve_active_routes(conditions, patient)
    with patch(
        "backend.services.clinical.guideline_gaps_production.retrieve_for_patient",
        return_value={"guideline_evidence": [], "routes": routes, "routing_mode": "condition_routed"},
    ):
        findings, ci_report = evaluate_guideline_gaps_findings(
            patient=patient,
            medications=_demo_meds(),
            active_routes=routes,
            risk_calculators={"cha2ds2_vasc": {"score": 3}},
        )
        recommendations, _ = evaluate_clinical_recommendations(
            findings=findings,
            patient=patient,
            medications=_demo_meds(),
        )
        apply_recommendations_to_report_findings(ci_report, recommendations)

    triple = next(
        item for item in ci_report["findings"] if item["rule_id"] == "af_triple_antithrombotic"
    )
    assert triple.get("therapeutic_alternatives")
    hf = next(item for item in ci_report["findings"] if item["rule_id"] == "hf_missing_sglt2i")
    assert any("dapagliflozin" in alt["alternative"] for alt in hf["therapeutic_alternatives"])
