"""Cost Plus options listing and strength-filtered price lookup."""

from __future__ import annotations

import sqlite3

from backend.services.optimization import cost as cost_mod
from backend.services.optimization import costplus_loader
from backend.services.optimization.cost import (
    _catalog_base_name,
    build_cost_report,
    list_costplus_options,
    lookup_costplus_price,
)


def _seed_atorvastatin(db_path: str) -> None:
    costplus_loader.init_costplus_table()
    conn = sqlite3.connect(db_path)
    rows = [
        ("sku-10", "Atorvastatin", "atorvastatin", "10mg", 1000, 5.26),
        ("sku-20", "Atorvastatin", "atorvastatin", "20mg", 1000, 5.46),
        ("sku-40", "Atorvastatin", "atorvastatin", "40mg", 1000, 5.74),
        ("sku-80", "Atorvastatin", "atorvastatin", "80mg", 1000, 5.92),
        (
            "sku-combo",
            "Amlodipine-Atorvastatin",
            "amlodipine-atorvastatin",
            "10-20mg",
            30,
            21.7,
        ),
    ]
    for sku, display, active, strength, pack, price in rows:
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
                "Tablet",
                strength,
                "Lipitor" if active == "atorvastatin" else None,
                pack,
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


def test_list_costplus_options_returns_strengths(tmp_path, monkeypatch):
    db_path = tmp_path / "costplus.db"
    monkeypatch.setattr(cost_mod, "DB_PATH", str(db_path))
    monkeypatch.setattr(costplus_loader, "DB_PATH", str(db_path))
    _seed_atorvastatin(str(db_path))

    monkeypatch.setattr(
        cost_mod,
        "ensure_costplus_products",
        lambda: {"refreshed": False},
    )

    options = list_costplus_options("atorvastatin")
    strength_ids = {item["id"] for item in options["strengths"]}
    assert {"10mg", "20mg", "40mg", "80mg"} <= strength_ids
    # Combo products should not dominate / invent fake sole strength.
    assert "10-20mg" not in strength_ids or len(strength_ids) > 1
    assert options["auto_strength"] is None
    assert options["auto_form"] == "Tablet"
    assert {item["id"] for item in options["forms"]} == {"Tablet"}


def test_list_costplus_options_resolves_brand_to_generic(tmp_path, monkeypatch):
    db_path = tmp_path / "costplus.db"
    monkeypatch.setattr(cost_mod, "DB_PATH", str(db_path))
    monkeypatch.setattr(costplus_loader, "DB_PATH", str(db_path))
    _seed_atorvastatin(str(db_path))
    monkeypatch.setattr(
        cost_mod,
        "ensure_costplus_products",
        lambda: {"refreshed": False},
    )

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
            "lis-5",
            "Lisinopril",
            "lisinopril",
            "Lisinopril",
            "Generic",
            "Tablet",
            "5mg",
            "Prinivil",
            30,
            1,
            "ea",
            1,
            5.21,
            10.21,
            "2026-01-01T00:00:00+00:00",
        ),
    )
    conn.commit()
    conn.close()

    options = list_costplus_options("Zestril")
    strength_ids = {item["id"] for item in options["strengths"]}
    assert "5mg" in strength_ids
    matches = lookup_costplus_price("Zestril", raw_name="Zestril", brand_names=["Zestril"])
    assert matches
    assert matches[0]["display_name"] == "Lisinopril"
    assert matches[0]["patient_price_no_shipping"] == 5.21


def test_list_costplus_options_strips_embedded_strength(tmp_path, monkeypatch):
    db_path = tmp_path / "costplus.db"
    monkeypatch.setattr(cost_mod, "DB_PATH", str(db_path))
    monkeypatch.setattr(costplus_loader, "DB_PATH", str(db_path))
    _seed_atorvastatin(str(db_path))
    monkeypatch.setattr(
        cost_mod,
        "ensure_costplus_products",
        lambda: {"refreshed": False},
    )

    options = list_costplus_options("atorvastatin 20mg")
    strength_ids = {item["id"] for item in options["strengths"]}
    assert "20mg" in strength_ids
    matches = lookup_costplus_price(
        "atorvastatin 20mg",
        raw_name="atorvastatin 20mg",
        strength="20mg",
    )
    assert matches
    assert matches[0]["strength"] == "20mg"


