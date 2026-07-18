"""Curated therapeutic alternatives on safety findings."""

from backend.services.optimization.therapeutic_alternatives import suggest_therapeutic_alternatives
from backend.services.reports.safety_issues import build_medication_safety_report


def test_pregnancy_ace_inhibitor_suggests_labetalol():
    report = build_medication_safety_report(
        {
            "contraindications": [{
                "medication": "lisinopril",
                "raw_name": "Lisinopril 10 mg tablet",
                "matched_condition": "pregnancy",
                "trigger_display": "Pregnancy",
                "severity": "high",
                "recommendation": "Contraindicated during pregnancy.",
                "evidence": [{"source": "Curated safety rule", "type": "curated_rule"}],
            }],
        },
        {"renal": {"adjustments": []}},
        medications=[{
            "status": "found",
            "generic_name": "lisinopril",
            "raw_name": "Lisinopril 10 mg tablet",
            "related": {"IN": ["lisinopril"]},
            "related_concepts": ["ACE Inhibitor"],
        }],
        patient={"pregnant": True, "age": 32, "sex": "female"},
    )
    finding = report["medications"][0]["findings"][0]
    alts = finding["therapeutic_alternatives"]
    assert any("labetalol" in alt["suggestion"].lower() for alt in alts)
    assert any("Lisinopril 10 mg tablet" in alt["suggestion"] for alt in alts)


def test_metformin_severe_renal_suggests_insulin():
    report = build_medication_safety_report(
        {
            "contraindications": [{
                "medication": "metformin",
                "raw_name": "Metformin 1000 mg tablet",
                "matched_condition": "severe_renal_impairment",
                "severity": "high",
                "recommendation": "Discontinue metformin.",
                "evidence": [{"source": "Curated rule", "type": "curated_rule"}],
            }],
        },
        {
            "renal": {
                "renal_function": {"egfr": 28},
                "adjustments": [{
                    "medication": "metformin",
                    "action": "contraindicated",
                    "severity": "high",
                }],
            },
        },
        medications=[{
            "status": "found",
            "generic_name": "metformin",
            "raw_name": "Metformin 1000 mg tablet",
            "related": {"IN": ["metformin"]},
        }],
        patient={"labs": {"egfr": 28}},
    )
    finding = report["medications"][0]["findings"][0]
    alts = finding["therapeutic_alternatives"]
    assert any("insulin" in alt["suggestion"].lower() for alt in alts)
    assert any("eGFR 28" in alt["suggestion"] or "28" in alt["suggestion"] for alt in alts)


def test_tmp_smx_sulfa_allergy_suggests_nitrofurantoin():
    report = build_medication_safety_report(
        {"contraindications": []},
        {"renal": {"adjustments": []}},
        {
            "conflicts": [{
                "medication": "sulfamethoxazole",
                "raw_name": "Bactrim DS",
                "allergy": "Sulfonamide (rash)",
                "severity": "high",
                "recommendation": "Review TMP-SMX use.",
                "source": "FDA DailyMed SPL",
                "match_type": "dailymed_label",
            }],
            "cautions": [],
        },
        medications=[{
            "status": "found",
            "generic_name": "sulfamethoxazole",
            "raw_name": "Bactrim DS",
            "related": {"IN": ["sulfamethoxazole", "trimethoprim"]},
            "related_concepts": ["Sulfonamide Antibacterial"],
        }],
    )
    finding = report["medications"][0]["findings"][0]
    alts = finding["therapeutic_alternatives"]
    assert any("nitrofurantoin" in alt["suggestion"].lower() for alt in alts)
    assert any(alt.get("caution") for alt in alts)


def test_alternatives_not_suggested_without_matching_context():
    alts = suggest_therapeutic_alternatives(
        {"finding_type": "pregnancy", "clinical_reason": "Pregnancy"},
        medication="lisinopril",
        display_name="Lisinopril",
        drug_classes=["ACE Inhibitor"],
        patient={"pregnant": False},
    )
    assert alts == []


def test_optimizer_af_triple_antithrombotic_suggests_deescalation():
    from backend.services.optimization.therapeutic_alternatives import (
        attach_therapeutic_alternatives_to_guideline_finding,
    )

    finding = {
        "rule_id": "af_triple_antithrombotic",
        "rule_type": "guideline_optimization",
        "route_id": "atrial_fibrillation",
        "reason": "Anticoagulant plus two antiplatelet agents increases bleeding risk.",
        "matched_medications": ["Warfarin 5 mg", "Clopidogrel 75 mg", "Aspirin 81 mg"],
    }
    attach_therapeutic_alternatives_to_guideline_finding(
        finding,
        medications=_demo_meds(),
        patient={"age": 76, "labs": {"egfr": 42}},
    )
    assert finding.get("therapeutic_alternatives")
    assert any(
        "monotherapy" in (alt.get("alternative") or "").lower()
        or "anticoagulation alone" in (alt.get("suggestion") or "").lower()
        for alt in finding["therapeutic_alternatives"]
    )


def _demo_meds():
    return [{
        "status": "found",
        "generic_name": "ibuprofen",
        "raw_name": "Ibuprofen 400 mg",
        "related": {"IN": ["ibuprofen"]},
        "related_concepts": ["Nonsteroidal Anti-inflammatory Drug"],
    }]
