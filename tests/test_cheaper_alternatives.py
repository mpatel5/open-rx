"""Patient cheaper alternatives from Cost Plus + combination helpers."""

from unittest.mock import patch

from backend.services.reports.cheaper_alternatives import (
    build_cheaper_alternatives,
    discover_costplus_combination_alternatives,
)
from backend.services.reports.cost_optimization import build_cost_optimization_report

# CI has an empty Cost Plus SQLite DB (openrx_costplus.db is gitignored).
# Seed the catalog rows these unit tests need instead of relying on a local scrape.
_LISINOPRIL_HCTZ_CATALOG = [
    {
        "display_name": "Lisinopril / HCTZ",
        "active_ingredient": "lisinopril / hctz",
        "strength": "10mg-12.5mg",
        "form": "Tablet",
        "brand_generic": "Generic",
        "patient_price_no_shipping": 5.44,
        "patient_price_with_shipping": 10.69,
        "in_stock": 1,
        "url": "https://www.costplusdrugs.com/medications/lisinoprilhctz-10mg_12_5mg-tablet/",
    },
]


def _lisinopril_hctz_fixture():
    medications = [
        {
            "raw_name": "lisinopril 10 mg",
            "generic_name": "lisinopril",
            "status": "found",
            "related": {"IN": ["lisinopril"]},
        },
        {
            "raw_name": "hydrochlorothiazide 25 mg",
            "generic_name": "hydrochlorothiazide",
            "status": "found",
            "related": {"IN": ["hydrochlorothiazide"]},
        },
    ]
    cost_report = {
        "source": "Cost Plus Drugs Local Database",
        "cost_items": [
            {
                "raw_name": "lisinopril 10 mg",
                "generic_name": "lisinopril",
                "match_count": 1,
                "best_match": {
                    "display_name": "Lisinopril",
                    "price_without_shipping": 5.39,
                },
                "alternatives": [],
            },
            {
                "raw_name": "hydrochlorothiazide 25 mg",
                "generic_name": "hydrochlorothiazide",
                "match_count": 1,
                "best_match": {
                    "display_name": "Hydrochlorothiazide",
                    "price_without_shipping": 5.25,
                },
                "alternatives": [],
            },
        ],
    }
    return medications, cost_report


def test_costplus_discovers_lisinopril_hctz_combination():
    medications, cost_report = _lisinopril_hctz_fixture()
    with patch(
        "backend.services.reports.cheaper_alternatives._load_costplus_combination_rows",
        return_value=_LISINOPRIL_HCTZ_CATALOG,
    ):
        suggestions = discover_costplus_combination_alternatives(medications, cost_report)
    assert suggestions, "Expected Cost Plus Lisinopril / HCTZ combo for separate ACE + thiazide"
    top = suggestions[0]
    assert top["kind"] == "combination"
    assert "lisinopril" in " ".join(top["ingredients"]).lower()
    assert any("hctz" in i or "hydrochlorothiazide" in i for i in top["ingredients"])
    assert len(top["replaces"]) >= 2
    assert top["alternative_monthly_cost"] is not None
    assert top["estimated_monthly_savings"] is not None
    assert top["estimated_monthly_savings"] > 0


def test_build_cheaper_alternatives_patient_tone():
    medications, cost_report = _lisinopril_hctz_fixture()
    with patch(
        "backend.services.reports.cheaper_alternatives._load_costplus_combination_rows",
        return_value=_LISINOPRIL_HCTZ_CATALOG,
    ):
        report = build_cheaper_alternatives(
            medications=medications,
            cost_report=cost_report,
            combination_report={"suggestions": []},
        )
    assert report["suggestion_count"] >= 1
    assert "doctor or pharmacist" in report["headline"].lower()
    suggestion = report["suggestions"][0]
    assert "discuss with your doctor or pharmacist" in suggestion["plain_language"].lower()
    assert "switch on your own" in suggestion["discussion_note"].lower()
    assert suggestion["price_source"] == "Cost Plus Drugs"


def test_guideline_sglt2_gap_is_not_promoted_as_cost_opportunity():
    report = build_cost_optimization_report(
        cost_report={"cost_items": []},
        medications=[{"generic_name": "metformin", "status": "found"}],
        guideline_report={
            "findings": [
                {
                    "recommendation": "Consider SGLT2 inhibitor for diabetic kidney disease",
                    "rule_id": "diabetes_ckd_sglt2i_gap",
                },
            ],
        },
        patient={"conditions": ["Type 2 diabetes", "CKD"], "labs": {"egfr": 45}},
    )
    issues = [str(item.get("issue") or "") for item in report.get("opportunities") or []]
    assert not any("sglt2" in issue.lower() for issue in issues)
    assert not any(
        warning.get("code") == "guideline_gap_cannot_be_cost_evidence"
        for warning in report.get("integrity_warnings") or []
    )


