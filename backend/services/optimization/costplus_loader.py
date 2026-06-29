from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

from backend.db_cache import ttl_seconds_for_source
from backend.paths import resolve_db_path
from backend.services.evidence.costplus import fetch_costplus_pricelist

DB_PATH = resolve_db_path("OPENRX_COSTPLUS_DB", "openrx_costplus.db")
COSTPLUS_TTL_SECONDS = ttl_seconds_for_source("costplus")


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


def get_costplus_snapshot_meta() -> dict:
    """
    Return local Cost Plus catalog metadata for freshness checks.
    """
    init_costplus_table()

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.execute("SELECT COUNT(*), MAX(updated_at) FROM costplus_products")
    count, latest_updated_at = cur.fetchone()
    conn.close()

    age_seconds = None
    is_fresh = False
    ttl_seconds = COSTPLUS_TTL_SECONDS

    if latest_updated_at:
        updated = datetime.fromisoformat(latest_updated_at.replace("Z", "+00:00"))
        if updated.tzinfo is None:
            updated = updated.replace(tzinfo=timezone.utc)
        age_seconds = (datetime.now(timezone.utc) - updated).total_seconds()
        is_fresh = age_seconds < ttl_seconds

    return {
        "product_count": count or 0,
        "latest_updated_at": latest_updated_at,
        "age_seconds": age_seconds,
        "ttl_seconds": ttl_seconds,
        "is_fresh": is_fresh and (count or 0) > 0,
    }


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


def ensure_costplus_products(force: bool = False) -> dict:
    """
    Load Cost Plus prices when the local snapshot is missing or stale.
    """
    meta = get_costplus_snapshot_meta()

    if not force and meta["is_fresh"]:
        return {
            "refreshed": False,
            "product_count": meta["product_count"],
            "latest_updated_at": meta["latest_updated_at"],
            "ttl_seconds": meta["ttl_seconds"],
            "db_path": DB_PATH,
            "source": "Cost Plus Drugs Local Database",
        }

    reason = "forced refresh" if force else "missing or stale snapshot"
    print(f"  Refreshing Cost Plus catalog ({reason})...")
    count = load_costplus_products()
    refreshed_meta = get_costplus_snapshot_meta()

    return {
        "refreshed": True,
        "product_count": count,
        "latest_updated_at": refreshed_meta["latest_updated_at"],
        "ttl_seconds": refreshed_meta["ttl_seconds"],
        "db_path": DB_PATH,
        "source": "Cost Plus Drugs API",
    }


if __name__ == "__main__":
    result = ensure_costplus_products(force=True)
    print(f"Loaded {result['product_count']} Cost Plus products.")