def test_list_costplus_options_filters_by_form(tmp_path, monkeypatch):
    db_path = tmp_path / "costplus.db"
    monkeypatch.setattr(cost_mod, "DB_PATH", str(db_path))
    monkeypatch.setattr(costplus_loader, "DB_PATH", str(db_path))
    costplus_loader.init_costplus_table()
    conn = sqlite3.connect(db_path)
    rows = [
        ("sku-cream", "Clobetasol", "clobetasol", "Cream", "0.05%", 15, 12.0),
        ("sku-oint", "Clobetasol", "clobetasol", "Ointment", "0.05%", 30, 14.0),
        ("sku-cream-60", "Clobetasol", "clobetasol", "Cream", "0.05%", 60, 18.0),
    ]
    for sku, display, active, form, strength, pack, price in rows:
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
                pack,
                1,
                "g",
                1,
                price,
                price + 5,
                "2026-01-01T00:00:00+00:00",
            ),
        )
    conn.commit()
    conn.close()

    monkeypatch.setattr(
        cost_mod,
        "ensure_costplus_products",
        lambda: {"refreshed": False},
    )

    options = list_costplus_options("clobetasol")
    assert {item["id"] for item in options["forms"]} == {"Cream", "Ointment"}
    assert options["auto_form"] is None
    assert options["auto_strength"] == "0.05%"

    cream = list_costplus_options("clobetasol", form="Cream")
    assert cream["auto_form"] == "Cream"
    assert {p["pack_size"] for p in cream["packs"]} == {15, 60}
    assert all(p["form"] == "Cream" for p in cream["packs"])


def test_lookup_with_strength_prefers_matching_row(tmp_path, monkeypatch):
    db_path = tmp_path / "costplus.db"
    monkeypatch.setattr(cost_mod, "DB_PATH", str(db_path))
    monkeypatch.setattr(costplus_loader, "DB_PATH", str(db_path))
    _seed_atorvastatin(str(db_path))

    matches = lookup_costplus_price("atorvastatin", strength="20mg")
    assert matches
    assert matches[0]["strength"] == "20mg"
    assert matches[0]["patient_price_no_shipping"] == 5.46


def test_lookup_with_form_and_pack_filters(tmp_path, monkeypatch):
    db_path = tmp_path / "costplus.db"
    monkeypatch.setattr(cost_mod, "DB_PATH", str(db_path))
    monkeypatch.setattr(costplus_loader, "DB_PATH", str(db_path))
    costplus_loader.init_costplus_table()
    conn = sqlite3.connect(db_path)
    for sku, form, pack, price in (
        ("a", "Cream", 15, 10.0),
        ("b", "Cream", 60, 16.0),
        ("c", "Ointment", 15, 12.0),
    ):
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
                "Clobetasol",
                "clobetasol",
                "Clobetasol",
                "Generic",
                form,
                "0.05%",
                None,
                pack,
                1,
                "g",
                1,
                price,
                price + 5,
                "2026-01-01T00:00:00+00:00",
            ),
        )
    conn.commit()
    conn.close()

    matches = lookup_costplus_price(
        "clobetasol",
        strength="0.05%",
        form="Cream",
        pack_size=60,
    )
    assert matches
    assert matches[0]["form"] == "Cream"
    assert matches[0]["pack_size"] == 60
    assert matches[0]["patient_price_no_shipping"] == 16.0


def _sample_pricing_raw_json(sample_rows: list[tuple[str, str]]) -> str:
    import json

    return json.dumps({
        "cpd_channel": {
            "sample_pricing": [
                {
                    "sample_pack_size": label,
                    "sample_pack_price": price,
                    "sample_pack_price_total_to_patient_without_shipping": price,
                }
                for label, price in sample_rows
            ]
        }
    })


