"""Regression: dose-rule TDM parsing must not crash analyze uploads."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api import app
from backend.dose_rule_db import ensure_rules_for_ingredients
from backend.services.dosing.parser import parse_tdm_rule

_REPO = Path(__file__).resolve().parents[1]
_USER_PDF = Path.home() / "Downloads" / "openrx_medication_upload_test.pdf"
_FIXTURE_PDF = _REPO / "examples" / "demo_inputs" / "test_meds.pdf"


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


def test_parse_tdm_rule_without_toxic_threshold_uses_fallback():
    """Excerpts that state a therapeutic range but no toxic cut-off."""
    text = "Monitor serum drug levels. Therapeutic range 10-50 ng/mL."
    rule = parse_tdm_rule(text, "sertraline")
    assert rule is not None
    assert rule["therapeutic_range"] == [10.0, 50.0]
    assert rule["toxic_threshold"] == pytest.approx(75.0)  # 50 * 1.5


def test_ensure_rules_for_sertraline_does_not_crash():
    # This previously raised TypeError when parser_fallback_config() returned None.
    ensure_rules_for_ingredients(["sertraline"])


def test_analyze_medication_upload_test_pdf_succeeds(client):
    pdf = _USER_PDF if _USER_PDF.exists() else _FIXTURE_PDF
    if not pdf.exists():
        pytest.skip("PDF fixture missing")
    response = client.post(
        "/api/analyze",
        files={"file": (pdf.name, pdf.read_bytes(), "application/pdf")},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body.get("ok") is True
    assert body.get("summary", {}).get("medication_count", 0) >= 1
