"""Production-source validation tests for substance evidence v2 staging snapshot."""

from __future__ import annotations

import hashlib
import inspect
import json
import re
from pathlib import Path
from unittest.mock import patch

import pytest

from backend.services.knowledge.snapshot import _load_snapshot, active_knowledge_snapshot
from backend.services.knowledge.sources.openfda.production_sync import (
    PRODUCTION_SYNC_PIPELINE,
    PRODUCTION_SYNC_PROVENANCE,
    verify_production_artifact,
)
from backend.services.knowledge.sources.validation import validate_substance_evidence_snapshot
from backend.services.knowledge.substance_related_risk.evaluator import evaluate_substance_related_risk_criteria
from backend.services.knowledge.substance_related_risk.registry import (
    SubstanceRiskRegistry,
    staging_report_registry,
)
from backend.services.knowledge.sources.pathways.evaluator import PathwayEvaluator
from backend.services.knowledge.sources.pathways.registry import InterventionPathwayRegistry
from backend.services.reports.substance_related_risk_report import (
    build_governed_substance_related_risk_report,
    build_parallel_staging_section,
)

_REPO_ROOT = Path(__file__).resolve().parents[1]
_V1_SNAPSHOT_ID = "snap_2026_08_substance_evidence_v1"
_V2_SNAPSHOT_ID = "snap_2026_08_substance_evidence_v2"
_V1_ROOT = _REPO_ROOT / "data/knowledge_snapshots/snapshots" / _V1_SNAPSHOT_ID
_V2_ROOT = _REPO_ROOT / "data/knowledge_snapshots/snapshots" / _V2_SNAPSHOT_ID
_V1_CHECKSUMS = _REPO_ROOT / "tests/fixtures/substance_evidence_v1_checksums.json"
_SECRET = "test-openfda-secret-key-12345"

_REQUIRED_CLINICAL_PACKET_FIELDS = (
    "criterion_id",
    "criterion_version",
    "trigger_expression",
    "normalized_medication_or_substance_concepts",
    "matched_entity_groups",
    "supported_outcomes",
    "priority",
    "recommendation",
    "exact_source_passages",
    "source_documents_and_versions",
    "positive_test_cases",
    "negative_test_cases",
    "ambiguity_notes",
    "open_clinical_review_questions",
)

