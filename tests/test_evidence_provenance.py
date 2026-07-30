"""Tests for evidence provenance formatting and recommendation confidence."""

from backend.services.reports.clinical_text import summarize_supporting_excerpt
from backend.services.reports.evidence_provenance import (
    build_confidence_patient_context,
    classify_evidence_item,
    confidence_label_from_percent,
    compute_evidence_certainty,
    compute_recommendation_confidence,
    format_evidence_provenance,
    format_recommendation_confidence_lines,
    format_single_evidence,
    infer_recommendation_certainty_tier,
)
from backend.services.reports.medication_plan import _dedupe_plan_items


def test_confidence_label_mapping():
    assert confidence_label_from_percent(96) == "Very High"
    assert confidence_label_from_percent(62) == "Low"


def test_confidence_label_bands():
    assert confidence_label_from_percent(96) == "Very High"
    assert confidence_label_from_percent(95) == "Very High"
    assert confidence_label_from_percent(94) == "High"
    assert confidence_label_from_percent(85) == "High"
    assert confidence_label_from_percent(83) == "High"
    assert confidence_label_from_percent(80) == "High"
    assert confidence_label_from_percent(79) == "Moderate"
    assert confidence_label_from_percent(84) == "High"
    assert confidence_label_from_percent(70) == "Moderate"
    assert confidence_label_from_percent(69) == "Low"
    assert confidence_label_from_percent(50) == "Low"
    assert confidence_label_from_percent(49) == "Very Low"


def test_monitoring_interaction_not_definitive_floor():
    ctx = build_confidence_patient_context(
        {"labs": {"inr": 2.8}, "conditions": ["Atrial fibrillation"]},
        finding_type="interaction",
        severity_group="Moderate",
        pair_drugs=("amlodipine", "warfarin"),
        active_generics={"amlodipine", "warfarin"},
    )
    result = compute_recommendation_confidence([
        {"source": "FDA DailyMed", "source_type": "label"},
    ], patient_context=ctx)
    assert result["percent"] < 90
    assert result.get("clinical_urgency") == "Routine"
    assert ctx["clinical_impact"] == "monitoring"


def test_simvastatin_warfarin_not_96_percent():
    ctx = build_confidence_patient_context(
        {"labs": {"inr": 2.8}},
        finding_type="interaction",
        pair_drugs=("simvastatin", "warfarin"),
        active_generics={"simvastatin", "warfarin"},
    )
    result = compute_recommendation_confidence([
        {"source": "FDA DailyMed", "source_type": "label"},
    ], patient_context=ctx)
    assert result["percent"] < 90
    assert result.get("clinical_urgency") == "Routine"


def test_bleeding_interaction_high_confidence():
    patient = {
        "labs": {"egfr": 34, "inr": 2.8, "potassium": 5.2},
        "conditions": ["CKD", "Atrial fibrillation"],
        "age": 71,
    }
    ctx = build_confidence_patient_context(
        patient,
        finding_type="interaction",
        severity="high",
        severity_group="Critical",
        pair_drugs=("warfarin", "ibuprofen"),
        recommendation="Avoid ibuprofen; prefer acetaminophen",
        active_generics={"warfarin", "ibuprofen", "aspirin"},
    )
    result = compute_recommendation_confidence([
        {"source": "FDA DailyMed", "source_type": "label"},
    ], patient_context=ctx)
    assert result["percent"] >= 96
    assert "FDA labeling" in result["rationale"]
    assert infer_recommendation_certainty_tier(
        finding_type="interaction",
        pair_drugs=("warfarin", "ibuprofen"),
        patient=patient,
    ) == "critical_interaction"


    assert result.get("clinical_urgency") == "Immediate"


def test_raas_hyperkalemia_high_confidence():
    patient = {
        "labs": {"potassium": 5.2, "egfr": 34},
        "conditions": ["CKD"],
    }
    ctx = build_confidence_patient_context(
        patient,
        finding_type="interaction",
        severity_group="Critical",
        pair_drugs=("lisinopril", "spironolactone"),
        recommendation="Hold spironolactone until potassium normalized",
        active_generics={"lisinopril", "spironolactone"},
    )
    result = compute_recommendation_confidence([
        {"source": "FDA DailyMed", "source_type": "label"},
    ], patient_context=ctx)
    assert result["percent"] >= 96
    assert result.get("clinical_urgency") == "Immediate"


