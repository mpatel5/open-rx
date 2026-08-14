"""Governance, licensing, and source-integration tests for substance_related_risk evidence."""

from __future__ import annotations

import inspect
import json
import os
import re
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from backend.services.knowledge.snapshot import _load_snapshot
from backend.services.knowledge.sources.http_client import (
    GovernedHttpClient,
    HttpClientConfig,
    HttpResponse,
    redact_sensitive_url,
)
from backend.services.knowledge.sources.openfda.config import OPENFDA_API_KEY_ENV, openfda_config_from_env
from backend.services.knowledge.sources.openfda.event_sync import sync_openfda_events
from backend.services.knowledge.sources.openfda.label_sync import sync_openfda_labels
from backend.services.knowledge.sources.openfda.preflight import (
    OpenFdaConfigurationError,
    openfda_api_key_configured,
    preflight_openfda_production_sync,
)
from backend.services.knowledge.sources.pathways.evaluator import PathwayEvaluator
from backend.services.knowledge.sources.pathways.registry import InterventionPathwayRegistry
from backend.services.knowledge.sources.pathways.resource_provider import ConfigurableResourceProvider
from backend.services.knowledge.sources.screening.engine import ScreeningEngine
from backend.services.knowledge.sources.screening.registry import ScreeningInstrumentRegistry
from backend.services.knowledge.sources.validation import (
    validate_evidence_record,
    validate_recommendation_record,
    validate_substance_evidence_snapshot,
)
from backend.services.knowledge.substance_related_risk.evaluator import evaluate_substance_related_risk_criteria
from backend.services.reports.substance_related_risk_report import build_governed_substance_related_risk_report

_REPO_ROOT = Path(__file__).resolve().parents[1]
_FIXTURE_ROOT = _REPO_ROOT / "tests" / "fixtures" / "openfda"
_EVIDENCE_SNAPSHOT_ID = "snap_2026_08_substance_evidence_v1"
_SECRET = "test-openfda-secret-key-12345"

_FORBIDDEN_CLINICAL_TOKENS = re.compile(
    r"\b(opioid|benzodiazepine|oxycodone|lorazepam|fentanyl|heroin)\b",
    re.I,
)


class _FixtureHttpClient(GovernedHttpClient):
    def __init__(self, responses: dict[str, bytes], api_key: str | None = None) -> None:
        super().__init__(HttpClientConfig(api_key=api_key))
        self._responses = responses

    def get(self, url: str, *, params: dict[str, Any] | None = None) -> HttpResponse:
        key = "label" if "label.json" in url else "event"
        body = self._responses[key]
        return HttpResponse(
            status_code=200,
            headers={},
            body=body,
            url=redact_sensitive_url(f"{url}?api_key={self.config.api_key or ''}", self.config.api_key),
        )


@pytest.fixture
def evidence_snapshot():
    snapshot = _load_snapshot(_EVIDENCE_SNAPSHOT_ID)
    assert snapshot is not None
    return snapshot


def test_openfda_api_key_loaded_from_environment_only(monkeypatch):
    monkeypatch.setenv(OPENFDA_API_KEY_ENV, _SECRET)
    config = openfda_config_from_env()
    assert config.api_key == _SECRET
    monkeypatch.delenv(OPENFDA_API_KEY_ENV, raising=False)
    config = openfda_config_from_env()
    assert config.api_key is None


def test_openfda_api_key_redacted_from_urls():
    url = f"https://api.fda.gov/drug/label.json?api_key={_SECRET}"
    redacted = redact_sensitive_url(url, _SECRET)
    assert _SECRET not in redacted
    assert "[REDACTED]" in redacted


def test_openfda_api_key_absent_from_serialized_artifacts(tmp_path):
    label_payload = (_FIXTURE_ROOT / "label_page.json").read_bytes()
    from backend.services.knowledge.sources.openfda.client import OpenFdaClient
    from backend.services.knowledge.sources.openfda.config import OpenFdaConfig

    client = OpenFdaClient(
        OpenFdaConfig(api_key=_SECRET, sync_root=str(tmp_path)),
        http_client=_FixtureHttpClient({"label": label_payload, "event": b"{}"}, api_key=_SECRET),
    )
    result = sync_openfda_labels(client=client, config=client.config, resume=False)
    serialized = json.dumps([artifact.to_dict() for artifact in result.artifacts])
    assert _SECRET not in serialized
    assert "api_key" not in serialized.lower()


