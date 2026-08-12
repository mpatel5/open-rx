"""
OpenRx Module: Engine Defaults

HARDCODED
----------
• CALCULATORS coefficients (CKD-EPI, Cockcroft-Gault, ASCVD, CHA2DS2-VASc, HAS-BLED)
• Calculator scaffolds (Wells, MELD, Child-Pugh, NIHSS — gates only, no scoring yet)
• HEURISTICS (hepatic severity, pill-burden thresholds, pediatric cutoff, Payne calcium)
• RXCLASS_KEYWORDS (antihypertensive, anticoagulant, bleeding-med, PRN analgesic filters)
• Diabetes condition keywords

DYNAMIC
-------
• Patient labs, demographics, conditions consumed at runtime by calculators.py
"""

from __future__ import annotations

CALCULATORS: dict[str, dict] = {
    "ckd_epi_2021": {
        "title": "CKD-EPI eGFR (2021, race-free)",
        "reference_url": "https://www.kidney.org/professionals/ckd-epi-creatinine-equation-2021",
        "source": "NKF CKD-EPI 2021 creatinine equation (Inker et al., NEJM 2021)",
        "female": {"kappa": 0.7, "alpha": -0.241, "sex_factor": 1.012},
        "male": {"kappa": 0.9, "alpha": -0.302, "sex_factor": 1.0},
        "base": 142,
        "ratio_high_power": -1.2,
        "age_factor": 0.9938,
        "ckd_stages": [
            {"max_exclusive": 15, "stage": "G5"},
            {"max_exclusive": 30, "stage": "G4"},
            {"max_exclusive": 45, "stage": "G3b"},
            {"max_exclusive": 60, "stage": "G3"},
            {"max_exclusive": 90, "stage": "G2"},
            {"max_exclusive": None, "stage": "G1"},
        ],
    },
    "cockcroft_gault": {
        "title": "Cockcroft-Gault creatinine clearance",
        "reference_url": "https://pubmed.ncbi.nlm.nih.gov/1244564/",
        "source": "Cockcroft DW, Gault MH. Nephron. 1976 (PMID 1244564)",
        "numerator_base": 140,
        "denominator": 72,
        "female_factor": 0.85,
        "male_factor": 1.0,
        "crcl_review_threshold": 30,
    },
    "ascvd_2013": {
        "title": "ACC/AHA 2013 Pooled Cohort ASCVD 10-year risk",
        "reference_url": "https://www.mdcalc.com/calc/9979/ascvd-2013-risk-calculator-aha-acc",
        "source": "ACC/AHA 2013 Pooled Cohort Equations",
        "age_min": 40,
        "age_max": 79,
        "risk_tiers": [
            {"min_percent": 7.5, "category": "high"},
            {"min_percent": 5.0, "category": "borderline"},
            {"min_percent": 0, "category": "low"},
        ],
        "female_white": {
            "terms": [
                ["ln_age", -29.799],
                ["ln_age_sq", 4.884],
                ["ln_tc", 13.54],
                ["ln_age_x_ln_tc", -3.114],
                ["ln_hdl", -13.578],
                ["ln_age_x_ln_hdl", 3.149],
                ["treated_sbp", 2.019],
                ["untreated_sbp", 1.957],
                ["smoker", 7.574],
                ["ln_age_x_smoker", -1.665],
                ["diabetes", 0.661],
            ],
            "baseline": 0.9665,
            "mean": -29.18,
        },
        "female_black": {
            "terms": [
                ["ln_age", 17.114],
                ["ln_tc", 0.94],
                ["ln_hdl", -18.92],
                ["ln_age_x_ln_hdl", 4.475],
                ["treated_sbp", 29.291],
                ["ln_age_x_treated_sbp", -6.432],
                ["untreated_sbp", 27.82],
                ["ln_age_x_untreated_sbp", -6.087],
                ["smoker", 0.691],
                ["diabetes", 0.874],
            ],
            "baseline": 0.9533,
            "mean": 86.61,
        },
        "male_white": {
            "terms": [
                ["ln_age", 12.344],
                ["ln_tc", 11.853],
                ["ln_age_x_ln_tc", -2.664],
                ["ln_hdl", -7.99],
                ["ln_age_x_ln_hdl", 1.769],
                ["treated_sbp", 1.797],
                ["untreated_sbp", 1.764],
                ["smoker", 7.837],
                ["ln_age_x_smoker", -1.795],
                ["diabetes", 0.658],
            ],
            "baseline": 0.9144,
            "mean": 61.18,
        },
        "male_black": {
            "terms": [
                ["ln_age", 2.469],
                ["ln_tc", 0.302],
                ["ln_hdl", -0.307],
                ["treated_sbp", 1.916],
                ["untreated_sbp", 1.809],
                ["smoker", 0.549],
                ["diabetes", 0.645],
            ],
            "baseline": 0.8954,
            "mean": 19.54,
        },
    },
    "cha2ds2_vasc": {
        "title": "CHA2DS2-VASc stroke risk in atrial fibrillation",
        "reference_url": "https://www.mdcalc.com/calc/801/cha2ds2-vasc-score-atrial-fibrillation-stroke-risk",
        "source": "ESC/EHRA atrial fibrillation guidelines",
        "requires_condition_keywords": ["atrial fibrillation", "atrial fib", "afib", "a-fib"],
        "components": [
            {"id": "chf", "points": 1, "condition_keywords": ["heart failure", "hfref", "hfpef", "chf", "congestive heart failure", "lvef"]},
            {"id": "hypertension", "points": 1, "condition_keywords": ["hypertension", "htn", "high blood pressure"]},
            {"id": "age_75_plus", "points": 2, "min_age": 75},
            {"id": "age_65_74", "points": 1, "min_age": 65, "max_age": 74},
            {"id": "diabetes", "points": 1, "diabetes": True},
            {"id": "stroke_tia", "points": 2, "condition_keywords": ["stroke", "tia", "transient ischemic", "prior stroke", "cva"]},
            {"id": "vascular_disease", "points": 1, "condition_keywords": ["myocardial infarction", "coronary artery disease", "cad", "ascvd", "peripheral artery disease", "pad", "aortic plaque", "revascularization"]},
            {"id": "female", "points": 1, "required_sex": "female", "min_age": 65},
        ],
    },
    "has_bled": {
        "title": "HAS-BLED major bleeding risk",
        "reference_url": "https://www.mdcalc.com/calc/807/has-bled-score-major-bleeding-risk",
        "source": "ESC/EHRA HAS-BLED",
        "requires_condition_keywords": ["atrial fibrillation", "atrial fib", "afib", "a-fib"],
        "low_risk_max_score": 2,
        "components": [
            {"id": "hypertension", "points": 1, "condition_keywords": ["hypertension", "htn", "high blood pressure"]},
            {"id": "abnormal_renal_function", "points": 1, "creatinine_threshold": 2.26},
            {"id": "abnormal_renal_function", "points": 1, "crcl_threshold": 30},
            {"id": "abnormal_renal_function", "points": 1, "condition_keywords": ["chronic kidney", "ckd", "renal failure", "dialysis", "esrd"]},
            {"id": "abnormal_liver_function", "points": 1, "condition_keywords": ["cirrhosis", "liver failure", "hepatitis", "liver disease"]},
            {"id": "stroke", "points": 1, "condition_keywords": ["stroke", "prior stroke", "cva", "intracranial hemorrhage"]},
            {"id": "bleeding_history", "points": 1, "condition_keywords": ["gi bleed", "gastrointestinal bleed", "bleeding", "hemorrhage"]},
            {"id": "labile_inr_or_anticoagulant", "points": 1, "rxclass_groups": ["has_bled_anticoagulant"]},
            {"id": "elderly", "points": 1, "min_age": 66},
            {"id": "bleeding_meds", "points": 1, "rxclass_groups": ["has_bled_bleeding_meds"]},
            {"id": "alcohol_or_smoking_proxy", "points": 1, "also_alcohol": True},
        ],
    },
    "wells_pe": {
        "title": "Wells criteria for pulmonary embolism",
        "reference_url": "https://www.mdcalc.com/calc/70/wells-criteria-pulmonary-embolism",
        "source": "Wells PE criteria",
        "requires_condition_keywords": [
            "pulmonary embolism", "pe ", " pe", "dvt", "deep vein thrombosis",
            "venous thromboembolism", "vte", "suspected pe",
        ],
        "required_inputs": ["clinical_probability_items"],
    },
    "wells_dvt": {
        "title": "Wells criteria for DVT",
        "reference_url": "https://www.mdcalc.com/calc/60/wells-criteria-dvt",
        "source": "Wells DVT criteria",
        "requires_condition_keywords": [
            "deep vein thrombosis", "dvt", "leg swelling", "venous thromboembolism", "vte",
        ],
        "required_inputs": ["clinical_probability_items"],
    },
    "meld_na": {
        "title": "MELD-Na score",
        "reference_url": "https://optn.transplant.hrsa.gov/",
        "source": "MELD / MELD-Na (OPTN/HRSA)",
        "requires_condition_keywords": [
            "cirrhosis", "liver failure", "hepatic failure", "portal hypertension",
            "ascites", "variceal bleed", "esld", "end stage liver disease",
        ],
        "required_inputs": ["bilirubin", "inr", "creatinine", "sodium"],
    },
    "child_pugh": {
        "title": "Child-Pugh score",
        "reference_url": "https://www.ncbi.nlm.nih.gov/books/NBK542308/",
        "source": "Child-Pugh classification (Pugh et al., Br J Surg 1973)",
        "requires_condition_keywords": [
            "cirrhosis", "liver failure", "hepatic failure", "portal hypertension",
            "ascites", "variceal bleed", "esld", "end stage liver disease",
        ],
        "required_inputs": ["bilirubin", "albumin", "inr", "ascites_grade", "encephalopathy_grade"],
    },
    "nih_stroke_scale": {
        "title": "NIH Stroke Scale (NIHSS)",
        "reference_url": "https://www.mdcalc.com/calc/715/nih-stroke-scale-score-nihss",
        "source": "NIH Stroke Scale",
        "requires_condition_keywords": [
            "stroke", "cva", "cerebrovascular accident", "acute ischemic stroke",
            "intracerebral hemorrhage", "tia", "transient ischemic attack",
        ],
        "required_inputs": ["neurologic_exam_items"],
    },
}