def test_duplicate_statin_moderate_high_confidence():
    ctx = build_confidence_patient_context(
        None,
        finding_type="duplicate_therapy",
        severity_group="Critical",
        pair_drugs=("atorvastatin", "simvastatin"),
        active_generics={"atorvastatin", "simvastatin"},
    )
    result = compute_recommendation_confidence([
        {
            "source": "Derived clinical logic",
            "type": "duplicate_therapy",
            "match_type": "duplicate_therapy",
        },
    ], patient_context=ctx)
    # Duplicate therapy is RxNorm/pattern-derived (not a licensed monograph).
    assert 55 <= result["percent"] <= 80
    assert result.get("clinical_urgency") == "Soon"


def test_allergy_crosswalk_lower_confidence():
    ctx = build_confidence_patient_context(
        {"allergies": ["sulfa"]},
        finding_type="allergy_caution",
        recommendation="Use caution with sulfonamide cross-reactivity",
    )
    result = compute_recommendation_confidence([
        {"source": "Allergy safety crosswalk", "source_type": "curated", "catalog_id": "allergy_sulfonamide"},
    ], patient_context=ctx)
    assert 40 <= result["percent"] <= 55


def test_confidence_display_uses_natural_rationale():
    lines = format_recommendation_confidence_lines([
        {"source": "FDA DailyMed", "source_type": "label"},
    ], patient_context=build_confidence_patient_context(
        {"labs": {"egfr": 34}},
        finding_type="interaction",
        severity_group="Critical",
        pair_drugs=("warfarin", "ibuprofen"),
        active_generics={"warfarin", "ibuprofen"},
    ))
    blob = "\n".join(lines)
    assert "Confidence based on:" in blob
    assert "✓ FDA labeling" in blob
    assert "+20" not in blob


def test_evidence_certainty_vs_recommendation_confidence():
    weak = compute_evidence_certainty([
        {"source": "PubMed", "source_type": "retrieved"},
    ])
    assert weak == "Moderate certainty"

    strong = compute_evidence_certainty([
        {"source": "FDA DailyMed", "source_type": "label"},
        {"source": "ACC/AHA guideline", "source_type": "guideline"},
    ])
    assert strong == "High certainty"


def test_fda_plus_implementation_not_double_counted():
    lines = format_evidence_provenance([
        {"source": "FDA DailyMed", "source_type": "label", "evidence_excerpt": "Do not exceed 20 mg daily."},
        {"source": "OpenRx clinical rule", "source_type": "curated", "type": "curated_rule",
         "citation": "Do not exceed 20 mg daily.", "reference_url": "https://dailymed.nlm.nih.gov/"},
    ], include_confidence=True)
    blob = "\n".join(lines)
    assert "Implementation: OpenRx structured clinical rule" in blob
    assert blob.count("Recommendation Confidence") == 1
    assert "Evidence agreement:" in blob


def test_confidence_not_in_evidence_body_by_default():
    lines = format_evidence_provenance([
        {"source": "FDA DailyMed", "source_type": "label"},
    ], include_confidence=False)
    assert "Recommendation Confidence" not in "\n".join(lines)
    confidence = format_recommendation_confidence_lines([
        {"source": "FDA DailyMed", "source_type": "label"},
    ])
    assert confidence[0] == "Recommendation Confidence"


def test_supporting_evidence_summarizes_spl_noise():
    summary = summarize_supporting_excerpt(
        "7 drug interactions do not exceed doses greater than 20 mg daily of simvastatin."
    )
    assert "7 drug" not in summary.lower()
    assert "Do not exceed" in summary


def test_plan_items_dedupe_duplicate_statin_problem():
    items = [
        {"problem": "Duplicate HMG-CoA reductase inhibitor therapy", "finding_type": "duplicate_therapy"},
        {"problem": "Duplicate HMG-CoA reductase inhibitor therapy", "finding_type": "interaction"},
    ]
    deduped = _dedupe_plan_items(items)
    assert len(deduped) == 1


def test_internal_heuristic_hidden():
    assert format_single_evidence({"source": "Internal heuristic", "source_type": "curated"}) == []
