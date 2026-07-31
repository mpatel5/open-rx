"""Report UX improvements — merge, summaries, cost strength, safety scoring."""

from backend.services.evidence.openfda import summarize_reactions_for_clinician
from backend.services.optimization.cost import _score_match
from backend.services.optimization.guideline_optimizer import (
    SAFETY_SCORE_FLOOR,
    _medication_safety_summary,
    _risk_level,
    _safety_score,
)
from backend.services.reports.public_view import (
    public_clinical_entry,
    public_guideline_report,
    strip_developer_fields,
)
from backend.services.reports.clinical_text import (
    EXCERPT_DISPLAY_MAX,
    MAX_RECOMMENDATION_CHARS,
    format_recommendation,
    truncate_excerpt,
)
from backend.services.reports.finding_catalog import (
    build_findings_catalog,
    build_ref_based_medication_report,
    build_ref_based_safety_issue_report,
    public_contraindication_report,
    slim_dose_adjustment_with_refs,
)
from backend.services.dosing.calculator_report import format_risk_calculator_panel
from backend.services.dosing.calculators import run_risk_calculators
from backend.services.reports.executive_summary import build_executive_summary
from backend.services.reports.formatter import (
    build_medication_safety_summary,
    format_medication_safety_summary,
    format_prescriber_report,
)
from backend.services.reports.safety_issues import build_medication_safety_report, build_safety_issue_report
from backend.services.reports.issue_registry import annotate_reports_with_issue_ids
from backend.services.clinical.interaction_detection import (
    _apply_curated_severity_overrides,
    _build_clinical_significance,
    _build_interaction_evidence_summary,
    _format_interaction_evidence,
    _interaction_recommendation,
    _interaction_recommendation_steps,
    _summarize_evidence,
)
from backend.services.optimization.pill_burden import score_pill_burden
from backend.services.optimization.guideline_optimizer import _optimization_score_category


def test_interaction_evidence_summary_is_clinician_readable():
    matches = [
        {"section": "drug_interactions", "severity": "moderate"},
        {"section": "warnings", "severity": "low"},
    ]
    summary = _build_interaction_evidence_summary(
        "moderate",
        matches,
        "May produce excessive hypotension, especially after ACE inhibitor initiation.",
    )
    assert summary["source"] == "FDA Label"
    assert summary["level"] == "Moderate"
    assert "Multiple FDA label sections" in summary["evidence"]
    assert "hypotension" in summary["evidence"].lower()


def test_findings_catalog_deduplicates_across_reports():
    contra = {
        "contraindications": [{
            "medication": "metformin",
            "matched_condition": "severe_renal_impairment",
            "severity": "high",
            "recommendation": "Stop metformin.",
            "evidence": [{"source": "Curated rule", "type": "curated_rule"}],
        }],
    }
    dose = {
        "renal": {
            "renal_function": {"egfr": 28},
            "adjustments": [{
                "medication": "metformin",
                "action": "contraindicated",
                "severity": "high",
            }],
        },
    }
    full = build_medication_safety_report(contra, dose)
    catalog = build_findings_catalog(full)
    ref_report = build_ref_based_medication_report(full)
    issue_report = build_ref_based_safety_issue_report(catalog)

    assert len(catalog) == 1
    issue_id = next(iter(catalog))
    assert ref_report["medications"][0]["finding_refs"] == [issue_id]
    assert issue_report["finding_refs"] == [issue_id]
    assert catalog[issue_id]["finding_id"] == issue_id
    assert catalog[issue_id]["recommendation"]
    assert "references" in catalog[issue_id]
    assert catalog[issue_id]["medication"] == "metformin"


def test_public_contra_report_ref_only_when_catalog_linked():
    contra = {
        "contraindications": [{
            "medication": "metformin",
            "matched_condition": "severe_renal_impairment",
            "severity": "high",
            "recommendation": "Stop metformin.",
            "raw_excerpts": ["OVERDOSAGE " + ("Signs of toxicity include nausea. " * 20)],
            "evidence": [{
                "source": "FDA label",
                "type": "label_contraindication",
                "reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=test",
            }],
        }],
    }
    dose = {"renal": {"renal_function": {"egfr": 28}, "adjustments": []}}
    full = build_medication_safety_report(contra, dose)
    catalog = build_findings_catalog(full)
    annotate_reports_with_issue_ids(full, contra, dose)
    public = public_contraindication_report(contra, catalog)
    entry = public["contraindications"][0]
    assert entry == {"finding_ref": next(iter(catalog)), "medication": "metformin"}
    assert catalog[next(iter(catalog))]["references"]


def test_public_contra_report_uses_excerpt_display_when_unlinked():
    contra = {
        "contraindications": [{
            "medication": "metformin",
            "matched_condition": "severe_renal_impairment",
            "severity": "high",
            "recommendation": "Stop metformin.",
            "raw_excerpts": ["OVERDOSAGE " + ("Signs of toxicity include nausea. " * 20)],
            "evidence": [{
                "source": "FDA label",
                "type": "label_contraindication",
                "reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=test",
            }],
        }],
    }
    full = build_medication_safety_report(contra, {"renal": {"adjustments": []}})
    public = public_contraindication_report(contra, {})
    entry = public["contraindications"][0]
    assert "raw_excerpts" not in entry
    assert entry.get("excerpt_display")
    assert "recommendation" not in entry


