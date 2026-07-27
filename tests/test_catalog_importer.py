"""Tests for catalog → StructuredCriterion import."""

import json

import pytest

from backend.services.knowledge.catalog_importer import (
    import_contraindication_criteria,
    import_deprescribing_criteria,
    import_dose_override_criteria,
    import_geriatric_safety_criteria,
    import_guideline_optimizer_criteria,
    import_interaction_criteria,
    import_lactation_criteria,
    interaction_pair_to_criterion,
)
from backend.services.knowledge.snapshot_builder import build_clinical_snapshot_v1


def test_interaction_import_maps_warfarin_nsaid_to_proof_id():
    criteria, _ = import_interaction_criteria(snapshot_id="test_snap")
    warfarin_nsaid = next(
        item for item in criteria if item["catalogSourceId"] == "warfarin_nsaid_bleeding"
    )
    assert warfarin_nsaid["id"] == "crit_warfarin_nsaid_bleeding"
    assert len(warfarin_nsaid["objectCodes"]) >= 7


def test_interaction_import_skips_existing_proof_pair():
    criteria, _ = import_interaction_criteria(
        snapshot_id="test_snap",
        skip_pair_ids={"warfarin_nsaid_bleeding"},
    )
    assert not any(item["catalogSourceId"] == "warfarin_nsaid_bleeding" for item in criteria)


def test_contraindication_import_returns_no_drug_rules():
    criteria, evidence = import_contraindication_criteria(snapshot_id="test_snap")
    assert criteria == []
    assert evidence == []


def test_guideline_import_returns_empty_when_catalog_retired():
    criteria, evidence = import_guideline_optimizer_criteria(snapshot_id="test_snap")
    assert criteria == []
    assert evidence == []


def test_deprescribing_import_returns_empty_when_catalog_retired():
    criteria, evidence = import_deprescribing_criteria(snapshot_id="test_snap")
    assert criteria == []
    assert evidence == []


def test_geriatric_import_returns_empty_when_catalog_retired():
    criteria, evidence = import_geriatric_safety_criteria(snapshot_id="test_snap")
    assert criteria == []
    assert evidence == []


def test_dose_override_import_returns_empty_when_catalog_retired():
    criteria, evidence = import_dose_override_criteria(snapshot_id="test_snap")
    assert criteria == []
    assert evidence == []


@pytest.mark.skip(reason="catalog retired — guideline optimizer rules no longer imported")
def test_guideline_import_maps_af_anticoagulant_nsaid():
    criteria, evidence = import_guideline_optimizer_criteria(
        snapshot_id="test_snap",
        skip_rule_ids={"hyperkalemia_raas_triple"},
    )
    rule = next(item for item in criteria if item["catalogSourceId"] == "af_anticoagulant_nsaid")
    assert rule["id"] == "crit_guideline_af_anticoagulant_nsaid"
    assert rule["requiresAllRxclassGroups"]
    assert rule["routeId"] == "atrial_fibrillation"
    assert evidence[0]["sourceType"] == "guideline_rag"


@pytest.mark.skip(reason="catalog retired — guideline optimizer rules no longer imported")
def test_guideline_import_includes_af_anticoagulation_gap():
    criteria, _ = import_guideline_optimizer_criteria(
        snapshot_id="test_snap",
        skip_rule_ids={"hyperkalemia_raas_triple"},
    )
    rule = next(item for item in criteria if item["catalogSourceId"] == "af_anticoagulation_gap")
    assert rule["id"] == "crit_guideline_af_anticoagulation_gap"
    assert rule["requiresCalculator"] == {"cha2ds2_vasc_gte": 2}


@pytest.mark.skip(reason="catalog retired — deprescribing rules no longer imported")
def test_deprescribing_import_maps_beers_benzodiazepine():
    criteria, evidence = import_deprescribing_criteria(snapshot_id="test_snap")
    rule = next(item for item in criteria if item["catalogSourceId"] == "beers_benzodiazepine_elderly")
    assert rule["id"] == "crit_deprescribing_beers_benzodiazepine_elderly"
    assert rule["criterionType"] == "deprescribing"
    assert rule["provenanceClassification"] == "legacy_migrated"
    assert rule["compatibilityBridge"] is True
    assert rule["legacyRuleGates"]["rule_id"] == "beers_benzodiazepine_elderly"
    assert len(evidence) == 15


