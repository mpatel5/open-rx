"""
Selected USPSTF screening and preventive medication counseling rules.

These flag preventive gaps documentable from age/sex/smoking — not full USPSTF catalog.
"""

USPSTF_DOCUMENT = {
    "document_id": "uspstf_preventive",
    "title": "U.S. Preventive Services Task Force recommendations (selected)",
    "society": "USPSTF",
    "specialty": "Preventive Medicine",
    "access": "free",
    "web_url": "https://www.uspreventiveservicestaskforce.org/uspstf/",
    "pdf_url": None,
    "summary": "Age- and sex-based screening and preventive counseling highlights.",
}

USPSTF_RULES = [
    {
        "rule_id": "uspstf_colorectal_screening_gap",
        "document_id": "uspstf_preventive",
        "guideline": "USPSTF",
        "rule_type": "preventive_gap",
        "min_age": 45,
        "max_age": 75,
        "screening_topic": "Colorectal cancer screening",
        "severity": "low",
        "reason": "USPSTF recommends colorectal cancer screening ages 45–75.",
        "recommendation": "Confirm screening status (colonoscopy, FIT, etc.) — not inferable from medication list alone.",
    },
    {
        "rule_id": "uspstf_breast_cancer_screening_gap",
        "document_id": "uspstf_preventive",
        "guideline": "USPSTF",
        "rule_type": "preventive_gap",
        "required_sex": "female",
        "min_age": 40,
        "max_age": 74,
        "screening_topic": "Breast cancer screening",
        "severity": "low",
        "reason": "USPSTF recommends biennial mammography for women 40–74.",
        "recommendation": "Confirm mammography screening status.",
    },
    {
        "rule_id": "uspstf_lung_cancer_screening_gap",
        "document_id": "uspstf_preventive",
        "guideline": "USPSTF",
        "rule_type": "preventive_gap",
        "min_age": 50,
        "max_age": 80,
        "requires_smoking": True,
        "screening_topic": "Lung cancer screening (LDCT)",
        "severity": "low",
        "reason": "USPSTF recommends annual LDCT for adults 50–80 with >=20 pack-year smoking history.",
        "recommendation": "Confirm smoking history pack-years and LDCT eligibility.",
    },
    {
        "rule_id": "uspstf_statin_primary_prevention_gap",
        "document_id": "uspstf_preventive",
        "guideline": "USPSTF",
        "rule_type": "preventive_gap",
        "min_age": 40,
        "max_age": 75,
        "screening_topic": "Statin for ASCVD primary prevention",
        "severity": "low",
        "reason": "USPSTF recommends statin when ASCVD risk threshold met (requires risk calculator).",
        "recommendation": "Calculate 10-year ASCVD risk; medication list alone cannot confirm eligibility.",
    },
    {
        "rule_id": "uspstf_aspirin_primary_prevention_review",
        "document_id": "uspstf_preventive",
        "guideline": "USPSTF",
        "rule_type": "review_therapy",
        "min_age": 40,
        "max_age": 59,
        "required_any_class_keywords": ["salicylate", "platelet aggregation inhibitor"],
        "also_requires_any_ingredients": [],
        "screening_topic": "Aspirin primary prevention",
        "severity": "low",
        "reason": "USPSTF: aspirin for primary prevention requires individualized bleeding vs CV benefit assessment.",
        "recommendation": "Review aspirin for primary prevention; often discontinued in older adults without ASCVD.",
    },
]