def test_risk_calculator_panel_includes_condition_scaffolds():
    patient = {
        "age": 68,
        "sex": "female",
        "conditions": ["Atrial fibrillation", "Cirrhosis", "Acute ischemic stroke"],
        "labs": {"creatinine": 1.4},
    }
    panel = format_risk_calculator_panel(run_risk_calculators(patient, []))
    ids = {item["id"] for item in panel}
    assert "ckd_epi_egfr" in ids
    assert "cha2ds2_vasc" in ids
    assert "meld_na" in ids
    assert "child_pugh" in ids
    assert "nih_stroke_scale" in ids
    cannot = [item for item in panel if item["status"] == "cannot_calculate"]
    assert any("Missing" in item["message"] or "missing" in item["message"] for item in cannot)


def test_executive_summary_collects_immediate_actions():
    from backend.services.reports.finding_catalog import build_findings_catalog

    contra = {
        "contraindications": [{
            "medication": "metformin",
            "raw_name": "Metformin 1000 mg tablet",
            "matched_condition": "severe_renal_impairment",
            "trigger_display": "Severe renal impairment (eGFR below 30)",
            "severity": "high",
            "recommendation": "Stop metformin.",
            "evidence": [{"source": "Curated rule", "type": "curated_rule"}],
        }],
    }
    med_report = build_medication_safety_report(
        contra,
        {"renal": {"renal_function": {"egfr": 28}, "adjustments": []}},
        medications=[{
            "status": "found",
            "generic_name": "metformin",
            "raw_name": "Metformin 1000 mg tablet",
            "related": {"IN": ["metformin"]},
        }],
    )
    catalog = build_findings_catalog(med_report)
    summary = build_executive_summary(
        findings_catalog=catalog,
        optimization_report={
            "score_title": "Medication Optimization Score",
            "overall_score": 52,
            "overall_score_display": "52 / 100",
            "score_category": "Needs optimization",
            "medication_safety": {"risk_level": "HIGH RISK", "reasons": []},
            "safety_details": {
                "interaction_count": 3,
                "contraindication_count": 4,
                "allergy_conflicts": 2,
                "renal_dosing_issues": 2,
            },
        },
        pill_burden_report={
            "tablets_per_day": 5,
            "daily_schedule": {"morning": 2, "afternoon": 1, "evening": 2},
        },
    )
    assert summary["optimization_score_display"] == "52 / 100"
    assert summary["score_category"] == "Needs optimization"
    assert summary["issue_counts"]["interactions"] == 3
    assert any(ref.startswith("RENAL_METFORMIN_EGFR_") for ref in summary["immediate_action_refs"])


def test_interaction_clinical_significance_uses_drug_classes():
    evidence = [{
        "summary": (
            "Hypotension patients on diuretics may experience excessive reduction "
            "in blood pressure after initiation of lisinopril."
        ),
        "raw_excerpt": (
            "Hypotension patients on diuretics may experience excessive reduction "
            "in blood pressure after initiation of lisinopril."
        ),
    }]
    clinical = _build_clinical_significance(
        "lisinopril",
        "hydrochlorothiazide",
        {"drug_classes": ["ACE Inhibitor"], "raw_name": "Lisinopril"},
        {"drug_classes": ["Thiazide Diuretic"], "raw_name": "Hydrochlorothiazide"},
        evidence,
    )
    assert clinical["pair_label"] == "Lisinopril + Hydrochlorothiazide"
    assert "excessive hypotension" in clinical["clinical_significance"].lower()
    assert "hydrochlorothiazide when administered" not in clinical["clinical_significance"].lower()


def test_truncate_excerpt_limits_public_label_text():
    long_text = "OVERDOSAGE " + ("Signs and symptoms of overdose include hypotension. " * 20)
    truncated = truncate_excerpt(long_text)
    assert len(truncated) <= EXCERPT_DISPLAY_MAX + 3
    assert truncated.endswith("...")
    assert not truncated.startswith("OVERDOSAGE")


def test_truncate_excerpt_tolerates_evidence_list_fragments():
    """Allergy emit can leave evidence lists where excerpts were expected."""
    nested = [{
        "source": "RxNorm ingredient identity",
        "citation": "Patient reports penicillin allergy.",
        "evidence_excerpt": None,
    }]
    assert "penicillin" in truncate_excerpt(nested).lower()
    assert truncate_excerpt([nested])  # nested list also safe


