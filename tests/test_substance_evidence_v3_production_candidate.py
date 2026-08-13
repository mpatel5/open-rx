"""Production-candidate review tests for substance evidence v3 staging snapshot."""

from __future__ import annotations

import hashlib
import inspect
import json
import re
from pathlib import Path
from unittest.mock import patch

import pytest

from backend.services.knowledge.snapshot import _load_snapshot, active_knowledge_snapshot
from backend.services.knowledge.sources.validation import validate_substance_evidence_snapshot
from backend.services.knowledge.substance_related_risk.evaluator import evaluate_substance_related_risk_criteria
from backend.services.knowledge.substance_related_risk.registry import (
    SubstanceRiskRegistry,
    staging_report_registry,
)
from backend.services.reports.substance_related_risk_report import (
    build_governed_substance_related_risk_report,
    build_parallel_staging_section,
    patient_substance_related_risk_section,
    public_substance_related_risk_report,
)

_REPO_ROOT = Path(__file__).resolve().parents[1]
_V1_SNAPSHOT_ID = "snap_2026_08_substance_evidence_v1"
_V2_SNAPSHOT_ID = "snap_2026_08_substance_evidence_v2"
_V3_SNAPSHOT_ID = "snap_2026_08_substance_evidence_v3"
_V1_ROOT = _REPO_ROOT / "data/knowledge_snapshots/snapshots" / _V1_SNAPSHOT_ID
_V2_ROOT = _REPO_ROOT / "data/knowledge_snapshots/snapshots" / _V2_SNAPSHOT_ID
_V3_ROOT = _REPO_ROOT / "data/knowledge_snapshots/snapshots" / _V3_SNAPSHOT_ID
_V1_CHECKSUMS = _REPO_ROOT / "tests/fixtures/substance_evidence_v1_checksums.json"
_V2_CHECKSUMS = _REPO_ROOT / "tests/fixtures/substance_evidence_v2_checksums.json"
_CRITERION_ID = "crit_production_concurrent_cns_depressant_v3"
_KR_ID = "KR-00016"

_FORBIDDEN_CLINICAL_TOKENS = re.compile(
    r"\b(opioid|benzodiazepine|oxycodone|lorazepam|fentanyl|heroin|substance use disorder|addiction)\b",
    re.I,
)

_PARALLEL_CASE_IDS = [
    "tc_full_match",
    "tc_medication_only_partial",
    "tc_second_medication_only",
    "tc_similar_outside_entity_group",
    "tc_duplicate_medication_entry",
    "tc_duplicate_opioid_only",
    "tc_combination_product_representation",
    "tc_brand_name_representation",
    "tc_missing_normalization",
    "tc_inactive_medication_excluded",
    "tc_adverse_event_only",
    "tc_match_without_reported_symptoms",
    "tc_nonmatching",
]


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


def _finding_from_parallel(v3_snapshot, medications, patient=None):
    findings = evaluate_substance_related_risk_criteria(
        patient=patient or {"age": 40},
        medications=medications,
        snapshot=v3_snapshot,
        registry=staging_report_registry(v3_snapshot),
    )
    assert findings
    finding_entry = {
        "finding_id": findings[0].finding_id,
        "severity": findings[0].severity,
        "headline": findings[0].headline_value(),
        "rationale": findings[0].rationale,
        "extra": findings[0].extra,
    }
    return findings, finding_entry


@pytest.fixture
def v2_snapshot():
    snapshot = _load_snapshot(_V2_SNAPSHOT_ID)
    assert snapshot is not None
    return snapshot


@pytest.fixture
def v3_snapshot():
    snapshot = _load_snapshot(_V3_SNAPSHOT_ID)
    assert snapshot is not None
    return snapshot


@pytest.fixture
def v3_parallel_env(monkeypatch):
    monkeypatch.setenv("OPENRX_SUBSTANCE_PARALLEL_STAGING", "1")
    monkeypatch.setenv("OPENRX_SUBSTANCE_STAGING_SNAPSHOT", _V3_SNAPSHOT_ID)
    monkeypatch.delenv("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", raising=False)
    monkeypatch.delenv("OPENRX_GOVERNED_PARALLEL", raising=False)
    active_knowledge_snapshot.cache_clear()
    yield
    active_knowledge_snapshot.cache_clear()


