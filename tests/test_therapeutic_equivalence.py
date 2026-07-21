"""Therapeutic equivalence gates for Cost Plus price matching."""

from __future__ import annotations

import sqlite3

from backend.services.optimization import cost as cost_mod
from backend.services.optimization import costplus_loader
from backend.services.optimization.cost import (
    _extract_prescribed_strength,
    _strength_equals,
    is_therapeutically_equivalent,
    lookup_costplus_price,
)


def _seed_advair_rows(db_path: str) -> None:
    costplus_loader.init_costplus_table()
    conn = sqlite3.connect(db_path)
    rows = [
        (
            "advair-250",
            "Fluticasone / Salmeterol",
            "fluticasone / salmeterol",
            "Diskus",
            "250-50mcg",
            117.57,
        ),
        (
            "advair-100",
            "Fluticasone / Salmeterol",
            "fluticasone / salmeterol",
            "Diskus",
            "100-50mcg",
            95.00,
        ),
        (
            "lis-10",
            "Lisinopril",
            "lisinopril",
            "Tablet",
            "10mg",
            5.39,
        ),
        (
            "lis-hctz",
            "Lisinopril / HCTZ",
            "lisinopril / hctz",
            "Tablet",
            "10mg-12.5mg",
            5.44,
        ),
    ]
    for sku, display, active, form, strength, price in rows:
        conn.execute(
            """
            INSERT INTO costplus_products (
                external_sku, display_name, active_ingredient, medication_name,
                brand_generic, form, strength, brand_name, pack_size, quantity, unit,
                in_stock, patient_price_no_shipping, patient_price_with_shipping, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sku,
                display,
                active,
                display,
                "Generic",
                form,
                strength,
                None,
                60,
                1,
                "ea",
                1,
                price,
                price + 5,
                "2026-01-01T00:00:00+00:00",
            ),
        )
    conn.commit()
    conn.close()


def test_extract_combo_strength_from_advair_name():
    assert _extract_prescribed_strength("Advair Diskus 250-50mcg", None) == "250-50mcg"
    assert _strength_equals("250-50mcg", "250/50mcg")


def test_lookup_rejects_different_combo_strength(tmp_path, monkeypatch):
    db_path = tmp_path / "costplus.db"
    monkeypatch.setattr(cost_mod, "DB_PATH", str(db_path))
    monkeypatch.setattr(costplus_loader, "DB_PATH", str(db_path))
    _seed_advair_rows(str(db_path))
    monkeypatch.setattr(cost_mod, "ensure_costplus_products", lambda: {"refreshed": False})

    matches = lookup_costplus_price(
        "fluticasone / salmeterol",
        raw_name="Advair Diskus 250-50mcg",
        strength="250-50mcg",
        form="Diskus",
        ingredient_names=["fluticasone", "salmeterol"],
    )
    assert len(matches) == 1
    assert matches[0]["strength"] == "250-50mcg"
    assert matches[0]["patient_price_no_shipping"] == 117.57

    wrong = lookup_costplus_price(
        "fluticasone / salmeterol",
        raw_name="Advair Diskus 250-50mcg",
        strength="250-50mcg",
        form="Diskus",
        ingredient_names=["fluticasone", "salmeterol"],
    )
    assert all(m["strength"] != "100-50mcg" for m in wrong)


def test_lookup_rejects_combo_for_single_ingredient(tmp_path, monkeypatch):
    db_path = tmp_path / "costplus.db"
    monkeypatch.setattr(cost_mod, "DB_PATH", str(db_path))
    monkeypatch.setattr(costplus_loader, "DB_PATH", str(db_path))
    _seed_advair_rows(str(db_path))
    monkeypatch.setattr(cost_mod, "ensure_costplus_products", lambda: {"refreshed": False})

    matches = lookup_costplus_price(
        "lisinopril",
        raw_name="lisinopril 10 mg",
        strength="10mg",
        form="Tablet",
        ingredient_names=["lisinopril"],
    )
    assert len(matches) == 1
    assert matches[0]["active_ingredient"] == "lisinopril"
    assert not is_therapeutically_equivalent(
        {"active_ingredient": "lisinopril / hctz", "strength": "10mg-12.5mg", "form": "Tablet"},
        strength="10mg",
        form="Tablet",
        ingredient_names=["lisinopril"],
    )


def _seed_costplus_advair_diskus_row(db_path: str) -> None:
    """Shape of the real Cost Plus catalog row for Advair Diskus."""
    costplus_loader.init_costplus_table()
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        INSERT INTO costplus_products (
            external_sku, display_name, active_ingredient, medication_name,
            brand_generic, form, strength, brand_name, pack_size, quantity, unit,
            in_stock, patient_price_no_shipping, patient_price_with_shipping, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "advair-diskus-250",
            "Advair Diskus (Fluticasone / Salmeterol)",
            "advair diskus (fluticasone / salmeterol)",
            "Advair Diskus (Fluticasone / Salmeterol)",
            "Brand",
            "Aerosol Powder Inhaler",
            "250-50mcg",
            "Advair Diskus",
            60,
            1,
            "ea",
            1,
            117.57,
            122.57,
            "2026-01-01T00:00:00+00:00",
        ),
    )
    conn.commit()
    conn.close()


def test_lookup_advair_diskus_matches_costplus_catalog_form(tmp_path, monkeypatch):
    db_path = tmp_path / "costplus.db"
    monkeypatch.setattr(cost_mod, "DB_PATH", str(db_path))
    monkeypatch.setattr(costplus_loader, "DB_PATH", str(db_path))
    _seed_costplus_advair_diskus_row(str(db_path))
    monkeypatch.setattr(cost_mod, "ensure_costplus_products", lambda: {"refreshed": False})

    matches = lookup_costplus_price(
        "Advair Diskus 250-50mcg",
        raw_name="Advair Diskus 250-50mcg",
        strength="250-50mcg",
        form="Diskus",
    )
    assert len(matches) == 1
    assert matches[0]["strength"] == "250-50mcg"
    assert matches[0]["form"] == "Aerosol Powder Inhaler"
    assert matches[0]["patient_price_no_shipping"] == 117.57
