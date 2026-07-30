"""Frontend summary actions include high-value guideline findings."""

from backend.api import extract_actions, build_frontend_summary
from backend.services.evidence.condition_router import resolve_active_routes
from backend.services.optimization.guideline_optimizer_rules import evaluate_guideline_optimizer_rules
from backend.services.reports.executive_summary import format_immediate_action
from backend.services.reports.optimization_safety import catalog_entries_from_guideline_report
from backend.services.reports.public_view import public_guideline_report


def test_format_immediate_action_uses_hyperkalemia_headline():
    text = format_immediate_action(
        "lisinopril, spironolactone",
        {
            "finding_type": "guideline_optimization",
            "headline": "Hyperkalemia triple threat",
            "rule_id": "hyperkalemia_raas_triple",
            "matched_medications": ["lisinopril", "spironolactone"],
            "guideline": "FDA labeling / ACC-AHA potassium monitoring",
        },
    )
    assert "Hyperkalemia triple threat" in text
    assert "lisinopril" in text.lower()


def test_format_immediate_action_skips_generic_guideline_headline():
    text = format_immediate_action(
        "Regimen",
        {
            "finding_type": "guideline_optimization",
            "headline": "Guideline optimization",
            "rule_id": "hyperkalemia_raas_triple",
            "matched_medications": ["lisinopril", "spironolactone"],
        },
    )
    assert "Hyperkalemia" in text or "hyperkalemia" in text
    assert text != "Guideline optimization: Regimen"


def test_extract_actions_merges_guideline_findings():
    registry = {
        "recommendations": [{
            "id": "REC-001",
            "priority": "High",
            "urgency": "Urgent",
            "medication": "Ibuprofen",
            "title": "Replace Ibuprofen",
            "action": {"display": "Replace Ibuprofen", "verb": "replace"},
            "reason": "Bleeding risk with warfarin",
        }],
    }
    guideline_report = {
        "findings": [
            {
                "rule_id": "hyperkalemia_raas_triple",
                "severity": "high",
                "headline": "Hyperkalemia triple threat",
                "rule_type": "guideline_optimization",
                "matched_medications": ["lisinopril", "spironolactone"],
                "reason": "Serum potassium 5.2 mmol/L with ACE and MRA.",
                "recommendation": "Hold or reduce spironolactone.",
                "guideline": "FDA labeling / ACC-AHA potassium monitoring",
            },
            {
                "rule_id": "copd_bronchodilator_monotherapy_gap",
                "severity": "moderate",
                "headline": "COPD LABA/LAMA gap",
                "rule_type": "guideline_optimization",
                "matched_medications": ["tiotropium"],
                "reason": "LAMA monotherapy without LABA.",
                "recommendation": "Escalate to LABA/LAMA.",
                "guideline": "GOLD COPD",
            },
            {
                "rule_id": "low_noise",
                "severity": "low",
                "headline": "Should not appear",
                "rule_type": "guideline_gap",
            },
        ],
    }

    actions = extract_actions(registry, guideline_report=guideline_report)
    ids = {item["id"] for item in actions}
    assert "REC-001" in ids
    assert "GUIDELINE-hyperkalemia_raas_triple" in ids
    assert "GUIDELINE-copd_bronchodilator_monotherapy_gap" in ids
    assert "GUIDELINE-low_noise" not in ids

    hyper = next(item for item in actions if item["id"] == "GUIDELINE-hyperkalemia_raas_triple")
    assert hyper["priority"] == "High"
    assert "Hyperkalemia" in hyper["action"]


def test_build_frontend_summary_includes_guideline_actions():
    result = {
        "patient": {"name": "Robert Chen", "age": 71, "labs": {"potassium": 5.2}},
        "medications": [{"generic_name": "lisinopril", "status": "found"}],
        "executive_summary": {},
        "recommendation_registry": {"recommendations": []},
        "clinical_payload": {},
        "guideline_report": {
            "findings": [{
                "rule_id": "af_anticoagulant_antiplatelet_nsaid_triple",
                "severity": "high",
                "headline": "Triple antithrombotic bleeding risk",
                "rule_type": "guideline_optimization",
                "matched_medications": ["warfarin", "aspirin", "ibuprofen"],
                "reason": "Stacked bleeding risk.",
                "guideline": "ACC/AHA 2023 Atrial Fibrillation",
            }],
        },
    }
    summary = build_frontend_summary(result)
    assert any(
        item.get("rule_id") == "af_anticoagulant_antiplatelet_nsaid_triple"
        for item in summary["actions"]
    )


