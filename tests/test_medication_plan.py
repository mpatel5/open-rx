"""Tests for medication optimization plan and presentation layer."""

from backend.models.finding import Evidence, Finding
from backend.services.findings.ranking import rank_findings
from backend.services.reports.medication_plan import (
    _duplicate_applies_to_med,
    _party_matches_med,
    build_action_plan,
    build_medication_optimization_plan,
)
from backend.services.reports.safety_issues import build_medication_safety_report


def test_metformin_egfr_34_shows_dose_adjustment_not_contraindicated():
    report = build_medication_safety_report(
        {"contraindications": []},
        {
            "renal": {
                "renal_function": {"egfr": 34},
                "adjustments": [{
                    "medication": "metformin",
                    "matched_ingredient": "metformin",
                    "action": "limit_dose",
                    "severity": "high",
                    "how_to_adjust": "Limit to maximum 1000 mg/day when eGFR is 30 to 45.",
                    "source": "FDA renal dosing",
                }],
            },
        },
        medications=[{
            "status": "found",
            "raw_name": "Metformin 1000 mg tablet",
            "generic_name": "metformin",
            "related": {"IN": ["metformin"]},
        }],
    )
    metformin = report["medications"][0]
    assert len(metformin["findings"]) == 1
    finding = metformin["findings"][0]
    assert finding["headline"] == "Renal dose adjustment"
    assert finding["severity"] == "moderate"
    assert "1000 mg" in finding["recommendation"]
    assert finding.get("evidence_summary")


def test_party_match_handles_empty_or_symbol_only_names():
    """Regression: party names that normalize to nothing must not crash matching."""
    med = {"medication": "metformin", "display_name": "Metformin 500 mg tablet"}
    assert _party_matches_med("", med) is False
    assert _party_matches_med("  ", med) is False
    assert _party_matches_med("+/-", med) is False
    assert _party_matches_med("Metformin", med) is True
    # Duplicate entries with missing/blank party keys must be a non-match, not an error.
    assert _duplicate_applies_to_med(med, {"generic1": "", "drug2": "—"}) is False
    assert _duplicate_applies_to_med(med, {"generic1": "metformin"}) is True


def test_interaction_pair_uses_drug_names():
    report = build_medication_safety_report(
        None,
        None,
        interaction_report={
            "interactions": [{
                "drug1": "Atorvastatin 40 mg daily",
                "drug2": "Omeprazole 20 mg daily",
                "pair_label": "Statin + Omeprazole",
                "severity": "moderate",
                "clinical_significance": "May increase statin exposure.",
                "recommendation": "Monitor for myopathy.",
            }],
        },
        medications=[
            {
                "status": "found",
                "raw_name": "Atorvastatin 40 mg daily",
                "generic_name": "atorvastatin",
                "related": {"IN": ["atorvastatin"]},
            },
            {
                "status": "found",
                "raw_name": "Omeprazole 20 mg daily",
                "generic_name": "omeprazole",
                "related": {"IN": ["omeprazole"]},
            },
        ],
    )
    atorvastatin = next(
        med for med in report["medications"]
        if "atorvastatin" in (med.get("medication") or "").lower()
    )
    finding = atorvastatin["findings"][0]
    assert "Atorvastatin" in finding["pair_label"]
    assert "Omeprazole" in finding["pair_label"]
    assert "Statin" not in finding["pair_label"]


def test_medication_plan_collapses_renal_items():
    med_report = build_medication_safety_report(
        {
            "contraindications": [{
                "medication": "metformin",
                "matched_condition": "severe_renal_impairment",
                "severity": "high",
                "recommendation": "Discontinue metformin.",
                "evidence": [{"source": "Curated safety rule", "type": "curated_rule"}],
            }],
        },
        {
            "renal": {
                "renal_function": {"egfr": 28},
                "adjustments": [{
                    "medication": "metformin",
                    "action": "contraindicated",
                    "severity": "high",
                    "how_to_adjust": "Do not use when eGFR is below 30.",
                }],
            },
        },
        medications=[{
            "status": "found",
            "raw_name": "Metformin",
            "generic_name": "metformin",
            "related": {"IN": ["metformin"]},
        }],
    )
    plan = build_medication_optimization_plan(med_report)
    assert plan["medication_count"] == 1
    items = plan["medications"][0]["items"]
    assert len(items) == 1
    assert items[0]["tier"] == "CRITICAL"


def test_action_plan_includes_ranked_findings():
    findings = rank_findings([
        Finding(
            finding_id="contra_lisinopril",
            category="contraindication",
            severity="high",
            recommendation="Avoid ACE inhibitors in pregnancy.",
            rationale="Documented pregnancy.",
            evidence=[Evidence(
                source="FDA label",
                source_type="label",
                reference_url="https://dailymed.nlm.nih.gov/",
                confidence="high",
            )],
            confidence="high",
            medication="lisinopril",
            headline="Contraindicated",
        ),
    ])
    catalog = {finding.resolved_finding_id(): finding.to_catalog_entry() for finding in findings}
    actions = build_action_plan(findings, catalog)
    assert len(actions) == 1
    assert actions[0]["tier"] == "CRITICAL"
    assert "lisinopril" in actions[0]["medication"].lower()
