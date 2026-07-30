"""Tests for canonical Finding model, adapters, ranking, and catalog merge."""

from backend.models.evidence_domains import EvidenceDomain, EvidenceSource
from backend.models.finding import Evidence, Finding, normalize_confidence
from backend.services.findings.adapters import (
    adapt_allergy_report,
    adapt_contraindication_report,
    adapt_deprescribing_report,
    adapt_guideline_gap_report,
    adapt_hepatic_dose_report,
    adapt_interaction_report,
    adapt_lactation_report,
    adapt_medication_safety_report,
    adapt_pregnancy_report,
    adapt_renal_dose_report,
    collect_pipeline_findings,
)
from backend.services.findings.ranking import rank_findings
from backend.services.findings.validation import validate_finding
from backend.services.reports.evidence_metadata import validate_findings_catalog
from backend.services.reports.finding_catalog import build_findings_catalog_from_findings
from backend.services.reports.safety_issues import build_medication_safety_report


def _sample_evidence(**overrides) -> Evidence:
    payload = {
        "source": "FDA label",
        "source_type": "label",
        "reference_url": "https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=human&query=metformin",
        "citation": "Avoid use when eGFR is below 30.",
        "confidence": "high",
    }
    payload.update(overrides)
    return Evidence(**payload)


def test_finding_to_catalog_entry_preserves_legacy_fields():
    finding = Finding(
        category="contraindication",
        severity="high",
        recommendation="Avoid use in severe renal impairment.",
        rationale="eGFR 28",
        evidence=[_sample_evidence()],
        confidence="high",
        medication="metformin",
        display_name="Metformin 1000 mg",
        finding_id="CONTRA_METFORMIN_SEVERE_RENAL",
        engine="contraindications",
    )
    entry = finding.to_catalog_entry()
    assert entry["finding_id"] == "CONTRA_METFORMIN_SEVERE_RENAL"
    assert entry["category"] == "contraindication"
    assert entry["finding_type"] == "contraindication"
    assert entry["clinical_reason"] == "eGFR 28"
    assert entry["evidence_metadata"]["reference_url"].startswith("http")
    assert entry["evidence_domain"] == EvidenceDomain.MEDICATION_SAFETY
    assert entry["evidence_source"] == EvidenceSource.DAILYMED
    assert entry["evidence_url"].startswith("https://dailymed")
    errors = validate_finding(finding)
    assert not errors, errors


def test_finding_provenance_explicit_overrides_inference():
    finding = Finding(
        category="pregnancy",
        severity="high",
        recommendation="Avoid ACE inhibitors in pregnancy.",
        rationale="Pregnancy",
        evidence=[_sample_evidence(source="MotherToBaby")],
        confidence="high",
        medication="lisinopril",
        engine="pregnancy_dosing",
        match_type="mothertobaby_record",
        evidence_domain="Reproductive Safety",
        evidence_source="TERIS",
        evidence_document="TERIS monograph",
        evidence_version="2024",
        evidence_url="https://example.com/teris",
    )
    entry = finding.to_catalog_entry()
    assert entry["evidence_domain"] == "Reproductive Safety"
    assert entry["evidence_source"] == "TERIS"
    assert entry["evidence_document"] == "TERIS monograph"
    assert entry["evidence_version"] == "2024"
    assert entry["evidence_url"] == "https://example.com/teris"


def test_adapt_contraindication_report():
    findings = adapt_contraindication_report({
        "contraindications": [{
            "medication": "lisinopril",
            "raw_name": "Lisinopril 10 mg",
            "matched_condition": "pregnancy",
            "severity": "high",
            "recommendation": "Avoid ACE inhibitors in pregnancy.",
            "source": "FDA ACE inhibitor pregnancy labeling",
            "reference_url": "https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=human&query=lisinopril",
            "evidence": [{
                "source": "FDA ACE inhibitor pregnancy labeling",
                "type": "curated_rule",
                "reference_url": "https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=human&query=lisinopril",
                "citation": "Contraindicated during pregnancy.",
            }],
        }],
    })
    assert len(findings) == 1
    assert findings[0].category == "pregnancy"
    assert findings[0].engine == "contraindications"


