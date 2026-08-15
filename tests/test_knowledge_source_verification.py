"""Tests for knowledge source URL verification workflow."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.services.knowledge.source_verification import (
    apply_verification_action,
    compute_verification_status,
    get_knowledge_source_detail,
    list_knowledge_sources_for_dashboard,
    load_verification_store,
    resolve_source_pdf_path,
)
from backend.services.evidence import knowledge_source_registry as ksr

REPO_ROOT = Path(__file__).resolve().parents[1]
VERIFICATION_PATH = REPO_ROOT / "data" / "knowledge_sources" / "verification.json"


@pytest.fixture(autouse=True)
def _reset_verification_store(tmp_path, monkeypatch):
    backup = VERIFICATION_PATH.read_text(encoding="utf-8") if VERIFICATION_PATH.exists() else None
    VERIFICATION_PATH.write_text('{"sources": {}}\n', encoding="utf-8")
    yield
    if backup is not None:
        VERIFICATION_PATH.write_text(backup, encoding="utf-8")


def test_dashboard_lists_sources_with_summary():
    payload = list_knowledge_sources_for_dashboard()
    assert payload["summary"]["total"] >= 1
    assert "sources" in payload
    assert any(row["sourceId"] == "ags_beers_2023" for row in payload["sources"])


def test_verified_publisher_source_is_needs_review_until_verified():
    registry = ksr.load_registry(refresh=True)
    source = registry["ags_beers_2023"]
    assert compute_verification_status(source, {}) == "needs_review"


def test_verify_action_marks_source_verified():
    apply_verification_action(
        "ags_beers_2023",
        action="verify",
        reviewer_identity="reviewer@example.com",
    )
    store = load_verification_store()
    overlay = store["sources"]["ags_beers_2023"]
    assert overlay["sourceUrlVerified"] is True
    assert overlay["sourceUrlVerifiedBy"] == "reviewer@example.com"

    registry = ksr.load_registry(refresh=True)
    status = compute_verification_status(registry["ags_beers_2023"], overlay)
    assert status == "verified"


def test_replace_and_verify_retains_history():
    apply_verification_action(
        "ags_beers_2023",
        action="replace_and_verify",
        reviewer_identity="reviewer@example.com",
        new_original_source_url="https://agsjournals.onlinelibrary.wiley.com/doi/abs/10.1111/jgs.18372",
        reason="Confirmed against publisher site",
    )
    store = load_verification_store()
    history = store["sources"]["ags_beers_2023"]["urlHistory"]
    assert len(history) == 1
    assert history[0]["changedBy"] == "reviewer@example.com"


def test_source_detail_includes_evidence_items():
    detail = get_knowledge_source_detail("ags_beers_2023")
    assert "evidenceItems" in detail
    assert isinstance(detail["evidenceItems"], list)


def test_resolve_source_pdf_path_for_beers():
    beers_pdf = REPO_ROOT / "Guidelines/medication_safety/ags/beers_criteria_2023/source.pdf"
    if not beers_pdf.is_file():
        pytest.skip("Beers PDF fixture not present")
    pdf_path = resolve_source_pdf_path("ags_beers_2023")
    assert pdf_path.is_file()
    assert pdf_path.name == "source.pdf"


@pytest.mark.parametrize(
    "route",
    [
        "/api/knowledge/sources",
        "/api/knowledge/sources/ags_beers_2023",
    ],
)
def test_knowledge_sources_api_requires_auth(route):
    import os
    import tempfile

    from fastapi.testclient import TestClient

    auth_db = os.path.join(tempfile.gettempdir(), "openrx_test_km_sources_api.db")
    os.environ["OPENRX_PLATFORM_AUTH_DB"] = auth_db
    os.environ["OPENRX_AUTH_DEV_MODE"] = "1"

    from backend.api import app
    from backend.services.identity.platform_auth import init_platform_auth_db

    if os.path.exists(auth_db):
        os.remove(auth_db)
    init_platform_auth_db()

    client = TestClient(app)
    response = client.get(route)
    assert response.status_code == 401
