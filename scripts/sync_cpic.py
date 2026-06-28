#!/usr/bin/env python3
"""
Sync CPIC pharmacogenomics recommendations into catalogs/cpic_pharmacogenomics.json.

Fetches gene–drug recommendations from the CPIC PostgREST API
(https://api.cpicpgx.org/v1/, also available via ClinPGx). Maps them to OpenRx PGx
override rules, bumps catalog_version, and reseeds reference_db.

Usage:
    python scripts/sync_cpic.py
    python scripts/sync_cpic.py --dry-run
    OPENRX_SYNC_SKIP_RESEED=1 python scripts/sync_cpic.py
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.sync_lib import (  # noqa: E402
    CATALOGS_DIR,
    SYNC_DIR,
    bump_catalog_version,
    load_json,
    maybe_reseed,
    paginate_postgrest,
    rule_diff,
    utc_now_iso,
    write_json,
)

CATALOG_PATH = CATALOGS_DIR / "cpic_pharmacogenomics.json"
MAPPING_PATH = SYNC_DIR / "cpic_sync_mapping.json"
SKIP_CLASSIFICATIONS = {"no recommendation", "optional"}


def infer_action(text: str, default: str) -> str:
    lowered = text.lower()
    if any(
        phrase in lowered
        for phrase in (
            "use prasugrel",
            "use ticagrelor",
            "alternative p2y12",
            "alternative antidepressant",
            "non-tramadol opioid",
        )
    ):
        if "avoid" in lowered or "not recommended" in lowered:
            return "avoid_or_switch" if "opioid" in lowered else "switch_therapy"
        return "switch_therapy"
    if "contraindicated" in lowered:
        return "contraindicated"
    if "not recommended" in lowered or "do not use" in lowered:
        if "hypersensitivity" in lowered:
            return "contraindicated"
        return "avoid"
    if "avoid" in lowered:
        return "avoid"
    if "reduce" in lowered or "lower" in lowered or "decrease" in lowered or "50%" in lowered:
        return "reduce_dose"
    return default


def _text_blob(rec: dict, gene: str) -> str:
    parts = [
        str(rec.get("drugrecommendation") or ""),
        str((rec.get("phenotypes") or {}).get(gene) or ""),
        str((rec.get("allelestatus") or {}).get(gene) or ""),
        str((rec.get("lookupkey") or {}).get(gene) or ""),
    ]
    return " ".join(parts).lower()


def recommendation_matches_pair(rec: dict, pair: dict) -> bool:
    gene = pair["cpic_gene"]
    blob = _text_blob(rec, gene)

    for pattern in pair.get("allele_patterns") or []:
        if pattern.lower() in blob:
            return True

    for pattern in pair.get("phenotype_patterns") or []:
        if pattern.lower() in blob:
            return True

    phenotypes = rec.get("phenotypes") or {}
    phenotype_value = str(phenotypes.get(gene) or "").lower()
    for pattern in pair.get("phenotype_patterns") or []:
        if pattern.lower() in phenotype_value:
            return True

    return False


def is_actionable(rec: dict) -> bool:
    classification = str(rec.get("classification") or "").strip().lower()
    if classification in SKIP_CLASSIFICATIONS:
        return False
    recommendation = str(rec.get("drugrecommendation") or "").strip().lower()
    if not recommendation or recommendation == "no recommendation":
        return False
    if "per standard dosing" in recommendation and "not recommended" not in recommendation:
        return False

    status_blob = " ".join(
        str(value)
        for value in list((rec.get("allelestatus") or {}).values())
        + list((rec.get("phenotypes") or {}).values())
    ).lower()
    negative_markers = [" negative", "normal metabolizer", "no increased", "low or reduced risk"]
    if any(marker in status_blob for marker in negative_markers):
        if "not recommended" not in recommendation and "avoid" not in recommendation:
            return False
    return True


def pick_recommendation(recs: list[dict], pair: dict) -> dict | None:
    candidates = [r for r in recs if recommendation_matches_pair(r, pair) and is_actionable(r)]
    if not candidates:
        return None

    def rank(rec: dict) -> tuple[int, int]:
        classification = str(rec.get("classification") or "").lower()
        strength = 0 if classification == "strong" else 1 if classification == "moderate" else 2
        text = str(rec.get("drugrecommendation") or "").lower()
        severity = 0 if any(word in text for word in ("avoid", "not recommended", "contraindicated")) else 1
        return strength, severity

    return sorted(candidates, key=rank)[0]


def build_rule(pair: dict, rec: dict, guideline: dict | None) -> dict:
    recommendation_text = str(rec.get("drugrecommendation") or "").strip()
    guideline_name = (guideline or {}).get("name") or f"CPIC {pair['cpic_gene']}"
    guideline_url = (guideline or {}).get("url") or "https://cpicpgx.org/guidelines/"

    return {
        "rule_id": pair["rule_id"],
        "family": "pharmacogenomics",
        "source": "cpic_api",
        "cpic_recommendation_id": rec.get("id"),
        "cpic_classification": rec.get("classification"),
        "triggers": [{"type": "phenotype", "key": pair["phenotype_key"]}],
        "action": infer_action(recommendation_text, pair["default_action"]),
        "how_to_adjust": recommendation_text,
        "guideline": guideline_name,
        "reference_url": guideline_url,
        "label_section": "warnings",
        "rxclass_keywords": list(pair.get("rxclass_keywords") or []),
    }


def fetch_guidelines(api_base: str) -> dict[int, dict]:
    rows = paginate_postgrest(f"{api_base}/guideline?select=id,name,url,version,genes")
    return {int(row["id"]): row for row in rows}


def fetch_drug_recommendations(api_base: str, rxnorm_id: str) -> list[dict]:
    drug_id = f"RxNorm:{rxnorm_id}"
    encoded = drug_id.replace(":", "%3A")
    url = (
        f"{api_base}/recommendation"
        f"?drugid=eq.{encoded}"
        f"&select=id,guidelineid,drugid,drugrecommendation,classification,"
        f"phenotypes,allelestatus,lookupkey,implications,version"
    )
    return paginate_postgrest(url)


def sync_cpic(*, dry_run: bool = False) -> dict:
    mapping = load_json(MAPPING_PATH)
    api_base = os.environ.get(
        mapping.get("api_base_env", "OPENRX_CPIC_API_BASE"),
        mapping.get("api_base", "https://api.cpicpgx.org/v1"),
    ).rstrip("/")

    existing = load_json(CATALOG_PATH) if CATALOG_PATH.exists() else {"rules": []}
    before = {rule["rule_id"]: rule for rule in existing.get("rules") or []}

    guidelines = fetch_guidelines(api_base)
    built: list[dict] = []
    missing: list[str] = []

    for pair in mapping.get("pairs") or []:
        recs = fetch_drug_recommendations(api_base, pair["rxnorm_id"])
        chosen = pick_recommendation(recs, pair)
        if not chosen:
            if pair["rule_id"] in before:
                built.append(before[pair["rule_id"]])
            else:
                missing.append(pair["rule_id"])
            continue
        guideline = guidelines.get(int(chosen.get("guidelineid") or 0))
        built.append(build_rule(pair, chosen, guideline))

    after = {rule["rule_id"]: rule for rule in built}
    diff = rule_diff(before, after)

    payload = {
        "catalog_version": existing.get("catalog_version") or 0,
        "source_id": "cpic_api",
        "source_type": "override",
        "title": "CPIC pharmacogenomics recommendations (synced from api.cpicpgx.org)",
        "ttl_hours": 168,
        "api_base": api_base,
        "mapping_version": mapping.get("mapping_version"),
        "rules": sorted(built, key=lambda rule: rule["rule_id"]),
    }
    new_version = bump_catalog_version(payload)

    write_json(CATALOG_PATH, payload, dry_run=dry_run)

    summary = {
        "catalog": str(CATALOG_PATH),
        "catalog_version": new_version,
        "rule_count": len(built),
        "diff": diff,
        "missing": missing,
        "synced_at": payload["synced_at"],
    }
    print(summary)
    maybe_reseed(dry_run=dry_run)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync CPIC PGx rules into OpenRx reference catalog.")
    parser.add_argument("--dry-run", action="store_true", help="Show diff without writing or reseeding.")
    args = parser.parse_args()
    sync_cpic(dry_run=args.dry_run)


if __name__ == "__main__":
    main()
