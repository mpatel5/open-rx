"""Slice 3 tests — governed Infer reasoning graph."""

from __future__ import annotations

from backend.models.finding import Evidence, Finding
from backend.services.intelligence.infer_graph import evaluate_infer_graph
from backend.services.intelligence.stages.infer import infer_findings


def _finding(category: str, *, finding_id: str | None = None) -> Finding:
    return Finding(
        category=category,
        severity="high",
        recommendation="Review",
        rationale="Test finding",
        confidence="moderate",
        finding_id=finding_id,
        evidence=[
            Evidence(
                source="DailyMed",
                source_type="label",
                reference_url="https://dailymed.nlm.nih.gov/",
                citation="test",
            )
        ],
    )


def test_infer_cns_depressant_fall_risk_pattern():
    medications = [
        {"generic_name": "lorazepam", "raw_name": "Lorazepam 1 mg"},
        {"generic_name": "zolpidem", "raw_name": "Zolpidem 5 mg"},
        {"generic_name": "oxycodone", "raw_name": "Oxycodone 5 mg"},
    ]
    findings, graph = evaluate_infer_graph(
        findings=[],
        patient_facts={"conditions": []},
        medications=medications,
    )
    inferred = [finding for finding in findings if finding.finding_id == "infer_cns_depressant_fall_risk"]
    assert len(inferred) == 1
    assert graph.graph_id
    assert inferred[0].evidence
    assert "OpenRx Infer Graph" not in inferred[0].evidence[0].source
    assert "openrx.local" not in (inferred[0].evidence[0].reference_url or "")


def test_infer_aki_risk_triple_pattern():
    medications = [
        {"generic_name": "ibuprofen", "raw_name": "Ibuprofen 400 mg"},
        {"generic_name": "lisinopril", "raw_name": "Lisinopril 10 mg"},
    ]
    findings, _graph = evaluate_infer_graph(
        findings=[_finding("interaction")],
        patient_facts={"conditions": ["CKD stage 3"]},
        medications=medications,
    )
    inferred = [finding for finding in findings if finding.finding_id == "infer_aki_risk_triple"]
    assert len(inferred) == 1


def test_infer_actionable_alternative_from_contraindication():
    findings, _graph = evaluate_infer_graph(
        findings=[_finding("contraindication", finding_id="crit_ace_inhibitor_pregnancy")],
        patient_facts={"conditions": []},
        medications=[],
    )
    inferred = [finding for finding in findings if finding.finding_id == "infer_actionable_alternative"]
    assert len(inferred) == 1
    assert inferred[0].extra.get("triggers_alternative_engine") is True


def test_infer_stage_attaches_reasoning_graph_id():
    result, graph = infer_findings(
        findings=[_finding("contraindication")],
        patient_facts={"conditions": []},
        medications=[],
    )
    inferred = [finding for finding in result if finding.finding_id == "infer_actionable_alternative"]
    assert inferred
    assert inferred[0].extra.get("reasoning_graph_id") == graph.graph_id
