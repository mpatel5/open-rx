"""Evidence metadata validation for clinical findings."""

import pytest

from backend.reference_db import (
    load_contraindication_critical_catalog,
    load_deprescribing_rules_catalog,
    load_guideline_optimizer_rules_catalog,
    load_lactation_rules_catalog,
    load_pregnancy_dose_rules_catalog,
    load_catalog_blob,
)
from backend.services.reports.evidence_metadata import (
    EvidenceValidationError,
    attach_rule_evidence_to_finding,
    build_evidence_metadata,
    enrich_catalog_entry,
    validate_curated_catalog_rules,
    validate_evidence_metadata,
    validate_findings_catalog,
)
from backend.services.reports.finding_catalog import build_findings_catalog, normalize_catalog_entry
from backend.services.reports.safety_issues import build_medication_safety_report


def test_validate_evidence_metadata_requires_core_fields():
    errors = validate_evidence_metadata({})
    assert any("missing source" in err for err in errors)
    assert any("missing reference_url" in err for err in errors)


def test_curated_catalog_rules_have_resolvable_evidence():
    catalogs = [
        load_contraindication_critical_catalog(),
        load_lactation_rules_catalog(),
        load_pregnancy_dose_rules_catalog(),
        load_deprescribing_rules_catalog(),
        load_guideline_optimizer_rules_catalog(),
        load_catalog_blob("clinical_dose_overrides"),
    ]
    for catalog in catalogs:
        errors = validate_curated_catalog_rules(catalog)
        assert not errors, errors


def test_curated_contraindication_finding_carries_evidence_metadata():
    catalog = load_contraindication_critical_catalog()
    rule = next(r for r in catalog["rules"] if r["rule_id"] == "ace_inhibitor_pregnancy")
    finding = attach_rule_evidence_to_finding({
        "medication": "lisinopril",
        "matched_condition": "pregnancy",
        "severity": "high",
        "recommendation": rule["recommendation"],
        "match_type": "curated_rule",
    }, rule, catalog)
    assert finding.get("evidence_metadata")
    assert finding["evidence_metadata"]["reference_url"].startswith("http")
    assert finding["evidence_metadata"]["citation"]


def test_medication_safety_catalog_passes_evidence_validation():
    contra = {
        "contraindications": [{
            "medication": "metformin",
            "matched_condition": "severe_renal_impairment",
            "severity": "high",
            "recommendation": "Stop metformin.",
            "reference_url": "https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=human&query=metformin",
            "evidence": [{
                "source": "FDA label",
                "type": "curated_rule",
                "rule_id": "metformin_severe_renal",
                "reference_url": "https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=human&query=metformin",
                "citation": "Metformin is contraindicated when eGFR is below 30.",
                "last_reviewed": "2026-06-27",
            }],
        }],
    }
    med_report = build_medication_safety_report(
        contra,
        {"renal": {"renal_function": {"egfr": 28}, "adjustments": []}},
        medications=[{
            "status": "found",
            "generic_name": "metformin",
            "raw_name": "Metformin 1000 mg",
            "related": {"IN": ["metformin"]},
        }],
    )
    catalog = build_findings_catalog(med_report)
    validate_findings_catalog(catalog)


def test_catalog_entry_rejects_missing_evidence_metadata():
    entry = normalize_catalog_entry({
        "issue_id": "TEST_FINDING",
        "finding_type": "contraindication",
        "headline": "Contraindicated",
        "severity": "high",
        "priority": "high",
        "recommendation": "Avoid use.",
        "evidence": [],
        "evidence_sources": [],
    }, {"medication": "test", "display_name": "Test"})
    with pytest.raises(EvidenceValidationError):
        validate_findings_catalog({"TEST_FINDING": entry})


def test_attach_rule_evidence_uses_catalog_defaults():
    catalog = load_contraindication_critical_catalog()
    rule = next(r for r in catalog["rules"] if r["rule_id"] == "ace_inhibitor_pregnancy")
    finding = attach_rule_evidence_to_finding({
        "medication": "lisinopril",
        "recommendation": rule["recommendation"],
        "match_type": "curated_rule",
    }, rule, catalog)
    metadata = finding["evidence_metadata"]
    assert metadata["reference_url"].startswith("http")
    assert metadata["confidence"] in {"high", "moderate", "low"}
    assert metadata.get("citation") or metadata.get("evidence_excerpt")


def test_reproductive_fixture_metadata_is_valid():
    finding = enrich_catalog_entry({
        "finding_id": "LACTATION_LITHIUM_LACTMED_RECORD",
        "medication": "lithium",
        "display_name": "Lithium 300 mg",
        "finding_type": "lactation_safety",
        "headline": "Breastfeeding safety (LactMed)",
        "severity": "moderate",
        "priority": "moderate",
        "recommendation": "Monitor infant for toxicity while breastfeeding.",
        "match_type": "lactmed_record",
        "reference_url": "https://www.ncbi.nlm.nih.gov/books/NBK501153/",
        "source": "Drugs and Lactation Database (LactMed®)",
        "lactmed": {"last_revision": "June 15, 2026"},
    })
    errors = validate_evidence_metadata(finding["evidence_metadata"], finding_id=finding["finding_id"])
    assert not errors, errors


def test_deprescribing_rule_evidence_metadata():
    catalog = load_deprescribing_rules_catalog()
    rule = next(r for r in catalog["rules"] if r["rule_id"] == "beers_zolpidem_elderly")
    finding = attach_rule_evidence_to_finding({
        "medication": "zolpidem",
        "recommendation": rule["recommendation"],
        "match_type": "deprescribing_rule",
    }, rule, catalog)
    assert finding["evidence_metadata"]["reference_url"].startswith("http")
    assert finding["evidence_metadata"]["citation"]