_REQUIRED_PATIENT_LANGUAGE_FIELDS = (
    "source_clinical_statement",
    "governed_patient_facing_wording",
    "concepts_retained",
    "concepts_intentionally_simplified",
    "clinician_review_required",
    "evidence_references",
    "reviewer_status",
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


@pytest.fixture
def v1_snapshot():
    snapshot = _load_snapshot(_V1_SNAPSHOT_ID)
    assert snapshot is not None
    return snapshot


@pytest.fixture
def v2_snapshot():
    snapshot = _load_snapshot(_V2_SNAPSHOT_ID)
    assert snapshot is not None
    return snapshot


@pytest.fixture
def v2_parallel_env(monkeypatch):
    monkeypatch.setenv("OPENRX_SUBSTANCE_PARALLEL_STAGING", "1")
    monkeypatch.setenv("OPENRX_SUBSTANCE_STAGING_SNAPSHOT", _V2_SNAPSHOT_ID)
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


def test_v2_snapshot_inactive_and_needs_review(v2_snapshot):
    assert v2_snapshot.is_active is False
    assert v2_snapshot.manifest.get("review_status") == "needs_review"
    assert v2_snapshot.manifest.get("active") is False


def test_v2_passes_extended_validation(v2_snapshot):
    ok, errors = validate_substance_evidence_snapshot(v2_snapshot)
    assert ok, errors


def test_v2_does_not_reference_openfda_fixture(v2_snapshot):
    serialized = json.dumps(
        {
            "criteria": list(v2_snapshot.criteria),
            "evidence": list(v2_snapshot.evidence),
            "source_artifacts": list(v2_snapshot.source_artifacts),
        }
    )
    assert "tests/fixtures/openfda" not in serialized
    assert "synthetic_set_001" not in serialized
    assert "openfda:label:synthetic_set_001" not in serialized


def test_v2_production_openfda_artifact_provenance(v2_snapshot):
    artifact = next(
        record
        for record in v2_snapshot.source_artifacts
        if str(record.get("source_id", "")).startswith("openfda:label:")
    )
    verification = verify_production_artifact(artifact)
    assert verification["sync_pipeline"] == PRODUCTION_SYNC_PIPELINE
    assert verification["sync_provenance"] == PRODUCTION_SYNC_PROVENANCE
    assert verification["artifact_exists"] is True
    assert verification["content_hash_matches"] is True
    assert verification["valid"] is True
    serialized = json.dumps(artifact)
    assert _SECRET not in serialized
    assert "api_key" not in serialized.lower()


def test_nida_instrument_identity_is_taps_not_modified_assist(v2_snapshot):
    instrument = v2_snapshot.screening_instruments[0]
    governance = instrument.get("governance") or {}
    assert governance.get("instrument_identity") == "TAPS"
    assert "NIDA-modified ASSIST" in (governance.get("distinct_from") or [])
    assert instrument.get("content_status") == "withheld"
    assert instrument.get("implementation_status") == "metadata_only"
    assert instrument.get("license_status") == "verified"
    assert not instrument.get("branching_rules")
    assert not instrument.get("scoring_rules")

    assist_manifest = json.loads(
        (_REPO_ROOT / "knowledge/substance_related_risk/manifests/nida_modified_assist_metadata.json").read_text()
    )
    assert assist_manifest["instrument_identity"] == "NIDA-modified ASSIST"
    assert assist_manifest["content_status"] == "withheld"
    assert assist_manifest["license_status"] == "pending"
    assert "TAPS" in assist_manifest["distinct_from"]


def test_samhsa_exact_document_metadata_pending_review():
    payload = json.loads(
        (_REPO_ROOT / "knowledge/substance_related_risk/manifests/samhsa_sbirt_source_identity.json").read_text()
    )
    assert payload["publication_title"] == "Screening, Brief Intervention, and Referral to Treatment (SBIRT)"
    assert payload["publication_identifier"] == "samhsa:publication:sbirt-overview"
    assert payload["official_source_url"] == "https://www.samhsa.gov/sbirt"
    assert payload["license_status"] == "pending_review"
    assert payload["executable"] is False
    assert payload["public_domain_statement"] == "pending_per_document_review"


def test_clinical_review_packet_complete(v2_snapshot):
    packet = json.loads(
        (
            _V2_ROOT
            / "clinical_review_packets/crit_candidate_production_label_guidance_combo.json"
        ).read_text()
    )
    for field in _REQUIRED_CLINICAL_PACKET_FIELDS:
        assert packet.get(field) is not None, field
    assert packet["adverse_event_evidence_excluded"] is True
    assert packet["research_appendix_ref"]


def test_patient_language_review_complete():
    record = json.loads(
        (
            _V2_ROOT
            / "patient_language_reviews/crit_candidate_production_label_guidance_combo.json"
        ).read_text()
    )
    for field in _REQUIRED_PATIENT_LANGUAGE_FIELDS:
        assert field in record, field
    assert record["report_generator_modified"] is False


def test_no_runtime_openfda_requests_during_evaluation(v2_snapshot):
    source = inspect.getsource(evaluate_substance_related_risk_criteria)
    assert "sync_openfda" not in source
    with patch("backend.services.knowledge.sources.openfda.client.OpenFdaClient.paginate") as paginate:
        findings = evaluate_substance_related_risk_criteria(
            patient={"age": 72},
            medications=_combo_medications(),
            snapshot=v2_snapshot,
            registry=staging_report_registry(v2_snapshot),
        )
        paginate.assert_not_called()
    assert findings


def test_no_runtime_openfda_requests_during_reporting(v2_snapshot, v2_parallel_env):
    with patch("backend.services.knowledge.sources.openfda.client.OpenFdaClient.paginate") as paginate:
        staging = build_parallel_staging_section(
            snapshot=v2_snapshot,
            patient={"age": 72},
            medications=_combo_medications(),
        )
        governed = build_governed_substance_related_risk_report(
            {"findings": [], "metadata": {"status": "no_findings"}},
            snapshot=v2_snapshot,
            patient_facts={"patient": {"age": 72}, "medications": _combo_medications()},
            include_parallel_staging=True,
        )
        paginate.assert_not_called()
    assert staging["runtime_emitted"] is False
    assert governed["parallel_staging"]["runtime_emitted"] is False


@pytest.mark.parametrize(
    "case_id,expected_match,expected_parallel",
    [
        ("tc_full_match", True, True),
        ("tc_medication_only_partial", False, False),
        ("tc_substance_only_partial", False, False),
        ("tc_nonmatching", False, False),
    ],
)
def test_v2_parallel_staging_match_cases(
    v2_snapshot,
    v2_parallel_env,
    case_id,
    expected_match,
    expected_parallel,
):
    case = json.loads((_V2_ROOT / "test_cases" / f"{case_id}.json").read_text())
    findings = evaluate_substance_related_risk_criteria(
        patient=case["patient"],
        medications=case["medications"],
        snapshot=v2_snapshot,
        registry=staging_report_registry(v2_snapshot),
    )
    assert bool(findings) is expected_match
    staging = build_parallel_staging_section(
        snapshot=v2_snapshot,
        patient=case["patient"],
        medications=case["medications"],
    )
    assert staging["snapshot_id"] == _V2_SNAPSHOT_ID
    assert staging["runtime_emitted"] is False
    assert bool(staging["candidate_findings"]) is expected_parallel


def test_adverse_event_signal_does_not_support_criterion(v2_snapshot):
    packet = json.loads(
        (
            _V2_ROOT
            / "clinical_review_packets/crit_candidate_production_label_guidance_combo.json"
        ).read_text()
    )
    criterion = v2_snapshot.criteria[0]
    evidence_ids = list(criterion.get("evidence_refs") or [])
    for evidence_id in evidence_ids:
        evidence = next(
            record
            for record in v2_snapshot.evidence
            if str(record.get("id") or record.get("evidence_id")) == evidence_id
        )
        assert str(evidence.get("sourceType") or evidence.get("source_type")) != "openfda_drug_event"
    appendix = json.loads((_V2_ROOT / "research_appendix/adverse_event_signals.json").read_text())
    assert appendix["signals"][0]["eligible_for_runtime_detection"] is False
    assert packet["adverse_event_evidence_excluded"] is True


def test_inactive_screening_not_offered(v2_snapshot, v2_parallel_env):
    governed = build_governed_substance_related_risk_report(
        {"findings": [], "metadata": {"status": "no_findings"}},
        snapshot=v2_snapshot,
        patient_facts={"patient": {"age": 45}, "medications": _combo_medications()},
        include_parallel_staging=True,
    )
    options = governed["screening_options"]
    assert options
    assert all(option.get("offered") is False for option in options)
    assert all(option.get("availability") == "not_offered" for option in options)
    assert all(option.get("content_status") == "withheld" for option in options)
    assert all(option.get("implementation_status") == "metadata_only" for option in options)


def test_inactive_pathway_not_executable():
    pathway = InterventionPathwayRegistry().load("pathway_samhsa_sbirt_v1")
    assert pathway is not None
    assert pathway.active is False
    result = PathwayEvaluator().evaluate(
        pathway=pathway,
        context={"screening_score": 6},
        patient_facts={"calculator": [{"code": "screening_score", "value": 6}]},
    )
    assert result["eligible"] is True
    samhsa = json.loads(
        (_REPO_ROOT / "knowledge/substance_related_risk/manifests/samhsa_sbirt_source_identity.json").read_text()
    )
    assert samhsa["executable"] is False


def test_runtime_findings_remain_empty_without_active_snapshot(v2_snapshot, monkeypatch):
    monkeypatch.delenv("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", raising=False)
    monkeypatch.delenv("OPENRX_GOVERNED_PARALLEL", raising=False)
    active_knowledge_snapshot.cache_clear()
    runtime_registry = SubstanceRiskRegistry.from_snapshot(v2_snapshot)
    assert runtime_registry is not None
    assert runtime_registry.criteria == ()
    findings = evaluate_substance_related_risk_criteria(
        patient={"age": 72},
        medications=_combo_medications(),
        snapshot=v2_snapshot,
        registry=runtime_registry,
    )
    assert findings == []


def test_v1_unchanged_still_validates(v1_snapshot):
    ok, errors = validate_substance_evidence_snapshot(v1_snapshot)
    assert ok, errors
    assert v1_snapshot.is_active is False


def test_knowledge_review_record_present(v2_snapshot):
    reviews = getattr(v2_snapshot, "knowledge_reviews", ())
    assert len(reviews) == 1
    review = reviews[0]
    assert review["review_id"] == "KR-00014"
    assert review["criterion_id"] == "crit_candidate_production_label_guidance_combo"
    assert review["approved_for_snapshot"] is False
    assert review["workflow_stage"] == "knowledge_review"


def test_knowledge_ops_dashboard_for_v2():
    from backend.services.knowledge.management import build_substance_knowledge_ops_dashboard

    panel = build_substance_knowledge_ops_dashboard("snap_2026_08_substance_evidence_v2")
    assert panel["title"] == "Candidate Knowledge"
    assert panel["candidates"]
    candidate = panel["candidates"][0]
    assert candidate["knowledge_review_id"] == "KR-00014"
    assert candidate["checklist"]["fda_label"]["status"] == "complete"
    assert candidate["checklist"]["clinical_review"]["status"] == "pending"
    assert candidate["checklist"]["parallel_validation"]["status"] == "waiting"
    assert candidate["actions"]["can_approve_snapshot"] is False
