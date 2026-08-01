"""Report integration and parallel-mode staging tests for substance_related_risk."""

from __future__ import annotations

import inspect
import json
import re
from pathlib import Path
from unittest.mock import patch

import pytest

from backend.services.intelligence.families.substance_related_risk import (
    build_substance_related_risk_report,
    evaluate_substance_related_risk_findings,
)
from backend.services.intelligence.registry import GENERATOR_PENDING_REPORT_FAMILIES
from backend.services.knowledge.snapshot import _load_snapshot
from backend.services.knowledge.substance_related_risk.evaluator import evaluate_substance_related_risk_criteria
from backend.services.knowledge.substance_related_risk.registry import staging_report_registry
from backend.services.reports.substance_related_risk_report import (
    build_governed_substance_related_risk_report,
    build_parallel_staging_section,
    public_substance_related_risk_report,
)

_REPO_ROOT = Path(__file__).resolve().parents[1]
_EVIDENCE_SNAPSHOT_ID = "snap_2026_08_substance_evidence_v1"
_RISK_SNAPSHOT_ID = "snap_2026_08_substance_related_risk_v1"
_REPORT_MODULE = _REPO_ROOT / "backend/services/reports/substance_related_risk_report.py"
_GENERATOR_MODULE = _REPO_ROOT / "backend/services/reports/generator.py"

_FORBIDDEN_CLINICAL_TOKENS = re.compile(
    r"\b(opioid|benzodiazepine|oxycodone|lorazepam|fentanyl|heroin|substance use disorder|addiction)\b",
    re.I,
)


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


def _single_group_medications():
    return [
        {
            "status": "found",
            "generic_name": "oxycodone",
            "related_concepts": ["Opioid Agonist", "Opiate"],
        }
    ]


@pytest.fixture
def evidence_snapshot():
    snapshot = _load_snapshot(_EVIDENCE_SNAPSHOT_ID)
    assert snapshot is not None
    return snapshot


@pytest.fixture
def parallel_evidence_env(monkeypatch):
    monkeypatch.setenv("OPENRX_SUBSTANCE_PARALLEL_STAGING", "1")
    monkeypatch.setenv("OPENRX_SUBSTANCE_STAGING_SNAPSHOT", _EVIDENCE_SNAPSHOT_ID)
    yield


def test_substance_related_risk_removed_from_generator_pending():
    assert "substance_related_risk" not in GENERATOR_PENDING_REPORT_FAMILIES


def test_clinician_report_serialization():
    findings, ci_report = evaluate_substance_related_risk_findings(
        patient={"age": 72},
        medications=_combo_medications(),
    )
    if not findings:
        pytest.skip("No active substance_related_risk snapshot in runtime environment")
    governed = build_governed_substance_related_risk_report(
        ci_report,
        include_parallel_staging=False,
    )
    public = public_substance_related_risk_report(governed)

    assert public["status"] in {"active", "no_findings"}
    assert "summary" in public
    assert "findings" in public
    assert public["display_config"]["clinician_section_title"]
    entry = public["findings"][0]
    assert entry["finding_kind"] == "clinical_safety_finding"
    assert entry["title"]
    assert entry["priority"]
    assert "source_provenance" in entry
    assert entry["snapshot_id"]
    assert entry["criterion_version"]


def test_patient_report_serialization():
    findings, ci_report = evaluate_substance_related_risk_findings(
        patient={"age": 72},
        medications=_combo_medications(),
    )
    if not findings:
        pytest.skip("No active substance_related_risk snapshot in runtime environment")
    governed = build_governed_substance_related_risk_report(ci_report, include_parallel_staging=False)
    patient = governed["patient"]
    assert patient["section_title"]
    item = patient["items"][0]
    assert item["what_openrx_detected"]
    assert item["why_it_may_matter"]
    assert item["clinician_review_required"] is True
    assert item["finding_kind"] == "clinical_safety_finding"