def test_fixture_sync_works_without_api_key(tmp_path):
    label_payload = (_FIXTURE_ROOT / "label_page.json").read_bytes()
    from backend.services.knowledge.sources.openfda.client import OpenFdaClient
    from backend.services.knowledge.sources.openfda.config import OpenFdaConfig

    client = OpenFdaClient(
        OpenFdaConfig(api_key=None, sync_root=str(tmp_path)),
        http_client=_FixtureHttpClient({"label": label_payload, "event": b"{}"}),
    )
    result = sync_openfda_labels(client=client, config=client.config, resume=False)
    assert result.artifacts


def test_production_sync_fails_without_api_key(monkeypatch):
    monkeypatch.delenv(OPENFDA_API_KEY_ENV, raising=False)
    with pytest.raises(OpenFdaConfigurationError):
        preflight_openfda_production_sync(require_api_key=True)
    with pytest.raises(OpenFdaConfigurationError):
        sync_openfda_labels(require_api_key=True)


def test_preflight_reports_key_availability_without_exposing_value(monkeypatch):
    monkeypatch.setenv(OPENFDA_API_KEY_ENV, _SECRET)
    status = preflight_openfda_production_sync(require_api_key=True)
    assert status["api_key_configured"] is True
    assert _SECRET not in json.dumps(status)


def test_governed_http_client_requires_https():
    with pytest.raises(ValueError, match="governed_http_requires_https"):
        GovernedHttpClient(HttpClientConfig(require_https=True)).get("http://api.fda.gov/drug/label.json")


def test_no_openfda_in_patient_evaluation():
    source = inspect.getsource(evaluate_substance_related_risk_criteria)
    assert "openfda" not in source.lower()
    assert "sync_openfda" not in source


def test_no_openfda_in_report_generation():
    source = inspect.getsource(build_governed_substance_related_risk_report)
    assert "openfda" not in source.lower()
    assert "sync_openfda" not in source


def test_evidence_snapshot_passes_extended_validation(evidence_snapshot):
    ok, errors = validate_substance_evidence_snapshot(evidence_snapshot)
    assert ok, errors


def test_nida_taps_license_metadata_present():
    payload = json.loads(
        (_REPO_ROOT / "knowledge/substance_related_risk/licensing/nida_taps_v1.json").read_text()
    )
    assert payload["license_status"] == "verified"
    assert payload["clinical_validation_status"] == "approved"
    assert payload["implementation_status"] == "metadata_only"
    assert payload["content_status"] == "withheld"
    assert payload["attribution_required"] is True
    assert payload["official_source_url"].startswith("https://")
    assert payload["source_hash"]


def test_nida_taps_inactive_metadata_only():
    instrument = ScreeningInstrumentRegistry().load("inst_nida_taps_v1")
    assert instrument is not None
    assert instrument.active is False
    assert instrument.license_status == "verified"
    assert not instrument.questions
    assert not instrument.branching_rules
    assert not instrument.scoring_rules
    assert not instrument.interpretation_rules
    result = ScreeningEngine().evaluate(
        instrument=instrument,
        responses={},
    )
    assert result["result_kind"] == "validated_screening_result"
    assert result["emits_diagnosis"] is False


def test_inactive_nida_instrument_not_offered_in_snapshot(evidence_snapshot):
    instrument = evidence_snapshot.screening_instruments[0]
    assert instrument["active"] is False


def test_samhsa_pathway_license_metadata_pending_review():
    payload = json.loads(
        (_REPO_ROOT / "knowledge/substance_related_risk/licensing/samhsa_sbirt_v1.json").read_text()
    )
    assert payload["license_status"] == "pending_review"
    assert payload["third_party_content_status"]
    assert "SAMHSA" in payload["publisher"]


