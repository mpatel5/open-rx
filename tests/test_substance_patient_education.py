"""Tests for governed MedlinePlus patient education in substance risk reports."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from backend.services.knowledge.snapshot import _load_snapshot
from backend.services.knowledge.sources.patient_education.resource_provider import (
    collect_patient_education_concepts,
    resolve_patient_education_resources,
)
from backend.services.knowledge.substance_related_risk.evaluator import evaluate_substance_related_risk_criteria
from backend.services.knowledge.substance_related_risk.registry import staging_report_registry
from backend.services.reports.substance_related_risk_report import (
    build_governed_substance_related_risk_report,
    patient_substance_related_risk_section,
)

_V3_SNAPSHOT_ID = "snap_2026_08_substance_evidence_v3"


def _combo_medications():
    return [
        {
            "status": "found",
            "generic_name": "oxycodone",
            "related_concepts": ["Opioid Agonist", "Opiate"],
        },
        {
            "status": "found",
            "generic_name": "lorazepam",
            "related_concepts": ["Benzodiazepine"],
        },
    ]


@pytest.fixture
def v3_snapshot():
    snapshot = _load_snapshot(_V3_SNAPSHOT_ID)
    assert snapshot is not None
    return snapshot


def _finding_entry_from_parallel(v3_snapshot):
    findings = evaluate_substance_related_risk_criteria(
        patient={"age": 40},
        medications=_combo_medications(),
        snapshot=v3_snapshot,
        registry=staging_report_registry(v3_snapshot),
    )
    assert findings
    finding = findings[0]
    return {
        "finding_id": finding.finding_id,
        "severity": finding.severity,
        "category": finding.category,
        "headline": finding.headline_value(),
        "rationale": finding.rationale,
        "recommendation": finding.recommendation,
        "medications": finding.medications,
        "extra": finding.extra,
        "evidence": finding.evidence,
    }


def test_v3_patient_education_resources_resolve_from_governed_concepts(v3_snapshot):
    finding_entry = _finding_entry_from_parallel(v3_snapshot)
    concepts = collect_patient_education_concepts([finding_entry], snapshot=v3_snapshot)
    assert "opioids" in concepts

    with patch(
        "backend.services.knowledge.sources.patient_education.resource_provider.fetch_medlineplus_health_topic",
        return_value=None,
    ):
        resources = resolve_patient_education_resources(
            snapshot=v3_snapshot,
            concepts=concepts,
            enrich=True,
        )

    assert len(resources) == 1
    resource = resources[0]
    assert resource["resource_id"] == "medlineplus_opioids_oud"
    assert resource["title"] == "Opioids and Opioid Use Disorder"
    assert resource["topic_url"].startswith("https://medlineplus.gov/")
    assert resource["learn_topics"]
    assert resource["read_label"] == "Read trusted resource"


def test_patient_report_includes_medlineplus_education_section(v3_snapshot):
    finding_entry = _finding_entry_from_parallel(v3_snapshot)
    ci_report = {
        "findings": [finding_entry],
        "overall_severity": "moderate",
        "metadata": {"status": "active"},
    }
    with patch(
        "backend.services.knowledge.sources.patient_education.resource_provider.fetch_medlineplus_health_topic",
        return_value=None,
    ):
        governed = build_governed_substance_related_risk_report(
            ci_report,
            snapshot=v3_snapshot,
            include_parallel_staging=False,
        )
    section = patient_substance_related_risk_section(governed)
    assert section is not None
    assert section["patient_education"]["section_label"] == "Learn about medicine safety"
    assert section["patient_education_resources"][0]["publisher"] == "MedlinePlus"


def test_medlineplus_resources_do_not_affect_criterion_evaluation(v3_snapshot):
    baseline = evaluate_substance_related_risk_criteria(
        patient={"age": 40},
        medications=_combo_medications(),
        snapshot=v3_snapshot,
        registry=staging_report_registry(v3_snapshot),
    )
    altered_snapshot = _load_snapshot(_V3_SNAPSHOT_ID)
    assert altered_snapshot is not None
    altered_resources = tuple(
        {
            **record,
            "active": False,
            "applicable_concepts": [],
        }
        for record in altered_snapshot.patient_education_resources
    )
    altered_snapshot = altered_snapshot.__class__(
        snapshot_id=altered_snapshot.snapshot_id,
        manifest=altered_snapshot.manifest,
        criteria=altered_snapshot.criteria,
        evidence=altered_snapshot.evidence,
        policy_snapshot_id=altered_snapshot.policy_snapshot_id,
        policy_snapshot_hash=altered_snapshot.policy_snapshot_hash,
        entity_groups=altered_snapshot.entity_groups,
        recommendations=altered_snapshot.recommendations,
        screening_instruments=altered_snapshot.screening_instruments,
        test_cases=altered_snapshot.test_cases,
        safety_signals=altered_snapshot.safety_signals,
        intervention_pathways=altered_snapshot.intervention_pathways,
        source_artifacts=altered_snapshot.source_artifacts,
        patient_education_resources=altered_resources,
        knowledge_reviews=altered_snapshot.knowledge_reviews,
    )
    altered = evaluate_substance_related_risk_criteria(
        patient={"age": 40},
        medications=_combo_medications(),
        snapshot=altered_snapshot,
        registry=staging_report_registry(altered_snapshot),
    )
    assert len(altered) == len(baseline)
    assert altered[0].severity == baseline[0].severity
    assert altered[0].finding_id == baseline[0].finding_id