def test_v1_snapshot_files_immutable():
    expected = json.loads(_V1_CHECKSUMS.read_text())
    for relative_path, digest in expected.items():
        actual = hashlib.sha256((_V1_ROOT / relative_path).read_bytes()).hexdigest()
        assert actual == digest, f"v1 file changed: {relative_path}"


def test_v2_snapshot_files_immutable():
    expected = json.loads(_V2_CHECKSUMS.read_text())
    for relative_path, digest in expected.items():
        actual = hashlib.sha256((_V2_ROOT / relative_path).read_bytes()).hexdigest()
        assert actual == digest, f"v2 file changed: {relative_path}"


def test_v3_snapshot_inactive_and_needs_review(v3_snapshot):
    assert v3_snapshot.is_active is False
    assert v3_snapshot.manifest.get("review_status") == "needs_review"
    assert v3_snapshot.manifest.get("production_eligible") is False
    assert v3_snapshot.manifest.get("active") is False


def test_v3_passes_extended_validation(v3_snapshot):
    ok, errors = validate_substance_evidence_snapshot(v3_snapshot)
    assert ok, errors


def test_v3_criterion_provenance_complete(v3_snapshot):
    criterion = next(
        record
        for record in v3_snapshot.criteria
        if str(record.get("criterion_id") or record.get("id")) == _CRITERION_ID
    )
    required = (
        "criterion_id",
        "version",
        "family",
        "trigger_expression",
        "applicability",
        "outcomes",
        "priority",
        "recommendation_refs",
        "evidence_refs",
        "presentation",
        "sourceProvenance",
        "knowledgeSnapshotId",
    )
    for field in required:
        assert criterion.get(field) is not None, field
    assert criterion["knowledgeSnapshotId"] == _V3_SNAPSHOT_ID
    assert criterion["version"] == "3.0.0"


def test_v3_every_outcome_recommendation_and_priority_linked_to_evidence(v3_snapshot):
    criterion = v3_snapshot.criteria[0]
    for outcome in criterion.get("outcomes") or []:
        assert outcome.get("evidence_refs"), outcome
    assert criterion["priority"].get("evidence_refs")
    for recommendation_id in criterion.get("recommendation_refs") or []:
        recommendation = next(
            record
            for record in v3_snapshot.recommendations
            if str(record.get("recommendation_id") or record.get("id")) == recommendation_id
        )
        assert recommendation.get("evidence_refs"), recommendation_id


def test_v3_entity_groups_use_production_identifiers(v3_snapshot):
    group_ids = {group["entity_group_id"] for group in v3_snapshot.entity_groups}
    assert group_ids == {
        "eg_rxclass_opioid_agonist_v1",
        "eg_rxclass_benzodiazepine_v1",
    }
    for group in v3_snapshot.entity_groups:
        assert "synthetic" not in group["entity_group_id"].lower()
        binding = group.get("terminology_binding") or {}
        assert binding.get("terminology_source_id") == "rxclass"
        assert binding.get("terminology_source_version")
        assert group.get("resolved_members")


def test_v3_entity_groups_resolve(v3_snapshot):
    criterion = v3_snapshot.criteria[0]
    group_ids = {group["entity_group_id"] for group in v3_snapshot.entity_groups}
    for clause in criterion["trigger_expression"]["all"]:
        assert clause["entity_group_ref"] in group_ids


def test_knowledge_review_v3_has_required_checklist_and_blockers(v3_snapshot):
    review = next(
        record for record in getattr(v3_snapshot, "knowledge_reviews", ()) if record["review_id"] == _KR_ID
    )
    assert review["approved_for_snapshot"] is False
    assert review["review_status"] == "pending"
    required_checklist = (
        "source_provenance_verified",
        "label_passage_verified",
        "guidance_passage_verified",
        "terminology_verified",
        "trigger_expression_verified",
        "outcomes_verified",
        "priority_verified",
        "recommendation_verified",
        "patient_language_reviewed",
        "clinician_language_reviewed",
        "positive_test_cases_passed",
        "negative_test_cases_passed",
        "parallel_validation_passed",
        "clinical_reviewer_approval",
        "production_approval",
    )
    for item in required_checklist:
        assert item in review["checklist"], item
    for blocker in (
        "clinical_reviewer_approval",
        "patient_language_approval",
        "terminology_approval",
        "parallel_validation_approval",
        "snapshot_production_approval",
    ):
        assert blocker in review["approval_blockers"]