def test_clinical_value_opportunities_without_economic_evidence_are_rejected():
    report = build_cost_optimization_report(
        cost_report={
            "cost_items": [
                {
                    "generic_name": "glipizide",
                    "raw_name": "Glipizide",
                    "best_match": {"price_without_shipping": 3.0},
                },
            ],
        },
        medications=[{"generic_name": "glipizide", "status": "found"}],
        patient={"conditions": ["Type 2 diabetes", "CKD"], "labs": {"egfr": 45}},
    )
    issues = [str(item.get("issue") or "") for item in report.get("opportunities") or []]
    assert not any("hypoglycemia" in issue.lower() for issue in issues)
    assert any(
        warning.get("code") == "guideline_gap_cannot_be_cost_evidence"
        for warning in report.get("integrity_warnings") or []
    )


def test_priced_opportunities_pass_canonical_validation():
    report = build_cost_optimization_report(
        cost_report={
            "cost_items": [
                {
                    "generic_name": "omeprazole",
                    "raw_name": "Omeprazole",
                    "best_match": {"display_name": "Omeprazole", "price_without_shipping": 5.0},
                },
            ],
        },
        medications=[{"generic_name": "omeprazole", "status": "found"}],
    )
    opportunities = report.get("opportunities") or []
    assert opportunities
    assert all(item.get("estimated_monthly_cost") is not None for item in opportunities)


def test_cost_optimization_report_includes_cheaper_alternatives():
    medications, cost_report = _lisinopril_hctz_fixture()
    with patch(
        "backend.services.reports.cheaper_alternatives._load_costplus_combination_rows",
        return_value=_LISINOPRIL_HCTZ_CATALOG,
    ):
        report = build_cost_optimization_report(
            cost_report=cost_report,
            medications=medications,
            combination_report={"suggestions": []},
        )
    cheaper = report.get("cheaper_alternatives") or {}
    assert cheaper.get("suggestion_count", 0) >= 1
    assert cheaper["suggestions"][0]["kind"] == "combination"


def test_same_drug_cheaper_catalog_option_requires_same_strength():
    cost_report = {
        "cost_items": [
            {
                "raw_name": "atorvastatin 40 mg",
                "generic_name": "atorvastatin",
                "match_count": 2,
                "best_match": {
                    "display_name": "Atorvastatin",
                    "strength": "40mg",
                    "price_without_shipping": 12.0,
                },
                "alternatives": [
                    {
                        "display_name": "Atorvastatin",
                        "strength": "20mg",
                        "price_without_shipping": 8.0,
                        "url": "https://www.costplusdrugs.com/medications/atorvastatin/",
                    }
                ],
            }
        ]
    }
    report = build_cheaper_alternatives(
        medications=[{
            "raw_name": "atorvastatin 40 mg",
            "generic_name": "atorvastatin",
            "status": "found",
            "related": {"IN": ["atorvastatin"]},
        }],
        cost_report=cost_report,
    )
    assert not any(item["kind"] == "same_drug" for item in report["suggestions"])


def test_same_drug_cheaper_catalog_option_at_matching_strength():
    cost_report = {
        "cost_items": [
            {
                "raw_name": "atorvastatin 40 mg",
                "generic_name": "atorvastatin",
                "match_count": 2,
                "best_match": {
                    "display_name": "Atorvastatin",
                    "strength": "40mg",
                    "price_without_shipping": 12.0,
                },
                "alternatives": [
                    {
                        "display_name": "Atorvastatin",
                        "strength": "40mg",
                        "price_without_shipping": 8.0,
                        "url": "https://www.costplusdrugs.com/medications/atorvastatin/",
                    }
                ],
            }
        ]
    }
    report = build_cheaper_alternatives(
        medications=[{
            "raw_name": "atorvastatin 40 mg",
            "generic_name": "atorvastatin",
            "status": "found",
            "related": {"IN": ["atorvastatin"]},
        }],
        cost_report=cost_report,
    )
    kinds = {item["kind"] for item in report["suggestions"]}
    assert "same_drug" in kinds
    same = next(item for item in report["suggestions"] if item["kind"] == "same_drug")
    assert same["estimated_monthly_savings"] == 4.0
    assert same["title"] == "Atorvastatin (40mg) $8/month"
