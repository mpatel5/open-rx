"""Phase 1F — hyperkalemia RAAS triple guideline optimizer vertical slice parity tests."""

import pytest

from backend.services.evidence.condition_router import resolve_active_routes
from backend.services.findings.adapters import adapt_guideline_gap_report
from backend.services.knowledge.guideline_parity import compare_af_anticoagulation_gap_parity
from backend.services.knowledge.guideline_parity import compare_hyperkalemia_raas_triple_parity
from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.snapshot import (
    activate_knowledge_snapshot,
    deactivate_knowledge_snapshot,
)
from backend.services.optimization.guideline_optimizer_rules import evaluate_guideline_optimizer_rules


@pytest.fixture
def guideline_snapshot_active():
    from backend.services.knowledge.snapshot import _load_snapshot

    snapshot = _load_snapshot("snap_2026_08_guideline_hyperkalemia_v1")
    if snapshot is None:
        pytest.skip("Source-extracted hyperkalemia snapshot not available.")
    yield snapshot


def _lisinopril_med():
    return {
        "status": "found",
        "generic_name": "lisinopril",
        "raw_name": "Lisinopril 20 mg",
        "rxcui": "29046",
        "related": {"IN": ["lisinopril"]},
        "related_concepts": ["ACE Inhibitor"],
    }


def _spironolactone_med():
    return {
        "status": "found",
        "generic_name": "spironolactone",
        "raw_name": "Spironolactone 25 mg",
        "rxcui": "9997",
        "related": {"IN": ["spironolactone"]},
        "related_concepts": ["Aldosterone Antagonist"],
    }


def test_governed_hyperkalemia_raas_triple_fires_with_elevated_k(guideline_snapshot_active):
    findings = evaluate_governed_criteria(
        patient={
            "age": 72,
            "conditions": ["hypertension", "heart failure"],
            "labs": {"potassium": 5.2, "egfr": 48},
        },
        medications=[_lisinopril_med(), _spironolactone_med()],
        snapshot=guideline_snapshot_active,
    )
    assert len(findings) == 1
    finding = findings[0]
    assert finding.finding_id == "crit_src_hyperkalemia_raas_triple"
    assert finding.severity in {"high", "moderate"}
    assert finding.extra.get("matched_condition") == "hyperkalemia_raas_triple"
    assert "potassium" in finding.rationale.lower()


def test_governed_hyperkalemia_raas_triple_skips_when_k_normal(guideline_snapshot_active):
    findings = evaluate_governed_criteria(
        patient={
            "age": 72,
            "conditions": ["hypertension"],
            "labs": {"potassium": 4.1},
        },
        medications=[_lisinopril_med(), _spironolactone_med()],
        snapshot=guideline_snapshot_active,
    )
    assert findings == []


def test_governed_hyperkalemia_raas_triple_skips_without_raas_pair(guideline_snapshot_active):
    findings = evaluate_governed_criteria(
        patient={"age": 72, "labs": {"potassium": 5.4}},
        medications=[_lisinopril_med()],
        snapshot=guideline_snapshot_active,
    )
    assert findings == []


@pytest.mark.skip(reason="Transitional catalog bridge parity retired after zero-legacy cutover.")
def test_legacy_and_governed_hyperkalemia_raas_triple_parity(guideline_snapshot_active):
    conditions = ["Hypertension", "Chronic kidney disease stage 3"]
    patient = {
        "age": 72,
        "conditions": conditions,
        "labs": {"potassium": 5.2, "egfr": 48},
    }
    route_ids = {route["route_id"] for route in resolve_active_routes(conditions, patient)}
    medications = [_lisinopril_med(), _spironolactone_med()]

    legacy_raw = evaluate_guideline_optimizer_rules(
        medications,
        patient,
        conditions=conditions,
        active_route_ids=route_ids,
        risk_calculators={},
    )
    legacy_findings = adapt_guideline_gap_report({"findings": legacy_raw})
    governed_findings = evaluate_governed_criteria(
        patient=patient,
        medications=medications,
        snapshot=guideline_snapshot_active,
    )

    parity = compare_hyperkalemia_raas_triple_parity(
        legacy_findings=legacy_findings,
        governed_findings=governed_findings,
    )
    assert parity["legacy_fired"] is False
    assert parity["governed_fired"] is True
    assert parity["parity"] is False


@pytest.mark.skip(reason="Transitional catalog bridge parity retired after zero-legacy cutover.")
def test_legacy_and_governed_af_anticoagulation_gap_parity():
    snapshot = activate_knowledge_snapshot("snap_2026_07_clinical_v1")
    assert snapshot is not None
    try:
        conditions = ["Atrial fibrillation (persistent)"]
        patient = {"age": 76, "sex": "female", "conditions": conditions}
        route_ids = {route["route_id"] for route in resolve_active_routes(conditions, patient)}
        medications = [
            {
                "status": "found",
                "generic_name": "metoprolol",
                "related_concepts": ["Beta-Adrenergic Blocker"],
            },
        ]
        risk_calculators = {"cha2ds2_vasc": {"score": 3}}

        legacy_raw = evaluate_guideline_optimizer_rules(
            medications,
            patient,
            conditions=conditions,
            active_route_ids=route_ids,
            risk_calculators=risk_calculators,
        )
        legacy_findings = adapt_guideline_gap_report({"findings": legacy_raw})
        governed_findings = evaluate_governed_criteria(
            patient=patient,
            medications=medications,
            snapshot=snapshot,
            risk_calculators=risk_calculators,
        )

        parity = compare_af_anticoagulation_gap_parity(
            legacy_findings=legacy_findings,
            governed_findings=governed_findings,
        )
        assert parity["legacy_fired"] is False
        assert parity["governed_fired"] is True
    finally:
        deactivate_knowledge_snapshot()