HEURISTICS: dict[str, dict | list] = {
    "hepatic_severity": {
        "bilirubin_mg_dl": [{"min": 3.0, "points": 2}, {"min": 2.0, "points": 1}],
        "albumin_g_dl": [{"max_exclusive": 2.8, "points": 2}, {"max_exclusive": 3.5, "points": 1}],
        "inr": [{"min": 1.7, "points": 2}, {"min": 1.3, "points": 1}],
        "severe_min_score": 4,
        "moderate_min_score": 2,
        "mild_min_score": 1,
    },
    "pediatric_dosing": {"pediatric_age_max": 17},
    "payne_calcium": {"normal_albumin_g_dl": 4.0, "correction_factor": 0.8},
    "pill_burden": {
        "polypharmacy_threshold": 5,
        "high_burden_threshold": 10,
        "score_per_extra_pill_penalty": 8,
    },
    "tdm_lab_keys": {
        "keys": [
            "digoxin_level",
            "vancomycin_trough",
            "lithium_level",
            "phenytoin_level",
            "valproate_level",
            "carbamazepine_level",
            "theophylline_level",
        ],
    },
    # Used when a label states a therapeutic range but no explicit toxic threshold.
    "parser_fallbacks": {
        "toxic_threshold_multiplier": 1.5,
    },
    "diabetes_condition_keywords": [
        "diabetes",
        "diabetes mellitus",
        "type 2 diabetes",
        "type 1 diabetes",
    ],
}

RXCLASS_KEYWORDS: dict[str, list[str]] = {
    "ascvd_antihypertensive": ["antihypertensive", "ace inhibitor", "angiotensin", "beta-adrenergic blocker", "calcium channel blocker", "thiazide", "diuretic"],
    "has_bled_anticoagulant": ["vitamin k antagonist", "direct factor xa inhibitor", "direct thrombin inhibitor", "anticoagulant"],
    "has_bled_bleeding_meds": ["nonsteroidal anti-inflammatory", "antiplatelet", "platelet aggregation inhibitor"],
    "prn_analgesic_filter": ["analgesic", "opioid", "opiate"],
    "symptomatic_otc_filter": ["analgesic", "antihistamine", "decongestant", "antitussive"],
}


def calculator_config(calculator_id: str) -> dict | None:
    return CALCULATORS.get(calculator_id)


def heuristic_config(key: str) -> dict | list | None:
    return HEURISTICS.get(key)


def rxclass_keyword_group(group_id: str) -> list[str]:
    return list(RXCLASS_KEYWORDS.get(group_id) or [])
