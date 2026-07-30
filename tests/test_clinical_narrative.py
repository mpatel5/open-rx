"""Tests for clinical recommendation rewriting and executive narrative."""

from backend.services.reports.clinical_recommendation import (
    clinical_recommendation_text,
    evidence_source_labels,
)
from backend.services.reports.executive_narrative import build_clinical_narrative


def test_metformin_renal_recommendation_is_clinical_prose():
    text = clinical_recommendation_text({
        "finding_type": "renal_dose_adjustment",
        "clinical_reason": "eGFR 34",
        "display_name": "Metformin 1000 mg tablet",
        "recommendation": (
            "eGFR between 30 and 45 mL/min/1.73 m², the maximum recommended dose is 1000 mg daily."
        ),
    })
    assert "Current eGFR is 34" in text
    assert "1000 mg/day" in text
    assert "creatinine clearance" not in text.lower()


def test_label_fragment_is_rewritten_for_allopurinol():
    text = clinical_recommendation_text({
        "finding_type": "renal_dose_adjustment",
        "clinical_reason": "eGFR 34",
        "display_name": "Allopurinol",
        "recommendation": (
            "kidney function tests. Prophylactic treatment for gout flares is recommended."
        ),
    })
    assert "Current eGFR is 34" in text
    assert "prophylactic treatment" not in text.lower()


def test_executive_narrative_mentions_key_themes():
    narrative = build_clinical_narrative(
        patient={
            "conditions": [
                "Type 2 diabetes mellitus with CKD",
                "Atrial fibrillation",
                "Liver cirrhosis (Child-Pugh B)",
            ],
            "labs": {"egfr": 34, "potassium": 5.2},
        },
        lab_assessment={"ckd_stage": "CKD stage G3b (eGFR 34.0)"},
        issue_counts={
            "interactions": 17,
            "contraindications": 5,
            "dose_adjustments": 4,
            "hepatic_dose": 4,
        },
        action_plan=[
            {"action": "Avoid NSAIDs with warfarin", "reason": "bleeding"},
            {"action": "Monitor potassium with lisinopril and spironolactone"},
        ],
        duplicate_therapy_report={"duplicate_therapy_count": 1},
        guideline_report={
            "findings": [{
                "recommendation": "Consider SGLT2 inhibitor for diabetic kidney disease.",
            }],
        },
    )
    assert "high-risk medication issues" in narrative
    assert "hyperkalemia" in narrative.lower() or "bleeding" in narrative.lower()
    assert len(narrative.split(".")) >= 2


def test_evidence_source_labels_normalize_fda():
    labels = evidence_source_labels({
        "evidence": [
            {"source": "dailymed_spl"},
            {"source": "Pharmacist-curated (Lexicomp-validated)"},
        ],
    })
    assert "FDA" in labels
    # Pharmacist-curated / Lexicomp must not ship as a citation label.
    assert "Lexicomp-validated" not in labels
    assert not any("pharmacist" in (label or "").lower() for label in labels)
    assert not any("lexicomp" in (label or "").lower() for label in labels)