@pytest.mark.parametrize("case_id", _PARALLEL_CASE_IDS)
def test_v3_parallel_staging_cases(v3_snapshot, v3_parallel_env, case_id):
    case = json.loads((_V3_ROOT / "test_cases" / f"{case_id}.json").read_text())
    findings = evaluate_substance_related_risk_criteria(
        patient=case.get("patient"),
        medications=case.get("medications") or [],
        snapshot=v3_snapshot,
        registry=staging_report_registry(v3_snapshot),
    )
    staging = build_parallel_staging_section(
        snapshot=v3_snapshot,
        patient=case.get("patient"),
        medications=case.get("medications") or [],
    )
    expected_match = bool(case.get("expected_match"))
    expected_parallel = bool(case.get("expected_parallel_candidate", expected_match))
    assert bool(findings) is expected_match
    assert staging["snapshot_id"] == _V3_SNAPSHOT_ID
    assert staging["runtime_emitted"] is False
    assert bool(staging["candidate_findings"]) is expected_parallel


def test_v3_adverse_event_signal_does_not_support_criterion(v3_snapshot):
    packet = json.loads(
        (_V3_ROOT / "clinical_review_packets" / f"{_CRITERION_ID}.json").read_text()
    )
    criterion = v3_snapshot.criteria[0]
    for evidence_id in criterion.get("evidence_refs") or []:
        evidence = next(
            record
            for record in v3_snapshot.evidence
            if str(record.get("id") or record.get("evidence_id")) == evidence_id
        )
        assert str(evidence.get("sourceType") or evidence.get("source_type")) != "openfda_drug_event"
    assert packet["adverse_event_evidence_excluded"] is True


def test_v3_runtime_findings_remain_empty_without_active_snapshot(v3_snapshot, monkeypatch):
    monkeypatch.delenv("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", raising=False)
    monkeypatch.delenv("OPENRX_GOVERNED_PARALLEL", raising=False)
    active_knowledge_snapshot.cache_clear()
    runtime_registry = SubstanceRiskRegistry.from_snapshot(v3_snapshot)
    assert runtime_registry is not None
    assert runtime_registry.criteria == ()
    findings = evaluate_substance_related_risk_criteria(
        patient={"age": 72},
        medications=_combo_medications(),
        snapshot=v3_snapshot,
        registry=runtime_registry,
    )
    assert findings == []


def test_v3_no_runtime_openfda_requests(v3_snapshot):
    with patch("backend.services.knowledge.sources.openfda.client.OpenFdaClient.paginate") as paginate:
        evaluate_substance_related_risk_criteria(
            patient={"age": 72},
            medications=_combo_medications(),
            snapshot=v3_snapshot,
            registry=staging_report_registry(v3_snapshot),
        )
        build_parallel_staging_section(
            snapshot=v3_snapshot,
            patient={"age": 72},
            medications=_combo_medications(),
        )
        paginate.assert_not_called()


def test_v3_patient_report_output_from_governed_data(v3_snapshot, v3_parallel_env):
    findings, finding_entry = _finding_from_parallel(v3_snapshot, _combo_medications())
    ci_report = {
        "findings": [finding_entry],
        "overall_severity": "moderate",
        "metadata": {"status": "active"},
    }
    governed = build_governed_substance_related_risk_report(
        ci_report,
        snapshot=v3_snapshot,
        patient_facts={"patient": {"age": 40}, "medications": _combo_medications()},
        include_parallel_staging=True,
    )
    public = public_substance_related_risk_report(governed)
    patient_section = patient_substance_related_risk_section(public)
    assert patient_section is not None
    item = patient_section["items"][0]
    criterion = v3_snapshot.criteria[0]
    patient_presentation = criterion["presentation"]["patient"]
    assert patient_section["section_title"] == "Medicine and substance safety"
    assert item["what_openrx_detected"] == patient_presentation["title"]
    assert item["why_it_may_matter"] == patient_presentation["summary"]
    assert item["source_supported_next_step"] == patient_presentation["next_step"]
    assert patient_section["optional_screening_available"] is False
    assert all(option.get("offered") is False for option in public["screening_options"])
    assert "addiction" not in json.dumps(item).lower()
    assert "misuse" not in json.dumps(item).lower()