def test_public_finding_uses_excerpt_display_not_raw():
    report = build_medication_safety_report(
        {
            "contraindications": [{
                "medication": "metformin",
                "matched_condition": "severe_renal_impairment",
                "severity": "high",
                "recommendation": "Stop metformin.",
                "raw_excerpts": ["CONTRAINDICATIONS " + ("Metformin is contraindicated. " * 30)],
                "evidence": [{"source": "FDA label", "type": "label_contraindication"}],
            }],
        },
        {"renal": {"renal_function": {"egfr": 28}, "adjustments": []}},
    )
    finding = report["medications"][0]["findings"][0]
    assert "raw_excerpts" not in finding
    assert finding["excerpt_display"]
    assert len(finding["excerpt_display"][0]) <= EXCERPT_DISPLAY_MAX + 3


def test_issue_registry_links_module_reports():
    contra = {
        "contraindications": [{
            "medication": "metformin",
            "matched_condition": "severe_renal_impairment",
            "severity": "high",
            "recommendation": "Stop metformin.",
            "evidence": [{"source": "Curated rule", "type": "curated_rule"}],
        }],
    }
    dose = {
        "renal": {
            "renal_function": {"egfr": 28},
            "adjustments": [{
                "medication": "metformin",
                "action": "contraindicated",
                "severity": "high",
                "label_excerpt": "Metformin is contraindicated when eGFR is below 30.",
            }],
        },
    }
    med_report = build_medication_safety_report(contra, dose)
    annotate_reports_with_issue_ids(med_report, contra, dose)
    issue_id = med_report["medications"][0]["findings"][0]["issue_id"]
    assert contra["contraindications"][0]["issue_id"] == issue_id
    assert dose["renal"]["adjustments"][0]["issue_id"] == issue_id


def test_openfda_filters_procedure_noise():
    reactions = [
        {"reaction": "Nausea", "count": 10},
        {"reaction": "Gingival recession", "count": 50},
        {"reaction": "Bone graft", "count": 40},
        {"reaction": "Intramedullary rod insertion", "count": 35},
        {"reaction": "Transfusion", "count": 30},
        {"reaction": "Lactic acidosis", "count": 2},
    ]
    summary = summarize_reactions_for_clinician(reactions)
    assert summary["most_common"][0]["reaction"] == "Nausea"
    bucket_reactions = {
        item["reaction"]
        for bucket in (
            summary["most_common"],
            summary["most_serious"],
            summary["clinically_important"],
            summary["boxed_warning_related"],
        )
        for item in bucket
    }
    assert "Gingival recession" not in bucket_reactions
    assert "Bone graft" not in bucket_reactions
    assert any(item["reaction"] == "Lactic acidosis" for item in summary["most_serious"])


def test_optimization_report_documents_planned_weights():
    from backend.services.optimization.guideline_optimizer import build_optimization_report

    report = build_optimization_report(
        {
            "interaction_report": {"severity": "none", "interaction_count": 0},
            "contraindication_report": {"overall_severity": "none", "contraindication_count": 0},
            "allergy_report": {"allergy_conflict_count": 0},
            "duplicate_therapy_report": {"duplicate_therapy_count": 0},
            "dose_adjustment_report": {"renal": {"adjustment_count": 0}},
        },
        {"pill_burden_score": 80},
    )
    assert report["planned_weights"]["safety"] == 0.40
    assert report["planned_weights"]["guideline_adherence"] == 0.20
    assert report["planned_weights"]["adherence"] == 0.05


def test_interaction_recommendation_extracts_monitoring_and_dose_actions():
    evidence = [{
        "summary": (
            "Concomitant use of sulfamethoxazole and trimethoprim may potentiate "
            "the hypoglycemic effect of metformin."
        ),
        "raw_excerpt": (
            "Concomitant use may potentiate the hypoglycemic effect of metformin; "
            "monitor blood glucose and adjust dose as needed."
        ),
    }]
    recommendation = _interaction_recommendation(
        evidence, "moderate", "sulfamethoxazole", "metformin",
    )
    assert "Monitor blood glucose" in recommendation
    assert "Consider dose adjustment" in recommendation


def test_interaction_recommendation_suggests_avoid_for_high_severity():
    evidence = [{
        "summary": "Warfarin and aspirin may increase bleeding risk.",
        "raw_excerpt": "Avoid concomitant use of warfarin and aspirin due to bleeding risk.",
    }]
    recommendation = _interaction_recommendation(
        evidence, "high", "warfarin", "aspirin",
    )
    assert recommendation.startswith("Avoid concomitant use.")
    assert "Monitor for bleeding." in recommendation


def test_optimization_report_includes_score_title():
    from backend.services.optimization.guideline_optimizer import build_optimization_report

    report = build_optimization_report(
        {
            "interaction_report": {"severity": "none", "interaction_count": 0},
            "contraindication_report": {"overall_severity": "none", "contraindication_count": 0},
            "allergy_report": {"allergy_conflict_count": 0},
            "duplicate_therapy_report": {"duplicate_therapy_count": 0},
            "dose_adjustment_report": {"renal": {"adjustment_count": 0}},
        },
        {"pill_burden_score": 80},
        {"medications_with_costplus_matches": 2, "total_medications_checked": 4},
    )
    assert report["score_title"] == "Medication Optimization Score"
    assert report["overall_score"] is not None
    assert report["overall_score_display"].endswith("/ 100")
    assert report["score_category"] == "Good"


