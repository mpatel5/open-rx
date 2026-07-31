"""Explainability fields on canonical findings."""

from backend.models.finding import Evidence
from backend.services.findings.emitter import emit_catalog_rule_finding, emit_finding, finding_to_legacy_dict
from backend.services.findings.explainability import explainability_from_source, explainability_kwargs
from backend.services.reports.finding_catalog import build_findings_catalog_from_findings
from backend.reference_db import load_deprescribing_rules_catalog


def _valid_evidence(**overrides) -> Evidence:
    payload = {
        "source": "DailyMed",
        "source_type": "label",
        "reference_url": "https://dailymed.nlm.nih.gov/",
        "citation": "See prescribing information.",
        "confidence": "moderate",
    }
    payload.update(overrides)
    return Evidence(**payload)


def test_explainability_from_pregnancy_dose_rule():
    rule = {
        "rule_id": "pregnancy_warfarin_first_trimester",
        "reason": "Should not appear unless no dedicated consequence field.",
        "dose_suggestions": [{
            "alternative": "enoxaparin",
            "suggested_dose": "1 mg/kg SC q12h",
            "monitoring": "Anti-Xa peak 0.6–1.0 IU/mL when high-risk",
        }],
    }
    payload = explainability_from_source(rule)
    assert payload["monitoring"] == "Anti-Xa peak 0.6–1.0 IU/mL when high-risk"
    assert payload["therapeutic_alternatives"][0]["alternative"] == "enoxaparin"
    assert payload["potential_consequence"] == rule["reason"]


def test_explainability_from_interaction_label_fields():
    payload = explainability_from_source({
        "clinical_significance": "Increased bleeding risk.",
        "risk": "Major",
        "monitoring": "INR and signs of bleeding",
    })
    assert payload["potential_consequence"] == "Increased bleeding risk."
    assert payload["monitoring"] == "INR and signs of bleeding"


def test_emit_catalog_rule_finding_carries_explainability():
    rule = {
        "rule_id": "pregnancy_warfarin_first_trimester",
        "recommendation": "Avoid warfarin in first trimester when possible.",
        "reason": "Teratogenic risk in first trimester.",
        "source": "MotherToBaby",
        "reference_url": "https://mothertobaby.org/fact-sheets/warfarin-pregnancy/",
        "citation": "Teratogenic risk in first trimester.",
        "last_reviewed": "2026-06-27",
        "dose_suggestions": [{
            "alternative": "enoxaparin",
            "suggested_dose": "1 mg/kg SC q12h",
            "monitoring": "Anti-Xa peak 0.6–1.0 IU/mL when high-risk",
        }],
    }
    catalog = {"rules": [rule], "catalog_version": "fixture", "evidence_defaults": {}}
    legacy = emit_catalog_rule_finding(
        category="pregnancy",
        rule=rule,
        catalog=catalog,
        engine="pregnancy_dosing",
        match_type="pregnancy_dose_rule",
        recommendation=rule["recommendation"],
        rationale="first_trimester",
        medication="warfarin",
    )
    assert legacy.get("monitoring")
    assert legacy.get("therapeutic_alternatives")
    assert "Anti-Xa" in legacy["monitoring"]


def test_deprescribing_rule_reason_surfaces_as_potential_consequence():
    rule = {
        "rule_id": "beers_zolpidem_elderly",
        "recommendation": "Avoid in older adults.",
        "reason": "Increased fall and delirium risk.",
        "source": "AGS Beers Criteria",
        "reference_url": "https://example.org/beers",
        "citation": "Beers criteria excerpt.",
        "last_reviewed": "2026-06-27",
        "confidence": "high",
    }
    catalog = {"rules": [rule], "catalog_version": "fixture", "evidence_defaults": {}}
    legacy = emit_catalog_rule_finding(
        category="deprescribing",
        rule=rule,
        catalog=catalog,
        engine="deprescribing",
        match_type="deprescribing_rule",
        recommendation=rule["recommendation"],
        rationale=rule["reason"],
        medications=["zolpidem"],
    )
    assert legacy.get("potential_consequence") == rule["reason"]


def test_catalog_entry_includes_explainability_fields():
    finding = emit_finding(
        category="interaction",
        severity="high",
        recommendation="Review concurrent use.",
        rationale="Increased bleeding risk.",
        evidence=[_valid_evidence()],
        confidence="high",
        medication="warfarin",
        potential_consequence="Increased bleeding risk.",
        monitoring="INR and bleeding signs",
        follow_up="Recheck INR in 3–5 days",
        therapeutic_alternatives=[{
            "alternative": "acetaminophen",
            "suggestion": "Use for mild pain when possible.",
            "monitoring": "Pain control",
        }],
    )
    entry = build_findings_catalog_from_findings([finding])[
        finding.resolved_finding_id()
    ]
    assert entry["monitoring"] == "INR and bleeding signs"
    assert entry["follow_up"] == "Recheck INR in 3–5 days"
    assert entry["potential_consequence"] == "Increased bleeding risk."
    assert entry["alternatives"][0]["alternative"] == "acetaminophen"


def test_finding_to_legacy_dict_exports_explainability():
    finding = emit_finding(
        category="renal_dose",
        severity="moderate",
        recommendation="Reduce dose.",
        rationale="eGFR 25",
        evidence=[_valid_evidence()],
        confidence="moderate",
        medication="metformin",
        monitoring="Renal function every 3–6 months",
        follow_up="Repeat eGFR after dose change",
    )
    legacy = finding_to_legacy_dict(finding)
    assert legacy["monitoring"] == "Renal function every 3–6 months"
    assert legacy["follow_up"] == "Repeat eGFR after dose change"


def test_explainability_kwargs_only_copies_present_source_fields():
    assert explainability_kwargs({}) == {}
    assert explainability_kwargs({"follow_up": "Repeat labs in 2 weeks"}) == {
        "follow_up": "Repeat labs in 2 weeks",
    }