def test_list_costplus_options_uses_costplus_sample_quantities(tmp_path, monkeypatch):
    db_path = tmp_path / "costplus.db"
    monkeypatch.setattr(cost_mod, "DB_PATH", str(db_path))
    monkeypatch.setattr(costplus_loader, "DB_PATH", str(db_path))
    costplus_loader.init_costplus_table()
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        INSERT INTO costplus_products (
            external_sku, display_name, active_ingredient, medication_name,
            brand_generic, form, strength, brand_name, pack_size, quantity, unit,
            in_stock, patient_price_no_shipping, patient_price_with_shipping, raw_json, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "lis-10",
            "Lisinopril",
            "lisinopril",
            "Lisinopril",
            "Generic",
            "Tablet",
            "10mg",
            None,
            1000,
            1,
            "ea",
            1,
            5.39,
            10.39,
            _sample_pricing_raw_json([
                ("30 count", "5.39"),
                ("60 count", "5.78"),
                ("90 count", "6.18"),
            ]),
            "2026-01-01T00:00:00+00:00",
        ),
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(cost_mod, "ensure_costplus_products", lambda: {"refreshed": False})

    options = list_costplus_options("lisinopril", form="Tablet", strength="10mg")
    labels = [pack["sample_pack_size"] for pack in options["packs"]]
    assert labels == ["30 count", "60 count", "90 count"]
    assert options["packs"][0]["price_no_shipping"] == 5.39

    matches = lookup_costplus_price(
        "lisinopril",
        strength="10mg",
        form="Tablet",
        pack_size="60 count",
    )
    assert matches
    assert matches[0]["patient_price_no_shipping"] == 5.78
    assert matches[0]["selected_sample_pack_size"] == "60 count"


def test_lookup_defaults_to_30_count_when_quantity_not_provided(tmp_path, monkeypatch):
    db_path = tmp_path / "costplus.db"
    monkeypatch.setattr(cost_mod, "DB_PATH", str(db_path))
    monkeypatch.setattr(costplus_loader, "DB_PATH", str(db_path))
    costplus_loader.init_costplus_table()
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        INSERT INTO costplus_products (
            external_sku, display_name, active_ingredient, brand_generic, form, strength,
            pack_size, unit, in_stock, patient_price_no_shipping, patient_price_with_shipping,
            raw_json, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "lis-10",
            "Lisinopril",
            "lisinopril",
            "Generic",
            "Tablet",
            "10mg",
            1000,
            "ea",
            1,
            6.18,
            11.18,
            _sample_pricing_raw_json([
                ("30 count", "5.39"),
                ("60 count", "5.78"),
                ("90 count", "6.18"),
            ]),
            "2026-01-01T00:00:00+00:00",
        ),
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(cost_mod, "ensure_costplus_products", lambda: {"refreshed": False})

    matches = lookup_costplus_price("lisinopril", strength="10mg", form="Tablet")
    assert matches
    assert matches[0]["patient_price_no_shipping"] == 5.39
    assert matches[0]["selected_sample_pack_size"] == "30 count"


def test_list_costplus_options_hides_quantities_until_strength_chosen(tmp_path, monkeypatch):
    db_path = tmp_path / "costplus.db"
    monkeypatch.setattr(cost_mod, "DB_PATH", str(db_path))
    monkeypatch.setattr(costplus_loader, "DB_PATH", str(db_path))
    costplus_loader.init_costplus_table()
    conn = sqlite3.connect(db_path)
    for sku, strength, price in (
        ("hfa-45", "45-21 mcg/act", 231.63),
        ("hfa-115", "115-21 mcg/act", 292.70),
    ):
        conn.execute(
            """
            INSERT INTO costplus_products (
                external_sku, display_name, active_ingredient, medication_name,
                brand_generic, form, strength, brand_name, pack_size, quantity, unit,
                in_stock, patient_price_no_shipping, patient_price_with_shipping, raw_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sku,
                "Fluticasone-Salmeterol",
                "fluticasone-salmeterol",
                "Fluticasone-Salmeterol",
                "Generic",
                "Aerosol Inhalation",
                strength,
                None,
                12,
                1,
                "ea",
                1,
                price,
                price + 5,
                _sample_pricing_raw_json([
                    ("1 Aerosol Inhalation", str(price)),
                    ("2 Aerosol Inhalation", str(price * 2)),
                ]),
                "2026-01-01T00:00:00+00:00",
            ),
        )
    conn.commit()
    conn.close()
    monkeypatch.setattr(cost_mod, "ensure_costplus_products", lambda: {"refreshed": False})

    without_strength = list_costplus_options(
        "fluticasone salmeterol",
        form="Aerosol Inhalation",
    )
    assert without_strength["packs"] == []
    assert len(without_strength["strengths"]) == 2

    with_strength = list_costplus_options(
        "fluticasone salmeterol",
        form="Aerosol Inhalation",
        strength="115-21 mcg/act",
    )
    assert [pack["label"] for pack in with_strength["packs"]] == [
        "1 Aerosol Inhalation",
        "2 Aerosol Inhalation",
    ]
    assert all("($" not in pack["label"] for pack in with_strength["packs"])
