"""
SQLite catalog for dose adjustment rules parsed from FDA DailyMed SPL labels.

No hardcoded dose bands in Python — rules are extracted from label text at seed
time or on-demand when a medication is first seen.
"""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from functools import lru_cache

from backend.data.dose_rules_catalog import CATALOG_VERSION, load_seed_ingredients
from backend.utils.sqlite_util import get_sqlite_connection

from backend.paths import resolve_db_path

DB_PATH = resolve_db_path("OPENRX_DOSE_RULES_DB", "openrx_dose_rules.db")


def init_dose_rule_db() -> None:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS dose_rule_documents (
            ingredient TEXT PRIMARY KEY,
            setid TEXT,
            title TEXT,
            reference_url TEXT,
            dosing_excerpt TEXT,
            label_sections_json TEXT,
            source TEXT,
            updated_at TEXT NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS dose_rules (
            rule_id TEXT PRIMARY KEY,
            family TEXT NOT NULL,
            rule_type TEXT NOT NULL,
            source TEXT NOT NULL,
            rule_json TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1,
            updated_at TEXT NOT NULL
        )
    """)

    cur.execute("""
        CREATE INDEX IF NOT EXISTS idx_dose_rules_family ON dose_rules(family)
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS dose_rule_meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
    """)

    conn.commit()
    try:
        cur.execute("ALTER TABLE dose_rule_documents ADD COLUMN label_sections_json TEXT")
        conn.commit()
    except sqlite3.OperationalError:
        pass
    conn.close()


def _rule_count() -> int:
    init_dose_rule_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM dose_rules WHERE active = 1")
    count = cur.fetchone()[0]
    conn.close()
    return count


def _stored_version() -> int | None:
    init_dose_rule_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT value FROM dose_rule_meta WHERE key = 'catalog_version'")
    row = cur.fetchone()
    conn.close()
    return int(row[0]) if row else None


def dose_rule_db_stats() -> dict:
    init_dose_rule_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT family, COUNT(*) FROM dose_rules WHERE active = 1 GROUP BY family")
    by_family = {row[0]: row[1] for row in cur.fetchall()}
    cur.execute("SELECT source, COUNT(*) FROM dose_rules WHERE active = 1 GROUP BY source")
    by_source = {row[0]: row[1] for row in cur.fetchall()}
    cur.execute("SELECT COUNT(*) FROM dose_rule_documents")
    doc_count = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM dose_rule_documents WHERE dosing_excerpt IS NOT NULL")
    excerpt_count = cur.fetchone()[0]
    conn.close()
    return {
        "catalog_version": _stored_version(),
        "rule_count": sum(by_family.values()),
        "by_family": by_family,
        "by_source": by_source,
        "document_count": doc_count,
        "documents_with_excerpts": excerpt_count,
        "db_path": DB_PATH,
    }


def _clear_dose_load_cache() -> None:
    _cached_dose_documents.cache_clear()
    _cached_dose_rules.cache_clear()
    _cached_dose_rule_regimen_index.cache_clear()


@lru_cache(maxsize=16)
def _cached_dose_rule_regimen_index(catalog_version: int) -> dict:
    rules = _cached_dose_rules(catalog_version, None)
    by_ingredient: dict[str, list[str]] = {}
    universal: list[str] = []
    rule_by_id: dict[str, dict] = {}
    for rule in rules:
        rule_by_id[rule["rule_id"]] = rule
        targets = (rule.get("payload") or {}).get("ingredients") or []
        if not targets:
            universal.append(rule["rule_id"])
            continue
        for target in targets:
            norm = (target or "").strip().lower()
            if not norm:
                continue
            by_ingredient.setdefault(norm, []).append(rule["rule_id"])
    return {
        "by_ingredient": by_ingredient,
        "universal": tuple(universal),
        "rule_by_id": rule_by_id,
        "target_entries": tuple((target, tuple(rule_ids)) for target, rule_ids in by_ingredient.items()),
    }


def dose_rules_for_ingredients(med_ingredients: set[str]) -> list[dict]:
    """Return dose rules matching regimen ingredients without scanning the full rule table."""
    if not med_ingredients:
        return []
    ensure_dose_rule_db()
    version = _stored_version() or 0
    index = _cached_dose_rule_regimen_index(version)
    seen: set[str] = set()
    candidates: list[dict] = []
    for rule_id in index["universal"]:
        if rule_id in seen:
            continue
        seen.add(rule_id)
        candidates.append(index["rule_by_id"][rule_id])
    for ingredient in med_ingredients:
        for rule_id in index["by_ingredient"].get(ingredient, ()):
            if rule_id in seen:
                continue
            seen.add(rule_id)
            candidates.append(index["rule_by_id"][rule_id])
        for target, rule_ids in index["target_entries"]:
            if target == ingredient:
                continue
            if target not in ingredient and ingredient not in target:
                continue
            for rule_id in rule_ids:
                if rule_id in seen:
                    continue
                seen.add(rule_id)
                candidates.append(index["rule_by_id"][rule_id])
    return candidates


@lru_cache(maxsize=1)
def _cached_dose_documents(catalog_version: int) -> dict[str, dict]:
    init_dose_rule_db()
    conn = get_sqlite_connection(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "SELECT ingredient, setid, title, reference_url, dosing_excerpt, label_sections_json, source "
        "FROM dose_rule_documents"
    )
    docs = {}
    for row in cur.fetchall():
        sections = json.loads(row[5]) if row[5] else {}
        docs[row[0]] = {
            "ingredient": row[0],
            "setid": row[1],
            "title": row[2],
            "reference_url": row[3],
            "dosing_excerpt": row[4],
            "label_sections": sections,
            "source": row[6],
        }
    return docs


@lru_cache(maxsize=16)
def _cached_dose_rules(catalog_version: int, family: str | None) -> tuple[dict, ...]:
    init_dose_rule_db()
    conn = get_sqlite_connection(DB_PATH)
    cur = conn.cursor()
    if family:
        cur.execute(
            "SELECT rule_id, family, rule_type, source, rule_json FROM dose_rules "
            "WHERE active = 1 AND family = ? ORDER BY rule_id",
            (family,),
        )
    else:
        cur.execute(
            "SELECT rule_id, family, rule_type, source, rule_json FROM dose_rules "
            "WHERE active = 1 ORDER BY family, rule_id"
        )
    rows = cur.fetchall()

    rules = []
    for rule_id, fam, rule_type, source, rule_json in rows:
        payload = json.loads(rule_json)
        rules.append({
            "rule_id": rule_id,
            "family": fam,
            "rule_type": rule_type,
            "source": source,
            "payload": payload,
        })
    return tuple(rules)


def load_dose_rules(family: str | None = None) -> list[dict]:
    ensure_dose_rule_db()
    version = _stored_version() or 0
    return list(_cached_dose_rules(version, family))


def load_dose_documents() -> dict[str, dict]:
    ensure_dose_rule_db()
    version = _stored_version() or 0
    return _cached_dose_documents(version)


def _dose_lookup_variants(ingredient: str) -> list[str]:
    """Generate dose-document keys for brand/combo/slash naming variants."""
    import re

    raw = (ingredient or "").strip().lower()
    if not raw:
        return []

    # Drop strength / form noise and brand parentheticals: "… (bactrim)".
    base = re.sub(r"\([^)]*\)", " ", raw)
    base = re.sub(
        r"\b(\d+(\.\d+)?\s*(mg|mcg|g|ml|%|meq)|tablet|capsule|oral|ds|ss)\b",
        " ",
        base,
    )
    base = re.sub(r"\s+", " ", base).strip(" /,-")

    variants: list[str] = []
    seen: set[str] = set()

    def add(value: str) -> None:
        key = re.sub(r"\s+", " ", (value or "").strip().lower()).strip(" /,-")
        if key and key not in seen:
            seen.add(key)
            variants.append(key)

    add(raw)
    add(base)
    # Slash / hyphen / "and" normalization for TMP-SMX-style combos.
    collapsed = re.sub(r"\s*/\s*", "/", base)
    spaced = re.sub(r"\s*/\s*", " / ", base)
    anded = re.sub(r"\s*/\s*", " and ", base)
    hyphen = re.sub(r"\s*/\s*", "-", base)
    for form in (collapsed, spaced, anded, hyphen):
        add(form)
        add(form.replace("-", " "))
        add(form.replace("-", " / "))

    # Brand → combo ingredient keys used in the local dose catalog.
    brand_blob = f"{raw} {base}"
    if any(token in brand_blob for token in ("bactrim", "septra", "sulfatrim", "tmp-smx", "tmp/smx")):
        add("bactrim")
        add("sulfamethoxazole / trimethoprim")
        add("sulfamethoxazole")
        add("trimethoprim")
    if "sulfamethoxazole" in base and "trimethoprim" in base:
        add("sulfamethoxazole / trimethoprim")
        add("sulfamethoxazole")
        add("trimethoprim")
        add("bactrim")

    return variants


def resolve_dose_document(
    ingredient: str,
    dose_documents: dict[str, dict] | None = None,
) -> tuple[str | None, dict]:
    """
    Resolve a medication/ingredient string to a local DailyMed dose document.

    Handles brand parentheticals, slash spacing, and TMP-SMX brand aliases so
    adaptive/pregnancy paths can use the catalog setid instead of a weak
    DailyMed search hit.
    """
    docs = dose_documents
    if docs is None:
        try:
            docs = load_dose_documents()
        except Exception:
            docs = {}
    docs = docs or {}

    for key in _dose_lookup_variants(ingredient):
        doc = docs.get(key)
        if isinstance(doc, dict) and (doc.get("setid") or doc.get("label_sections") or doc.get("dosing_excerpt")):
            return key, doc
    return None, {}


def _insert_rule(cur, rule: dict, now: str) -> None:
    cur.execute(
        """
        INSERT OR REPLACE INTO dose_rules
        (rule_id, family, rule_type, source, rule_json, active, updated_at)
        VALUES (?, ?, ?, ?, ?, 1, ?)
        """,
        (
            rule["rule_id"],
            rule["family"],
            rule["rule_type"],
            rule["source"],
            json.dumps(rule["payload"]),
            now,
        ),
    )


def _insert_document(cur, doc: dict, now: str) -> None:
    sections = doc.get("label_sections") or {}
    cur.execute(
        """
        INSERT INTO dose_rule_documents
        (ingredient, setid, title, reference_url, dosing_excerpt, label_sections_json, source, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(ingredient) DO UPDATE SET
            setid = excluded.setid,
            title = excluded.title,
            reference_url = excluded.reference_url,
            dosing_excerpt = COALESCE(excluded.dosing_excerpt, dose_rule_documents.dosing_excerpt),
            label_sections_json = COALESCE(excluded.label_sections_json, dose_rule_documents.label_sections_json),
            source = excluded.source,
            updated_at = excluded.updated_at
        """,
        (
            doc["ingredient"],
            doc.get("setid"),
            doc.get("title"),
            doc.get("reference_url"),
            doc.get("dosing_excerpt"),
            json.dumps(sections) if sections else None,
            doc.get("source", "dailymed_spl"),
            now,
        ),
    )


def ingredient_has_rules(ingredient: str) -> bool:
    init_dose_rule_db()
    ing = ingredient.lower()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "SELECT COUNT(*) FROM dose_rules WHERE active = 1 AND rule_json LIKE ?",
        (f'%"{ing}"%',),
    )
    count = cur.fetchone()[0]
    conn.close()
    return count > 0


def upsert_document_and_rules(doc: dict) -> int:
    """Store label document and parse/insert rules. Returns rules inserted."""
    from backend.services.dosing.parser import parse_dosing_excerpt

    init_dose_rule_db()
    now = datetime.now(timezone.utc).isoformat()
    ing = doc["ingredient"].lower()
    doc = {**doc, "ingredient": ing}

    rules = parse_dosing_excerpt(
        doc.get("dosing_excerpt") or "",
        ing,
        doc.get("reference_url"),
    )

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    _insert_document(cur, doc, now)

    # Replace prior SPL rules for this ingredient
    cur.execute(
        "DELETE FROM dose_rules WHERE source = 'dailymed_spl' AND rule_json LIKE ?",
        (f'%"{ing}"%',),
    )
    for rule in rules:
        _insert_rule(cur, rule, now)

    conn.commit()
    conn.close()
    _clear_dose_load_cache()
    return len(rules)


def ensure_rules_for_ingredients(ingredients: list[str]) -> None:
    """On-demand: fetch and parse DailyMed label for ingredients missing rules."""
    if os.environ.get("OPENRX_SKIP_DAILYMED_DOSE_ENRICH") == "1":
        return

    from backend.services.evidence.fda_labels import fetch_ingredient_dosing_document

    for ingredient in ingredients:
        ing = ingredient.lower().strip()
        if not ing or ingredient_has_rules(ing):
            continue
        doc = fetch_ingredient_dosing_document(ing)
        if doc:
            upsert_document_and_rules(doc)


def ensure_rules_for_medications(medications: list[dict]) -> None:
    from backend.services.clinical.allergy_detection import _get_ingredients, _normalize

    ingredients = set()
    for med in medications:
        if med.get("status") != "found":
            continue
        for ing in _get_ingredients(med):
            ingredients.add(_normalize(ing))
        generic = _normalize(med.get("generic_name") or med.get("raw_name") or "")
        if generic:
            ingredients.add(generic)
    ensure_rules_for_ingredients(sorted(ingredients))


def seed_dose_rule_db(enrich_dailymed: bool = True) -> dict:
    """Seed DB exclusively from DailyMed SPL labels."""
    init_dose_rule_db()
    now = datetime.now(timezone.utc).isoformat()

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("DELETE FROM dose_rules")

    documents: dict[str, dict] = {}
    if enrich_dailymed:
        from backend.services.evidence.fda_labels import fetch_ingredient_dosing_document

        for ingredient in load_seed_ingredients():
            doc = fetch_ingredient_dosing_document(ingredient)
            if not doc:
                continue
            documents[doc["ingredient"]] = doc
            _insert_document(cur, doc, now)
    else:
        cur.execute(
            "SELECT ingredient, setid, title, reference_url, dosing_excerpt, label_sections_json, source "
            "FROM dose_rule_documents"
        )
        for row in cur.fetchall():
            sections = json.loads(row[5]) if row[5] else {}
            documents[row[0]] = {
                "ingredient": row[0],
                "setid": row[1],
                "title": row[2],
                "reference_url": row[3],
                "dosing_excerpt": row[4],
                "label_sections": sections,
                "source": row[6],
            }

    from backend.services.dosing.parser import extract_rules_from_documents

    extracted_rules = extract_rules_from_documents(documents)
    for rule in extracted_rules:
        _insert_rule(cur, rule, now)

    total = len(extracted_rules)
    cur.execute(
        "INSERT INTO dose_rule_meta (key, value) VALUES ('catalog_version', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (str(CATALOG_VERSION),),
    )
    cur.execute(
        "INSERT INTO dose_rule_meta (key, value) VALUES ('rule_count', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (str(total),),
    )
    cur.execute(
        "INSERT INTO dose_rule_meta (key, value) VALUES ('extracted_rule_count', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (str(total),),
    )
    conn.commit()
    conn.close()
    _clear_dose_load_cache()
    return dose_rule_db_stats()


def ensure_dose_rule_db() -> None:
    init_dose_rule_db()
    version = _stored_version()
    if version != CATALOG_VERSION or _rule_count() == 0:
        seed_dose_rule_db(enrich_dailymed=os.environ.get("OPENRX_SKIP_DAILYMED_DOSE_ENRICH") != "1")
