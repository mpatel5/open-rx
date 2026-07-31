"""Cost Plus cash pricing should resolve brands via RxNorm ingredients / brand_name."""

from __future__ import annotations

from unittest.mock import patch

from backend.services.optimization.cost import (
    _catalog_base_name,
    _pricing_name_candidates,
    build_cost_report,
    lookup_costplus_price,
)
from backend.services.reports.cost_optimization import build_medication_price_list


def test_pricing_candidates_prefer_ingredient_then_brand():
    names = _pricing_name_candidates(
        generic_name="Lipitor",
        raw_name="Lipitor",
        ingredient_names=["atorvastatin"],
        brand_names=["Lipitor"],
    )
    assert names[0].lower() == "atorvastatin"
    assert "Lipitor" in names


def test_lookup_matches_brand_name_column_when_ingredient_query_missing(tmp_path, monkeypatch):
    """Direct brand string should still hit Cost Plus brand_name (defense in depth)."""
    import sqlite3

    from backend.services.optimization import cost as cost_mod
    from backend.services.optimization import costplus_loader

    db_path = tmp_path / "costplus.db"
    monkeypatch.setattr(cost_mod, "DB_PATH", str(db_path))
    monkeypatch.setattr(costplus_loader, "DB_PATH", str(db_path))
    costplus_loader.init_costplus_table()

    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        INSERT INTO costplus_products (
            external_sku, display_name, active_ingredient, brand_name, form, strength,
            in_stock, patient_price_no_shipping, patient_price_with_shipping, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "sku-atorva-10",
            "Atorvastatin",
            "atorvastatin",
            "Lipitor",
            "tablet",
            "10mg",
            1,
            5.26,
            10.51,
            "2026-01-01T00:00:00+00:00",
        ),
    )
    conn.commit()
    conn.close()

    matches = lookup_costplus_price("Lipitor", raw_name="Lipitor")
    assert matches
    assert matches[0]["active_ingredient"] == "atorvastatin"
    assert matches[0]["patient_price_no_shipping"] == 5.26


def test_build_cost_report_uses_related_ingredient_for_brand_med():
    """Brand RxNorm rows with related.IN must price even if generic_name is still the brand."""
    med = {
        "raw_name": "Lipitor",
        "generic_name": "Lipitor",
        "term_type": "BN",
        "rxcui": "153165",
        "status": "found",
        "related": {"IN": ["atorvastatin"], "BN": ["Lipitor"]},
    }
    fake_match = {
        "display_name": "Atorvastatin",
        "active_ingredient": "atorvastatin",
        "strength": "10mg",
        "form": "tablet",
        "brand_generic": "Generic",
        "patient_price_no_shipping": 5.26,
        "patient_price_with_shipping": 10.51,
        "in_stock": 1,
        "url": "https://example.test/atorvastatin",
        "match_score": 145,
    }

    with patch(
        "backend.services.optimization.cost.ensure_costplus_products",
        return_value={"refreshed": False},
    ), patch(
        "backend.services.optimization.cost.lookup_costplus_price",
        return_value=[fake_match],
    ) as lookup:
        report = build_cost_report({"medications": [med]})

    assert lookup.called
    kwargs = lookup.call_args.kwargs
    assert "atorvastatin" in (kwargs.get("ingredient_names") or [])
    assert "Lipitor" in (kwargs.get("brand_names") or [])

    prices = build_medication_price_list(report, [med])
    assert prices[0]["has_price"] is True
    assert prices[0]["estimated_monthly_cost"] == 5.26
    assert prices[0]["prescription_kind"] == "brand"
    assert prices[0]["generic_available"] is True
    assert prices[0]["medication"] == "Lipitor 10 mg tablet"


def test_build_cost_report_prices_advair_with_strength_in_name():
    med = {
        "raw_name": "Advair Diskus 250-50mcg",
        "generic_name": None,
        "status": "not_found",
        "prescribed_strength": "250-50mcg",
    }
    with patch(
        "backend.services.optimization.cost.ensure_costplus_products",
        return_value={"refreshed": False},
    ), patch(
        "backend.services.optimization.cost.lookup_costplus_price",
        return_value=[{
            "display_name": "Advair Diskus (Fluticasone / Salmeterol)",
            "strength": "250-50mcg",
            "patient_price_no_shipping": 117.57,
            "patient_price_with_shipping": 122.57,
            "in_stock": 1,
            "match_score": 100,
        }],
    ) as lookup:
        report = build_cost_report({"medications": [med]})

    assert lookup.called
    call_kwargs = lookup.call_args.kwargs
    assert call_kwargs.get("raw_name") == "Advair Diskus 250-50mcg"
    assert report["cost_items"][0]["match_count"] == 1
    from backend.services.reports.cost_optimization import build_medication_price_list
    prices = build_medication_price_list(report)
    assert prices[0]["has_price"] is True
    assert prices[0]["estimated_monthly_cost"] == 117.57


def test_catalog_base_name_strips_strength_suffix():
    assert _catalog_base_name("Advair Diskus 250-50mcg") == "Advair Diskus"
    assert _catalog_base_name("atorvastatin 20mg") == "atorvastatin"


def test_bn_lookup_prefers_ingredient_generic_name():
    """RxNorm brand concepts should expose the ingredient as generic_name for pricing."""
    from backend.services.normalization import rxnorm

    lipitor_bn = "153165"
    atorva_in = "83367"

    def fake_get(url, params=None, timeout=None):
        class Resp:
            def raise_for_status(self):
                return None

            def json(self):
                if url.endswith("/rxcui.json"):
                    return {"idGroup": {"rxnormId": [lipitor_bn]}}
                if url.endswith("/properties.json"):
                    return {"properties": {"name": "Lipitor", "tty": "BN"}}
                if "/related.json" in url:
                    return {
                        "relatedGroup": {
                            "conceptGroup": [
                                {
                                    "tty": "IN",
                                    "conceptProperties": [
                                        {"rxcui": atorva_in, "name": "atorvastatin", "tty": "IN"},
                                    ],
                                }
                            ]
                        }
                    }
                return {}

        return Resp()

    with patch.object(rxnorm, "get_rxnorm", return_value=None), \
         patch.object(rxnorm, "get_cached", return_value=None), \
         patch.object(rxnorm, "set_cached"), \
         patch.object(rxnorm, "store_rxnorm"), \
         patch.object(rxnorm, "wait_for_rxnorm_slot"), \
         patch.object(rxnorm, "_get_drug_classes", return_value=[]), \
         patch.object(rxnorm.requests, "get", side_effect=fake_get):
        result = rxnorm.lookup_drug_name("Lipitor", full_metadata=True)

    assert result["term_type"] == "BN"
    assert result["generic_name"] == "atorvastatin"
    assert result["raw_name"] == "Lipitor"
    assert "atorvastatin" in (result.get("related") or {}).get("IN", [])