def test_optimization_score_categories():
    assert _optimization_score_category(90) == "Excellent"
    assert _optimization_score_category(75) == "Good"
    assert _optimization_score_category(55) == "Needs optimization"
    assert _optimization_score_category(30) == "Needs immediate intervention"


def test_formatter_shows_medication_optimization_score():
    pipeline = {
        "patient": {"name": "Test", "age": 50, "sex": "male"},
        "medications": [],
        "contraindication_report": {"contraindications": []},
        "dose_adjustment_report": {"renal": {"adjustments": []}},
        "allergy_report": {"conflicts": [], "cautions": []},
        "interaction_report": {"interactions": []},
        "pill_burden_report": {"tablets_per_day": 5, "daily_schedule": {"morning": 2, "afternoon": 1, "evening": 2}},
        "optimization_report": {
            "score_title": "Medication Optimization Score",
            "overall_score": 72.5,
            "overall_score_display": "72.5 / 100",
            "score_category": "Good",
            "medication_safety": {"risk_level": "MODERATE RISK", "reasons": []},
            "safety_details": {
                "interaction_count": 0,
                "contraindication_count": 0,
                "allergy_conflicts": 0,
                "renal_dosing_issues": 0,
            },
        },
    }
    text = format_medication_safety_summary(pipeline)
    assert "Medication Optimization Score: 72.5 / 100" in text
    assert "Good" in text
    assert "Executive Summary" in text


def test_interaction_recommendation_uses_separate_monitor_lines():
    evidence = [{
        "summary": "Lisinopril and hydrochlorothiazide may cause hypotension.",
        "raw_excerpt": (
            "Monitor blood pressure and renal function; monitor potassium when "
            "ACE inhibitors are used with thiazide diuretics."
        ),
    }]
    steps = _interaction_recommendation_steps(
        evidence, "moderate", "lisinopril", "hydrochlorothiazide",
    )
    assert steps.count("Monitor blood pressure.") == 1
    assert "Monitor serum creatinine." in steps
    assert "Monitor potassium." in steps
    assert "Repeat BMP in 1 week." in steps
    assert "Consider dose reduction if symptomatic hypotension develops." in steps


def test_safety_issue_report_separates_finding_summary_and_recommendation():
    report = build_safety_issue_report(
        {
            "contraindications": [{
                "medication": "metformin",
                "matched_condition": "severe_renal_impairment",
                "trigger_display": "Severe renal impairment (eGFR below 30)",
                "severity": "high",
                "recommendation": "Stop metformin when eGFR is below 30.",
                "evidence": [{"source": "Curated rule", "type": "curated_rule"}],
            }],
        },
        {"renal": {"renal_function": {"egfr": 28}, "adjustments": []}},
        medications=[{
            "status": "found",
            "generic_name": "metformin",
            "raw_name": "Metformin 1000 mg tablet",
            "related": {"IN": ["metformin"]},
        }],
    )
    issue = report["issues"][0]
    assert issue["issue_id"].startswith("RENAL_METFORMIN_EGFR_")
    assert issue["headline"] == "Contraindicated"
    assert issue["clinical_reason"] != issue["recommendation"]
    assert "eGFR" in issue["clinical_reason"] or "renal" in issue["clinical_reason"].lower()
    assert "Stop metformin" in issue["recommendation"]


def test_pill_burden_includes_daily_schedule():
    report = score_pill_burden([
        {"status": "found", "raw_name": "Metformin 1000 mg tablet", "generic_name": "metformin"},
        {"status": "found", "raw_name": "Lisinopril 10 mg tablet", "generic_name": "lisinopril"},
    ])
    assert report["daily_schedule"]["morning"] >= 2
    assert report["tablets_per_day"] >= 2


def test_medication_findings_sorted_by_priority():
    report = build_medication_safety_report(
        {"contraindications": []},
        {"renal": {"adjustments": []}},
        {
            "conflicts": [{
                "medication": "metformin",
                "allergy": "Penicillin",
                "severity": "high",
                "recommendation": "Review allergy.",
            }],
            "cautions": [{
                "medication": "metformin",
                "allergy": "Sulfa",
                "severity": "moderate",
                "recommendation": "Use with caution.",
            }],
        },
        {"interactions": []},
        medications=[{
            "status": "found",
            "generic_name": "metformin",
            "raw_name": "Metformin 1000 mg tablet",
            "related": {"IN": ["metformin"]},
        }],
    )
    priorities = [f["priority"] for f in report["medications"][0]["findings"]]
    assert priorities.index("high") < priorities.index("low")


def test_contraindication_style_interaction_evidence_uses_summary():
    matches = [{
        "source_ingredient": "warfarin",
        "target_ingredient": "aspirin",
        "section": "drug_interactions",
        "severity": "moderate",
        "evidence_summary": "Warfarin and aspirin may increase bleeding risk.",
        "full_evidence": (
            "DRUG INTERACTIONS Warfarin and aspirin may increase bleeding risk."
        ),
    }]
    evidence = _format_interaction_evidence(matches)
    assert evidence[0]["summary"].startswith("Warfarin and aspirin")
    assert "DRUG INTERACTIONS" not in evidence[0]["summary"]
    assert evidence[0]["raw_excerpt"]
    assert "excerpt_display" not in evidence[0]