def test_robert_chen_style_findings_reach_frontend_actions():
    """Robert Chen regimen: hyperkalemia + AF triple + COPD LABA/LAMA gap → FindingCards."""
    conditions = [
        "Type 2 diabetes mellitus with CKD",
        "Atrial fibrillation",
        "Hypertension",
        "Chronic obstructive pulmonary disease (COPD)",
    ]
    patient = {
        "age": 71,
        "sex": "male",
        "conditions": conditions,
        "labs": {"potassium": 5.2, "egfr": 34},
    }
    route_ids = {route["route_id"] for route in resolve_active_routes(conditions, patient)}
    meds = [
        {"status": "found", "generic_name": "warfarin", "related": {"IN": ["warfarin"]},
         "related_concepts": ["Vitamin K Antagonists"]},
        {"status": "found", "generic_name": "aspirin", "related": {"IN": ["aspirin"]},
         "related_concepts": ["Platelet Aggregation Inhibitors"]},
        {"status": "found", "generic_name": "ibuprofen", "related": {"IN": ["ibuprofen"]},
         "related_concepts": ["Nonsteroidal Anti-inflammatory Agents"]},
        {"status": "found", "generic_name": "lisinopril", "related": {"IN": ["lisinopril"]},
         "related_concepts": ["Angiotensin-Converting Enzyme Inhibitors"]},
        {"status": "found", "generic_name": "spironolactone", "related": {"IN": ["spironolactone"]},
         "related_concepts": ["Aldosterone Antagonists"]},
        {"status": "found", "generic_name": "tiotropium", "related": {"IN": ["tiotropium"]},
         "related_concepts": ["Antimuscarinics"]},
        {"status": "found", "generic_name": "allopurinol", "related": {"IN": ["allopurinol"]}},
    ]
    raw_findings = evaluate_guideline_optimizer_rules(
        meds, patient, conditions=conditions, active_route_ids=route_ids,
    )
    raw_report = {"findings": raw_findings, "guideline_finding_count": len(raw_findings)}
    public = public_guideline_report(raw_report)
    catalog = catalog_entries_from_guideline_report(raw_report)

    target = {
        "hyperkalemia_raas_triple",
        "af_anticoagulant_antiplatelet_nsaid_triple",
        "copd_bronchodilator_monotherapy_gap",
    }
    by_id = {item["rule_id"]: item for item in public["findings"]}
    assert target <= set(by_id)
    assert by_id["hyperkalemia_raas_triple"]["headline"] == "Hyperkalemia triple threat"
    assert by_id["af_anticoagulant_antiplatelet_nsaid_triple"]["headline"] == (
        "Triple antithrombotic bleeding risk"
    )
    assert by_id["copd_bronchodilator_monotherapy_gap"]["headline"] == "COPD LABA/LAMA gap"
    assert by_id["copd_bronchodilator_monotherapy_gap"]["matched_medications"] == ["tiotropium"]
    assert "allopurinol" not in by_id["copd_bronchodilator_monotherapy_gap"]["matched_medications"]

    actions = extract_actions(
        {"recommendations": []},
        guideline_report=public,
        findings_catalog=catalog,
    )
    action_by_rule = {item.get("rule_id"): item for item in actions if item.get("rule_id")}
    assert target <= set(action_by_rule)
    assert "Hyperkalemia" in action_by_rule["hyperkalemia_raas_triple"]["action"]
    assert "Triple antithrombotic" in action_by_rule["af_anticoagulant_antiplatelet_nsaid_triple"]["action"]
    assert "COPD" in action_by_rule["copd_bronchodilator_monotherapy_gap"]["action"]
    assert "tiotropium" in action_by_rule["copd_bronchodilator_monotherapy_gap"]["medication"].lower()
    assert "allopurinol" not in (
        action_by_rule["copd_bronchodilator_monotherapy_gap"]["medication"] or ""
    ).lower()


