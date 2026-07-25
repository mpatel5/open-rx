"""Tests for interaction copy and duplicate statin presentation."""

from backend.services.reports.interaction_copy import (
    build_interaction_item_copy,
    sanitize_interaction_text,
)
from backend.services.intelligence.families.duplicate_therapy import evaluate_duplicate_therapy_report


def test_sanitize_ppi_template_bug():
    text = "Proton Pump Inhibitors (PPIs) combined with ppis partners may have additive effects."
    cleaned = sanitize_interaction_text(
        text,
        pair_label="Simvastatin + Omeprazole",
        med_display="Simvastatin 40 mg daily",
    )
    assert "combined with ppis" not in cleaned.lower()
    assert "omeprazole" in cleaned.lower() or "metabol" in cleaned.lower()


def test_warfarin_statin_copy_mentions_inr_not_statin_toxicity():
    finding = {
        "finding_type": "interaction",
        "pair_label": "Warfarin + Atorvastatin",
        "clinical_reason": "May increase bleeding risk.",
        "recommendation": "Monitor INR.",
        "severity": "moderate",
    }
    copy = build_interaction_item_copy(finding, "Warfarin 5 mg daily")
    assert "statin toxicity" not in copy["why_it_matters"].lower()
    assert "inr" in copy["why_it_matters"].lower() or "inr" in copy["recommended_action"].lower()


def test_duplicate_statin_recommendation_is_explicit():
    meds = [
        {
            "status": "found",
            "raw_name": "Atorvastatin 80 mg daily",
            "generic_name": "atorvastatin",
            "related": {"IN": ["atorvastatin"]},
            "related_concepts": ["HMG-CoA Reductase Inhibitors (Statins)"],
        },
        {
            "status": "found",
            "raw_name": "Simvastatin 40 mg daily",
            "generic_name": "simvastatin",
            "related": {"IN": ["simvastatin"]},
            "related_concepts": ["HMG-CoA Reductase Inhibitors (Statins)"],
        },
    ]
    report = evaluate_duplicate_therapy_report(medications=meds)
    assert report["duplicate_therapy_count"] == 1
    dup = report["duplicates"][0]
    assert "Duplicate HMG-CoA reductase inhibitor" in dup["recommendation"]
    assert "rarely indicated" in dup["recommendation"].lower()