def test_summarize_evidence_strips_section_headers():
    text = "CONTRAINDICATIONS Metformin is contraindicated when eGFR is below 30."
    assert _summarize_evidence(text).startswith("Metformin is contraindicated")


def test_cost_score_prefers_exact_strength_match():
    row_500 = {
        "display_name": "metformin 500 mg tablet",
        "active_ingredient": "metformin",
        "form": "tablet",
        "strength": "500 mg",
        "in_stock": 1,
    }
    row_1000 = {
        "display_name": "metformin 1000 mg tablet",
        "active_ingredient": "metformin",
        "form": "tablet",
        "strength": "1000 mg",
        "in_stock": 1,
    }
    prescribed = 1000.0
    assert _score_match("metformin", row_1000, prescribed) > _score_match(
        "metformin", row_500, prescribed,
    )


def test_safety_score_uses_floor_instead_of_zero():
    bundle = {
        "interaction_report": {
            "severity": "high",
            "interaction_count": 12,
        },
        "contraindication_report": {
            "overall_severity": "high",
            "contraindication_count": 4,
        },
        "allergy_report": {"allergy_conflict_count": 2},
        "duplicate_therapy_report": {"duplicate_therapy_count": 1},
    }
    safety = _safety_score(bundle)
    assert safety["safety_score"] >= SAFETY_SCORE_FLOOR
    assert safety["safety_score"] < 50


def test_medication_safety_summary_lists_clinician_reasons():
    safety = {
        "safety_score": 42,
        "contraindication_count": 4,
        "allergy_conflicts": 2,
        "interaction_count": 3,
        "renal_dosing_issues": 2,
        "duplicate_therapies": 0,
    }
    summary = _medication_safety_summary(safety)
    assert summary["risk_level"] == "HIGH RISK"
    assert "4 contraindications" in summary["reasons"]
    assert "2 allergy conflicts" in summary["reasons"]
    assert "3 interactions" in summary["reasons"]
    assert "2 renal dosing issues" in summary["reasons"]


def test_risk_level_bands():
    assert _risk_level(30) == "HIGH RISK"
    assert _risk_level(55) == "MODERATE RISK"
    assert _risk_level(80) == "LOW RISK"


def test_safety_issues_merge_metformin_contra_and_renal():
    contra = {
        "contraindications": [{
            "medication": "metformin",
            "matched_condition": "severe_renal_impairment",
            "severity": "high",
            "recommendation": "Discontinue.",
            "summary": "Contraindicated because eGFR is 28.",
            "evidence": [
                {"source": "Curated safety rule", "type": "curated_rule", "rule_id": "metformin-egfr"},
                {"source": "FDA label", "type": "label_contraindication"},
            ],
        }],
    }
    dose = {
        "renal": {
            "renal_function": {"egfr": 28},
            "adjustments": [{
                "medication": "metformin",
                "action": "contraindicated",
                "severity": "high",
                "how_to_adjust": "Do not use when eGFR is below 30.",
            }],
        },
    }
    report = build_medication_safety_report(contra, dose)
    assert report["medication_count"] == 1
    metformin = report["medications"][0]
    assert metformin["display_name"] == "Metformin"
    assert len(metformin["findings"]) == 1
    finding = metformin["findings"][0]
    assert finding["headline"] == "Contraindicated"
    assert finding["clinical_reason"] == "eGFR 28"
    assert finding["issue_id"].startswith("RENAL_METFORMIN_EGFR_")
    assert len(finding["evidence"]) == 3
    assert finding["evidence_sources"] == [
        "FDA DailyMed",
        "FDA label",
        "Curated safety rule",
    ]


