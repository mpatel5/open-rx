"""Tests for clinical polish fixes: interactions, anticoagulation review, regimen evidence."""

from __future__ import annotations

from backend.services.intelligence.families.deprescribing import evaluate_deprescribing_findings
from backend.services.optimization.optimized_regimen import build_recommended_regimen
from backend.services.reports.interaction_copy import build_interaction_item_copy


def test_amlodipine_warfarin_not_major_bleeding_template():
    finding = {
        "pair_label": "Amlodipine + Warfarin",
        "clinical_reason": "Combined effects on hemostasis with warfarin increase bleeding risk.",
        "severity": "high",
    }
    copy = build_interaction_item_copy(finding, "Amlodipine 5 mg")
    assert "Major increase in GI bleeding" not in copy["why_it_matters"]
    assert "INR" in copy["recommended_action"] or "bleeding risk is not expected" in copy["recommended_action"]


def test_warfarin_not_flagged_for_deprescribe_with_af_and_cha2():
    medications = [
        {"status": "found", "generic_name": "warfarin", "raw_name": "Warfarin 5 mg"},
    ]
    patient = {"age": 71, "conditions": ["Atrial fibrillation"]}
    risk_calculators = {"cha2ds2_vasc": {"score": 4}}
    findings, _ = evaluate_deprescribing_findings(
        patient=patient,
        medications=medications,
        risk_calculators=risk_calculators,
    )
    warfarin_findings = [
        item for item in findings
        if "warfarin" in " ".join(item.medications or []).lower()
    ]
    assert not warfarin_findings


def test_regimen_plan_includes_evidence_and_confidence():
    medications = [
        {"status": "found", "generic_name": "metformin", "raw_name": "Metformin"},
        {"status": "found", "generic_name": "glipizide", "raw_name": "Glipizide"},
    ]
    report = build_recommended_regimen(
        medications,
        guideline_report={
            "findings": [{"recommendation": "Add SGLT2 inhibitor", "reason": "ADA/KDIGO CKD"}],
        },
        patient={"conditions": ["Type 2 diabetes mellitus with CKD"]},
    )
    emp = next(row for row in report["regimen_plan"] if row.get("medication") == "Empagliflozin")
    assert emp.get("evidence") == "ADA/KDIGO"
    assert emp.get("confidence") == "High"
