"""Brand vs generic presentation for Cost Plus medication prices."""

from __future__ import annotations

from backend.services.reports.cost_optimization import (
    build_medication_price_list,
    classify_prescription_kind,
    format_product_label,
)


def _cost_item(
    *,
    raw_name: str,
    generic_name: str | None = None,
    best_match: dict | None = None,
    alternatives: list[dict] | None = None,
) -> dict:
    return {
        "raw_name": raw_name,
        "generic_name": generic_name,
        "source": "Cost Plus Drugs",
        "match_count": 1 if best_match else 0,
        "best_match": best_match,
        "alternatives": alternatives or [],
    }


def test_brand_patient_shows_equivalent_generic_price():
    med = {
        "raw_name": "Advair Diskus 115/21 mcg inhaler",
        "generic_name": "fluticasone / salmeterol",
        "term_type": "BN",
        "related": {"BN": ["Advair Diskus"], "IN": ["fluticasone", "salmeterol"]},
    }
    generic_match = {
        "display_name": "Fluticasone-Salmeterol",
        "strength": "115-21 mcg/act",
        "form": "Aerosol Inhalation",
        "brand_generic": "Generic",
        "price_without_shipping": 292.70,
    }
    item = _cost_item(
        raw_name=med["raw_name"],
        generic_name="fluticasone",
        best_match=generic_match,
    )
    prices = build_medication_price_list({"cost_items": [item]}, [med])
    assert prices[0]["prescription_kind"] == "brand"
    assert prices[0]["generic_available"] is True
    assert prices[0]["equivalent_generic_product"] == (
        "Fluticasone-Salmeterol 115-21 mcg/act aerosol inhalation"
    )
    assert prices[0]["estimated_monthly_cost"] == 292.70


def test_generic_patient_has_no_equivalent_section():
    med = {
        "raw_name": "Lisinopril 10 mg tablet",
        "generic_name": "lisinopril",
        "term_type": "IN",
    }
    item = _cost_item(
        raw_name=med["raw_name"],
        generic_name="lisinopril",
        best_match={
            "display_name": "Lisinopril",
            "strength": "10mg",
            "form": "Tablet",
            "brand_generic": "Generic",
            "price_without_shipping": 6.18,
        },
    )
    prices = build_medication_price_list({"cost_items": [item]}, [med])
    assert prices[0]["prescription_kind"] == "generic"
    assert prices[0]["generic_available"] is None
    assert prices[0]["equivalent_generic_product"] is None
    assert prices[0]["estimated_monthly_cost"] == 6.18


def test_brand_without_generic_or_price():
    med = {
        "raw_name": "Eliquis 5 mg tablet",
        "generic_name": "apixaban",
        "term_type": "BN",
        "related": {"BN": ["Eliquis"], "IN": ["apixaban"]},
    }
    item = _cost_item(raw_name=med["raw_name"], generic_name="apixaban", best_match=None)
    prices = build_medication_price_list({"cost_items": [item]}, [med])
    assert prices[0]["prescription_kind"] == "brand"
    assert prices[0]["generic_available"] is False
    assert prices[0]["has_price"] is False


def test_brand_without_generic_uses_branded_catalog_price():
    med = {
        "raw_name": "Eliquis 5 mg tablet",
        "generic_name": "apixaban",
        "term_type": "BN",
    }
    branded = {
        "display_name": "Eliquis",
        "strength": "5mg",
        "form": "Tablet",
        "brand_generic": "Branded",
        "price_without_shipping": 148.50,
    }
    item = _cost_item(
        raw_name=med["raw_name"],
        generic_name="apixaban",
        best_match=branded,
    )
    prices = build_medication_price_list({"cost_items": [item]}, [med])
    assert prices[0]["prescription_kind"] == "brand"
    assert prices[0]["generic_available"] is False
    assert prices[0]["equivalent_generic_product"] is None
    assert prices[0]["estimated_monthly_cost"] == 148.50


def test_classify_prescription_kind_uses_brand_map():
    assert classify_prescription_kind({"raw_name": "Zestril 5mg"}) == "brand"
    assert classify_prescription_kind({"raw_name": "lisinopril 10mg"}) == "generic"


def test_format_product_label_normalizes_strength_and_form():
    assert format_product_label("Cozaar", "100mg", "Tablet") == "Cozaar 100 mg tablet"
    assert format_product_label("Losartan", "100mg", "Tablet") == "Losartan 100 mg tablet"


def test_brand_patient_includes_form_and_quantity():
    med = {
        "raw_name": "Cozaar 100mg",
        "generic_name": "losartan",
        "term_type": "BN",
        "prescribed_strength": "100mg",
        "prescribed_form": "Tablet",
        "pack_label": "60 count",
    }
    generic_match = {
        "display_name": "Losartan",
        "strength": "100mg",
        "form": "Tablet",
        "brand_generic": "Generic",
        "price_without_shipping": 6.59,
    }
    item = _cost_item(
        raw_name=med["raw_name"],
        generic_name="losartan",
        best_match=generic_match,
    )
    prices = build_medication_price_list({"cost_items": [item]}, [med])
    assert prices[0]["medication"] == "Cozaar 100 mg tablet"
    assert prices[0]["equivalent_generic_product"] == "Losartan 100 mg tablet"
    assert prices[0]["quantity_label"] == "60 count"
    assert prices[0]["days_supply_label"] == "60-day supply"
    assert prices[0]["estimated_monthly_cost"] == 6.59


def test_review_flow_shows_days_supply_when_quantity_not_entered():
    med = {
        "raw_name": "lisinopril 10mg",
        "generic_name": "lisinopril",
        "term_type": "IN",
    }
    item = _cost_item(
        raw_name=med["raw_name"],
        generic_name="lisinopril",
        best_match={
            "display_name": "Lisinopril",
            "strength": "10mg",
            "form": "Tablet",
            "brand_generic": "Generic",
            "price_without_shipping": 6.18,
            "sample_pack_size": "30 count",
        },
    )
    prices = build_medication_price_list({"cost_items": [item]}, [med])
    assert prices[0]["quantity_label"] is None
    assert prices[0]["days_supply_label"] == "30-day supply"