def test_evidence_sources_ranked_by_authority():
    report = build_medication_safety_report(
        {
            "contraindications": [{
                "medication": "metformin",
                "matched_condition": "severe_renal_impairment",
                "severity": "high",
                "recommendation": "Avoid metformin.",
                "evidence": [
                    {"source": "Curated safety rule", "type": "curated_rule"},
                    {"source": "FDA label", "type": "label_contraindication"},
                ],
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
    )
    finding = report["medications"][0]["findings"][0]
    assert [item["source"] for item in finding["evidence"]] == [
        "FDA DailyMed",
        "FDA label",
        "Curated safety rule",
    ]


def test_medication_safety_report_dedupes_raw_name_and_ingredient():
    patient_meds = [
        {
            "status": "found",
            "generic_name": "metformin",
            "raw_name": "Metformin 1000 mg tablet",
            "related": {"IN": ["metformin"]},
        },
        {
            "status": "found",
            "generic_name": "hydrochlorothiazide",
            "raw_name": "Hydrochlorothiazide 25 mg tablet",
            "related": {"IN": ["hydrochlorothiazide"]},
        },
    ]
    report = build_medication_safety_report(
        {
            "contraindications": [{
                "medication": "metformin",
                "raw_name": "Metformin 1000 mg tablet",
                "matched_condition": "severe_renal_impairment",
                "trigger_display": "Severe renal impairment (eGFR below 30)",
                "severity": "high",
                "recommendation": "Avoid metformin when eGFR is below 30.",
                "evidence": [{"source": "Curated rule", "type": "curated_rule"}],
            }],
        },
        {
            "renal": {
                "renal_function": {"egfr": 28},
                "adjustments": [],
            },
        },
        {"conflicts": [], "cautions": []},
        {
            "interactions": [{
                "drug1": "Metformin 1000 mg tablet",
                "drug2": "Hydrochlorothiazide 25 mg tablet",
                "severity": "moderate",
                "recommendation": "Review both medications.",
                "source": "FDA label",
            }],
        },
        medications=patient_meds,
    )
    assert report["medication_count"] == 2
    assert len(report["medications"]) == 2
    med_keys = {item["medication"] for item in report["medications"]}
    assert med_keys == {"metformin", "hydrochlorothiazide"}
    metformin = next(item for item in report["medications"] if item["medication"] == "metformin")
    assert metformin["display_name"] == "Metformin 1000 mg tablet"
    assert all(item["finding_count"] > 0 for item in report["medications"])


def test_formatter_renders_physician_summary():
    pipeline = {
        "patient": {"name": "Jane Doe", "age": 70, "sex": "female"},
        "medications": [{
            "status": "found",
            "generic_name": "metformin",
            "raw_name": "Metformin 1000 mg tablet",
            "related": {"IN": ["metformin"]},
        }],
        "optimization_report": {
            "score_title": "Medication Optimization Score",
            "overall_score": 40,
            "overall_score_display": "40 / 100",
            "score_category": "Needs immediate intervention",
            "medication_safety": {
                "risk_level": "HIGH RISK",
                "reasons": ["1 contraindications"],
            },
            "safety_details": {
                "interaction_count": 0,
                "contraindication_count": 1,
                "allergy_conflicts": 0,
                "renal_dosing_issues": 1,
            },
        },
        "pill_burden_report": {"tablets_per_day": 1, "daily_schedule": {"morning": 1, "afternoon": 0, "evening": 0}},
        "contraindication_report": {
            "contraindications": [{
                "medication": "metformin",
                "raw_name": "Metformin 1000 mg tablet",
                "matched_condition": "severe_renal_impairment",
                "trigger_display": "Severe renal impairment (eGFR below 30)",
                "severity": "high",
                "recommendation": "Discontinue.",
                "evidence": [{"source": "FDA label", "type": "label_contraindication"}],
            }],
        },
        "dose_adjustment_report": {
            "renal": {
                "renal_function": {"egfr": 28},
                "adjustments": [{
                    "medication": "metformin",
                    "action": "contraindicated",
                    "severity": "high",
                }],
            },
        },
        "allergy_report": {"conflicts": [], "cautions": []},
        "interaction_report": {"interactions": []},
    }
    text = format_prescriber_report(pipeline, detail_level="full")
    assert "Executive Summary" in text
    assert "MEDICATION REVIEW" in text or "Medication Analysis" in text
    assert "Risk: HIGH" in text
    assert "Metformin 1000 mg tablet" in text
    assert "Contraindicated" in text or "Avoid metformin" in text or "eGFR 28" in text
    assert "Discontinue." in text or "eGFR 28" in text
    assert "FDA" in text

    structured = build_medication_safety_summary(pipeline)
    assert structured["medications"][0]["medication"] == "Metformin 1000 mg tablet"
    assert structured["medications"][0]["findings"][0]["priority"] == "high"


def test_public_clinical_entry_hides_developer_fields():
    med = {"raw_name": "Metformin 1000 mg", "rxcui": "123"}
    label = {
        "title": "METFORMIN TABLET",
        "setid": "abc-setid",
        "published_date": "2020-01-01",
        "match_score": 95,
    }
    reactions = [{"reaction": "Nausea", "count": 5}, {"reaction": "Diarrhea", "count": 3}]
    public, detail = public_clinical_entry(
        med, "metformin", label, reactions, status="success",
    )
    assert public["selected_label"]["title"] == "METFORMIN TABLET"
    assert public["selected_label"]["confidence"] == "high"
    assert public["selected_label"]["source"] == "DailyMed"
    assert "setid" not in public
    assert "match_score" not in public
    assert "adverse_event_summary" in public
    assert detail["setid"] == "abc-setid"
    assert detail["match_score"] == 95


def test_openfda_reactions_bucketed_for_clinicians():
    reactions = [
        {"reaction": "Nausea", "count": 10},
        {"reaction": "Vomiting", "count": 8},
        {"reaction": "Lactic acidosis", "count": 2},
        {"reaction": "Balance disorder", "count": 50},
        {"reaction": "Medication residue present", "count": 40},
    ]
    summary = summarize_reactions_for_clinician(reactions)
    categories = {item["category"] for item in summary["clinical_categories"]}
    assert "GI" in categories
    assert "Metabolic / endocrine" in categories
    assert summary["most_common"][0]["reaction"] == "Nausea"
    highlighted = summary["highlighted_reactions"]
    assert all("Balance disorder" not in item["reaction"] for item in highlighted)
    assert any("frequent" in item["tags"] for item in summary["most_common"])
    assert any(
        "serious" in item["tags"]
        for item in summary["most_serious"]
        if item["reaction"] == "Lactic acidosis"
    )


def test_public_guideline_report_hides_catalog_stats():
    raw = {
        "guideline_finding_count": 0,
        "overall_severity": "none",
        "findings": [],
        "rules_loaded": 0,
        "catalog": {"rule_count": 0, "catalog_count": 3},
        "conditions_evaluated": 2,
        "risk_calculators": {
            "ascvd_ten_year": {
                "calculator": "ASCVD 10-year risk",
                "ten_year_risk_percent": None,
                "missing_inputs": ["HDL", "total cholesterol", "systolic BP"],
                "note": "Cannot calculate ASCVD risk without: hdl, total cholesterol, systolic bp.",
            },
        },
    }
    public = public_guideline_report(raw)
    assert public["status"] == "not_enabled"
    assert "no condition-routed" in public["message"].lower()
    assert "catalog" not in public
    assert "rules_loaded" not in public
    ascvd = public["risk_calculators"][0]
    assert ascvd["status"] == "cannot_calculate"
    assert "HDL cholesterol" in ascvd["missing_inputs"]
    assert public["guideline_optimization"]["status"] == "no_findings"


def test_interaction_pair_shown_once():
    report = build_medication_safety_report(
        {"contraindications": []},
        {},
        {"conflicts": [], "cautions": []},
        {
            "interactions": [{
                "drug1": "Metformin 1000 mg",
                "drug2": "Bactrim DS",
                "severity": "moderate",
                "recommendation": "Review both medications.",
                "source": "FDA label",
            }],
        },
    )
    interaction_findings = [
        (med["display_name"], finding)
        for med in report["medications"]
        for finding in med["findings"]
        if finding["finding_type"] == "interaction"
    ]
    assert len(interaction_findings) == 1
    _med_name, finding = interaction_findings[0]
    assert "Metformin" in finding["headline"]
    assert "Bactrim" in finding["headline"]
    assert "Interacts with" in finding["clinical_reason"] or "review" in finding["clinical_reason"].lower()


def test_tmp_smx_recommendation_is_clinician_friendly():
    report = build_medication_safety_report(
        {
            "contraindications": [{
                "medication": "sulfamethoxazole",
                "raw_name": "Bactrim DS",
                "matched_condition": "severe_renal_impairment",
                "severity": "high",
                "recommendation": "Avoid TMP-SMX in severe renal impairment when eGFR is below 30.",
                "evidence": [{"source": "FDA label", "type": "label_contraindication"}],
            }],
        },
        {"renal": {"renal_function": {"egfr": 28}, "adjustments": []}},
    )
    finding = report["medications"][0]["findings"][0]
    assert "TMP-SMX" in finding["recommendation"]
    assert "eGFR is below 30" in finding["recommendation"]
    assert "CONTRAINDICATIONS" not in finding["recommendation"]


def test_moderate_interaction_suppressed_when_both_meds_high_priority():
    report = build_medication_safety_report(
        {
            "contraindications": [
                {
                    "medication": "metformin",
                    "matched_condition": "severe_renal_impairment",
                    "severity": "high",
                    "recommendation": "Discontinue.",
                    "evidence": [{"source": "Curated rule", "type": "curated_rule"}],
                },
                {
                    "medication": "sulfamethoxazole",
                    "raw_name": "Bactrim DS",
                    "matched_condition": "severe_renal_impairment",
                    "severity": "high",
                    "recommendation": "Avoid TMP-SMX.",
                    "evidence": [{"source": "Curated rule", "type": "curated_rule"}],
                },
            ],
        },
        {"renal": {"renal_function": {"egfr": 28}, "adjustments": []}},
        {"conflicts": [], "cautions": []},
        {
            "interactions": [{
                "drug1": "Metformin 1000 mg",
                "drug2": "Bactrim DS",
                "severity": "moderate",
                "recommendation": "Review both medications.",
                "source": "FDA label",
            }],
        },
    )
    interaction_findings = [
        finding
        for med in report["medications"]
        for finding in med["findings"]
        if finding["finding_type"] == "interaction"
    ]
    assert interaction_findings == []


def test_formatter_includes_patient_context_header():
    pipeline = {
        "patient": {
            "name": "Jordan Lee",
            "age": 32,
            "sex": "female",
            "pregnant": True,
            "conditions": ["Type 2 diabetes", "hypertension", "anuria"],
            "labs": {"egfr": 28, "creatinine": 2.1, "potassium": 4.2},
        },
        "optimization_report": {"medication_safety": {"risk_level": "HIGH RISK", "reasons": []}},
        "contraindication_report": {"contraindications": []},
        "dose_adjustment_report": {},
        "allergy_report": {"conflicts": [], "cautions": []},
        "interaction_report": {"interactions": []},
    }
    text = format_medication_safety_summary(pipeline)
    assert "Patient: Jordan Lee, 32F" in text
    assert "Pregnant: Yes" in text
    assert "Type 2 diabetes" in text
    assert "eGFR 28" in text
    assert "creatinine 2.1" in text


def test_recommendation_truncation_is_console_only():
    raw = (
        "Patient reports 'Sulfonamide (rash)'. hydrochlorothiazide label contraindications "
        "mention hypersensitivity to sulfonamides. Review for contraindication or alternative "
        "and document clinical rationale for continuing or switching therapy based on reaction "
        "severity, indication urgency, and available non-sulfonamide options."
    )
    assert len(raw) > MAX_RECOMMENDATION_CHARS

    pipeline = {
        "patient": {},
        "optimization_report": {"medication_safety": {"risk_level": "MODERATE RISK", "reasons": []}},
        "contraindication_report": {"contraindications": []},
        "dose_adjustment_report": {},
        "allergy_report": {
            "conflicts": [],
            "cautions": [{
                "medication": "hydrochlorothiazide",
                "raw_name": "Hydrochlorothiazide 25 mg",
                "allergy": "Sulfonamide (rash)",
                "severity": "moderate",
                "recommendation": raw,
                "source": "FDA DailyMed SPL",
                "match_type": "dailymed_label",
            }],
        },
        "interaction_report": {"interactions": []},
        "medications": [{
            "status": "found",
            "generic_name": "hydrochlorothiazide",
            "raw_name": "Hydrochlorothiazide 25 mg",
            "related": {"IN": ["hydrochlorothiazide"]},
        }],
    }

    med_report = build_medication_safety_report(
        pipeline["contraindication_report"],
        pipeline["dose_adjustment_report"],
        pipeline["allergy_report"],
        pipeline["interaction_report"],
    )
    engine_rec = med_report["medications"][0]["findings"][0]["recommendation"]
    assert engine_rec == raw

    structured = build_medication_safety_summary(pipeline)
    saved_rec = structured["medications"][0]["findings"][0]["recommendation"]
    assert saved_rec == raw

    text = format_prescriber_report(pipeline, detail_level="full")
    assert "Hydrochlorothiazide" in text
    assert "Sulfonamide" in text
    displayed = next(
        line for line in text.splitlines()
        if "Sulfonamide" in line and "hydrochlorothiazide" in line.lower()
    )
    assert len(displayed) < len(raw)


def test_warfarin_tmp_smx_interaction_severity_is_high():
    severity = _apply_curated_severity_overrides(
        "warfarin",
        "trimethoprim",
        {"drug_classes": ["Vitamin K Antagonist"], "raw_name": "Warfarin"},
        {"drug_classes": ["Sulfonamide Antibacterial"], "raw_name": "TMP-SMX"},
        "moderate",
    )
    assert severity == "high"


def test_slim_dose_adjustment_dedupes_renal_findings_by_ref():
    dose_report = {
        "renal": {
            "adjustment_count": 2,
            "adjustments": [
                {"unified_finding_ref": "RENAL_SULFAMETHOXAZOLE_EGFR_42", "medication": "TMP-SMX"},
                {"unified_finding_ref": "RENAL_SULFAMETHOXAZOLE_EGFR_42", "medication": "TMP-SMX"},
            ],
        },
    }
    slim = slim_dose_adjustment_with_refs(dose_report, {"RENAL_SULFAMETHOXAZOLE_EGFR_42": {}})
    assert len(slim["renal"]["adjustments"]) == 1
    assert slim["renal"]["adjustment_count"] == 1


def test_public_guideline_report_suppresses_retrieval_errors():
    public = public_guideline_report({
        "guideline_finding_count": 1,
        "overall_severity": "moderate",
        "findings": [{"rule_type": "guideline_gap", "severity": "moderate"}],
        "guideline_evidence": [{"error": "403 Forbidden"}],
        "guideline_routes": [],
        "rag_routing_mode": "retrieval_unavailable",
    })
    assert public["guideline_evidence"] == []
    assert public["status"] == "enabled"


def test_strip_developer_fields_removes_internal_scaffolding():
    payload = strip_developer_fields({
        "optimization_report": {
            "overall_score": 50,
            "planned_weights": {"safety": 0.4},
            "weight_model_note": "internal",
            "cost_note": "proxy",
        },
        "executive_summary": {
            "coverage_note": "internal",
            "guideline_optimization": {
                "status": "enabled",
                "planned_capabilities": ["future"],
            },
        },
        "medication_safety_report": {"coverage_note": "internal"},
    })
    assert "planned_weights" not in payload["optimization_report"]
    assert "coverage_note" not in payload["executive_summary"]
    assert "planned_capabilities" not in payload["executive_summary"]["guideline_optimization"]
    assert "coverage_note" not in payload["medication_safety_report"]
