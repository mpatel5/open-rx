import json
import sqlite3
from datetime import datetime, timezone

from backend.apis.costplus import fetch_costplus_pricelist

DB_PATH = "openrx_cache.db"


def normalize_name(name: str | None) -> str:
    if not name:
        return ""

    name = name.lower().strip()

    replacements = {
        " hcl": "",
        " hydrochloride": "",
        " magnesium": "",
        " sodium": "",
        " potassium": "",
        " calcium": "",
        " delayed release": "",
        " extended release": "",
        " immediate release": "",
        " er": "",
        " xr": "",
        " dr": "",
        " ir": "",
        "(er)": "",
        "(xr)": "",
        "(dr)": "",
    }

    for old, new in replacements.items():
        name = name.replace(old, new)

    return " ".join(name.split())


def init_costplus_table():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS costplus_products (
            external_sku TEXT PRIMARY KEY,
            display_name TEXT,
            active_ingredient TEXT,
            medication_name TEXT,
            brand_generic TEXT,
            form TEXT,
            strength TEXT,
            brand_name TEXT,
            pack_size INTEGER,
            quantity INTEGER,
            unit TEXT,
            in_stock INTEGER,
            price_per_unit REAL,
            sample_pack_size TEXT,
            sample_pack_price REAL,
            patient_price_no_shipping REAL,
            patient_price_with_shipping REAL,
            url TEXT,
            raw_json TEXT,
            updated_at TEXT
        )
    """)

    cur.execute("""
        CREATE INDEX IF NOT EXISTS idx_costplus_active_ingredient
        ON costplus_products(active_ingredient)
    """)

    cur.execute("""
        CREATE INDEX IF NOT EXISTS idx_costplus_display_name
        ON costplus_products(display_name)
    """)

    conn.commit()
    conn.close()


def clear_costplus_table():
    init_costplus_table()

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.execute("DELETE FROM costplus_products")

    conn.commit()
    conn.close()


def _to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def load_costplus_products() -> int:
    init_costplus_table()
    clear_costplus_table()

    products = fetch_costplus_pricelist()
    now = datetime.now(timezone.utc).isoformat()

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    for item in products:
        channel = item.get("cpd_channel") or {}

        display_name = item.get("medication_name")
        active_ingredient = normalize_name(display_name)

        cur.execute("""
            INSERT OR REPLACE INTO costplus_products (
                external_sku,
                display_name,
                active_ingredient,
                medication_name,
                brand_generic,
                form,
                strength,
                brand_name,
                pack_size,
                quantity,
                unit,
                in_stock,
                price_per_unit,
                sample_pack_size,
                sample_pack_price,
                patient_price_no_shipping,
                patient_price_with_shipping,
                url,
                raw_json,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            item.get("external_sku"),
            display_name,
            active_ingredient,
            item.get("medication_name"),
            item.get("brand_generic"),
            item.get("form"),
            item.get("strength"),
            item.get("brand_name"),
            item.get("pack_size"),
            item.get("quantity"),
            item.get("unit"),
            1 if channel.get("in_stock") else 0,
            channel.get("price_per_unit"),
            str(item.get("sample_pack_size") or ""),
            _to_float(channel.get("sample_pack_price")),
            _to_float(channel.get("sample_pack_price_total_to_patient_without_shipping")),
            _to_float(channel.get("sample_pack_price_w_shipping_dispensing")),
            item.get("url"),
            json.dumps(item),
            now,
        ))

    conn.commit()
    conn.close()

    return len(products)


if __name__ == "__main__":
    count = load_costplus_products()
    print(f"Loaded {count} Cost Plus products.")