"""Tests for hard-stop vs warning arbitration and RxCUI class-side matching."""

from __future__ import annotations

from backend.services.findings.arbitration import (
    build_arbitration_report,
    classify_disposition,
    classify_finding,
)
from backend.services.knowledge.interaction_catalog import _pair_matches_entry
from backend.services.clinical.contraindication_detection import _med_matches_curated_rule


def test_high_severity_contraindication_is_hard_stop():
    assert classify_finding({
        "category": "contraindication",
        "severity": "high",
        "headline": "Contraindicated",
    }) == "hard_stop"


def test_moderate_interaction_is_warning():
    assert classify_finding({
        "category": "interaction",
        "severity": "moderate",
    }) == "warning"


def test_stop_disposition_is_hard_stop():
    assert classify_disposition({"disposition": "Stop"}) == "hard_stop"
    assert classify_disposition({"action": "Hold"}) == "hard_stop"
    assert classify_disposition({"disposition": "Continue"}) == "warning"


def test_arbitration_report_blocks_when_hard_stop_present():
    report = build_arbitration_report(
        findings_catalog={
            "f1": {"finding_id": "f1", "category": "allergy", "severity": "high", "medication": "Amoxicillin"},
        },
        medication_dispositions=[
            {"medication": "Metformin", "disposition": "Continue", "reason": "ok"},
        ],
    )
    assert report["blocks_action"] is True
    assert report["hard_stop_count"] == 1
    assert report["warning_count"] == 1


def test_class_member_rxcui_matches_ssri_side():
    """Sertraline RxCUI hits an SSRI class-member set without name keywords."""
    entry = {
        "pair_id": "ssri_maoi_test",
        "ingredient_a_keywords": [],
        "ingredient_b_keywords": ["phenelzine"],
        "rxclass_a_keywords": ["ssri"],
        "rxclass_a_member_rxcuis": ["36437"],  # sertraline
        "ingredient_b_rxcuis": ["8123"],
        "severity": "high",
    }
    med_a = {"drug_classes": [], "ingredient_rxcuis": ["36437"]}
    med_b = {"drug_classes": [], "ingredient_rxcuis": ["8123"]}
    assert _pair_matches_entry("unknown-brand", "unknown-maoi", med_a, med_b, entry)


def test_contraindication_rule_matches_by_ingredient_rxcui():
    rule = {
        "rule_id": "test_rxcui_contra",
        "ingredient_keywords": ["metformin"],
        "ingredient_rxcuis": ["6809"],
        "rxclass_keywords": [],
    }
    med = {
        "status": "found",
        "generic_name": "weird-brand-name",
        "raw_name": "Weird Brand",
        "ingredient_rxcuis": ["6809"],
        "related": {"IN": []},
        "related_concepts": [],
    }
    assert _med_matches_curated_rule(med, rule)
