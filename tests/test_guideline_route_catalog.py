"""Tests for dynamic guideline route catalog bindings."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.services.evidence.guideline_route_catalog import (
    clear_guideline_routes_catalog_cache,
    load_guideline_routes_catalog,
)


@pytest.fixture(autouse=True)
def _fresh_route_catalog():
    clear_guideline_routes_catalog_cache()
    yield
    clear_guideline_routes_catalog_cache()


def test_dynamic_catalog_resolves_histoplasmosis_guideline_binding():
    catalog = load_guideline_routes_catalog()
    route = next(item for item in catalog["routes"] if item["route_id"] == "histoplasmosis")
    guideline_ids = {
        rule["guideline_id"]
        for rule in route.get("indexed_sources") or []
        if rule.get("guideline_id")
    }
    assert "idsa_histoplasmosis_2025" in guideline_ids


def test_dynamic_catalog_keeps_pregnancy_source_filters():
    catalog = load_guideline_routes_catalog()
    route = next(item for item in catalog["routes"] if item["route_id"] == "pregnancy")
    filters = route.get("indexed_sources") or []
    assert any(rule.get("guideline_id") == "acog_maternal_immunizations_2026" for rule in filters)
    assert any("mothertobaby.org/fact-sheets" in str(rule.get("source_url_contains") or "") for rule in filters)


def test_new_indexed_guideline_auto_binds_by_route_token(tmp_path, monkeypatch):
    report_path = tmp_path / "guideline_evidence_index_report.json"
    report_path.write_text(
        json.dumps(
            {
                "summary": {
                    "indexed": [
                        {
                            "guideline_id": "idsa_histoplasmosis_2030",
                            "source_url": "evidence://histoplasmosis_2030",
                            "title": "IDSA Histoplasmosis Guideline (2030)",
                        }
                    ]
                }
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "backend.services.evidence.guideline_route_catalog.INDEX_REPORT_PATH",
        report_path,
    )
    catalog = load_guideline_routes_catalog()
    route = next(item for item in catalog["routes"] if item["route_id"] == "histoplasmosis")
    guideline_ids = {
        rule["guideline_id"]
        for rule in route.get("indexed_sources") or []
        if rule.get("guideline_id")
    }
    assert "idsa_histoplasmosis_2030" in guideline_ids


def test_profiles_file_exists():
    profiles_path = Path("data/reference/guideline_routes/guideline_route_profiles.json")
    assert profiles_path.exists()
    payload = json.loads(profiles_path.read_text(encoding="utf-8"))
    assert len(payload.get("profiles") or []) >= 40
