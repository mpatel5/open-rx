"""Tests for governed recommendation rendering (Phase 3.4)."""

from backend.services.recommendations.render import (
    enrich_action_with_governed,
    governed_alternatives_for_rule,
)


def _governed_report():
    return {
        "governed": {
            "provider": [{
                "id": "rec_test",
                "supportingFindings": ["AF_TRIPLE_ANTITHROMBOTIC"],
                "providerSummary": "Consider anticoagulation monotherapy.",
                "legacyAlternative": {
                    "alternative": "Anticoagulation monotherapy",
                    "suggestion": "Consider anticoagulation monotherapy.",
                    "rule_id": "af_triple_antithrombotic",
                },
                "governance": {
                    "confidence": "high",
                    "estimatedBenefit": "Lower bleeding risk",
                    "estimatedRisk": "Residual stroke risk if anticoagulation stopped",
                },
            }],
        },
    }


def test_governed_alternatives_for_rule():
    alts = governed_alternatives_for_rule(
        _governed_report(),
        "af_triple_antithrombotic",
    )
    assert len(alts) == 1
    assert "monotherapy" in (alts[0].get("alternative") or "").lower()


def test_enrich_action_with_governed_fills_governance_fields():
    action = {
        "rule_id": "af_triple_antithrombotic",
        "alternatives": [],
        "expected_benefit": None,
        "confidence": None,
    }
    enriched = enrich_action_with_governed(action, _governed_report())
    assert enriched["alternatives"]
    assert enriched["expected_benefit"] == "Lower bleeding risk"
    assert enriched["confidence"] == "high"
