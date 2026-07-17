"""
OpenRx Module: Reference DB

Central index for where clinical knowledge lives. Start here when asking
"where does this recommendation come from?"

CURATED (static JSON in data/reference/, editable in-repo)
---------------------------------------------------------
• contraindications/critical_contraindication_rules.json
• therapeutic_alternatives/therapeutic_alternatives.json
• catalogs/sulfonamide_allergy.json

SYNCED (API → JSON → SQLite cache; refresh via sync scripts)
-----------------------------------------------------------
• catalogs/cpic_pharmacogenomics.json (scripts/sync_cpic.py → CPIC API)
• catalogs/clinical_dose_overrides.json (geriatric, weight/BSA, pregnancy dose, Child-Pugh hepatic)
• contraindications/lactation_rules.json
• Retrieved at runtime: LactMed® (NCBI Bookshelf NBK501922) via backend/services/evidence/lactmed.py
• Retrieved at runtime: MotherToBaby fact sheets via backend/services/evidence/mothertobaby.py
• Curated MotherToBaby URL catalog: data/reference/mothertobaby/fact_sheets.json (RAG + drug-specific links)
• contraindications/pregnancy_dose_rules.json
• deprescribing/deprescribing_rules.json

DYNAMIC (runtime / separate DB, not hand-edited catalogs)
--------------------------------------------------------
• FDA renal/hepatic dose rules → dose_rule_db (parsed from DailyMed SPL)
• Findings catalog entries require evidence_metadata (see backend/services/reports/evidence_metadata.py)

NOT ENABLED
-----------
• Society guideline bundles (ADA/ACC/KDIGO) — no public sync API yet

FUTURE (RETRIEVED)
------------------
• Guideline RAG / hybrid retrieval — not wired; use CURATED until bundles exist
"""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

from backend.paths import CATALOGS_DIR, REFERENCE_DATA_DIR, SYNC_DIR
from backend.utils.sqlite_util import get_sqlite_connection

DATA_DIR = REFERENCE_DATA_DIR
MANIFEST_PATH = DATA_DIR / "reference_manifest.json"
from backend.paths import resolve_db_path

DB_PATH = resolve_db_path("OPENRX_REFERENCES_DB", "openrx_references.db")

CPIC_CATALOG_ID = "cpic_pharmacogenomics"
CLINICAL_OVERRIDE_CATALOG_ID = "clinical_dose_overrides"
SULFONAMIDE_CATALOG_ID = "sulfonamide_allergy"
CONTRAINDICATION_CATALOG_ID = "contraindication_critical"
SULFONAMIDE_GROUP_ANTIMICROBIAL = "antimicrobial_sulfonamide"
SULFONAMIDE_GROUP_NON_ANTIMICROBIAL = "non_antimicrobial_sulfonamide"