def test_build_frontend_summary_includes_cost_estimates():
    summary = build_frontend_summary(
        {
            "patient": {"age": 40, "sex": "female", "labs": {}},
            "medications": [{"generic_name": "metformin", "raw_name": "metformin", "status": "found"}],
            "executive_summary": {},
            "recommendation_registry": {"recommendations": [], "medication_dispositions": []},
            "clinical_payload": {},
            "cost_optimization_report": {
                "estimated_monthly_regimen_cost": 12.5,
                "medication_prices": [
                    {"medication": "metformin", "estimated_monthly_cost": 12.5},
                ],
                "coverage_note": "Cash proxy pricing.",
                "opportunities": [],
            },
            "patient_report": {
                "cost_note": "Estimated cash-price medicine cost: about $12.5/month.",
                "key_messages": [],
                "questions_for_your_doctor": [],
            },
        }
    )
    assert summary["cost"]["estimated_monthly_regimen_cost"] == 12.5
    assert summary["cost"]["medication_prices"][0]["medication"] == "metformin"
    assert summary["cost"]["medication_prices"][0]["has_price"] is True
    assert summary["cost"]["source"] == "Cost Plus Drugs"
    assert summary["cost"]["medication_prices"][0]["price_source"] == "Cost Plus Drugs"
    assert "12.5" in (summary["patient_messages"]["cost_note"] or "")

    missing_price = build_frontend_summary(
        {
            "patient": {"age": 50, "sex": "male", "labs": {}},
            "medications": [
                {"generic_name": "metformin", "raw_name": "metformin", "status": "found"},
                {"generic_name": None, "raw_name": "unknown-otc-gel", "status": "not_found"},
            ],
            "executive_summary": {},
            "recommendation_registry": {"recommendations": [], "medication_dispositions": []},
            "clinical_payload": {},
            "cost_optimization_report": {
                "estimated_monthly_regimen_cost": 12.5,
                "medication_prices": [
                    {"medication": "metformin", "estimated_monthly_cost": 12.5, "has_price": True},
                ],
                "opportunities": [],
            },
            "patient_report": {"cost_note": None, "key_messages": [], "questions_for_your_doctor": []},
        }
    )
    meds = {item["medication"]: item for item in missing_price["cost"]["medication_prices"]}
    assert meds["metformin"]["has_price"] is True
    assert meds["unknown-otc-gel"]["has_price"] is False
    assert meds["unknown-otc-gel"]["estimated_monthly_cost"] is None

    catalog = {
        "PREGNANCY_METHOTREXATE": {
            "finding_id": "PREGNANCY_METHOTREXATE",
            "category": "pregnancy",
            "severity": "high",
            "headline": "Pregnancy safety review",
            "medication": "methotrexate",
            "recommendation": (
                "Methotrexate is contraindicated in pregnancy (abortifacient/teratogen). "
                "Discontinue before conception when possible."
            ),
            "match_type": "pregnancy_dose_rule",
            "rule_id": "pregnancy_methotrexate",
        }
    }
    actions = extract_actions({"recommendations": []}, findings_catalog=catalog)
    assert len(actions) == 1
    assert actions[0]["medication"] == "methotrexate"
    assert "contraindicated in pregnancy" in (actions[0]["reason"] or "").lower()
    assert actions[0]["priority"] == "High"

    moderate = {
        "PREGNANCY_MTX_RAG": {
            "finding_id": "PREGNANCY_MTX_RAG",
            "category": "pregnancy",
            "severity": "moderate",
            "headline": "Pregnancy safety (MotherToBaby)",
            "medication": "methotrexate",
            "recommendation": "Methotrexate is not recommended in pregnancy.",
            "match_type": "guideline_rag",
            "source": "MotherToBaby",
            "reference_url": "https://mothertobaby.org/fact-sheets/methotrexate-pregnancy/",
            "evidence": [{
                "source": "MotherToBaby",
                "reference_url": "https://mothertobaby.org/fact-sheets/methotrexate-pregnancy/",
            }],
        }
    }
    moderate_actions = extract_actions({"recommendations": []}, findings_catalog=moderate)
    assert len(moderate_actions) == 1
    assert moderate_actions[0]["reference_url"].endswith("methotrexate-pregnancy/")
    assert moderate_actions[0]["source_label"] == "MotherToBaby"
