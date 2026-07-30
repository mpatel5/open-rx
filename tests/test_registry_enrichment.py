"""Tests for recommendation registry enrichment and presentation."""

from __future__ import annotations

from backend.services.reports.registry_enrichment import (
    enrich_recommendation_registry,
    resolve_master_confidence,
)
from backend.services.reports.recommendation_engine import build_recommendation_registry


def test_master_confidence_uses_interaction_catalog():
    registry = build_recommendation_registry(
        recommended_regimen={
            "regimen_plan": [{"medication": "Ibuprofen", "action": "Replace"}],
            "changes": [{"action": "replace", "medication": "Ibuprofen"}],
        },
        interaction_catalog={
            "interactions": [{
                "drug_a": "ibuprofen",
                "drug_b": "warfarin",
                "recommendation_confidence": {"percent": 96, "label": "Very High"},
            }],
        },
    )
    enriched = enrich_recommendation_registry(
        registry,
        medication_sections=[{
            "medication": "ibuprofen",
            "display_name": "Ibuprofen",
            "grouped_items": {"Critical": [{"problem": "Bleeding risk"}]},
        }],
        interaction_catalog=registry and {
            "interactions": [{
                "drug_a": "ibuprofen",
                "drug_b": "warfarin",
                "recommendation_confidence": {"percent": 96, "label": "Very High"},
            }],
        },
    )
    rec = enriched["recommendations"][0]
    assert rec["confidence"]["percent"] == 96
    assert rec["problems"] == ["Bleeding risk"]
    assert rec["confidence"].get("master") is True


def test_dedupe_evidence_sources():
    from backend.services.reports.evidence_objects import dedupe_evidence_source_names

    names = dedupe_evidence_source_names([
        "FDA DailyMed SPL label",
        "FDA",
        "Critical contraindication catalog",
        "ClinicalKey class overview (HMG-CoA Reductase Inhibitors)",
        "Lexicomp-validated",
        "ACC/AHA antithrombotic guidance",
    ])
    assert "FDA DailyMed" in names
    assert names.count("FDA DailyMed") == 1
    # Licensed aggregators must not ship as citation labels.
    assert "ClinicalKey" not in names
    assert "Lexicomp" not in names
    assert "ACC/AHA" in names
    assert not any("Critical contraindication" in item for item in names)


def test_registry_includes_monitoring_tasks():
    registry = enrich_recommendation_registry(
        build_recommendation_registry(
            recommended_regimen={
                "regimen_plan": [{"medication": "Ibuprofen", "action": "Replace"}],
                "changes": [{"action": "replace", "medication": "Ibuprofen"}],
            },
            interaction_catalog={"interactions": []},
        ),
        medication_sections=[],
        interaction_catalog={"interactions": []},
    )
    monitoring = [rec for rec in registry["all_recommendations"] if rec.get("type") == "monitoring"]
    assert monitoring
    assert monitoring[0].get("owner")
    assert monitoring[0].get("timeline")
    assert registry.get("task_management", {}).get("open")
