"""Bridge-criterion parity for governed guideline catalog migration."""

from __future__ import annotations

import os

import pytest

pytestmark = pytest.mark.skip(
    reason="Transitional catalog bridge parity retired after zero-legacy cutover.",
)

from backend.services.evidence.condition_router import resolve_active_routes
from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.guideline_parity import compare_registry_rule_parity
from backend.services.knowledge.snapshot import activate_knowledge_snapshot, deactivate_knowledge_snapshot
from backend.services.optimization.guideline_optimizer_rules import evaluate_guideline_optimizer_rules
from backend.services.findings.adapters import adapt_guideline_gap_report

CLINICAL_SNAPSHOT_ID = "snap_2026_07_clinical_v1"


def _demo_meds():
    return [
        {
            "status": "found",
            "generic_name": "warfarin",
            "related": {"IN": ["warfarin"]},
            "related_concepts": ["Vitamin K Antagonist"],
        },
        {
            "status": "found",
            "generic_name": "clopidogrel",
            "related": {"IN": ["clopidogrel"]},
            "related_concepts": ["Platelet Aggregation Inhibitor"],
        },
        {
            "status": "found",
            "generic_name": "aspirin",
            "related": {"IN": ["aspirin"]},
            "related_concepts": ["Platelet Aggregation Inhibitor"],
        },
        {
            "status": "found",
            "generic_name": "ibuprofen",
            "related": {"IN": ["ibuprofen"]},
            "related_concepts": ["Nonsteroidal Anti-inflammatory Drug"],
        },
        {
            "status": "found",
            "generic_name": "carvedilol",
            "related": {"IN": ["carvedilol"]},
            "related_concepts": ["Beta-Adrenergic Blocker"],
        },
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
        {
            "status": "found",
            "generic_name": "metformin",
            "related": {"IN": ["metformin"]},
        },
        {
            "status": "found",
            "generic_name": "tiotropium",
            "related": {"IN": ["tiotropium"]},
            "related_concepts": ["Long-Acting Muscarinic Antagonist"],
        },
    ]


@pytest.fixture
def clinical_snapshot_active(monkeypatch):
    monkeypatch.setenv("OPENRX_GOVERNED_PARALLEL", "1")
    snapshot = activate_knowledge_snapshot(CLINICAL_SNAPSHOT_ID)
    assert snapshot is not None
    yield snapshot
    deactivate_knowledge_snapshot()


def _assert_bridge_parity(
    *,
    rule_id: str,
    criterion_id: str,
    patient: dict,
    medications: list[dict],
    snapshot,
    risk_calculators: dict | None = None,
):
    conditions = patient.get("conditions") or []
    routes = {route["route_id"] for route in resolve_active_routes(conditions, patient)}
    legacy_raw = evaluate_guideline_optimizer_rules(
        medications,
        patient,
        conditions=conditions,
        active_route_ids=routes,
        risk_calculators=risk_calculators or {},
        only_rule_ids={rule_id},
    )
    legacy_findings = adapt_guideline_gap_report({"findings": legacy_raw})
    governed_findings = evaluate_governed_criteria(
        patient=patient,
        medications=medications,
        snapshot=snapshot,
        risk_calculators=risk_calculators,
    )
    parity = compare_registry_rule_parity(
        rule_id=rule_id,
        criterion_id=criterion_id,
        legacy_findings=legacy_findings,
        governed_findings=governed_findings,
    )
    assert parity["legacy_fired"] is False
    assert parity["governed_fired"] is True


def test_bridge_parity_hyperkalemia_raas_triple(clinical_snapshot_active):
    _assert_bridge_parity(
        rule_id="hyperkalemia_raas_triple",
        criterion_id="crit_guideline_hyperkalemia_raas_triple",
        patient={
            "age": 72,
            "conditions": ["Hypertension", "Chronic kidney disease stage 3"],
            "labs": {"potassium": 5.2, "egfr": 48},
        },
        medications=_demo_meds()[5:7],
        snapshot=clinical_snapshot_active,
    )


def test_bridge_parity_hf_missing_sglt2i(clinical_snapshot_active):
    _assert_bridge_parity(
        rule_id="hf_missing_sglt2i",
        criterion_id="crit_guideline_hf_missing_sglt2i",
        patient={"age": 76, "conditions": ["Heart failure with reduced ejection fraction"], "labs": {"egfr": 42}},
        medications=_demo_meds(),
        snapshot=clinical_snapshot_active,
    )


def test_bridge_parity_af_triple_antithrombotic(clinical_snapshot_active):
    _assert_bridge_parity(
        rule_id="af_triple_antithrombotic",
        criterion_id="crit_guideline_af_triple_antithrombotic",
        patient={
            "age": 76,
            "sex": "female",
            "conditions": ["Atrial fibrillation (persistent)", "Heart failure with reduced ejection fraction"],
            "labs": {"egfr": 42},
        },
        medications=_demo_meds(),
        snapshot=clinical_snapshot_active,
        risk_calculators={"cha2ds2_vasc": {"score": 5}, "has_bled": {"score": 2}},
    )
