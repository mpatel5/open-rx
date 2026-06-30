"""Tests for class overview rule catalog generation."""

import json
from pathlib import Path

from backend.services.reference.class_overview_rule_builder import (
    build_contraindication_catalog,
    build_contraindication_rules_from_class,
    infer_trigger_id,
    load_class_files,
)


def test_infer_trigger_from_renal_safety_topic():
    assert infer_trigger_id(
        "Renal impairment",
        "Agents are contraindicated in patients with severe renal impairment.",
    ) == "severe_renal_impairment"


def test_ace_class_generates_pregnancy_contraindication_rule():
    path = Path("data/reference/class_overviews/classes/angiotensin_converting_enzyme_ace_inhibitors.json")
    payload = json.loads(path.read_text(encoding="utf-8"))
    rules = build_contraindication_rules_from_class(payload)
    pregnancy = [rule for rule in rules if rule["trigger_id"] == "pregnancy"]
    assert pregnancy, "Expected ACE pregnancy contraindication from class overview safety"


def test_build_catalog_preserves_seed_metformin_rule():
    seed = json.loads(
        Path("data/reference/contraindications/critical_contraindication_rules.json").read_text()
    )
    catalog = build_contraindication_catalog(load_class_files(), seed_catalog=seed)
    rule_ids = {rule["rule_id"] for rule in catalog["rules"]}
    assert "metformin_severe_renal" in rule_ids
    assert catalog["generated_from_class_overviews"] >= 20
    assert "hyperkalemia" in catalog["triggers"]