def test_adapt_renal_and_hepatic_reports():
    renal = adapt_renal_dose_report({
        "renal": {
            "renal_function": {"egfr": 28},
            "adjustments": [{
                "medication": "metformin",
                "severity": "high",
                "action": "contraindicated",
                "how_to_adjust": "Discontinue metformin when eGFR is below 30.",
                "reference_url": "https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=human&query=metformin",
            }],
        },
    })
    hepatic = adapt_hepatic_dose_report({
        "hepatic_override": {
            "adjustments": [{
                "medication": "oxycodone",
                "rule_id": "oxycodone_child_pugh_b",
                "severity": "moderate",
                "how_to_adjust": "Reduce oxycodone dose in Child-Pugh B.",
                "child_pugh_class": "B",
                "reference_url": "https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=human&query=oxycodone",
            }],
        },
    })
    assert renal[0].category == "renal_dose"
    assert hepatic[0].category == "hepatic_dose"
    assert hepatic[0].finding_id == "OXYCODONE_CHILD_PUGH_B"


def test_adapt_reproductive_deprescribing_and_guideline_reports():
    lactation = adapt_lactation_report({
        "findings": [{
            "medication": "lithium",
            "severity": "moderate",
            "recommendation": "Monitor infant while breastfeeding.",
            "source": "LactMed",
            "rule_id": "lactmed_lithium",
            "reference_url": "https://www.ncbi.nlm.nih.gov/books/NBK501153/",
            "match_type": "lactmed_record",
            "evidence_metadata": {
                "source": "Drugs and Lactation Database (LactMed®)",
                "source_type": "retrieved",
                "reference_url": "https://www.ncbi.nlm.nih.gov/books/NBK501153/",
                "citation": "Monitor infant while breastfeeding.",
                "confidence": "high",
                "retrieved_at": "2026-06-27T00:00:00+00:00",
            },
        }],
    })
    pregnancy = adapt_pregnancy_report({
        "findings": [{
            "medication": "lisinopril",
            "severity": "high",
            "recommendation": "Avoid in pregnancy.",
            "rule_id": "ace_inhibitor_pregnancy",
            "reference_url": "https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=human&query=lisinopril",
            "match_type": "curated_rule",
            "evidence_metadata": {
                "source": "FDA ACE inhibitor pregnancy labeling",
                "source_type": "curated",
                "reference_url": "https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=human&query=lisinopril",
                "citation": "Avoid in pregnancy.",
                "confidence": "high",
                "retrieved_at": "2026-06-27T00:00:00+00:00",
            },
        }],
    })
    deprescribing = adapt_deprescribing_report({
        "findings": [{
            "rule_id": "beers_zolpidem_elderly",
            "severity": "moderate",
            "recommendation": "Taper zolpidem.",
            "reason": "Fall risk in older adults.",
            "matched_medications": ["zolpidem"],
            "reference_url": "https://www.ncbi.nlm.nih.gov/pmc/articles/PMC10586187/",
            "match_type": "deprescribing_rule",
            "evidence_metadata": {
                "source": "AGS Beers Criteria",
                "source_type": "guideline",
                "reference_url": "https://www.ncbi.nlm.nih.gov/pmc/articles/PMC10586187/",
                "citation": "Fall risk in older adults.",
                "confidence": "moderate",
                "retrieved_at": "2026-06-27T00:00:00+00:00",
            },
        }],
    })
    guideline = adapt_guideline_gap_report({
        "findings": [{
            "rule_id": "hf_missing_sglt2i",
            "rule_type": "guideline_gap",
            "severity": "moderate",
            "guideline": "AHA/ACC/HFSA 2022 Heart Failure",
            "reason": "Missing SGLT2 inhibitor.",
            "recommendation": "Consider adding SGLT2 inhibitor.",
            "matched_medications": ["lisinopril"],
            "reference_url": "https://www.heart.org/en/health-topics/heart-failure/treatment-options-for-heart-failure",
            "match_type": "guideline_optimizer_rule",
            "evidence_metadata": {
                "source": "AHA/ACC/HFSA 2022 Heart Failure",
                "source_type": "guideline",
                "reference_url": "https://www.heart.org/en/health-topics/heart-failure/treatment-options-for-heart-failure",
                "citation": "Missing SGLT2 inhibitor.",
                "confidence": "moderate",
                "retrieved_at": "2026-06-27T00:00:00+00:00",
            },
        }],
    })
    assert lactation[0].category == "lactation"
    assert pregnancy[0].category == "pregnancy"
    assert deprescribing[0].category == "deprescribing"
    assert guideline[0].category == "guideline_gap"