def test_evidence_and_provenance_rendering(evidence_snapshot, parallel_evidence_env):
    staging = build_parallel_staging_section(
        snapshot=evidence_snapshot,
        patient={"age": 40},
        medications=_combo_medications(),
    )
    ci_report = {
        "findings": [
            {
                "finding_id": "crit_candidate_label_guidance_combo",
                "severity": "moderate",
                "headline": "Candidate concurrent exposure review (label + guidance)",
                "rationale": "Candidate criterion from corroborated openFDA label and FDA safety communication evidence.",
                "extra": {
                    "finding_kind": "combination_safety",
                    "clinician_presentation": {"title": "Candidate concurrent exposure review (label + guidance)"},
                    "patient_presentation": {"title": "Medicine and substance safety", "summary": "Some combinations may need review."},
                    "knowledge_snapshot_id": evidence_snapshot.snapshot_id,
                    "criterion_version": "1.0.0",
                    "matched_exposures": staging["candidate_findings"][0]["matched_exposures"],
                    "supported_outcomes": staging["candidate_findings"][0]["supported_outcomes"],
                    "source_document_id": "fda:safety_communication:opioid_benzodiazepine_cns_depressants",
                    "source_version": "2016-08-31",
                    "source_section": "Health care professional recommendations",
                    "source_passage": "Health care professionals should limit prescribing opioid pain medicines with benzodiazepines or other medicines that depress the central nervous system only to patients for whom alternative treatment options are inadequate.",
                },
            }
        ],
        "overall_severity": "moderate",
        "metadata": {"status": "active"},
    }
    governed = build_governed_substance_related_risk_report(
        ci_report,
        snapshot=evidence_snapshot,
        include_parallel_staging=False,
    )
    assert governed["evidence"]
    assert governed["source_provenance"]
    for record in governed["evidence"]:
        assert record.get("excerpt") or record.get("source_title") or record.get("source")


def test_screening_and_pathway_status_rendering(evidence_snapshot):
    governed = build_governed_substance_related_risk_report(
        {"findings": [], "overall_severity": "none", "metadata": {"status": "no_findings"}},
        snapshot=evidence_snapshot,
        include_parallel_staging=False,
    )
    screening = governed["screening_options"][0]
    assert screening["active"] is False
    assert screening["availability"] == "not_offered"
    assert screening["license_status"] == "public_domain_verified"

    pathway = governed["intervention_pathways"][0]
    assert pathway["active"] is False
    assert pathway["executable"] is False
    assert pathway["source_provenance"]["license_status"] == "pending_review"


def test_research_safety_signal_excluded_from_findings(evidence_snapshot):
    governed = build_governed_substance_related_risk_report(
        {"findings": [], "overall_severity": "none", "metadata": {"status": "no_findings"}},
        snapshot=evidence_snapshot,
        include_parallel_staging=False,
    )
    signals = governed["research_only_safety_signals"]
    assert len(signals) == 1
    assert signals[0]["finding_kind"] == "research_only_safety_signal"
    assert signals[0]["emits_patient_finding"] is False
    assert governed["patient"]["items"] == []
    assert governed["findings"] == []


def test_inactive_candidate_excluded_from_runtime(evidence_snapshot):
    findings = evaluate_substance_related_risk_criteria(
        patient={"age": 40},
        medications=_combo_medications(),
        snapshot=evidence_snapshot,
    )
    assert findings == []


def test_parallel_mode_candidate_reporting(evidence_snapshot, parallel_evidence_env):
    runtime_findings = evaluate_substance_related_risk_criteria(
        patient={"age": 40},
        medications=_combo_medications(),
        snapshot=evidence_snapshot,
    )
    assert runtime_findings == []

    staging = build_parallel_staging_section(
        snapshot=evidence_snapshot,
        patient={"age": 40},
        medications=_combo_medications(),
    )
    assert staging["enabled"] is True
    assert staging["runtime_emitted"] is False
    assert staging["candidate_finding_count"] == 1
    assert staging["candidate_findings"][0]["finding_kind"] == "clinical_safety_finding"


def test_nonmatching_patient_produces_no_candidate(parallel_evidence_env, evidence_snapshot):
    staging = build_parallel_staging_section(
        snapshot=evidence_snapshot,
        patient={"age": 40},
        medications=_single_group_medications(),
    )
    assert staging["candidate_finding_count"] == 0


def test_adverse_event_signal_alone_cannot_produce_finding(evidence_snapshot):
    governed = build_governed_substance_related_risk_report(
        {"findings": [], "overall_severity": "none", "metadata": {"status": "no_findings"}},
        snapshot=evidence_snapshot,
        include_parallel_staging=False,
    )
    assert governed["research_only_safety_signals"]
    assert governed["findings"] == []
    staging = build_parallel_staging_section(
        snapshot=evidence_snapshot,
        patient={"age": 40},
        medications=_combo_medications(),
    )
    assert staging["candidate_finding_count"] == 1
    assert all(
        signal["signal_id"] != staging["candidate_findings"][0]["finding_id"]
        for signal in governed["research_only_safety_signals"]
    )


def test_inactive_screening_not_offered(evidence_snapshot):
    governed = build_governed_substance_related_risk_report(
        {"findings": [], "metadata": {"status": "no_findings"}},
        snapshot=evidence_snapshot,
        screening_responses={},
        include_parallel_staging=False,
    )
    assert all(option["offered"] is False for option in governed["screening_options"])