@pytest.mark.skip(reason="catalog retired — geriatric safety rules no longer imported")
def test_geriatric_import_maps_long_acting_benzodiazepine():
    criteria, evidence = import_geriatric_safety_criteria(snapshot_id="test_snap")
    rule = next(
        item for item in criteria if item["catalogSourceId"] == "geriatric_beers_long_acting_benzodiazepine"
    )
    assert rule["id"] == "crit_geriatric_geriatric_beers_long_acting_benzodiazepine"
    assert rule["criterionType"] == "geriatric_safety"
    assert rule["geriatricCriterion"] == "beers"
    assert len(evidence) == 5


def test_lactation_import_maps_lithium_rule():
    criteria, evidence = import_lactation_criteria(snapshot_id="test_snap")
    rule = next(item for item in criteria if item["catalogSourceId"] == "lithium_lactation")
    assert rule["id"] == "crit_lactation_lithium_lactation"
    assert rule["criterionType"] == "lactation_contraindication"
    assert rule["catalogMatchRule"]["rule_id"] == "lithium_lactation"
    assert rule["applicability"]["code"] == "breastfeeding"
    assert len(evidence) == 6


def test_lactation_import_maps_ace_inhibitor_rxclass_rule():
    criteria, _ = import_lactation_criteria(snapshot_id="test_snap")
    rule = next(item for item in criteria if item["catalogSourceId"] == "ace_inhibitor_lactation")
    assert rule["catalogMatchRule"]["rxclass_keywords"] == ["ace inhibitor"]


@pytest.mark.skip(reason="catalog retired — dose override rules no longer imported")
def test_dose_override_import_maps_zolpidem_geriatric_max():
    criteria, evidence = import_dose_override_criteria(snapshot_id="test_snap")
    rule = next(item for item in criteria if item["catalogSourceId"] == "zolpidem_geriatric_max")
    assert rule["id"] == "crit_dose_override_zolpidem_geriatric_max"
    assert rule["criterionType"] == "dose_override"
    assert rule["doseOverrideFamily"] == "geriatric"
    assert rule["legacyRuleGates"]["rule_id"] == "zolpidem_geriatric_max"
    assert len(evidence) == 17


def test_build_clinical_snapshot_v1_contains_proof_and_imported_rules(tmp_path, monkeypatch):
    snap_root = tmp_path / "knowledge_snapshots"
    repo_snapshots = snap_root / "snapshots"
    for snapshot_id in (
        "snap_2026_07_renal_v1",
        "snap_2026_07_interactions_v1",
        "snap_2026_07_contraindications_v1",
        "snap_2026_07_guideline_v1",
    ):
        source = (
            __import__("pathlib").Path(__file__).resolve().parents[1]
            / "data"
            / "knowledge_snapshots"
            / "snapshots"
            / snapshot_id
        )
        target = repo_snapshots / snapshot_id
        target.parent.mkdir(parents=True, exist_ok=True)
        __import__("shutil").copytree(source, target)

    monkeypatch.setattr(
        "backend.services.knowledge.snapshot_builder._SNAPSHOT_ROOT",
        snap_root,
    )
    monkeypatch.setattr(
        "backend.services.knowledge.catalog_importer._REFERENCE_ROOT",
        __import__("pathlib").Path(__file__).resolve().parents[1] / "data" / "reference",
    )

    output = build_clinical_snapshot_v1(
        snapshot_id="test_clinical_snap",
        output_root=snap_root / "snapshots" / "test_clinical_snap",
    )
    manifest = json.loads((output / "manifest.json").read_text())
    criteria = list((output / "criteria").glob("*.json"))
    assert manifest["criterion_count"] == len(criteria)
    assert manifest["criterion_count"] == 30
    assert (output / "criteria" / "crit_metformin_egfr30.json").exists()
    assert not (output / "criteria" / "crit_ci_arb_pregnancy.json").exists()
    assert (output / "criteria" / "crit_ddi_warfarin_aspirin_bleeding.json").exists()
    assert (output / "criteria" / "crit_guideline_hyperkalemia_raas_triple.json").exists()
    assert not (output / "criteria" / "crit_deprescribing_beers_benzodiazepine_elderly.json").exists()
    assert not (output / "criteria" / "crit_geriatric_geriatric_beers_long_acting_benzodiazepine.json").exists()
    assert (output / "criteria" / "crit_lactation_lithium_lactation.json").exists()
    assert not (output / "criteria" / "crit_dose_override_zolpidem_geriatric_max.json").exists()