API_ONLY_NOTE = (
    "Society guideline rules removed (no public API). "
    "Clinical checks use FDA DailyMed labels and CPIC pharmacogenomics sync."
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_manifest() -> dict:
    return json.loads(MANIFEST_PATH.read_text())


def _catalog_path(filename: str) -> Path:
    return DATA_DIR / filename


def init_reference_db() -> None:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS reference_catalogs (
            catalog_id TEXT PRIMARY KEY,
            source_type TEXT NOT NULL,
            catalog_version INTEGER NOT NULL,
            title TEXT,
            ttl_hours INTEGER,
            file_name TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS reference_documents (
            document_id TEXT PRIMARY KEY,
            catalog_id TEXT NOT NULL,
            title TEXT,
            society TEXT,
            specialty TEXT,
            access TEXT,
            web_url TEXT,
            pdf_url TEXT,
            summary TEXT,
            updated_at TEXT NOT NULL
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS reference_rules (
            rule_id TEXT PRIMARY KEY,
            catalog_id TEXT NOT NULL,
            family TEXT,
            rule_type TEXT,
            severity TEXT,
            rule_json TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1,
            updated_at TEXT NOT NULL
        )
    """)
    cur.execute("""
        CREATE INDEX IF NOT EXISTS idx_reference_rules_catalog
        ON reference_rules(catalog_id)
    """)
    cur.execute("""
        CREATE INDEX IF NOT EXISTS idx_reference_rules_family
        ON reference_rules(family)
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS reference_calculators (
            calculator_id TEXT PRIMARY KEY,
            catalog_id TEXT NOT NULL,
            calculator_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS reference_crosswalks (
            group_id TEXT PRIMARY KEY,
            catalog_id TEXT NOT NULL,
            group_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS reference_heuristics (
            heuristic_key TEXT PRIMARY KEY,
            catalog_id TEXT NOT NULL,
            heuristic_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS reference_meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
    """)
    conn.commit()
    conn.close()


def _stored_catalog_version(catalog_id: str) -> int | None:
    init_reference_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "SELECT catalog_version FROM reference_catalogs WHERE catalog_id = ?",
        (catalog_id,),
    )
    row = cur.fetchone()
    conn.close()
    return int(row[0]) if row else None


def _seed_catalog(catalog_id: str, entry: dict, data: dict) -> None:
    now = _now()
    version = int(data.get("catalog_version") or data.get("manifest_version") or 1)
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.execute("DELETE FROM reference_rules WHERE catalog_id = ?", (catalog_id,))
    cur.execute("DELETE FROM reference_documents WHERE catalog_id = ?", (catalog_id,))
    cur.execute("DELETE FROM reference_calculators WHERE catalog_id = ?", (catalog_id,))
    cur.execute("DELETE FROM reference_crosswalks WHERE catalog_id = ?", (catalog_id,))
    if catalog_id == "clinical_heuristics":
        cur.execute("DELETE FROM reference_heuristics WHERE catalog_id = ?", (catalog_id,))

    cur.execute(
        """
        INSERT OR REPLACE INTO reference_catalogs
        (catalog_id, source_type, catalog_version, title, ttl_hours, file_name, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            catalog_id,
            entry.get("source_type"),
            version,
            data.get("title"),
            data.get("ttl_hours"),
            entry.get("file"),
            now,
        ),
    )

    for doc in data.get("documents") or []:
        cur.execute(
            """
            INSERT OR REPLACE INTO reference_documents
            (document_id, catalog_id, title, society, specialty, access, web_url, pdf_url, summary, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                doc["document_id"],
                catalog_id,
                doc.get("title"),
                doc.get("society"),
                doc.get("specialty"),
                doc.get("access", "free"),
                doc.get("web_url"),
                doc.get("pdf_url"),
                doc.get("summary"),
                now,
            ),
        )

    for rule in data.get("rules") or []:
        payload = dict(rule)
        cur.execute(
            """
            INSERT OR REPLACE INTO reference_rules
            (rule_id, catalog_id, family, rule_type, severity, rule_json, active, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, 1, ?)
            """,
            (
                rule["rule_id"],
                catalog_id,
                rule.get("family"),
                rule.get("rule_type"),
                rule.get("severity"),
                json.dumps(payload),
                now,
            ),
        )

    for calc_id, calc in (data.get("calculators") or {}).items():
        cur.execute(
            """
            INSERT OR REPLACE INTO reference_calculators
            (calculator_id, catalog_id, calculator_json, updated_at)
            VALUES (?, ?, ?, ?)
            """,
            (calc_id, catalog_id, json.dumps(calc), now),
        )

    for group_id, group in (data.get("groups") or {}).items():
        cur.execute(
            """
            INSERT OR REPLACE INTO reference_crosswalks
            (group_id, catalog_id, group_json, updated_at)
            VALUES (?, ?, ?, ?)
            """,
            (group_id, catalog_id, json.dumps(group), now),
        )

    for key, value in (data.get("heuristics") or {}).items():
        cur.execute(
            """
            INSERT OR REPLACE INTO reference_heuristics
            (heuristic_key, catalog_id, heuristic_json, updated_at)
            VALUES (?, ?, ?, ?)
            """,
            (key, catalog_id, json.dumps(value), now),
        )

    if data.get("seeds"):
        cur.execute(
            """
            INSERT OR REPLACE INTO reference_heuristics
            (heuristic_key, catalog_id, heuristic_json, updated_at)
            VALUES (?, ?, ?, ?)
            """,
            ("combination_seeds", catalog_id, json.dumps(data["seeds"]), now),
        )

    if data.get("intensity_mg_daily"):
        cur.execute(
            """
            INSERT OR REPLACE INTO reference_heuristics
            (heuristic_key, catalog_id, heuristic_json, updated_at)
            VALUES (?, ?, ?, ?)
            """,
            ("statin_intensity_table", catalog_id, json.dumps(data), now),
        )

    conn.commit()
    conn.close()


def _manifest_catalog_ids(manifest: dict) -> set[str]:
    return {entry["catalog_id"] for entry in manifest.get("catalogs", [])}


def _purge_orphan_catalogs(allowed_ids: set[str]) -> list[str]:
    """Remove DB rows for catalogs no longer listed in reference_manifest.json."""
    init_reference_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT catalog_id FROM reference_catalogs")
    orphans = {row[0] for row in cur.fetchall()} - allowed_ids
    if not orphans:
        conn.close()
        return []

    for catalog_id in orphans:
        cur.execute("DELETE FROM reference_rules WHERE catalog_id = ?", (catalog_id,))
        cur.execute("DELETE FROM reference_documents WHERE catalog_id = ?", (catalog_id,))
        cur.execute("DELETE FROM reference_calculators WHERE catalog_id = ?", (catalog_id,))
        cur.execute("DELETE FROM reference_crosswalks WHERE catalog_id = ?", (catalog_id,))
        cur.execute("DELETE FROM reference_heuristics WHERE catalog_id = ?", (catalog_id,))
        cur.execute("DELETE FROM reference_catalogs WHERE catalog_id = ?", (catalog_id,))

    conn.commit()
    conn.close()
    return sorted(orphans)


def _stored_manifest_version() -> str | None:
    init_reference_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT value FROM reference_meta WHERE key = 'manifest_version'")
    row = cur.fetchone()
    conn.close()
    return row[0] if row else None


def _clear_reference_caches() -> None:
    _clear_cpic_rules_cache()
    _document_index.cache_clear()
    _cached_json_catalog.cache_clear()
    _cached_clinical_catalog_stats.cache_clear()


def _json_catalog_cache_version() -> str:
    ensure_reference_db()
    stored = _stored_manifest_version()
    if stored:
        return stored
    return str(_load_manifest().get("manifest_version", 1))


@lru_cache(maxsize=32)
def _cached_json_catalog(cache_version: str, relative_path: str) -> dict:
    return json.loads(_catalog_path(relative_path).read_text())


def _load_static_catalog(relative_path: str) -> dict:
    ensure_reference_db()
    return _cached_json_catalog(_json_catalog_cache_version(), relative_path)


def seed_reference_db(force: bool = False) -> dict:
    init_reference_db()
    manifest = _load_manifest()
    allowed_ids = _manifest_catalog_ids(manifest)
    seeded = []

    for entry in manifest.get("catalogs", []):
        catalog_id = entry["catalog_id"]
        path = _catalog_path(entry["file"])
        if not path.exists():
            continue
        data = json.loads(path.read_text())
        version = int(data.get("catalog_version") or 1)
        if not force and _stored_catalog_version(catalog_id) == version:
            continue
        _seed_catalog(catalog_id, entry, data)
        seeded.append(catalog_id)

    purged = _purge_orphan_catalogs(allowed_ids)

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "INSERT OR REPLACE INTO reference_meta (key, value) VALUES ('manifest_version', ?)",
        (str(manifest.get("manifest_version", 1)),),
    )
    cur.execute(
        "INSERT OR REPLACE INTO reference_meta (key, value) VALUES ('seeded_at', ?)",
        (_now(),),
    )
    conn.commit()
    conn.close()
    _clear_reference_caches()
    return {"seeded_catalogs": seeded, "purged_catalogs": purged, "db_path": DB_PATH}


def ensure_reference_db() -> None:
    init_reference_db()
    manifest = _load_manifest()
    current_manifest_version = str(manifest.get("manifest_version", 1))

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM reference_catalogs")
    count = cur.fetchone()[0]
    conn.close()

    stored_manifest_version = _stored_manifest_version()
    if count == 0 or stored_manifest_version != current_manifest_version:
        seed_reference_db(force=True)
        return

    seed_reference_db(force=False)


@lru_cache(maxsize=1)
def _document_index() -> dict[str, dict]:
    ensure_reference_db()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("SELECT * FROM reference_documents")
    rows = {row["document_id"]: dict(row) for row in cur.fetchall()}
    conn.close()
    return rows


def load_reference_documents(catalog_id: str = "guidelines") -> list[dict]:
    ensure_reference_db()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute(
        """
        SELECT document_id, title, society, specialty, access, web_url, pdf_url, summary
        FROM reference_documents
        WHERE catalog_id = ?
        ORDER BY society, title
        """,
        (catalog_id,),
    )
    rows = [dict(row) for row in cur.fetchall()]
    conn.close()
    return rows


def load_reference_rules(
    catalog_id: str | None = None,
    family: str | None = None,
) -> list[dict]:
    ensure_reference_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    query = "SELECT rule_json FROM reference_rules WHERE active = 1"
    params: list[Any] = []
    if catalog_id:
        query += " AND catalog_id = ?"
        params.append(catalog_id)
    if family:
        query += " AND family = ?"
        params.append(family)
    query += " ORDER BY rule_id"
    cur.execute(query, params)
    rules = [json.loads(row[0]) for row in cur.fetchall()]
    conn.close()

    if catalog_id == "guidelines" or any(rule.get("document_id") for rule in rules):
        doc_index = _document_index()
        enriched = []
        for rule in rules:
            doc = doc_index.get(rule.get("document_id"), {})
            enriched.append({
                **rule,
                "reference_url": rule.get("reference_url") or doc.get("web_url"),
                "pdf_url": doc.get("pdf_url"),
                "document_title": doc.get("title"),
            })
        return enriched
    return rules


def load_calculator(calculator_id: str) -> dict | None:
    ensure_reference_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "SELECT calculator_json FROM reference_calculators WHERE calculator_id = ?",
        (calculator_id,),
    )
    row = cur.fetchone()
    conn.close()
    return json.loads(row[0]) if row else None


def load_all_calculators() -> dict[str, dict]:
    ensure_reference_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT calculator_id, calculator_json FROM reference_calculators")
    out = {cid: json.loads(payload) for cid, payload in cur.fetchall()}
    conn.close()
    return out


def load_heuristic(key: str) -> dict | None:
    ensure_reference_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "SELECT heuristic_json FROM reference_heuristics WHERE heuristic_key = ?",
        (key,),
    )
    row = cur.fetchone()
    conn.close()
    if not row:
        return None
    value = json.loads(row[0])
    return value if isinstance(value, dict) else {"value": value}


def load_heuristics() -> dict[str, Any]:
    ensure_reference_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT heuristic_key, heuristic_json FROM reference_heuristics")
    out = {key: json.loads(payload) for key, payload in cur.fetchall()}
    conn.close()
    return out


def load_crosswalk_group(group_id: str) -> dict:
    ensure_reference_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "SELECT group_json FROM reference_crosswalks WHERE group_id = ?",
        (group_id,),
    )
    row = cur.fetchone()
    conn.close()
    if not row:
        return {}
    return json.loads(row[0])


def load_crosswalk_groups() -> dict[str, dict]:
    ensure_reference_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT group_id, group_json FROM reference_crosswalks")
    out = {gid: json.loads(payload) for gid, payload in cur.fetchall()}
    conn.close()
    return out


def load_combination_seeds() -> list[dict]:
    ensure_reference_db()
    raw = load_heuristic("combination_seeds")
    if isinstance(raw, list):
        return raw
    return []


def load_sulfonamide_allergy_catalog() -> dict:
    """Static sulfonamide allergy crosswalk (antimicrobial + non-antimicrobial groups)."""
    return _load_static_catalog("catalogs/sulfonamide_allergy.json")


def load_contraindication_critical_catalog() -> dict:
    """Static high-yield contraindication rules (pregnancy, severe renal, anuria, etc.)."""
    return _load_static_catalog("contraindications/critical_contraindication_rules.json")


def load_curated_drug_interactions_catalog() -> dict:
    """Pharmacist-curated DDI pairs (Lexicomp/UpToDate-validated); supplements openFDA label scan."""
    return _load_static_catalog("interactions/curated_drug_interactions.json")


def load_class_overview_interactions_catalog() -> dict:
    """Interaction rules from ClinicalKey class overview ingest.

    Runtime matching prefers ``load_class_overview_interaction_pairs()`` which reads
    per-class JSON in ``class_overviews/classes/`` with boilerplate filtering.
    This consolidated file is kept for tooling/export compatibility.
    """
    path = DATA_DIR / "class_overviews" / "class_overview_interactions.json"
    if not path.exists():
        return {"pairs": [], "evidence_defaults": {}}
    return json.loads(path.read_text(encoding="utf-8"))


def load_class_overview_therapeutic_catalog() -> dict:
    """Therapeutic use and off-label entries from class overview ingest."""
    path = DATA_DIR / "class_overviews" / "class_overview_therapeutic_use.json"
    if not path.exists():
        return {"entries": [], "evidence_defaults": {}}
    return json.loads(path.read_text(encoding="utf-8"))


def load_class_overview_safety_catalog() -> dict:
    """Safety issue topics from class overview ingest."""
    path = DATA_DIR / "class_overviews" / "class_overview_safety.json"
    if not path.exists():
        return {"entries": [], "evidence_defaults": {}}
    return json.loads(path.read_text(encoding="utf-8"))


def load_class_overview_dosing_rules_catalog() -> dict:
    """Dosing adjustment rules derived from class overview therapeutic tables."""
    path = DATA_DIR / "class_overviews" / "class_overview_dosing_rules.json"
    if not path.exists():
        return {"rules": [], "evidence_defaults": {}}
    return json.loads(path.read_text(encoding="utf-8"))


def load_lactation_rules_catalog() -> dict:
    """Curated lactation safety rules when breastfeeding is documented."""
    return _load_static_catalog("contraindications/lactation_rules.json")


def load_pregnancy_dose_rules_catalog() -> dict:
    """Curated pregnancy dose adjustment and monitoring rules."""
    return _load_static_catalog("contraindications/pregnancy_dose_rules.json")


def load_deprescribing_rules_catalog() -> dict:
    """Curated deprescribing rules (Beers/STOPP-inspired)."""
    return _load_static_catalog("deprescribing/deprescribing_rules.json")


def load_geriatric_safety_rules_catalog() -> dict:
    """Curated geriatric safety rules (burden, fall risk, frailty)."""
    return _load_static_catalog("geriatric/geriatric_safety_rules.json")


def load_therapeutic_alternatives_catalog() -> dict:
    """Curated medication swap suggestions for contraindication and allergy findings."""
    return _load_static_catalog("therapeutic_alternatives/therapeutic_alternatives.json")


def load_guideline_routes_catalog() -> dict:
    """Curated condition → society guideline routing for RAG retrieval."""
    return _load_static_catalog("guideline_routes/guideline_routes.json")


def load_guideline_recommendation_topics_catalog() -> dict:
    """Curated structured recommendation topics keyed by guideline route_id."""
    return _load_static_catalog("guideline_routes/guideline_recommendation_topics.json")


def load_guideline_optimizer_rules_catalog() -> dict:
    """Curated medication-list guideline optimization rules keyed by condition route."""
    return _load_static_catalog("guideline_routes/guideline_optimizer_rules.json")


def load_assessment_gaps_catalog() -> dict:
    """Curated assessment gaps requiring data beyond the medication list."""
    return _load_static_catalog("guideline_routes/assessment_gaps.json")


def sulfonamide_allergy_group_ids(catalog: dict | None = None) -> list[str]:
    catalog = catalog or load_sulfonamide_allergy_catalog()
    return [
        group_id
        for group_id in (catalog.get("groups") or {})
        if group_id != "allergen_synonyms"
    ]


def load_statin_intensity_catalog() -> dict:
    ensure_reference_db()
    table = load_heuristic("statin_intensity_table")
    return table if isinstance(table, dict) else load_catalog_blob("statin_intensity")


def load_catalog_blob(catalog_id: str) -> dict:
    """Load full JSON catalog (e.g. statin intensity table)."""
    ensure_reference_db()
    manifest = _load_manifest()
    entry = next(c for c in manifest["catalogs"] if c["catalog_id"] == catalog_id)
    return _load_static_catalog(entry["file"])


def reference_db_stats() -> dict:
    ensure_reference_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    stats = {}
    for table, key in [
        ("reference_catalogs", "catalog_count"),
        ("reference_documents", "document_count"),
        ("reference_rules", "rule_count"),
        ("reference_calculators", "calculator_count"),
        ("reference_crosswalks", "crosswalk_count"),
        ("reference_heuristics", "heuristic_count"),
    ]:
        cur.execute(f"SELECT COUNT(*) FROM {table}")
        stats[key] = cur.fetchone()[0]
    conn.close()
    stats["db_path"] = DB_PATH
    manifest = _load_manifest()
    stats["access_model"] = manifest.get("access_model", "api_only")
    return stats


def _clear_cpic_rules_cache() -> None:
    _cached_cpic_rules.cache_clear()
    _cached_clinical_override_rules.cache_clear()


@lru_cache(maxsize=8)
def _cached_clinical_override_rules(catalog_version: int, family_key: str) -> tuple[dict, ...]:
    conn = get_sqlite_connection(DB_PATH)
    cur = conn.cursor()
    query = "SELECT rule_json FROM reference_rules WHERE active = 1 AND catalog_id = ?"
    params: list[Any] = [CLINICAL_OVERRIDE_CATALOG_ID]
    if family_key:
        query += " AND family = ?"
        params.append(family_key)
    query += " ORDER BY rule_id"
    cur.execute(query, params)
    return tuple(json.loads(row[0]) for row in cur.fetchall())


@lru_cache(maxsize=8)
def _cached_cpic_rules(catalog_version: int, family_key: str) -> tuple[dict, ...]:
    conn = get_sqlite_connection(DB_PATH)
    cur = conn.cursor()
    query = "SELECT rule_json FROM reference_rules WHERE active = 1 AND catalog_id = ?"
    params: list[Any] = [CPIC_CATALOG_ID]
    if family_key:
        query += " AND family = ?"
        params.append(family_key)
    query += " ORDER BY rule_id"
    cur.execute(query, params)
    rules = tuple(json.loads(row[0]) for row in cur.fetchall())
    return rules


def load_cpic_rules(family: str | None = None) -> list[dict]:
    """Load CPIC pharmacogenomics override rules from the reference cache."""
    ensure_reference_db()
    version = _stored_catalog_version(CPIC_CATALOG_ID) or 0
    return list(_cached_cpic_rules(version, family or ""))


def load_clinical_override_rules(family: str | None = None) -> list[dict]:
    """Load curated clinical dose override rules (geriatric, weight/BSA, pregnancy, hepatic)."""
    ensure_reference_db()
    version = _stored_catalog_version(CLINICAL_OVERRIDE_CATALOG_ID) or 0
    return list(_cached_clinical_override_rules(version, family or ""))


def load_all_override_rules(family: str | None = None) -> list[dict]:
    """Merge CPIC PGx rules with curated clinical override rules."""
    return load_cpic_rules(family) + load_clinical_override_rules(family)


def clinical_catalog_stats() -> dict:
    """Catalog metadata for clinical report surfaces."""
    ensure_reference_db()
    return _cached_clinical_catalog_stats(_json_catalog_cache_version())


@lru_cache(maxsize=1)
def _cached_clinical_catalog_stats(manifest_version: str) -> dict:
    stats = reference_db_stats()
    return {
        "db_path": stats["db_path"],
        "access_model": stats["access_model"],
        "catalog_count": stats["catalog_count"],
        "cpic_rule_count": len(load_cpic_rules()),
        "clinical_override_rule_count": len(load_clinical_override_rules()),
        "document_count": 0,
        "rule_count": 0,
        "documents_with_pdf": 0,
        "note": API_ONLY_NOTE,
    }
