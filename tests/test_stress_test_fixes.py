"""Focused tests for PDF/TXT parity, duplicate class therapy, and contra counts."""

from unittest.mock import patch

from backend.services.optimization.guideline_optimizer import _safety_score
from backend.services.reports.executive_summary import build_executive_summary
from backend.services.reports.finding_catalog import slim_interaction_report
from backend.services.reports.safety_issues import (
    _headline_for_finding,
    _renal_adjustment_headline,
    build_medication_safety_report,
)
from backend.services.intelligence.families.duplicate_therapy import evaluate_duplicate_therapy_report
from backend.services.clinical.interaction_detection import (
    _get_ingredients,
    _split_ingredient_tokens,
    detect_interactions,
)


WARFARIN_LABEL = {
    "drug_interactions": (
        "Concomitant use of aspirin increases the risk of bleeding in patients "
        "receiving warfarin. Simvastatin may increase the anticoagulant effect "
        "of warfarin. Amlodipine may increase exposure to warfarin."
    ),
    "warnings": "Monitor INR when warfarin is combined with other drugs.",
}

ASPIRIN_LABEL = {
    "drug_interactions": (
        "Concomitant use of warfarin increases bleeding risk. "
        "Ibuprofen may increase the risk of bleeding when combined with aspirin."
    ),
}


def _med(raw_name: str, *, generic_name: str | None = None, related_concepts: list[str] | None = None) -> dict:
    med = {
        "status": "found",
        "raw_name": raw_name,
        "generic_name": generic_name,
        "related": {},
    }
    if related_concepts:
        med["related_concepts"] = related_concepts
    return med


def test_split_ingredient_tokens_strip_dose_from_sig():
    assert _split_ingredient_tokens("Warfarin 5 mg daily") == {"warfarin"}
    assert _split_ingredient_tokens("Aspirin 81 mg daily") == {"aspirin"}


def test_get_ingredients_uses_clean_tokens_without_rxnorm_in():
    med = _med("Warfarin 5 mg daily")
    assert _get_ingredients(med) == {"warfarin"}


@patch("backend.services.clinical.interaction_detection.get_openfda_label_sections")
def test_interactions_match_with_full_sig_raw_names(mock_labels):
    def _labels(ingredient: str) -> dict:
        if ingredient == "warfarin":
            return WARFARIN_LABEL
        if ingredient == "aspirin":
            return ASPIRIN_LABEL
        return {}

    mock_labels.side_effect = _labels

    meds = [
        _med("Warfarin 5 mg daily"),
        _med("Aspirin 81 mg daily"),
    ]
    result = detect_interactions(meds)

    assert result["interaction_count"] >= 1
    pair = result["interactions"][0]
    assert pair.get("drug1")
    assert pair.get("drug2")
    ingredients = {token.lower() for token in pair.get("ingredients") or []}
    assert ingredients == {"aspirin", "warfarin"}


def test_duplicate_statin_therapy_detection():
    meds = [
        _med(
            "Atorvastatin 80 mg daily",
            generic_name="atorvastatin",
            related_concepts=["Hydroxymethylglutaryl-CoA Reductase Inhibitors"],
        ),
        _med(
            "Simvastatin 40 mg daily",
            generic_name="simvastatin",
            related_concepts=["Hydroxymethylglutaryl-CoA Reductase Inhibitors"],
        ),
    ]

    result = evaluate_duplicate_therapy_report(medications=meds)

    assert result["duplicate_therapy_count"] == 1
    duplicate = result["duplicates"][0]
    assert duplicate["reason"] == "same_therapeutic_class"
    assert duplicate["shared_therapeutic_classes"] == ["statin"]


def test_renal_adjustments_use_renal_headline_not_contraindicated():
    assert _renal_adjustment_headline(
        {"action": "reduce_dose", "severity": "moderate"}, "renal_impairment",
    ) == "Renal dose adjustment"
    assert _renal_adjustment_headline(
        {"action": "reduce_dose", "severity": "high"}, "renal_impairment", egfr=34,
    ) == "Renal dose adjustment"
    assert _renal_adjustment_headline(
        {"action": "reduce_dose", "severity": "high"}, "renal_impairment", egfr=28,
    ) == "Contraindicated"
    assert _headline_for_finding("contraindication", "high") == "Contraindicated"


