"""Tests for class overview therapeutic/safety pipeline wiring."""

from backend.services.safety.class_overview_findings import build_class_overview_report
from backend.services.safety.class_overview_match import med_matches_class_entry


def test_ropinirole_matches_dopamine_agonist_class():
    med = {
        "status": "found",
        "generic_name": "Ropinirole",
        "related": {"IN": ["ropinirole"]},
        "drug_classes": ["Dopamine Agonist"],
    }
    entry = {
        "class_id": "dopamine_agonists",
        "display_name": "Dopamine Agonists",
        "class_ingredient_keywords": ["ropinirole", "pramipexole"],
        "class_rxclass_keywords": ["dopamine agonist"],
    }
    assert med_matches_class_entry(med, entry)


def test_off_label_rls_finding_for_dopamine_agonist():
    med = {
        "status": "found",
        "raw_name": "Ropinirole",
        "generic_name": "Ropinirole",
        "related": {"IN": ["ropinirole"]},
        "drug_classes": ["Dopamine Agonist"],
    }
    report = build_class_overview_report([med], patient={"age": 72, "conditions": []})
    findings = report.get("findings") or []
    assert report["class_overview_finding_count"] >= 1
    rls = [
        item for item in findings
        if item.get("extra", {}).get("indication_text", "").lower().find("restless") >= 0
        or "restless" in (item.get("rationale") or item.get("reason") or "").lower()
    ]
    assert rls, "Expected restless legs off-label finding for ropinirole"


def test_renal_dosing_flag_when_egfr_low():
    med = {
        "status": "found",
        "raw_name": "Lisinopril",
        "generic_name": "Lisinopril",
        "related": {"IN": ["lisinopril"]},
        "drug_classes": ["ACE Inhibitor"],
    }
    patient = {"labs": {"egfr": 42}, "conditions": []}
    report = build_class_overview_report([med], patient=patient)
    dosing = [
        item for item in (report.get("findings") or [])
        if item.get("match_type") == "class_overview_dosing_flag"
    ]
    assert dosing, "Expected renal dosing flag for ACE inhibitor with low eGFR"
