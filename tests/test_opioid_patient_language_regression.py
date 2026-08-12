"""Regression: opioid/substance candidate language from clinical inputs (not names)."""

from __future__ import annotations

import json
from pathlib import Path

from backend.services.knowledge.snapshot import _load_snapshot
from backend.services.knowledge.substance_related_risk.evaluator import (
    evaluate_substance_related_risk_criteria,
)
from backend.services.knowledge.substance_related_risk.registry import (
    staging_report_registry,
)
from backend.services.reports.substance_related_risk_report import (
    build_parallel_staging_section,
)

_V3_SNAPSHOT_ID = "snap_2026_08_substance_evidence_v3"
_REPO = Path(__file__).resolve().parents[1]
_V3 = _REPO / "data/knowledge_snapshots/snapshots" / _V3_SNAPSHOT_ID


def test_oxycodone_inputs_produce_naloxone_candidate_with_patient_language():
    """Danny-style regression without name checks: oxycodone regimen → candidate finding."""
    snapshot = _load_snapshot(_V3_SNAPSHOT_ID)
    assert snapshot is not None
    medications = [
        {
            "status": "found",
            "generic_name": "oxycodone",
            "related_concepts": ["Opioid Agonist", "Opiate"],
        }
    ]
    patient = {"age": 54, "sex": "male"}

    findings = evaluate_substance_related_risk_criteria(
        patient=patient,
        medications=medications,
        snapshot=snapshot,
        registry=staging_report_registry(snapshot),
    )
    assert findings, "Expected staging candidate finding for opioid agonist exposure"
    finding = findings[0]
    text = f"{finding.recommendation or ''} {finding.category or ''}".lower()
    assert "naloxone" in text or "opioid" in text

    criterion = json.loads(
        (_V3 / "criteria/crit_production_opioid_naloxone_consider_v3.json").read_text()
    )
    patient_copy = criterion["presentation"]["patient"]
    summary = patient_copy["summary"].lower()
    assert "naloxone" in summary or "medicine" in summary
    assert "abruptly" not in summary
    assert "addiction" not in summary
    assert criterion["active"] is False
    assert criterion["status"] == "candidate"

    staging = build_parallel_staging_section(
        snapshot=snapshot,
        patient=patient,
        medications=medications,
    )
    assert staging["runtime_emitted"] is False
    assert staging["candidate_findings"]


def test_runtime_registry_does_not_emit_inactive_opioid_candidates():
    snapshot = _load_snapshot(_V3_SNAPSHOT_ID)
    assert snapshot is not None
    findings = evaluate_substance_related_risk_criteria(
        patient={"age": 54},
        medications=[
            {
                "status": "found",
                "generic_name": "oxycodone",
                "related_concepts": ["Opioid Agonist", "Opiate"],
            }
        ],
        snapshot=snapshot,
    )
    assert findings == []
