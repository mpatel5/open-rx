"""Regression: analyze failures must not hide the underlying exception."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api import app

_REPO = Path(__file__).resolve().parents[1]
_TXT = _REPO / "examples" / "demo_inputs" / "test_polypharmacy.txt"
_PDF = _REPO / "examples" / "demo_inputs" / "test_meds.pdf"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(
        "backend.pipeline.orchestrator.ensure_costplus_products",
        lambda: {"refreshed": False},
    )
    monkeypatch.setattr(
        "backend.services.llm.clinical_llm.generate_action_explanations",
        lambda actions: {},
    )
    return TestClient(app)


def test_analyze_txt_completes_full_flow(client):
    assert _TXT.exists()
    response = client.post(
        "/api/analyze",
        files={"file": ("meds.txt", _TXT.read_bytes(), "text/plain")},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body.get("ok") is True
    assert body.get("summary", {}).get("medication_count", 0) >= 1
    # OST report must survive attach + public strip for clinician UI.
    assert "substance_related_risk_report" in (body.get("result") or {})


def test_analyze_pdf_completes_full_flow(client):
    assert _PDF.exists()
    response = client.post(
        "/api/analyze",
        files={"file": ("meds.pdf", _PDF.read_bytes(), "application/pdf")},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body.get("ok") is True
    assert body.get("summary", {}).get("medication_count", 0) >= 1


def test_analyze_pipeline_error_includes_error_id(client, monkeypatch):
    monkeypatch.setattr(
        "backend.api.execute_pipeline",
        lambda **kwargs: (_ for _ in ()).throw(RuntimeError("forced pipeline boom")),
    )
    response = client.post(
        "/api/analyze",
        files={"file": ("meds.txt", b"Metformin 500 mg daily\n", "text/plain")},
    )
    assert response.status_code == 500
    detail = str(response.json().get("detail") or "")
    assert "Analysis failed unexpectedly" in detail
    assert "error_id" in detail


def test_analyze_pipeline_error_surfaces_exception_in_debug(client, monkeypatch):
    monkeypatch.setenv("OPENRX_DEBUG", "1")
    monkeypatch.setattr(
        "backend.api.execute_pipeline",
        lambda **kwargs: (_ for _ in ()).throw(RuntimeError("forced pipeline boom")),
    )
    response = client.post(
        "/api/analyze",
        files={"file": ("meds.txt", b"Metformin 500 mg daily\n", "text/plain")},
    )
    assert response.status_code == 500
    detail = str(response.json().get("detail") or "")
    assert "RuntimeError" in detail
    assert "forced pipeline boom" in detail
    assert "error_id=" in detail


def test_trajectory_tolerates_malformed_screening_and_observations():
    """Previously raised AttributeError and became the generic analyze 500."""
    from backend.services.knowledge.substance_related_risk.opioid_trajectory.engine import (
        build_trajectory_from_patient_context,
    )

    out = build_trajectory_from_patient_context(
        patient={
            "medications": [{"name": "oxycodone", "rxcui": "7804"}],
            "opioid_trajectory_observations": "not-a-list",
        },
        substance_report={
            "findings": ["not-a-dict", {"headline": "CNS depressant overlap"}],
            "screening": [{"status": "available"}],  # list used to crash .get()
            "screening_results": [{"status": "available"}],
        },
    )
    assert isinstance(out, dict)
    assert out.get("assessment") or out.get("feature_name")
