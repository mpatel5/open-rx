"""Phase 2 substance-related evidence source ingestion and isolation tests."""

from __future__ import annotations

import inspect
import json
import re
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from backend.services.knowledge.snapshot import _load_snapshot, active_knowledge_snapshot
from backend.services.knowledge.sources.artifact_store import content_hash_json
from backend.services.knowledge.sources.http_client import GovernedHttpClient, HttpClientConfig, HttpResponse
from backend.services.knowledge.sources.models import ScreeningInstrument
from backend.services.knowledge.sources.openfda.client import OpenFdaClient
from backend.services.knowledge.sources.openfda.config import OpenFdaConfig
from backend.services.knowledge.sources.openfda.event_sync import sync_openfda_events
from backend.services.knowledge.sources.openfda.label_sync import sync_openfda_labels
from backend.services.knowledge.sources.openfda.signal_aggregator import aggregate_event_signals
from backend.services.knowledge.sources.pathways.evaluator import PathwayEvaluator
from backend.services.knowledge.sources.pathways.registry import InterventionPathwayRegistry
from backend.services.knowledge.sources.screening.engine import ScreeningEngine
from backend.services.knowledge.sources.screening.registry import ScreeningInstrumentRegistry
from backend.services.knowledge.sources.validation import validate_substance_evidence_snapshot
from backend.services.knowledge.substance_related_risk.evaluator import evaluate_substance_related_risk_criteria
from backend.services.knowledge.substance_related_risk.screening_evaluator import evaluate_screening_instruments
from backend.services.knowledge.substance_related_risk.registry import SubstanceRiskRegistry

_REPO_ROOT = Path(__file__).resolve().parents[1]
_FIXTURE_ROOT = _REPO_ROOT / "tests" / "fixtures" / "openfda"
_EVIDENCE_SNAPSHOT_ID = "snap_2026_08_substance_evidence_v1"
_DETECTOR_SCAN_PATHS = (
    _REPO_ROOT / "backend/services/knowledge/substance_related_risk/evaluator.py",
    _REPO_ROOT / "backend/services/knowledge/substance_related_risk/trigger_evaluator.py",
    _REPO_ROOT / "backend/services/knowledge/sources/openfda/label_sync.py",
    _REPO_ROOT / "backend/services/knowledge/sources/openfda/event_sync.py",
    _REPO_ROOT / "backend/services/knowledge/sources/screening/engine.py",
    _REPO_ROOT / "backend/services/knowledge/sources/pathways/evaluator.py",
)

_FORBIDDEN_CLINICAL_TOKENS = re.compile(
    r"\b(opioid|benzodiazepine|oxycodone|lorazepam|fentanyl|heroin)\b",
    re.I,
)


class _FixtureHttpClient(GovernedHttpClient):
    def __init__(self, responses: dict[str, bytes]) -> None:
        super().__init__(HttpClientConfig())
        self._responses = responses

    def get(self, url: str, *, params: dict | None = None) -> HttpResponse:
        key = "label" if "label.json" in url else "event"
        body = self._responses[key]
        return HttpResponse(status_code=200, headers={}, body=body, url=url)


@pytest.fixture
def evidence_snapshot():
    snapshot = _load_snapshot(_EVIDENCE_SNAPSHOT_ID)
    assert snapshot is not None
    return snapshot


def test_evidence_snapshot_is_inactive_and_valid(evidence_snapshot):
    assert evidence_snapshot.is_active is False
    ok, errors = validate_substance_evidence_snapshot(evidence_snapshot)
    assert ok, errors


def test_openfda_label_sync_uses_fixture_without_live_api(tmp_path):
    label_payload = (_FIXTURE_ROOT / "label_page.json").read_bytes()
    client = OpenFdaClient(
        OpenFdaConfig(api_key=None, sync_root=str(tmp_path)),
        http_client=_FixtureHttpClient({"label": label_payload, "event": b"{}"}),
    )
    result = sync_openfda_labels(client=client, config=client.config, resume=False)
    assert len(result.artifacts) == 1
    assert result.evidence_records
    assert all(record.review_status == "needs_review" for record in result.evidence_records)


def test_openfda_event_sync_produces_research_only_signals(tmp_path):
    event_payload = (_FIXTURE_ROOT / "event_page.json").read_bytes()
    client = OpenFdaClient(
        OpenFdaConfig(api_key=None, sync_root=str(tmp_path)),
        http_client=_FixtureHttpClient({"label": b"{}", "event": event_payload}),
    )
    result = sync_openfda_events(client=client, config=client.config, resume=False)
    assert len(result.safety_signals) == 1
    signal = result.safety_signals[0]
    assert signal.status == "research_only"
    assert signal.eligible_for_runtime_detection is False
    assert signal.report_count == 2


def test_safety_signal_aggregation_is_deterministic():
    events = [
        {"serious": "1", "report_date": "20250101", "reported_drugs": [{"medicinal_product": "A"}], "reported_reactions": ["Sedation"]},
        {"serious": "2", "report_date": "20250201", "reported_drugs": [{"medicinal_product": "B"}], "reported_reactions": ["Sedation"]},
    ]
    first = aggregate_event_signals(events, query_definition={"search": "x"})
    second = aggregate_event_signals(events, query_definition={"search": "x"})
    assert first[0].signal_id == second[0].signal_id