def test_inactive_pathway_not_executable(evidence_snapshot):
    governed = build_governed_substance_related_risk_report(
        {"findings": [], "metadata": {"status": "no_findings"}},
        snapshot=evidence_snapshot,
        pathway_context={"screening_score": 5},
        include_parallel_staging=False,
    )
    pathway = governed["intervention_pathways"][0]
    assert pathway["executable"] is False
    assert pathway.get("evaluation", {}).get("reason") == "inactive_or_pending_license"


def test_screening_result_not_displayed_as_diagnosis(evidence_snapshot):
    governed = build_governed_substance_related_risk_report(
        {"findings": [], "metadata": {"status": "no_findings"}},
        snapshot=evidence_snapshot,
        screening_responses={},
        include_parallel_staging=False,
    )
    for result in governed["screening_results"]:
        assert result["display_as_diagnosis"] is False
        assert result["finding_kind"] == "screening_result"


def test_missing_evidence_blocks_criterion_admission(evidence_snapshot):
    registry = staging_report_registry(evidence_snapshot)
    assert registry is not None
    blocked_registry = staging_report_registry(evidence_snapshot)
    blocked_criterion = dict(blocked_registry.criteria[0])
    blocked_criterion["evidence_refs"] = ["missing_evidence_ref"]
    blocked_criterion["outcomes"] = [{"concept": "x", "evidence_refs": ["missing_evidence_ref"]}]
    from backend.services.knowledge.substance_related_risk.registry import SubstanceRiskRegistry

    custom_registry = SubstanceRiskRegistry(
        snapshot=blocked_registry.snapshot,
        criteria=(blocked_criterion,),
        entity_groups=blocked_registry.entity_groups,
        recommendations=blocked_registry.recommendations,
        evidence=blocked_registry.evidence,
        screening_instruments=blocked_registry.screening_instruments,
        test_cases=blocked_registry.test_cases,
    )
    findings = evaluate_substance_related_risk_criteria(
        patient={"age": 40},
        medications=_combo_medications(),
        snapshot=evidence_snapshot,
        registry=custom_registry,
    )
    assert findings == []


def test_missing_license_review_blocks_activation(evidence_snapshot):
    instrument = evidence_snapshot.screening_instruments[0]
    assert instrument["active"] is False
    assert instrument["license_status"] == "public_domain_verified"
    assert instrument["review_status"] == "needs_review"
    pathway = evidence_snapshot.intervention_pathways[0]
    assert pathway["active"] is False
    assert pathway.get("license_status") == "pending_review"


def test_report_generation_uses_canonical_governed_content_only(evidence_snapshot, parallel_evidence_env):
    staging = build_parallel_staging_section(
        snapshot=evidence_snapshot,
        patient={"age": 40},
        medications=_combo_medications(),
    )
    candidate = staging["candidate_findings"][0]
    ci_report = {
        "findings": [
            {
                "finding_id": candidate["finding_id"],
                "severity": candidate["priority"],
                "headline": candidate["title"],
                "rationale": "Candidate criterion from corroborated openFDA label and FDA safety communication evidence.",
                "extra": {
                    "finding_kind": "combination_safety",
                    "clinician_presentation": {"title": candidate["title"]},
                    "patient_presentation": {
                        "title": "Medicine and substance safety",
                        "summary": "Some combinations may need review with your healthcare professional.",
                    },
                    "knowledge_snapshot_id": evidence_snapshot.snapshot_id,
                    "criterion_version": candidate["criterion_version"],
                    "matched_exposures": candidate["matched_exposures"],
                    "supported_outcomes": candidate["supported_outcomes"],
                },
            }
        ],
        "overall_severity": "moderate",
        "metadata": {"status": "active"},
    }
    governed = build_governed_substance_related_risk_report(
        ci_report,
        snapshot=evidence_snapshot,
        include_parallel_staging=False,
    )
    assert governed["findings"][0]["title"] == candidate["title"]


def test_no_live_source_lookup_during_reporting():
    source = inspect.getsource(build_governed_substance_related_risk_report)
    assert "openfda" not in source.lower()
    assert "requests.get" not in source
    assert "sync_openfda" not in source
    with patch("backend.services.reports.substance_related_risk_report._load_snapshot") as load_snapshot:
        build_governed_substance_related_risk_report(
            build_substance_related_risk_report([]),
            include_parallel_staging=False,
        )
        load_snapshot.assert_not_called()


def test_report_generators_have_no_hardcoded_clinical_wording():
    violations = []
    for path in (_REPORT_MODULE, _GENERATOR_MODULE):
        if _FORBIDDEN_CLINICAL_TOKENS.search(path.read_text()):
            violations.append(str(path))
    assert violations == []


def test_generator_reads_substance_related_risk_report():
    from backend.services.reports import generator

    source = inspect.getsource(generator.build_clinical_report)
    assert "substance_related_risk_report" in source
