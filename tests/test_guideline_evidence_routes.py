"""Coverage and routing tests for evidence-package guideline routes."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.reference_db import load_guideline_routes_catalog
from backend.services.evidence.condition_router import metadata_matches_route, resolve_active_routes
from backend.services.evidence.guideline_route_catalog import clear_guideline_routes_catalog_cache

INDEX_REPORT = Path("data/mappings/guideline_evidence_index_report.json")


@pytest.fixture(autouse=True)
def _fresh_route_catalog():
    clear_guideline_routes_catalog_cache()
    yield
    clear_guideline_routes_catalog_cache()


def _indexed_guideline_ids() -> set[str]:
    report = json.loads(INDEX_REPORT.read_text(encoding="utf-8"))
    return {item["guideline_id"] for item in report["summary"]["indexed"]}


def _routed_guideline_ids() -> set[str]:
    routed: set[str] = set()
    for route in load_guideline_routes_catalog().get("routes") or []:
        for rule in route.get("indexed_sources") or []:
            guideline_id = rule.get("guideline_id")
            if guideline_id:
                routed.add(guideline_id)
    return routed


def test_all_indexed_evidence_packages_are_routed():
    indexed = _indexed_guideline_ids()
    routed = _routed_guideline_ids()
    assert indexed, "expected indexed guideline ids from evidence index report"
    missing = indexed - routed
    assert not missing, f"indexed guidelines missing from routes: {sorted(missing)}"


def test_resolve_sepsis_and_pneumonia_routes():
    routes = resolve_active_routes(
        ["Sepsis due to E. coli", "Community-acquired pneumonia"],
        patient={"age": 68},
    )
    route_ids = {route["route_id"] for route in routes}
    assert "sepsis" in route_ids
    assert "community_acquired_pneumonia" in route_ids


def test_resolve_pregnancy_route_includes_acog_maternal_immunizations():
    routes = resolve_active_routes([], patient={"pregnant": True})
    pregnancy = next(route for route in routes if route["route_id"] == "pregnancy")
    guideline_ids = {
        rule.get("guideline_id")
        for rule in pregnancy.get("indexed_sources") or []
        if rule.get("guideline_id")
    }
    assert "acog_maternal_immunizations_2026" in guideline_ids


def test_metadata_matches_evidence_package_guideline_id():
    route = next(
        route
        for route in load_guideline_routes_catalog()["routes"]
        if route["route_id"] == "histoplasmosis"
    )
    assert metadata_matches_route(
        {
            "guideline_id": "idsa_histoplasmosis_2025",
            "source_url": "evidence://data/evidence/infectious/idsa/histoplasmosis_2025",
            "document_title": "IDSA 2025 Clinical Practice Guideline Update on Histoplasmosis",
        },
        route,
    )
