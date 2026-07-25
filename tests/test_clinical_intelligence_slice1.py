"""Slice 1 tests for Clinical Intelligence architecture skeleton."""

from __future__ import annotations

from backend.models.finding_explanation import FindingExplanation
from backend.models.knowledge_record import KnowledgeBundle, KnowledgeRecord
from backend.models.reasoning_graph import ReasoningGraph, ReasoningNode
from backend.services.knowledge.layer import KnowledgeLayer
from backend.services.knowledge.query import KnowledgeQuery
from backend.services.policy.engine import PolicyEngine
from backend.models.finding import Finding, Evidence


def test_knowledge_record_is_immutable():
    record = KnowledgeRecord.create(
        source="dailymed",
        source_version="setid-1",
        record_type="contraindication",
        content={"subject": "lisinopril", "text": "contraindicated in pregnancy"},
        reference_url="https://dailymed.nlm.nih.gov/",
    )
    bundle = KnowledgeBundle(query_id="q1", records=(record,))
    assert bundle.records[0].record_id == record.record_id
    assert record.content["subject"] == "lisinopril"


def test_knowledge_layer_is_consumer_agnostic():
    layer = KnowledgeLayer()
    bundle = layer.query(
        KnowledgeQuery(
            subject="lisinopril",
            aspects=("identity", "contraindications", "pregnancy"),
            context={
                "medication": {
                    "generic_name": "lisinopril",
                    "rxcui": "29046",
                    "related": {"IN": ["lisinopril"]},
                },
                "label_sections": {
                    "_setid": "setid-1",
                    "contraindications": "Contraindicated in pregnancy",
                    "pregnancy": "Use during pregnancy only if benefit outweighs risk",
                    "_reference_url": "https://dailymed.nlm.nih.gov/",
                },
            },
        )
    )
    types = {record.record_type for record in bundle.records}
    assert "identity" in types
    assert "contraindication" in types
    assert "pregnancy" in types


def test_policy_engine_ranks_without_reading_sources():
    finding_a = Finding(
        category="interaction",
        severity="moderate",
        recommendation="Review interaction",
        rationale="Test interaction",
        confidence="moderate",
        headline="Interaction",
        evidence=[Evidence(source="DailyMed", source_type="label", reference_url="https://example.com", citation="x")],
    )
    finding_b = Finding(
        category="contraindication",
        severity="critical",
        recommendation="Stop medication",
        rationale="Test contraindication",
        confidence="high",
        headline="Contraindication",
        evidence=[Evidence(source="DailyMed", source_type="label", reference_url="https://example.com", citation="y")],
    )
    result = PolicyEngine().apply([finding_a, finding_b])
    assert result.findings[0].severity == "critical"


def test_reasoning_graph_builds_trace():
    graph = ReasoningGraph.build(
        nodes=[
            ReasoningNode(id="n1", kind="patient_fact", ref_id="pregnant", label="Patient is pregnant"),
            ReasoningNode(id="n2", kind="knowledge", ref_id="k1", label="ACE inhibitor contraindicated"),
        ],
        edges=[],
    )
    assert graph.graph_id
    assert "pregnant" in graph.step_labels()[0]


def test_finding_explanation_round_trip():
    explanation = FindingExplanation(
        why="ACE inhibitor contraindicated in pregnancy",
        knowledge_record_ids=("rec-1",),
        reasoning_steps=("Patient is pregnant", "Medication applies"),
        policy_snapshot_id="clinical_policy_v1",
    )
    restored = FindingExplanation.from_extra(explanation.to_extra())
    assert restored is not None
    assert restored.why == explanation.why
    assert restored.knowledge_record_ids == ("rec-1",)
