"""Tests for Phase 3 presentation modules."""

from backend.services.optimization.pill_burden import score_pill_burden
from backend.services.optimization.score_simulator import build_score_simulations
from backend.services.reports.deprescribing_detail import build_deprescribing_detail_report
from backend.services.reports.hepatic_cards import build_hepatic_cards, hepatic_card_for_medication
from backend.services.reports.patient_report import build_patient_report, format_patient_report_text
from backend.services.reports.formatter import (
    format_medication_safety_summary,
    format_patient_report_section,
    format_prescriber_report,
)


def test_hepatic_cards_child_pugh_format():
    dose_report = {
        "hepatic": {
            "child_pugh": {"class": "B", "score": 8},
            "adjustments": [{
                "medication": "simvastatin",
                "severity": "high",
                "action": "avoid",
                "child_pugh_class": "B",
                "how_to_adjust": "Avoid in Child-Pugh B",
            }],
        },
    }
    cards = build_hepatic_cards(dose_report, medications=[{
        "status": "found",
        "generic_name": "simvastatin",
        "raw_name": "Simvastatin 40 mg tablet",
    }])
    assert len(cards) == 1
    assert cards[0]["child_pugh_class"] == "B"
    assert cards[0]["current_dose"]
    assert cards[0]["recommended"]
    assert cards[0]["monitor"]


def test_deprescribing_detail_enrichment():
    report = build_deprescribing_detail_report({
        "findings": [{
            "rule_id": "beers_zolpidem_elderly",
            "matched_medications": ["zolpidem"],
            "action": "deprescribe",
            "reason": "Nonbenzodiazepine hypnotics increase falls in older adults.",
            "recommendation": "Taper and discontinue when possible.",
            "severity": "moderate",
            "source": "AGS Beers Criteria",
        }],
    })
    finding = report["findings"][0]
    assert finding["why_inappropriate"]
    assert finding["suggested_taper"]
    assert finding["monitoring"]
    assert finding["expected_benefit"]


def test_pill_burden_four_period_schedule():
    report = score_pill_burden([
        {"status": "found", "raw_name": "Metformin 1000 mg BID", "generic_name": "metformin"},
        {"status": "found", "raw_name": "Zolpidem 5 mg QHS", "generic_name": "zolpidem"},
    ])
    schedule = report["daily_schedule"]
    assert "morning" in schedule
    assert "lunch" in schedule
    assert "dinner" in schedule
    assert "bedtime" in schedule
    assert schedule["bedtime"] >= 1
    assert report["schedule_display"]
    assert "Morning" in report["schedule_display"]


def test_score_simulator_cumulative_scenarios():
    bundle = {
        "interaction_report": {
            "interactions": [
                {"severity": "high", "medication": "warfarin", "drug1": "warfarin", "drug2": "ibuprofen"},
                {"severity": "moderate", "medication": "simvastatin", "drug1": "simvastatin", "drug2": "amlodipine"},
            ],
            "interaction_count": 2,
            "severity": "high",
        },
        "contraindication_report": {
            "contraindications": [
                {"severity": "high", "medication": "simvastatin"},
            ],
            "contraindication_count": 1,
            "overall_severity": "high",
        },
        "duplicate_therapy_report": {
            "duplicates": [{
                "generic1": "atorvastatin",
                "generic2": "simvastatin",
                "drug1": "atorvastatin",
                "drug2": "simvastatin",
            }],
            "duplicate_therapy_count": 1,
        },
        "allergy_report": {"allergy_conflict_count": 0, "allergy_caution_count": 0},
        "dose_adjustment_report": {
            "renal": {"adjustments": [], "adjustment_count": 0},
            "hepatic": {"adjustments": [{"medication": "simvastatin"}], "adjustment_count": 1},
        },
        "deprescribing_report": {
            "findings": [{"matched_medications": ["zolpidem"], "action": "deprescribe"}],
        },
        "combination_report": {},
    }
    medications = [
        {"status": "found", "generic_name": "warfarin"},
        {"status": "found", "generic_name": "ibuprofen"},
        {"status": "found", "generic_name": "simvastatin"},
        {"status": "found", "generic_name": "atorvastatin"},
        {"status": "found", "generic_name": "zolpidem"},
        {"status": "found", "generic_name": "glipizide"},
    ]
    pill = score_pill_burden(medications)
    sims = build_score_simulations(bundle, pill, {}, medications=medications, current_score=33.0)
    assert len(sims) == 4
    scores = [sim["projected_score"] for sim in sims if sim.get("projected_score") is not None]
    assert scores == sorted(scores)
    assert scores[-1] > scores[0]


def test_patient_report_plain_language():
    report = build_patient_report(
        patient={"labs": {"egfr": 34, "potassium": 5.2}},
        executive_summary={
            "optimization_score": 33,
            "top_priorities": [{
                "action": "Remove duplicate statin therapy",
                "medication": "Atorvastatin + Simvastatin",
                "tier": "CRITICAL",
            }],
        },
        cost_optimization_report={
            "estimated_monthly_regimen_cost": 546.5,
            "medication_prices": [{
                "medication": "Metformin 1000 mg tablet",
                "estimated_monthly_cost": 12.5,
            }],
            "opportunities": [{
                "medication": "Atorvastatin + Simvastatin",
                "issue": "Duplicate statin therapy",
            }],
        },
        score_simulations=[{
            "label": "Stop ibuprofen",
            "projected_score": 44,
            "projected_monthly_cost_savings": 35.0,
        }],
    )
    text = format_patient_report_text(report)
    assert "Your Medication Summary" in text
    assert "546.5" in text or "546" in text
    assert "Metformin" in text
    assert "12.5" in text or "12.50" in text
    assert "lower-cost" in text.lower() or "cost" in text.lower()
    assert "Questions to ask your doctor" in text