def test_http_client_retries_rate_limit(monkeypatch):
    calls = {"count": 0}

    def fake_urlopen(request, timeout=30):
        calls["count"] += 1
        if calls["count"] == 1:
            import urllib.error
            raise urllib.error.HTTPError(request.full_url, 429, "rate limit", hdrs=None, fp=None)
        return MagicMock(
            status=200,
            read=lambda: b'{"results":[]}',
            headers={},
            __enter__=lambda self: self,
            __exit__=lambda *args: None,
        )

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    client = GovernedHttpClient(HttpClientConfig(base_backoff_seconds=0))
    response = client.get("https://example.test/openfda", params={"limit": 1})
    assert response.status_code == 200
    assert calls["count"] == 2


def test_generic_screening_engine_uses_synthetic_instrument():
    registry = ScreeningInstrumentRegistry(
        _REPO_ROOT / "knowledge" / "screening_instruments",
    )
    instrument = registry.load("inst_synthetic_two_question_v1")
    assert instrument is not None
    result = ScreeningEngine().evaluate(
        instrument=instrument,
        responses={"q1": "yes", "q2": "often"},
    )
    assert result["result_kind"] == "validated_screening_result"
    assert result["emits_diagnosis"] is False
    assert result["interpretation"]["label"] == "higher_band"


def test_generic_pathway_evaluator_uses_source_defined_steps():
    registry = InterventionPathwayRegistry(_REPO_ROOT / "knowledge" / "intervention_pathways")
    pathway = registry.load("pathway_synthetic_sbirt_v1")
    assert pathway is not None
    result = PathwayEvaluator().evaluate(
        pathway=pathway,
        context={},
        patient_facts={"calculator": [{"code": "screening_score", "value": 4}]},
    )
    assert result["eligible"] is True
    assert result["steps"]
    assert all(step.get("resource_provider_ref") for step in result["audit"])


def test_candidate_criterion_not_emitted_at_runtime(evidence_snapshot):
    findings = evaluate_substance_related_risk_criteria(
        patient={"age": 40},
        medications=[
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
        ],
        snapshot=evidence_snapshot,
    )
    assert findings == []


def test_patient_evaluation_does_not_call_openfda_sync():
    source = inspect.getsource(evaluate_substance_related_risk_criteria)
    assert "openfda" not in source.lower()
    assert "requests.get" not in source
    assert "sync_openfda" not in source


def test_validation_rejects_runtime_eligible_safety_signal(evidence_snapshot):
    signals = [dict(item) for item in evidence_snapshot.safety_signals]
    signals[0]["eligible_for_runtime_detection"] = True
    snapshot = _replace_snapshot(evidence_snapshot, safety_signals=signals)
    ok, errors = validate_substance_evidence_snapshot(snapshot)
    assert not ok
    assert any(error.startswith("safety_signal_runtime_eligible_forbidden") for error in errors)


def test_validation_rejects_adverse_event_only_criterion(evidence_snapshot):
    criteria = [dict(item) for item in evidence_snapshot.criteria]
    evidence = list(evidence_snapshot.evidence) + [{
        "id": "ev_event_only",
        "sourceType": "openfda_drug_event",
        "source_id": "openfda:event:case-001",
        "source_version": "20250601",
        "excerpt": "Synthetic adverse event excerpt.",
        "exact_source_passage": "Synthetic adverse event excerpt.",
        "content_hash": "abc",
    }]
    criteria[0]["evidence_refs"] = ["ev_event_only"]
    criteria[0]["outcomes"] = [{"concept": "x", "evidence_refs": ["ev_event_only"]}]
    criteria[0]["priority"] = {"value": "low", "evidence_refs": ["ev_event_only"]}
    snapshot = _replace_snapshot(evidence_snapshot, criteria=criteria, evidence=evidence)
    ok, errors = validate_substance_evidence_snapshot(snapshot)
    assert not ok
    assert any(error.startswith("criterion_adverse_event_only_forbidden") for error in errors)


def test_snapshot_screening_via_registry(evidence_snapshot):
    registry = SubstanceRiskRegistry.from_snapshot(evidence_snapshot)
    assert registry is not None
    results = evaluate_screening_instruments(
        responses={},
        registry=registry,
    )
    assert results[0]["result_kind"] == "validated_screening_result"
    assert results[0]["emits_diagnosis"] is False


def test_detector_modules_have_no_hardcoded_clinical_tokens():
    violations = []
    for path in _DETECTOR_SCAN_PATHS:
        if _FORBIDDEN_CLINICAL_TOKENS.search(path.read_text()):
            violations.append(str(path))
    assert violations == []


def test_content_hash_is_stable():
    payload = {"section": "drug_interactions", "passage": "Synthetic passage"}
    assert content_hash_json(payload) == content_hash_json(payload)


def _replace_snapshot(snapshot, **kwargs):
    from backend.services.knowledge.snapshot import KnowledgeSnapshot

    data = {
        "snapshot_id": snapshot.snapshot_id,
        "manifest": snapshot.manifest,
        "criteria": snapshot.criteria,
        "evidence": snapshot.evidence,
        "policy_snapshot_id": snapshot.policy_snapshot_id,
        "policy_snapshot_hash": snapshot.policy_snapshot_hash,
        "entity_groups": snapshot.entity_groups,
        "recommendations": snapshot.recommendations,
        "screening_instruments": snapshot.screening_instruments,
        "test_cases": snapshot.test_cases,
        "safety_signals": snapshot.safety_signals,
        "intervention_pathways": snapshot.intervention_pathways,
        "source_artifacts": snapshot.source_artifacts,
    }
    data.update(kwargs)
    return KnowledgeSnapshot(**data)
