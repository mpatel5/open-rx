"""Tests for clinical reasoning chain generation."""

from backend.services.reports.reasoning_chain import build_reasoning_chain


def test_metformin_renal_chain():
    patient = {"conditions": ["CKD"], "labs": {"egfr": 34}}
    chain = build_reasoning_chain(
        generic="metformin",
        action="Reduce",
        patient=patient,
        target_dose="500 mg BID",
    )
    graph = chain["graph"]
    assert "Patient" in graph
    assert "eGFR 34" in graph
    assert "500 mg BID" in graph


def test_global_reasoning_graph_branches():
    from backend.services.reports.reasoning_chain import build_global_reasoning_graph

    plan = [
        {
            "medication": "Metformin 1000 mg BID",
            "action": "Reduce",
            "target_dose": "500 mg BID",
        },
        {"medication": "Allopurinol 300 mg daily", "action": "Reduce"},
        {"medication": "Empagliflozin", "action": "Add"},
    ]
    patient = {"conditions": ["CKD"], "labs": {"egfr": 34}}
    graph = build_global_reasoning_graph(plan, patient=patient)
    text = graph["graph"]
    assert "CKD" in text
    assert "Metformin" in text
    assert "Allopurinol" in text
    assert "├─" in text or "└─" in text
    assert len(graph.get("branches") or []) >= 1