def test_v3_clinician_report_output_from_governed_data(v3_snapshot, v3_parallel_env):
    findings, finding_entry = _finding_from_parallel(v3_snapshot, _combo_medications())
    ci_report = {
        "findings": [finding_entry],
        "overall_severity": "moderate",
        "metadata": {"status": "active"},
    }
    governed = build_governed_substance_related_risk_report(
        ci_report,
        snapshot=v3_snapshot,
        patient_facts={"patient": {"age": 40}, "medications": _combo_medications()},
        include_parallel_staging=False,
    )
    clinician = governed["findings"][0]
    recommendation = v3_snapshot.recommendations[0]
    assert clinician["title"]
    assert clinician["priority"]
    assert clinician["matched_exposures"]
    assert clinician["supported_outcomes"]
    assert clinician["recommendations"]
    assert clinician["source_provenance"]["source_document_id"]
    assert clinician["source_provenance"]["source_version"]
    assert clinician["snapshot_id"] == _V3_SNAPSHOT_ID
    assert clinician["criterion_version"] == "3.0.0"
    assert recommendation.get("qualifiers")
    assert governed["research_only_safety_signals"]
    assert all(signal.get("emits_patient_finding") is False for signal in governed["research_only_safety_signals"])


def test_v3_taps_remains_inactive(v3_snapshot):
    instrument = next(
        record
        for record in v3_snapshot.screening_instruments
        if record.get("instrument_id") == "inst_nida_taps_v1"
    )
    assert instrument.get("active") is False
    assert instrument.get("clinical_validation_status") == "approved"
    assert instrument.get("emits_diagnosis") is False


def test_no_clinical_tokens_in_detector_or_frontend_conditionals():
    detector = inspect.getsource(evaluate_substance_related_risk_criteria)
    assert not _FORBIDDEN_CLINICAL_TOKENS.search(detector)
    finding_cards = (_REPO_ROOT / "frontend/src/components/PatientFindingCards.jsx").read_text()
    assert not _FORBIDDEN_CLINICAL_TOKENS.search(finding_cards)
    substance_screening = (_REPO_ROOT / "frontend/src/lib/substanceScreening.js").read_text()
    assert "oxycodone" not in substance_screening.lower()
    assert "lorazepam" not in substance_screening.lower()


def test_v3_knowledge_ops_dashboard_approval_disabled(v3_snapshot):
    from backend.services.knowledge.management import build_substance_knowledge_ops_dashboard

    panel = build_substance_knowledge_ops_dashboard(_V3_SNAPSHOT_ID, criterion_id=_CRITERION_ID)
    candidate = panel["candidates"][0]
    assert candidate["actions"]["can_approve_snapshot"] is False
    assert candidate["checklist"]["clinical_review"]["status"] == "pending"


def test_v3_duplicate_exposures_deduplicated_before_group_counting(v3_snapshot):
    from backend.services.knowledge.substance_related_risk.exposure_normalizer import normalize_exposures
    from backend.services.knowledge.substance_related_risk.terminology_registry import TerminologyRegistry
    from backend.services.knowledge.substance_related_risk.trigger_evaluator import evaluate_trigger_expression

    medications = [
        {
            "status": "found",
            "generic_name": "oxycodone",
            "related_concepts": ["Opioid Agonist", "Opiate"],
        },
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
    exposures = normalize_exposures(medications=medications)
    registry = TerminologyRegistry.from_snapshot_records(v3_snapshot.entity_groups)
    opioid_matches = registry.matched_exposures_for_group(
        exposures,
        "eg_rxclass_opioid_agonist_v1",
    )
    assert len(opioid_matches) == 1

    criterion = v3_snapshot.criteria[0]
    result = evaluate_trigger_expression(
        criterion["trigger_expression"],
        exposures=exposures,
        terminology_registry=registry,
        patient_facts={},
    )
    assert result.matched is True
    assert len(result.matched_exposures) == 2


def test_v2_unchanged_after_v3_bootstrap(v2_snapshot):
    ok, errors = validate_substance_evidence_snapshot(v2_snapshot)
    assert ok, errors
    assert v2_snapshot.manifest["snapshot_id"] == _V2_SNAPSHOT_ID
    assert v2_snapshot.criteria[0]["criterion_id"] == "crit_candidate_production_label_guidance_combo"