def test_adapt_allergy_and_interaction_reports():
    allergy = adapt_allergy_report({
        "conflicts": [{
            "medication": "cephalexin",
            "allergy": "Penicillin",
            "severity": "high",
            "recommendation": "Review cross-reactivity.",
            "reference_url": "https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=human&query=cephalexin",
            "match_type": "dailymed_label",
            "label_excerpt": "Hypersensitivity to beta-lactam antibiotics.",
        }],
    })
    interaction = adapt_interaction_report({
        "interactions": [{
            "drug1": "warfarin",
            "drug2": "aspirin",
            "severity": "high",
            "recommendation": "Avoid combination when possible.",
            "clinical_significance": "Increased bleeding risk.",
            "reference_url": "https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=human&query=warfarin",
            "pair_label": "Warfarin + Aspirin",
        }],
    })
    assert allergy[0].category == "allergy"
    assert interaction[0].category == "interaction"
    assert interaction[0].headline == "Warfarin + Aspirin"


def test_medication_safety_adapter_preserves_issue_ids():
    med_report = build_medication_safety_report(
        {
            "contraindications": [{
                "medication": "metformin",
                "matched_condition": "severe_renal_impairment",
                "severity": "high",
                "recommendation": "Stop metformin.",
                "reference_url": "https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=human&query=metformin",
                "evidence": [{
                    "source": "FDA label",
                    "type": "curated_rule",
                    "reference_url": "https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=human&query=metformin",
                    "citation": "Stop metformin when eGFR is below 30.",
                }],
            }],
        },
        {"renal": {"renal_function": {"egfr": 28}, "adjustments": []}},
    )
    findings = adapt_medication_safety_report(med_report)
    assert findings
    assert findings[0].finding_id == med_report["medications"][0]["findings"][0]["issue_id"]


def test_collect_pipeline_findings_builds_valid_catalog():
    med_report = build_medication_safety_report(
        {
            "contraindications": [{
                "medication": "metformin",
                "matched_condition": "severe_renal_impairment",
                "severity": "high",
                "recommendation": "Stop metformin.",
                "reference_url": "https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=human&query=metformin",
                "evidence": [{
                    "source": "FDA label",
                    "type": "curated_rule",
                    "reference_url": "https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=human&query=metformin",
                    "citation": "Stop metformin when eGFR is below 30.",
                }],
            }],
        },
        {"renal": {"renal_function": {"egfr": 28}, "adjustments": []}},
    )
    findings = collect_pipeline_findings(
        medication_safety_report=med_report,
        lactation_report={"findings": []},
        pregnancy_report={"findings": []},
        deprescribing_report={"findings": []},
        guideline_report={"findings": []},
    )
    catalog = build_findings_catalog_from_findings(rank_findings(findings))
    validate_findings_catalog(catalog)
    assert len(catalog) >= 1


def test_rank_findings_prioritizes_high_severity_contraindications():
    ranked = rank_findings([
        Finding(
            category="deprescribing",
            severity="moderate",
            recommendation="Taper sedative.",
            rationale="Fall risk",
            evidence=[_sample_evidence(citation="Fall risk")],
            confidence="moderate",
            medication="zolpidem",
        ),
        Finding(
            category="contraindication",
            severity="high",
            recommendation="Avoid use.",
            rationale="eGFR 20",
            evidence=[_sample_evidence(citation="Avoid use.")],
            confidence="high",
            medication="metformin",
        ),
    ])
    assert ranked[0].category == "contraindication"
    assert normalize_confidence(ranked[0].confidence) == "high"
