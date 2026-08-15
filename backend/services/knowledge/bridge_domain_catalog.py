"""Bridge-to-source domain promotion catalog (Phase 3.5)."""

from __future__ import annotations

from typing import Any

CLINICAL_BRIDGE_SNAPSHOT_ID = "snap_2026_07_clinical_v1"

BRIDGE_DOMAIN_PROMOTIONS: list[dict[str, Any]] = [
    {
        "snapshot_id": "snap_2026_08_guideline_af_bleeding_v1",
        "description": "AF bleeding-risk antithrombotic optimization — bridge to source promotion",
        "source_document_id": "guideline:acc_aha_af_2023",
        "source_section": "bleeding_risk_antithrombotic_optimization",
        "validation_record_id": "val_af_bleeding_bridge_promotion_2026_07",
        "rules": [
            {"rule_id": "af_triple_antithrombotic", "criterion_id": "crit_guideline_af_triple_antithrombotic"},
            {"rule_id": "af_anticoagulant_nsaid", "criterion_id": "crit_guideline_af_anticoagulant_nsaid"},
            {
                "rule_id": "af_anticoagulant_antiplatelet_nsaid_triple",
                "criterion_id": "crit_guideline_af_anticoagulant_antiplatelet_nsaid_triple",
            },
        ],
    },
    {
        "snapshot_id": "snap_2026_08_guideline_hyperkalemia_v1",
        "description": "Hyperkalemia RAAS triple therapy — bridge to source promotion",
        "source_document_id": "guideline:fda_raas_hyperkalemia",
        "source_section": "raas_triple_hyperkalemia_risk",
        "validation_record_id": "val_hyperkalemia_raas_triple_promotion_2026_07",
        "rules": [
            {"rule_id": "hyperkalemia_raas_triple", "criterion_id": "crit_guideline_hyperkalemia_raas_triple"},
        ],
    },
    {
        "snapshot_id": "snap_2026_08_guideline_heart_failure_v1",
        "description": "Heart failure guideline therapy gaps — bridge to source promotion",
        "source_document_id": "guideline:aha_acc_hfsa_hf_2022",
        "source_section": "heart_failure_guideline_directed_therapy",
        "validation_record_id": "val_hf_bridge_promotion_2026_07",
        "rules": [
            {"rule_id": "hf_missing_sglt2i", "criterion_id": "crit_guideline_hf_missing_sglt2i"},
            {"rule_id": "hf_missing_beta_blocker", "criterion_id": "crit_guideline_hf_missing_beta_blocker"},
            {"rule_id": "hf_missing_mra", "criterion_id": "crit_guideline_hf_missing_mra"},
        ],
    },
    {
        "snapshot_id": "snap_2026_08_guideline_ckd_diabetes_v1",
        "description": "Diabetes CKD SGLT2i gap — bridge to source promotion",
        "source_document_id": "guideline:ada_kdigo_diabetes_ckd",
        "source_section": "ckd_diabetes_sglt2i_therapy",
        "validation_record_id": "val_diabetes_ckd_sglt2i_promotion_2026_07",
        "rules": [
            {"rule_id": "diabetes_ckd_sglt2i_gap", "criterion_id": "crit_guideline_diabetes_ckd_sglt2i_gap"},
        ],
    },
    {
        "snapshot_id": "snap_2026_08_guideline_diabetes_v1",
        "description": "Diabetes ASCVD GLP-1/SGLT2 gap — bridge to source promotion",
        "source_document_id": "guideline:ada_diabetes",
        "source_section": "ascvd_cardiorenal_therapy",
        "validation_record_id": "val_diabetes_ascvd_glp1_sglt2_promotion_2026_07",
        "rules": [
            {
                "rule_id": "diabetes_ascvd_glp1_or_sglt2_gap",
                "criterion_id": "crit_guideline_diabetes_ascvd_glp1_or_sglt2_gap",
            },
        ],
    },
    {
        "snapshot_id": "snap_2026_08_guideline_copd_v1",
        "description": "COPD maintenance inhaler gaps — bridge to source promotion",
        "source_document_id": "guideline:gold_copd",
        "source_section": "copd_maintenance_therapy",
        "validation_record_id": "val_copd_bridge_promotion_2026_07",
        "rules": [
            {"rule_id": "copd_maintenance_inhaler_gap", "criterion_id": "crit_guideline_copd_maintenance_inhaler_gap"},
            {
                "rule_id": "copd_bronchodilator_monotherapy_gap",
                "criterion_id": "crit_guideline_copd_bronchodilator_monotherapy_gap",
            },
        ],
    },
    {
        "snapshot_id": "snap_2026_08_guideline_hypertension_v1",
        "description": "Hypertension monotherapy gap — bridge to source promotion",
        "source_document_id": "guideline:acc_aha_hypertension_2017",
        "source_section": "hypertension_combination_therapy",
        "validation_record_id": "val_hypertension_monotherapy_promotion_2026_07",
        "rules": [
            {"rule_id": "hypertension_monotherapy_gap", "criterion_id": "crit_guideline_hypertension_monotherapy_gap"},
        ],
    },
    {
        "snapshot_id": "snap_2026_08_guideline_lipids_v1",
        "description": "ASCVD statin gap — bridge to source promotion",
        "source_document_id": "guideline:acc_aha_lipid",
        "source_section": "ascvd_statin_therapy",
        "validation_record_id": "val_lipid_ascvd_statin_promotion_2026_07",
        "rules": [
            {"rule_id": "lipid_ascvd_statin_gap", "criterion_id": "crit_guideline_lipid_ascvd_statin_gap"},
        ],
    },
    {
        "snapshot_id": "snap_2026_08_deprescribing_beers_v1",
        "description": "AGS Beers Criteria deprescribing — bridge to source promotion",
        "source_document_id": "guideline:ags_beers_2023",
        "source_section": "potentially_inappropriate_medications_older_adults",
        "validation_record_id": "val_beers_deprescribing_promotion_2026_08",
        "source_version": "2023",
        "rules": [
            {
                "rule_id": "beers_zolpidem_elderly",
                "criterion_id": "crit_deprescribing_beers_zolpidem_elderly",
            },
            {
                "rule_id": "beers_nsaids_elderly_chronic",
                "criterion_id": "crit_deprescribing_beers_nsaids_elderly_chronic",
            },
            {
                "rule_id": "beers_ppi_long_term",
                "criterion_id": "crit_deprescribing_beers_ppi_long_term",
            },
        ],
    },
]
