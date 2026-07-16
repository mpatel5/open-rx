"""Frontend summary actions include high-value guideline findings."""

from backend.api import extract_actions, build_frontend_summary
from backend.services.reports.executive_summary import format_immediate_action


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