def test_contraindication_count_aligns_with_clinical_findings():
    renal_adjustments = [
        {
            "medication": "simvastatin",
            "matched_ingredient": "simvastatin",
            "action": "reduce_dose",
            "severity": "high",
            "recommendation": "Reduce dose for renal impairment.",
            "source": "FDA renal dosing",
        },
        {
            "medication": "metformin",
            "matched_ingredient": "metformin",
            "action": "reduce_dose",
            "severity": "high",
            "recommendation": "Limit dose for eGFR 30-45.",
            "source": "FDA renal dosing",
        },
    ]
    contraindication_report = {
        "contraindication_count": 1,
        "overall_severity": "high",
        "contraindications": [{
            "medication": "atorvastatin",
            "matched_condition": "hepatic_impairment",
            "severity": "high",
            "recommendation": "Avoid in significant hepatic impairment.",
            "raw_name": "Atorvastatin 80 mg daily",
            "evidence": [{"source": "FDA label", "type": "contraindication"}],
        }],
    }
    dose_adjustment_report = {
        "renal": {
            "renal_function": {"egfr": 34},
            "adjustments": renal_adjustments,
        },
    }

    med_report = build_medication_safety_report(
        contraindication_report,
        dose_adjustment_report,
        interaction_report={"interactions": []},
    )
    contra_headlines = [
        finding["headline"]
        for med in med_report["medications"]
        for finding in med["findings"]
    ]
    assert contra_headlines.count("Contraindicated") == 1
    assert contra_headlines.count("Renal dose adjustment") == 2

    safety = _safety_score({
        "contraindication_report": contraindication_report,
        "dose_adjustment_report": dose_adjustment_report,
        "interaction_report": {"interaction_count": 0, "severity": "none"},
        "allergy_report": {},
        "duplicate_therapy_report": {"duplicate_therapy_count": 0},
    })
    assert safety["contraindication_count"] == 1
    assert safety.get("score_breakdown")

    executive = build_executive_summary(
        optimization_report={
            "overall_score": 70,
            "medication_safety": {"risk_level": "MODERATE RISK"},
            "safety_details": safety,
        },
        contraindication_report=contraindication_report,
        dose_adjustment_report=dose_adjustment_report,
    )
    assert executive["issue_counts"]["contraindications"] == 1


def test_slim_interaction_report_preserves_drug_pair_names():
    report = {
        "interaction_count": 1,
        "interactions": [{
            "finding_ref": "INTERACTION_WARFARIN_ASPIRIN",
            "unified_finding_ref": "INTERACTION_WARFARIN_ASPIRIN",
            "drug1": "Warfarin 5 mg daily",
            "drug2": "Aspirin 81 mg daily",
            "pair_label": "Anticoagulant + Aspirin",
        }],
    }
    catalog = {"INTERACTION_WARFARIN_ASPIRIN": {"finding_id": "INTERACTION_WARFARIN_ASPIRIN"}}

    slim = slim_interaction_report(report, catalog)["interactions"][0]

    assert slim["drug1"] == "Warfarin 5 mg daily"
    assert slim["drug2"] == "Aspirin 81 mg daily"
    assert slim["pair_label"] == "Anticoagulant + Aspirin"


def test_priority_list_personalizes_generic_statin_anticoagulant_labels():
    from backend.services.reports.executive_summary import format_immediate_action

    finding = {
        "finding_type": "interaction",
        "pair_label": "Statin + Anticoagulant",
        "headline": "Statin + Anticoagulant",
    }
    simvastatin = format_immediate_action("Simvastatin 40 mg daily", finding)
    atorvastatin = format_immediate_action("Atorvastatin 80 mg daily", finding)

    assert simvastatin == "Review Simvastatin + Anticoagulant interaction"
    assert atorvastatin == "Review Atorvastatin + Anticoagulant interaction"
    assert simvastatin != atorvastatin