def test_score_simulator_adjusts_cost_report():
    cost_report = {
        "cost_items": [
            {"generic_name": "ibuprofen", "match_count": 1, "best_match": {"price_with_shipping": 12.0}},
            {"generic_name": "simvastatin", "match_count": 1, "best_match": {"price_with_shipping": 8.0}},
            {"generic_name": "warfarin", "match_count": 1, "best_match": {"price_with_shipping": 15.0}},
        ],
        "total_medications_checked": 3,
        "medications_with_costplus_matches": 3,
    }
    bundle = {
        "interaction_report": {"interactions": [], "interaction_count": 0, "severity": "none"},
        "contraindication_report": {"contraindications": [], "contraindication_count": 0, "overall_severity": "none"},
        "duplicate_therapy_report": {"duplicates": [], "duplicate_therapy_count": 0},
        "allergy_report": {"allergy_conflict_count": 0, "allergy_caution_count": 0},
        "dose_adjustment_report": {"renal": {"adjustments": []}, "hepatic": {"adjustments": []}},
        "deprescribing_report": {"findings": []},
        "combination_report": {},
    }
    medications = [
        {"status": "found", "generic_name": "ibuprofen"},
        {"status": "found", "generic_name": "simvastatin"},
        {"status": "found", "generic_name": "warfarin"},
    ]
    pill = score_pill_burden(medications)
    sim = build_score_simulations(bundle, pill, cost_report, medications=medications, current_score=33.0)[0]
    assert sim.get("current_monthly_cost") == 35.0
    assert sim.get("projected_monthly_cost") == 23.0
    assert sim.get("projected_monthly_cost_savings") == 12.0


def test_monthly_price_prefers_list_price_without_shipping():
    """Displayed $/mo should match Cost Plus product-page list price, not checkout total."""
    from backend.services.reports.cost_optimization import (
        build_medication_price_list,
        monthly_price,
    )

    item = {
        "generic_name": "lisinopril",
        "best_match": {
            "display_name": "Lisinopril",
            "price_without_shipping": 5.56,
            "price_with_shipping": 10.81,
        },
    }
    assert monthly_price(item) == 5.56
    prices = build_medication_price_list({"cost_items": [item]})
    assert prices[0]["estimated_monthly_cost"] == 5.56

    # Fallback when only the shipping-inclusive total is present.
    assert monthly_price({
        "best_match": {"price_with_shipping": 10.81},
    }) == 10.81


def test_medication_price_list_and_formatting():
    from backend.services.reports.cost_optimization import (
        build_cost_optimization_report,
        build_medication_price_list,
        format_medication_prices_lines,
    )

    cost_report = {
        "cost_items": [
            {
                "raw_name": "Metformin 1000 mg tablet",
                "generic_name": "metformin",
                "best_match": {"display_name": "Metformin", "price_with_shipping": 12.5},
                "match_count": 1,
            },
            {
                "raw_name": "Lisinopril 10 mg tablet",
                "generic_name": "lisinopril",
                "best_match": {"display_name": "Lisinopril", "price_with_shipping": 7.0},
                "match_count": 1,
            },
        ],
    }
    prices = build_medication_price_list(cost_report)
    assert len(prices) == 2
    assert prices[0]["estimated_monthly_cost"] == 12.5

    report = build_cost_optimization_report(cost_report=cost_report, medications=[])
    assert report["estimated_monthly_regimen_cost"] == 19.5
    assert len(report["medication_prices"]) == 2
    assert "before shipping" in report["coverage_note"]

    lines = format_medication_prices_lines(report["medication_prices"])
    assert any("Metformin" in line for line in lines)
    assert any("$12.5" in line or "$12.50" in line for line in lines)

    unpriced = build_medication_price_list({
        "cost_items": [
            {
                "raw_name": "BrandX Specialty",
                "generic_name": "brandx",
                "best_match": None,
                "match_count": 0,
            },
            {
                "raw_name": "Metformin 1000 mg tablet",
                "generic_name": "metformin",
                "best_match": {"display_name": "Metformin", "price_with_shipping": 12.5},
                "match_count": 1,
            },
        ],
    })
    assert len(unpriced) == 2
    assert unpriced[0]["has_price"] is True
    assert unpriced[1]["has_price"] is False
    assert unpriced[1]["estimated_monthly_cost"] is None
    unavailable_lines = format_medication_prices_lines(unpriced, patient_facing=True)
    assert any("price not available" in line for line in unavailable_lines)


def test_report_has_separate_prescriber_and_patient_sections():
    pipeline = {
        "patient_report": build_patient_report(
            executive_summary={"optimization_score": 70},
            cost_optimization_report={"estimated_monthly_regimen_cost": 100},
        ),
        "executive_summary": {
            "optimization_score": 70,
            "optimization_score_display": "70 / 100",
            "optimization_score_title": "Medication Optimization Score",
        },
        "medication_optimization_plan": {"medications": []},
        "findings_catalog": {},
    }
    full = format_medication_safety_summary(pipeline)
    assert "PRESCRIBER REPORT" in full
    assert "PATIENT REPORT" in full
    assert full.index("PRESCRIBER REPORT") < full.index("PATIENT REPORT")

    prescriber = format_prescriber_report(pipeline)
    patient = format_patient_report_section(pipeline)
    assert "PRESCRIBER REPORT" in prescriber
    assert "PATIENT REPORT" not in prescriber
    assert "PATIENT REPORT" in patient
    assert "PRESCRIBER REPORT" not in patient