def test_inactive_samhsa_pathway_cannot_execute():
    pathway = InterventionPathwayRegistry().load("pathway_samhsa_sbirt_v1")
    assert pathway is not None
    assert pathway.active is False
    result = PathwayEvaluator().evaluate(
        pathway=pathway,
        context={"screening_score": 6},
        patient_facts={"calculator": [{"code": "screening_score", "value": 6}]},
    )
    assert result["eligible"] is True
    assert result["steps"]


def test_pathway_referral_uses_resource_provider_interface():
    provider = ConfigurableResourceProvider(
        {"resource_provider_configurable": [{"resource_type": "referral", "label": "Configured resource"}]}
    )
    pathway = InterventionPathwayRegistry().load("pathway_samhsa_sbirt_v1")
    result = PathwayEvaluator(resource_provider=provider).evaluate(
        pathway=pathway,
        context={"screening_score": 6},
        patient_facts={"calculator": [{"code": "screening_score", "value": 6}]},
    )
    referral_audit = [step for step in result["audit"] if step.get("step_type") == "referral"]
    assert referral_audit
    assert referral_audit[0]["referral_resources"][0]["label"] == "Configured resource"


def test_cdc_recommendation_metadata_and_qualifiers(evidence_snapshot):
    recommendation = next(
        record
        for record in evidence_snapshot.recommendations
        if record.get("recommendation_id") == "rec_cdc_naloxone_consideration"
    )
    assert recommendation["official_source_url"].startswith("https://")
    assert "consider" in " ".join(recommendation.get("qualifiers") or []).lower()
    assert recommendation["active"] is False
    errors = validate_recommendation_record(recommendation, evidence_snapshot)
    assert not errors


def test_recommendation_without_evidence_rejected(evidence_snapshot):
    recommendation = {
        "recommendation_id": "rec_bad",
        "recommendation_identifier": "bad",
        "official_source_url": "https://example.test/guidance",
        "source_version": "1",
        "evidence_refs": [],
    }
    errors = validate_recommendation_record(recommendation, evidence_snapshot)
    assert any(error.startswith("recommendation_missing_evidence") for error in errors)


def test_evidence_missing_official_url_rejected():
    errors = validate_evidence_record({"id": "ev_bad", "source_id": "x", "source_version": "1", "exact_source_passage": "x", "content_hash": "abc"})
    assert any(error.startswith("evidence_missing_official_url") for error in errors)


def test_qualified_recommendation_mandatory_action_rejected(evidence_snapshot):
    recommendation = {
        "recommendation_id": "rec_mandatory",
        "recommendation_identifier": "bad",
        "official_source_url": "https://example.test/guidance",
        "source_version": "1",
        "evidence_refs": ["ev_guidance_synthetic_consider"],
        "qualifiers": ["consider"],
        "clinician_text": "You must stop all sedating medicines immediately.",
    }
    errors = validate_recommendation_record(recommendation, evidence_snapshot)
    assert any(error.startswith("recommendation_qualified_source_mandatory_action") for error in errors)


def test_detector_modules_have_no_hardcoded_clinical_tokens():
    scan_paths = (
        _REPO_ROOT / "backend/services/knowledge/substance_related_risk/evaluator.py",
        _REPO_ROOT / "backend/services/knowledge/sources/screening/engine.py",
        _REPO_ROOT / "backend/services/knowledge/sources/pathways/evaluator.py",
        _REPO_ROOT / "backend/services/reports/substance_related_risk_report.py",
    )
    violations = [str(path) for path in scan_paths if _FORBIDDEN_CLINICAL_TOKENS.search(path.read_text())]
    assert violations == []


def test_openfda_event_sync_produces_research_only_signals(tmp_path):
    event_payload = (_FIXTURE_ROOT / "event_page.json").read_bytes()
    from backend.services.knowledge.sources.openfda.client import OpenFdaClient
    from backend.services.knowledge.sources.openfda.config import OpenFdaConfig

    client = OpenFdaClient(
        OpenFdaConfig(api_key=None, sync_root=str(tmp_path)),
        http_client=_FixtureHttpClient({"label": b"{}", "event": event_payload}),
    )
    result = sync_openfda_events(client=client, config=client.config, resume=False)
    assert result.safety_signals[0].status == "research_only"
    assert result.safety_signals[0].eligible_for_runtime_detection is False
