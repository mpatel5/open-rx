"""Governed optional screening workflow tests."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api import app
from backend.services.knowledge.snapshot import _load_snapshot
from backend.services.knowledge.sources.screening.eligibility import assess_instrument_availability
from backend.services.knowledge.sources.screening.engine import ScreeningEngine
from backend.services.knowledge.sources.screening.registry import ScreeningInstrumentRegistry
from backend.services.knowledge.sources.screening.session_store import ScreeningSessionStore
from backend.services.knowledge.sources.screening.workflow import ScreeningWorkflow, ScreeningWorkflowError

_REPO_ROOT = Path(__file__).resolve().parents[1]
_FIXTURE_INSTRUMENT = _REPO_ROOT / "tests" / "fixtures" / "screening" / "inst_synthetic_screening_v1.json"
_V2_SNAPSHOT_ID = "snap_2026_08_substance_evidence_v2"
_TAPS_ID = "inst_nida_taps_v1"
_SECRET_PATTERNS = re.compile(r"syn_taps|weekly|monthly", re.I)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENRX_SCREENING_SESSION_DB", str(tmp_path / "screening_sessions.db"))
    return TestClient(app)


@pytest.fixture
def synthetic_registry_root(tmp_path):
    instruments = tmp_path / "instruments"
    instruments.mkdir(parents=True)
    (instruments / "inst_synthetic_screening_v1.json").write_text(
        _FIXTURE_INSTRUMENT.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    return tmp_path


@pytest.fixture
def synthetic_workflow(synthetic_registry_root, tmp_path, monkeypatch):
    monkeypatch.setenv("OPENRX_SCREENING_SESSION_DB", str(tmp_path / "screening_sessions.db"))
    return ScreeningWorkflow(registry_root=synthetic_registry_root)


def test_inactive_taps_availability_blocks_start():
    v2 = _load_snapshot(_V2_SNAPSHOT_ID)
    assert v2 is not None
    taps = next(item for item in v2.screening_instruments if item["instrument_id"] == _TAPS_ID)
    availability = assess_instrument_availability(taps, snapshot=v2)
    assert availability["available"] is False
    assert availability["optional_screening_available"] is False
    assert "instrument_inactive" in availability["blockers"]


def test_unavailable_content_blocks_session_creation(synthetic_workflow, synthetic_registry_root):
    payload = json.loads(_FIXTURE_INSTRUMENT.read_text(encoding="utf-8"))
    payload["content_status"] = "withheld"
    (synthetic_registry_root / "instruments" / "inst_synthetic_screening_v1.json").write_text(
        json.dumps(payload),
        encoding="utf-8",
    )
    with pytest.raises(ScreeningWorkflowError) as exc:
        synthetic_workflow.start_session(instrument_id="inst_synthetic_screening_v1")
    assert exc.value.code == "instrument_unavailable"


def test_active_synthetic_instrument_session_flow(synthetic_workflow):
    started = synthetic_workflow.start_session(
        instrument_id="inst_synthetic_screening_v1",
        guest_session_id="guest-test-001",
        consent_or_acknowledgment=True,
    )
    assert started["session"]["session_id"]
    assert started["next"]["items"]
    assert started["next"]["items"][0]["question_id"] == "syn_taps1_use"

    after_first = synthetic_workflow.submit_response(
        session_id=started["session"]["session_id"],
        owner_token=started["owner_token"],
        question_id="syn_taps1_use",
        response="weekly",
    )
    assert any(item["question_id"] == "syn_taps2_alcohol" for item in after_first["next"]["items"])

    after_second = synthetic_workflow.submit_response(
        session_id=started["session"]["session_id"],
        owner_token=started["owner_token"],
        question_id="syn_taps2_alcohol",
        response="never",
    )
    assert after_second["next"]["complete"] is True

    completed = synthetic_workflow.complete_session(
        session_id=started["session"]["session_id"],
        owner_token=started["owner_token"],
        final_confirmation=True,
    )
    result = completed["screening_result"]
    assert result["display_as_diagnosis"] is False
    assert result["result_type"] == "screening_result"
    assert result["requires_clinical_interpretation"] is True
    pathway = completed.get("pathway")
    assert pathway is None or pathway.get("executable") is False


def test_branching_and_scoring_occur_on_backend_only(synthetic_workflow):
    instrument = ScreeningInstrumentRegistry(root=synthetic_workflow.registry_root).load(
        "inst_synthetic_screening_v1"
    )
    engine = ScreeningEngine()
    next_items = engine.next_items(
        instrument=instrument,
        responses={"syn_taps1_use": "weekly"},
    )
    assert any(item["question_id"] == "syn_taps2_alcohol" for item in next_items["items"])
    evaluation = engine.evaluate(
        instrument=instrument,
        responses={"syn_taps1_use": "weekly", "syn_taps2_alcohol": "monthly"},
    )
    assert evaluation["score"] >= 2


def test_in_progress_session_pins_instrument_version(synthetic_workflow, synthetic_registry_root):
    started = synthetic_workflow.start_session(instrument_id="inst_synthetic_screening_v1")
    session = synthetic_workflow.store.get_session_internal(started["session"]["session_id"])
    assert session is not None
    payload = json.loads(_FIXTURE_INSTRUMENT.read_text(encoding="utf-8"))
    payload["version"] = "9.9.9"
    (synthetic_registry_root / "instruments" / "inst_synthetic_screening_v1.json").write_text(
        json.dumps(payload),
        encoding="utf-8",
    )
    pinned = synthetic_workflow._load_pinned_instrument(session)
    assert pinned.version == "1.0.0"


def test_declining_screening_does_not_create_diagnosis_result(synthetic_workflow):
    started = synthetic_workflow.start_session(instrument_id="inst_synthetic_screening_v1")
    declined = synthetic_workflow.decline_session(
        session_id=started["session"]["session_id"],
        owner_token=started["owner_token"],
    )
    assert declined["screening_result"] is None
    assert declined["session"]["status"] == "declined"


def test_unauthorized_user_cannot_read_session_responses(synthetic_workflow):
    started = synthetic_workflow.start_session(instrument_id="inst_synthetic_screening_v1")
    synthetic_workflow.submit_response(
        session_id=started["session"]["session_id"],
        owner_token=started["owner_token"],
        question_id="syn_taps1_use",
        response="never",
    )
    denied = synthetic_workflow.store.get_session(
        started["session"]["session_id"],
        owner_token="wrong-token",
        include_responses=True,
    )
    assert denied is None


def test_api_does_not_log_responses(client, synthetic_registry_root, monkeypatch, tmp_path, caplog):
    monkeypatch.setenv("OPENRX_SCREENING_SESSION_DB", str(tmp_path / "screening_sessions.db"))
    workflow = ScreeningWorkflow(registry_root=synthetic_registry_root)
    monkeypatch.setattr("backend.screening_routes._workflow", lambda: workflow)

    with caplog.at_level(logging.DEBUG):
        started = client.post(
            "/api/screening/sessions",
            json={
                "instrument_id": "inst_synthetic_screening_v1",
                "guest_session_id": "guest-abc",
                "consent_or_acknowledgment": True,
            },
        )
    assert started.status_code == 200
    body = started.json()
    token = body["owner_token"]
    session_id = body["session"]["session_id"]
    response = client.post(
        f"/api/screening/sessions/{session_id}/responses",
        headers={"Screening-Session-Token": token},
        json={"question_id": "syn_taps1_use", "response": "weekly"},
    )
    assert response.status_code == 200
    combined_logs = "\n".join(caplog.messages)
    assert "weekly" not in combined_logs


def test_taps_inactive_via_api(client):
    availability = client.get(f"/api/screening/instruments/{_TAPS_ID}/availability")
    assert availability.status_code == 200
    payload = availability.json()
    assert payload["available"] is False
    blocked = client.post(
        "/api/screening/sessions",
        json={"instrument_id": _TAPS_ID, "guest_session_id": "guest-1", "consent_or_acknowledgment": True},
    )
    assert blocked.status_code == 403


def test_questions_and_answers_load_from_governed_data(synthetic_workflow):
    started = synthetic_workflow.start_session(instrument_id="inst_synthetic_screening_v1")
    first_item = started["next"]["items"][0]
    assert first_item["prompt"]
    assert first_item["answer_options"]
    assert all("value" in option and "label" in option for option in first_item["answer_options"])
    assert first_item["question_id"] == "syn_taps1_use"


def test_report_generator_has_no_hardcoded_screening_content():
    report_path = _REPO_ROOT / "backend" / "services" / "reports" / "substance_related_risk_report.py"
    text = report_path.read_text(encoding="utf-8")
    assert "syn_taps" not in text
    assert "if alcohol" not in text.lower()
    assert "taps_tobacco" not in text.lower()
    scan_paths = [
        _REPO_ROOT / "frontend/src/components/substance/ScreeningSessionFlow.jsx",
        _REPO_ROOT / "frontend/src/components/substance/PatientSubstanceRelatedRiskSection.jsx",
        _REPO_ROOT / "frontend/src/lib/substanceScreening.js",
    ]
    for path in scan_paths:
        text = path.read_text(encoding="utf-8")
        assert "if alcohol" not in text.lower()
        assert "taps_tobacco" not in text.lower()
