"""Enrich clinical catalogs with ingredient RxCUIs (TTY = IN).

Covers:
  - curated interaction pairs: ingredient keywords + class-member RxCUI sets
  - contraindication / deprescribing / geriatric rules: ingredient_keywords

Class membership uses a curated ingredient roster per class keyword (more
reliable than ambiguous RxClass name search for short labels like "SSRI").
Ingredient keywords are resolved via resolve_to_ingredient().

Ingestion-time only — requires network. Re-run when catalogs change:

    python scripts/enrich_catalog_rxcuis.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.services.normalization.rxnorm import resolve_to_ingredient

_ROOT = Path(__file__).resolve().parents[1]
_REF = _ROOT / "data" / "reference"

# Curated class → representative ingredient names. Aliases share the same roster.
_CLASS_ROSTERS: dict[str, tuple[str, ...]] = {
    "ssri": (
        "sertraline", "fluoxetine", "paroxetine", "citalopram",
        "escitalopram", "fluvoxamine",
    ),
    "selective serotonin reuptake inhibitor": (
        "sertraline", "fluoxetine", "paroxetine", "citalopram",
        "escitalopram", "fluvoxamine",
    ),
    "nsaid": (
        "ibuprofen", "naproxen", "diclofenac", "celecoxib", "meloxicam",
        "indomethacin", "ketorolac", "piroxicam", "etodolac",
    ),
    "nonsteroidal anti-inflammatory": (
        "ibuprofen", "naproxen", "diclofenac", "celecoxib", "meloxicam",
        "indomethacin", "ketorolac", "piroxicam", "etodolac",
    ),
    "cyclooxygenase inhibitor": (
        "ibuprofen", "naproxen", "diclofenac", "celecoxib", "aspirin",
    ),
    "ace inhibitor": (
        "lisinopril", "enalapril", "ramipril", "benazepril", "captopril",
        "fosinopril", "quinapril", "perindopril", "trandolapril",
    ),
    "angiotensin converting enzyme inhibitor": (
        "lisinopril", "enalapril", "ramipril", "benazepril", "captopril",
        "fosinopril", "quinapril", "perindopril", "trandolapril",
    ),
    "angiotensin ii receptor antagonist": (
        "losartan", "valsartan", "olmesartan", "irbesartan", "candesartan",
        "telmisartan", "azilsartan",
    ),
    "angiotensin receptor blocker": (
        "losartan", "valsartan", "olmesartan", "irbesartan", "candesartan",
        "telmisartan", "azilsartan",
    ),
    "cyp3a4 inhibitor": (
        "clarithromycin", "erythromycin", "ketoconazole", "itraconazole",
        "voriconazole", "ritonavir", "cobicistat", "diltiazem", "verapamil",
        "grapefruit",
    ),
    "azole antifungal": (
        "fluconazole", "ketoconazole", "itraconazole", "voriconazole",
        "posaconazole",
    ),
    "macrolide antibiotic": (
        "clarithromycin", "erythromycin", "azithromycin",
    ),
    "maoi": (
        "phenelzine", "tranylcypromine", "isocarboxazid", "selegiline",
        "rasagiline", "linezolid",
    ),
    "monoamine oxidase inhibitor": (
        "phenelzine", "tranylcypromine", "isocarboxazid", "selegiline",
        "rasagiline", "linezolid",
    ),
    "opioid": (
        "oxycodone", "hydrocodone", "morphine", "fentanyl", "codeine",
        "tramadol", "hydromorphone", "methadone", "buprenorphine",
    ),
    "benzodiazepine": (
        "alprazolam", "lorazepam", "clonazepam", "diazepam", "temazepam",
        "midazolam", "oxazepam",
    ),
    "sedative": (
        "alprazolam", "lorazepam", "clonazepam", "diazepam", "zolpidem",
        "eszopiclone", "zaleplon",
    ),
}

_keyword_cache: dict[str, str | None] = {}


def _resolve_one(name: str) -> str | None:
    key = (name or "").strip().lower()
    if not key:
        return None
    if key in _keyword_cache:
        return _keyword_cache[key]
    rxcui = resolve_to_ingredient(key)
    _keyword_cache[key] = rxcui
    if not rxcui:
        print(f"    (no ingredient RxCUI for {name!r})")
    return rxcui


def _resolve_keywords(keywords: list[str]) -> list[str]:
    rxcuis: list[str] = []
    for keyword in keywords or []:
        rxcui = _resolve_one(keyword)
        if rxcui and rxcui not in rxcuis:
            rxcuis.append(rxcui)
    return rxcuis


def _resolve_class_members(keywords: list[str]) -> list[str]:
    rxcuis: list[str] = []
    for keyword in keywords or []:
        roster = _CLASS_ROSTERS.get((keyword or "").strip().lower())
        if not roster:
            print(f"    (no class roster for {keyword!r})")
            continue
        for name in roster:
            rxcui = _resolve_one(name)
            if rxcui and rxcui not in rxcuis:
                rxcuis.append(rxcui)
    return rxcuis


def _write(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def enrich_interactions() -> None:
    path = _REF / "interactions" / "curated_drug_interactions.json"
    if not path.exists():
        print("  curated DDI catalog retired — skipping interaction enrichment")
        return
    catalog = json.loads(path.read_text(encoding="utf-8"))
    enriched = 0
    for pair in catalog.get("pairs") or []:
        pair_id = pair.get("pair_id") or "?"
        print(f"  interaction {pair_id}")
        a = _resolve_keywords(pair.get("ingredient_a_keywords") or [])
        b = _resolve_keywords(pair.get("ingredient_b_keywords") or [])
        a_class = _resolve_class_members(pair.get("rxclass_a_keywords") or [])
        b_class = _resolve_class_members(pair.get("rxclass_b_keywords") or [])
        if a:
            pair["ingredient_a_rxcuis"] = a
        if b:
            pair["ingredient_b_rxcuis"] = b
        if a_class:
            pair["rxclass_a_member_rxcuis"] = a_class
        if b_class:
            pair["rxclass_b_member_rxcuis"] = b_class
        if a or b or a_class or b_class:
            enriched += 1
    _write(path, catalog)
    print(f"  → enriched {enriched}/{len(catalog.get('pairs') or [])} pairs\n")


def enrich_rules_catalog(relative: str, label: str) -> None:
    path = _REF / relative
    if not path.exists():
        print(f"  {relative} retired — skipping {label} enrichment")
        return
    catalog = json.loads(path.read_text(encoding="utf-8"))
    rules = catalog.get("rules") or []
    enriched = 0
    for rule in rules:
        keywords = rule.get("ingredient_keywords") or []
        if not keywords:
            continue
        print(f"  {label} {rule.get('rule_id') or '?'}")
        rxcuis = _resolve_keywords(keywords)
        if rxcuis:
            rule["ingredient_rxcuis"] = rxcuis
            enriched += 1
    _write(path, catalog)
    print(f"  → enriched {enriched}/{len(rules)} rules in {relative}\n")


def main() -> int:
    print("Enriching curated interactions (ingredients + class members)…")
    enrich_interactions()
    print("Enriching contraindication rules…")
    enrich_rules_catalog(
        "contraindications/critical_contraindication_rules.json",
        "contra",
    )
    print("Enriching deprescribing rules…")
    enrich_rules_catalog("deprescribing/deprescribing_rules.json", "deprescribe")
    print("Enriching geriatric rules…")
    enrich_rules_catalog("geriatric/geriatric_safety_rules.json", "geriatric")
    print(f"Keyword cache size: {len(_keyword_cache)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
