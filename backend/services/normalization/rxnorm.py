"""
Layer 2 — Normalization
Takes raw medication names and looks them up in the free RxNorm API.
Returns a structured JSON object with full drug metadata for each medication.

RxNorm API docs: https://lhncbc.nlm.nih.gov/RxNav/APIs/RxNormAPIs.html
No API key required — completely free and public.
"""

from __future__ import annotations

import requests
import json
import time
import re
from concurrent.futures import ThreadPoolExecutor, as_completed

from backend.db_cache import get_cached, set_cached
from backend.utils.rxnorm_rate_limit import wait_for_rxnorm_slot
from backend.pipeline.cache import (
    get_rxnorm,
    store_rxnorm,
)

from backend.services.normalization.sig_parser import parse_medication_sig

RXNORM_BASE = "https://rxnav.nlm.nih.gov/REST"

# How long to wait between API calls (be polite to the free API)
REQUEST_DELAY_SECONDS = 0.3


# ─── Main Entry Point ────────────────────────────────────────────────────────

def normalize_medications(drug_names: list[str | dict]) -> dict:
    """
    Takes raw medication strings or structured dicts from input.py.
    Returns a JSON-ready dict with full RxNorm metadata for each drug.
    """
    parsed: list[dict] = []

    for item in drug_names:
        if isinstance(item, dict):
            name = (item.get("name") or _clean_lookup_name(item.get("raw_line", ""))).strip()
            raw_line = item.get("raw_line") or name
            sig = item.get("sig") or parse_medication_sig(raw_line)
            source_name = item.get("source_name")
            name_normalized = item.get("name_normalized")
            normalization_reason = item.get("normalization_reason")
            prescribed_strength = item.get("prescribed_strength")
            prescribed_form = item.get("prescribed_form")
            prescribed_pack_size = item.get("prescribed_pack_size")
            pack_label = item.get("pack_label")
        else:
            name = item.strip()
            raw_line = name
            sig = parse_medication_sig(name)
            source_name = None
            name_normalized = None
            normalization_reason = None
            prescribed_strength = None
            prescribed_form = None
            prescribed_pack_size = None
            pack_label = None

        if not name or _should_skip_candidate(name):
            continue

        parsed.append({
            "name": name,
            "raw_line": raw_line,
            "sig": sig,
            "source_name": source_name,
            "name_normalized": name_normalized,
            "normalization_reason": normalization_reason,
            "prescribed_strength": prescribed_strength,
            "prescribed_form": prescribed_form,
            "prescribed_pack_size": prescribed_pack_size,
            "pack_label": pack_label,
        })

    lookup_by_name = _parallel_rxnorm_lookups([entry["name"] for entry in parsed])

    medications = []
    seen_ingredients = set()

    for entry in parsed:
        result = dict(lookup_by_name.get(entry["name"].lower(), {
            "raw_name": entry["name"],
            "status": "not_found",
        }))
        result["raw_name"] = entry["raw_line"]
        if entry.get("source_name"):
            result["source_name"] = entry["source_name"]
        if entry.get("name_normalized"):
            result["name_normalized"] = True
            result["normalization_reason"] = entry.get("normalization_reason")
        if entry["sig"]:
            result["sig"] = entry["sig"]
        if entry.get("prescribed_strength"):
            result["prescribed_strength"] = entry["prescribed_strength"]
        if entry.get("prescribed_form"):
            result["prescribed_form"] = entry["prescribed_form"]
        if entry.get("prescribed_pack_size") is not None and entry.get("prescribed_pack_size") != "":
            result["prescribed_pack_size"] = entry["prescribed_pack_size"]
        if entry.get("pack_label"):
            result["pack_label"] = entry["pack_label"]

        if result.get("status") != "found":
            medications.append(result)
            continue

        ingredient_key = _ingredient_dedupe_key(result)
        if ingredient_key in seen_ingredients:
            continue

        seen_ingredients.add(ingredient_key)
        medications.append(result)

    found_count = sum(1 for m in medications if m["status"] == "found")

    return {
        "total_found": found_count,
        "total_not_found": len(medications) - found_count,
        "medications": medications,
    }


def _parallel_rxnorm_lookups(names: list[str]) -> dict[str, dict]:
    """Resolve unique drug names concurrently; keys are lowercased names."""
    unique: list[str] = []
    seen: set[str] = set()
    for name in names:
        key = name.strip().lower()
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append(name)

    if not unique:
        return {}

    if len(unique) == 1:
        key = unique[0].lower()
        return {key: lookup_drug_name(unique[0])}

    results: dict[str, dict] = {}
    workers = min(8, len(unique))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(lookup_drug_name, name): name.lower() for name in unique}
        for future in as_completed(futures):
            key = futures[future]
            try:
                results[key] = future.result()
            except Exception as exc:
                results[key] = {
                    "raw_name": key,
                    "status": "not_found",
                    "error": str(exc),
                }
    return results


def _clean_lookup_name(line: str) -> str:
    name = re.split(r"\s+\d", line)[0].strip()
    return re.sub(r"[^a-zA-Z\s\-]", "", name).strip()


def _is_usable_rxnorm_result(result: dict | None, *, full_metadata: bool) -> bool:
    """Reject truncated/poisoned cache entries (e.g. {'status': 'found'} alone).

    A 'found' hit must carry an RxCUI and a usable name. Incomplete rows would
    otherwise surface as status=found with a blank generic in the UI — exactly
    the metformin failure mode.
    """
    if not isinstance(result, dict):
        return False
    status = result.get("status")
    if status == "not_found":
        return True
    if status != "found":
        return False
    if not result.get("rxcui"):
        return False
    if not (result.get("generic_name") or result.get("raw_name")):
        return False
    if full_metadata:
        # Full lookups must carry ingredient identity for RxCUI-keyed matching.
        # Legacy rows with empty related{} and no ingredient_rxcuis force a refetch.
        if result.get("ingredient_rxcuis"):
            return True
        related_in = (result.get("related") or {}).get("IN") or []
        if related_in:
            return True
        # Ingredient concepts are themselves the identity.
        if result.get("term_type") == "IN":
            return True
        return False
    return True


def _prefer_ingredient_generic_name(result: dict) -> dict:
    """Use related ingredient as generic_name for brand/clinical concepts.

    Also repairs older cache rows that stored the brand label as generic_name
    even when related.IN was present (needed for Cost Plus ingredient matching).
    """
    if not isinstance(result, dict) or result.get("status") != "found":
        return result

    tty = result.get("term_type")
    ingredients = [
        str(item).strip()
        for item in ((result.get("related") or {}).get("IN") or [])
        if str(item or "").strip()
    ]
    if not ingredients:
        return result
    if tty not in {"SCD", "SCDC", "SBD", "BPCK", "GPCK", "BN", "PIN"}:
        return result

    ingredient = ingredients[0]
    if (result.get("generic_name") or "").strip() == ingredient:
        return result

    fixed = dict(result)
    fixed["generic_name"] = ingredient
    return fixed


def lookup_drug_name(
    name: str,
    log_label: str = "RxNorm",
    *,
    full_metadata: bool = True,
) -> dict:
    """
    Cached RxNorm lookup for combination discovery and allergy resolution.
    """
    name = name.strip()
    if not name:
        return {"raw_name": name, "status": "not_found"}

    in_request = get_rxnorm(name, full_metadata=full_metadata)
    if in_request is not None and _is_usable_rxnorm_result(in_request, full_metadata=full_metadata):
        return _prefer_ingredient_generic_name(in_request)

    cache_key = f"rxnorm:lookup:{'full' if full_metadata else 'lite'}:{name.lower()}"
    cached = get_cached(cache_key, source="rxnorm")
    if cached is None and full_metadata:
        cached = get_cached(f"rxnorm:lookup:{name.lower()}", source="rxnorm")
    if cached is not None and _is_usable_rxnorm_result(cached, full_metadata=full_metadata):
        repaired = _prefer_ingredient_generic_name(cached)
        store_rxnorm(name, repaired, full_metadata=full_metadata)
        return repaired
    # Incomplete cache hit — fall through and refetch rather than trust it.

    print(f"  [{log_label}] Looking up: {name}")
    result = _prefer_ingredient_generic_name(
        _lookup_single_drug(name, full_metadata=full_metadata)
    )
    set_cached(cache_key, "rxnorm", result)
    store_rxnorm(name, result, full_metadata=full_metadata)
    wait_for_rxnorm_slot(REQUEST_DELAY_SECONDS)
    return result


def lookup_drug_names(
    names: list[str],
    log_label: str = "combo RxNorm",
    *,
    full_metadata: bool = False,
) -> list[dict]:
    """
    Look up additional drug or combination product names in RxNorm.

    Used for combination-pill brand resolution without affecting the
    primary medication list deduplication logic in normalize_medications().
    """
    cleaned = [name for name in names if name.strip()]
    if not cleaned:
        return []

    if len(cleaned) == 1:
        return [lookup_drug_name(cleaned[0], log_label=log_label, full_metadata=full_metadata)]

    results: dict[str, dict] = {}
    workers = min(8, len(cleaned))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(
                lookup_drug_name,
                name,
                log_label,
                full_metadata=full_metadata,
            ): name.lower()
            for name in cleaned
        }
        for future in as_completed(futures):
            key = futures[future]
            try:
                results[key] = future.result()
            except Exception as exc:
                results[key] = {"raw_name": key, "status": "not_found", "error": str(exc)}

    return [results[name.lower()] for name in cleaned if name.lower() in results]


def disambiguate_medication(name: str, max_candidates: int = 5) -> dict:
    """
    Ranked RxNorm candidates for patient confirmation (typo-tolerant).

    Strategy:
    1. RxNorm approximateTerm (handles Flaggyl → Flagyl, lisopril → lisinopril)
    2. RxNorm spelling suggestions, then re-resolve
    3. Local fuzzy match against common outpatient names (handles harder
       typos like mehotrate → methotrexate that RxNorm misses)
    4. Exact/approximate single lookup as last resort

    Never auto-confirms — callers must ask the patient.
    """
    query = (name or "").strip()
    if not query:
        return {"query": name or "", "tier": "unresolved", "candidates": []}

    cache_key = f"rxnorm:disambiguate:v2:{max_candidates}:{query.lower()}"
    cached = get_cached(cache_key, source="rxnorm")
    if cached is not None:
        return cached

    match_term = _match_term(query)
    candidates = _approximate_term_candidates(match_term, max_entries=max(max_candidates * 3, 10))

    if not candidates:
        for suggestion in _spelling_suggestions(match_term):
            candidates.extend(
                _approximate_term_candidates(suggestion, max_entries=max_candidates)
            )
            if candidates:
                break

    if not candidates:
        for local_name, score in _local_fuzzy_med_names(match_term, n=max_candidates):
            hit = lookup_drug_name(local_name, log_label="RxNorm fuzzy", full_metadata=False)
            if hit.get("status") == "found" and hit.get("rxcui"):
                candidates.append({
                    "rxcui": hit["rxcui"],
                    "normalized_name": hit.get("generic_name") or local_name,
                    "score": score,
                    "term_type": hit.get("term_type"),
                })

    if not candidates:
        hit = lookup_drug_name(match_term, log_label="RxNorm disambiguate", full_metadata=False)
        if hit.get("status") == "found" and hit.get("rxcui"):
            candidates = [{
                "rxcui": hit["rxcui"],
                "normalized_name": hit.get("generic_name") or hit.get("synonym") or query,
                "score": 1.0,
                "term_type": hit.get("term_type"),
            }]

    # Prefer ingredient / brand display names; drop empty / duplicate RxCUIs.
    seen: set[str] = set()
    ranked: list[dict] = []
    for item in candidates:
        rxcui = str(item.get("rxcui") or "")
        if not rxcui or rxcui in seen:
            continue
        seen.add(rxcui)
        props = _get_properties(rxcui)
        display = (props.get("name") or item.get("normalized_name") or "").strip()
        if not display or _should_skip_candidate(display):
            continue
        ranked.append({
            "rxcui": rxcui,
            "normalized_name": display,
            "score": float(item.get("score") or 0),
            "term_type": props.get("tty") or item.get("term_type"),
        })
        if len(ranked) >= max_candidates:
            break
        wait_for_rxnorm_slot(REQUEST_DELAY_SECONDS)

    if not ranked:
        result = {"query": query, "tier": "unresolved", "candidates": []}
    else:
        top = ranked[0]
        query_l = match_term.lower()
        top_l = top["normalized_name"].lower()
        if top_l == query_l:
            tier = "needs_confirmation"
        else:
            tier = "disambiguation"
        result = {"query": query, "tier": tier, "candidates": ranked}

    set_cached(cache_key, "rxnorm", result)
    return result


def _match_term(name: str) -> str:
    """Strip trailing dose/sig so matching focuses on the drug token(s)."""
    cleaned = re.sub(
        r"\b\d+(?:\.\d+)?\s*(mg|mcg|g|ml|units?|iu)\b.*$",
        "",
        name.strip(),
        flags=re.I,
    ).strip(" ,;-")
    return cleaned or name.strip()


def _spelling_suggestions(term: str) -> list[str]:
    cache_key = f"rxnorm:spell:{term.strip().lower()}"
    cached = get_cached(cache_key, source="rxnorm")
    if cached is not None:
        return cached.get("suggestions") or []

    url = f"{RXNORM_BASE}/spellingsuggestions.json"
    try:
        wait_for_rxnorm_slot(REQUEST_DELAY_SECONDS)
        response = requests.get(url, params={"name": term}, timeout=10)
        response.raise_for_status()
        data = response.json()
    except requests.RequestException as exc:
        print(f"    Warning: spelling suggestions failed for '{term}': {exc}")
        set_cached(cache_key, "rxnorm", {"suggestions": []})
        return []

    raw = ((data.get("suggestionGroup") or {}).get("suggestionList") or {}).get("suggestion") or []
    if isinstance(raw, str):
        raw = [raw]
    suggestions = [s.strip() for s in raw if isinstance(s, str) and s.strip()]
    set_cached(cache_key, "rxnorm", {"suggestions": suggestions})
    return suggestions


# Common outpatient / specialty names for last-resort fuzzy rescue when RxNorm
# approximateTerm and spelling APIs both miss (e.g. mehotrate → methotrexate).
_COMMON_MED_NAMES = (
    "acetaminophen", "albuterol", "allopurinol", "alprazolam", "amiodarone",
    "amlodipine", "amoxicillin", "apixaban", "aspirin", "atenolol", "atorvastatin",
    "azithromycin", "baclofen", "budesonide", "bumetanide", "buspirone",
    "canagliflozin", "captopril", "carbamazepine", "carvedilol", "celecoxib",
    "cetirizine", "chlorthalidone", "citalopram", "clopidogrel", "cyclobenzaprine",
    "dapagliflozin", "diazepam", "digoxin", "diltiazem", "doxycycline", "duloxetine",
    "empagliflozin", "enalapril", "escitalopram", "esomeprazole", "estradiol",
    "ezetimibe", "famotidine", "fentanyl", "fexofenadine", "finasteride", "fluoxetine",
    "fluticasone", "furosemide", "gabapentin", "glipizide", "hydrochlorothiazide",
    "hydrocodone", "hydroxyzine", "ibuprofen", "insulin", "isosorbide", "ketorolac",
    "labetalol", "lansoprazole", "levothyroxine", "lisinopril", "lithium", "loratadine",
    "lorazepam", "losartan", "meloxicam", "metformin", "methotrexate", "metoprolol",
    "montelukast", "morphine", "naproxen", "nifedipine", "nitrofurantoin", "nitroglycerin",
    "omeprazole", "ondansetron", "oxycodone", "pantoprazole", "paroxetine", "phentermine",
    "phenytoin", "pioglitazone", "potassium", "pravastatin", "prednisone", "pregabalin",
    "propranolol", "quetiapine", "ramipril", "ranitidine", "risperidone", "rivaroxaban",
    "rosuvastatin", "sertraline", "sildenafil", "simvastatin", "sitagliptin", "spironolactone",
    "sumatriptan", "tamsulosin", "tramadol", "trazodone", "valsartan", "venlafaxine",
    "verapamil", "warfarin", "zolpidem", "flagyl", "metronidazole", "sulfamethoxazole",
    "trimethoprim", "augmentin", "amoxicillin-clavulanate",
)


def _local_fuzzy_med_names(term: str, n: int = 5) -> list[tuple[str, float]]:
    import difflib

    query = term.strip().lower()
    if len(query) < 4:
        return []
    # Prefer close spelling matches; cutoff 0.55 catches mehotrate→methotrexate (~0.7).
    matches = difflib.get_close_matches(query, _COMMON_MED_NAMES, n=n, cutoff=0.55)
    scored: list[tuple[str, float]] = []
    for name in matches:
        ratio = difflib.SequenceMatcher(None, query, name).ratio()
        scored.append((name, round(ratio, 4)))
    scored.sort(key=lambda item: item[1], reverse=True)
    return scored


def _approximate_term_candidates(term: str, max_entries: int = 10) -> list[dict]:
    """Call RxNorm approximateTerm and return scored unique RxCUI rows."""
    cache_key = f"rxnorm:approxTerm:{max_entries}:{term.strip().lower()}"
    cached = get_cached(cache_key, source="rxnorm")
    if cached is not None:
        return cached.get("candidates") or []

    url = f"{RXNORM_BASE}/approximateTerm.json"
    params = {"term": term, "maxEntries": max_entries}
    try:
        wait_for_rxnorm_slot(REQUEST_DELAY_SECONDS)
        response = requests.get(url, params=params, timeout=10)
        response.raise_for_status()
        data = response.json()
    except requests.RequestException as exc:
        print(f"    Warning: approximateTerm failed for '{term}': {exc}")
        set_cached(cache_key, "rxnorm", {"candidates": []})
        return []

    raw = (data.get("approximateGroup") or {}).get("candidate") or []
    if isinstance(raw, dict):
        raw = [raw]

    # approximateTerm scores are larger = better; normalize to 0–1 relative to top.
    parsed: list[dict] = []
    for row in raw:
        rxcui = row.get("rxcui")
        if not rxcui:
            continue
        try:
            score = float(row.get("score") or 0)
        except (TypeError, ValueError):
            score = 0.0
        parsed.append({
            "rxcui": str(rxcui),
            "normalized_name": row.get("name"),
            "score": score,
        })

    if parsed:
        top_score = max(item["score"] for item in parsed) or 1.0
        for item in parsed:
            item["score"] = round(item["score"] / top_score, 4)

    set_cached(cache_key, "rxnorm", {"candidates": parsed})
    return parsed


BAD_CANDIDATES = {
    "capsul", "capsule", "capsules", "tablet", "tablets", "tabler",
    "inhaler", "inhale", "mouth", "oral", "nasal spray", "spray",
    "nasal", "allergy", "symptoms", "breakfast", "bedtime",
    "stomach", "empty stomach", "meals", "wheezing", "puffs",
    "nostril", "before", "needed", "daily", "morning", "evening",
}


def _should_skip_candidate(name: str) -> bool:
    return name.strip().lower() in BAD_CANDIDATES


def _ingredient_dedupe_key(med: dict) -> str:
    related = med.get("related", {})
    ingredients = related.get("IN", [])
    if ingredients:
        return ingredients[0].strip().lower()
    generic = (med.get("generic_name") or med.get("raw_name") or "").strip().lower()
    return generic or str(med.get("rxcui"))


# ─── RxNorm API Calls ─────────────────────────────────────────────────────────

def _lookup_single_drug(raw_name: str, *, full_metadata: bool = True) -> dict:
    """
    Full lookup pipeline for one drug name:
    1. Get RxCUI (the unique ID RxNorm assigns to every drug)
    2. Get basic properties (generic name, drug type)
    3. Get drug classes (e.g. "Biguanides" for Metformin) — skipped when lite
    4. Get available strengths and forms
    """
    rxcui = _get_rxcui(raw_name)

    if not rxcui:
        return {
            "raw_name": raw_name,
            "rxcui": None,
            "status": "not_found",
            "note": "No match found in RxNorm. Check spelling or try the generic name."
        }

    properties = _get_properties(rxcui)
    if full_metadata:
        drug_classes = _get_drug_classes(rxcui)
        related_drugs = _get_related(rxcui)
    else:
        drug_classes = []
        related_drugs = _get_related(rxcui, tty="IN")

    ingredient_rxcuis = _get_ingredient_rxcuis(rxcui)
    concept_name = properties.get("name")
    # Prefer the ingredient name for display when RxNorm resolved a clinical
    # drug / pack (SCD/SCDC/SBD) — clinicians expect "metformin", not the
    # strength-qualified concept string. Fall back to concept name, then raw.
    ingredient_names = related_drugs.get("IN") or []
    tty = properties.get("tty")
    # Prefer ingredient for clinical packs AND brand concepts (BN). Cost Plus and
    # most downstream matchers key on generic active ingredient, not brand label.
    # raw_name keeps what the user typed (e.g. "Lipitor"); related.BN keeps brands.
    if tty in {"SCD", "SCDC", "SBD", "BPCK", "GPCK", "BN", "PIN"} and ingredient_names:
        display_generic = ingredient_names[0]
    else:
        display_generic = concept_name or (ingredient_names[0] if ingredient_names else None)

    # Ingredient concepts are their own identity when related.IN is empty.
    if not ingredient_rxcuis and tty == "IN" and rxcui:
        ingredient_rxcuis = [rxcui]
    if tty == "IN" and not ingredient_names and display_generic:
        related_drugs = {**related_drugs, "IN": [display_generic]}

    return {
        "raw_name": raw_name,
        "rxcui": rxcui,
        "status": "found",
        "generic_name": display_generic,
        "synonym": properties.get("synonym"),
        "term_type": tty,       # e.g. "IN" = ingredient, "BN" = brand name
        "related_concepts": drug_classes,             # e.g. ["Biguanides", "Antidiabetic Agents"]
        "related": related_drugs,                 # brand names, ingredients, clinical forms
        # Canonical ingredient identity (TTY=IN RxCUIs) — what constraint
        # stores should key on instead of normalized name strings.
        "ingredient_rxcuis": ingredient_rxcuis,
    }


def _get_rxcui(drug_name: str) -> str | None:
    """
    Step 1: Find the RxCUI for a drug name.

    Strategy:
    1. Try exact lookup first.
    2. Prefer exact ingredient match.
    3. Use approximate matching only as fallback.
    """
    exact = _get_exact_rxcui(drug_name)
    if exact:
        return exact

    return _get_approximate_rxcui(drug_name)


def _get_exact_rxcui(drug_name: str) -> str | None:
    cache_key = f"rxnorm:rxcui:exact:{drug_name.strip().lower()}"
    cached = get_cached(cache_key, source="rxnorm")
    if cached is not None:
        return cached.get("rxcui")

    url = f"{RXNORM_BASE}/rxcui.json"
    params = {
        "name": drug_name,
    }

    try:
        response = requests.get(url, params=params, timeout=10)
        response.raise_for_status()
        data = response.json()
        ids = data.get("idGroup", {}).get("rxnormId", [])

        if not ids:
            set_cached(cache_key, "rxnorm", {"rxcui": None})
            return None

        normalized_query = drug_name.strip().lower()
        _prefetch_properties(ids)

        for rxcui in ids:
            props = _get_properties(rxcui)
            rx_name = (props.get("name") or "").strip().lower()
            tty = props.get("tty")

            if rx_name == normalized_query and tty == "IN":
                set_cached(cache_key, "rxnorm", {"rxcui": rxcui})
                return rxcui

        for rxcui in ids:
            props = _get_properties(rxcui)
            rx_name = (props.get("name") or "").strip().lower()

            if rx_name == normalized_query:
                set_cached(cache_key, "rxnorm", {"rxcui": rxcui})
                return rxcui

        set_cached(cache_key, "rxnorm", {"rxcui": ids[0]})
        return ids[0]

    except requests.RequestException as e:
        print(f"    Warning: Exact RxNorm lookup failed for '{drug_name}': {e}")
        return None


def _get_approximate_rxcui(drug_name: str) -> str | None:
    cache_key = f"rxnorm:rxcui:approx:{drug_name.strip().lower()}"
    cached = get_cached(cache_key, source="rxnorm")
    if cached is not None:
        return cached.get("rxcui")

    url = f"{RXNORM_BASE}/rxcui.json"
    params = {
        "name": drug_name,
        "search": 1,
    }

    try:
        response = requests.get(url, params=params, timeout=10)
        response.raise_for_status()
        data = response.json()
        ids = data.get("idGroup", {}).get("rxnormId", [])

        if not ids:
            set_cached(cache_key, "rxnorm", {"rxcui": None})
            return None

        normalized_query = drug_name.strip().lower()
        _prefetch_properties(ids)

        for rxcui in ids:
            props = _get_properties(rxcui)
            rx_name = (props.get("name") or "").strip().lower()

            if rx_name == normalized_query:
                set_cached(cache_key, "rxnorm", {"rxcui": rxcui})
                return rxcui

        set_cached(cache_key, "rxnorm", {"rxcui": ids[0]})
        return ids[0]

    except requests.RequestException as e:
        print(f"    Warning: Approximate RxNorm lookup failed for '{drug_name}': {e}")
        return None


def prefetch_rxnorm_metadata(
    rxcuis: list[str],
    *,
    full_metadata: bool = True,
    related_tty: str = "IN+BN+SCD+SBD",
) -> None:
    """
    Fetch uncached RxNorm properties, related concepts, and classes for many RxCUIs.

    RxNorm REST has no multi-RxCUI batch endpoint; this dedupes IDs and fills
    SQLite cache sequentially (used by warm_api_cache and disambiguation).
    """
    unique: list[str] = []
    seen: set[str] = set()
    for rxcui in rxcuis:
        if rxcui and rxcui not in seen:
            seen.add(rxcui)
            unique.append(rxcui)

    _prefetch_properties(unique)

    tty = related_tty if full_metadata else "IN"
    for rxcui in unique:
        cache_key = f"rxnorm:related:{rxcui}:{tty}"
        if get_cached(cache_key, source="rxnorm") is None:
            _get_related(rxcui, tty=tty)
            wait_for_rxnorm_slot(REQUEST_DELAY_SECONDS)

    if not full_metadata:
        return

    for rxcui in unique:
        cache_key = f"rxnorm:classes:v2:{rxcui}"
        if get_cached(cache_key, source="rxnorm") is None:
            _get_drug_classes(rxcui)
            wait_for_rxnorm_slot(REQUEST_DELAY_SECONDS)


def _prefetch_properties(rxcuis: list[str]) -> None:
    """Warm properties cache for candidate RxCUIs before disambiguation loops."""
    seen: set[str] = set()
    for rxcui in rxcuis:
        if not rxcui or rxcui in seen:
            continue
        seen.add(rxcui)
        cache_key = f"rxnorm:properties:{rxcui}"
        if get_cached(cache_key, source="rxnorm") is None:
            _get_properties(rxcui)
            wait_for_rxnorm_slot(REQUEST_DELAY_SECONDS)


def _get_properties(rxcui: str) -> dict:
    """
    Step 2: Get basic properties for a known RxCUI.
    Returns name, synonym, term type (brand vs generic vs ingredient).
    """
    cache_key = f"rxnorm:properties:{rxcui}"
    cached = get_cached(cache_key, source="rxnorm")
    if cached is not None:
        return cached

    url = f"{RXNORM_BASE}/rxcui/{rxcui}/properties.json"

    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        data = response.json()
        properties = data.get("properties", {})
        set_cached(cache_key, "rxnorm", properties)
        return properties
    except requests.RequestException:
        return {}


# Pharmacologic / chemical / therapeutic class types only.
# DISEASE (Pregnancy, Hypertension, Drug Hypersensitivity), PE, and PK are not drug classes.
_DRUG_CLASS_TYPES = frozenset({"MOA", "EPC", "CHEM", "TC", "VA"})
# CHEM has_ingredient is the drug itself, not a class patients should be asked about.
_CHEM_INGREDIENT_RELAS = frozenset({"has_ingredient", "has_active_moiety"})


def _is_pharmacologic_class_entry(entry: dict) -> bool:
    """Keep MED-RT rows that look like drug classes, not disease/PE tags."""
    item = entry.get("rxclassMinConceptItem") or {}
    class_type = str(item.get("classType") or "").strip().upper()
    if class_type not in _DRUG_CLASS_TYPES:
        return False
    rela = str(entry.get("rela") or "").strip().lower()
    if class_type == "CHEM" and rela in _CHEM_INGREDIENT_RELAS:
        return False
    return bool(item.get("className"))


def _get_drug_classes(rxcui: str) -> list[str]:
    """
    Step 3: Get the drug class(es) for this medication.
    Example: Lisinopril → ["Angiotensin-converting Enzyme Inhibitors"]
    Uses MED-RT via RxClass API. Excludes DISEASE / PE / PK tags and CHEM ingredients.
    """
    cache_key = f"rxnorm:classes:v2:{rxcui}"
    cached = get_cached(cache_key, source="rxnorm")
    if cached is not None:
        return cached

    url = f"https://rxnav.nlm.nih.gov/REST/rxclass/class/byRxcui.json"
    params = {
        "rxcui": rxcui,
        "relaSource": "MEDRT"   # MED-RT is the modern drug class system
    }

    try:
        response = requests.get(url, params=params, timeout=10)
        response.raise_for_status()
        data = response.json()
        classes = data.get("rxclassDrugInfoList", {}).get("rxclassDrugInfo", [])
        result = sorted({
            c["rxclassMinConceptItem"]["className"]
            for c in classes
            if _is_pharmacologic_class_entry(c)
        })
        set_cached(cache_key, "rxnorm", result)
        return result
    except requests.RequestException:
        return []


def _fetch_related_single_tty(rxcui: str, tty: str) -> dict | None:
    """Fetch one TTY from /related.json. None = network/HTTP failure (do not cache)."""
    url = f"{RXNORM_BASE}/rxcui/{rxcui}/related.json"
    try:
        response = requests.get(url, params={"tty": tty}, timeout=10)
        response.raise_for_status()
        data = response.json()
    except requests.RequestException:
        return None

    related: dict = {}
    groups = data.get("relatedGroup", {}).get("conceptGroup", [])
    for group in groups:
        group_tty = group.get("tty")
        concepts = group.get("conceptProperties", [])
        if concepts:
            related[group_tty] = [c.get("name") for c in concepts if c.get("name")]
    return related


def _get_related(rxcui: str, tty: str = "IN+BN+SCD+SBD") -> dict:
    """
    Step 4: Get related drug concepts — brand names, ingredients, clinical forms.
    This tells us if a brand-name drug was entered and what its generic form is.

    RxNav rejects multi-TTY ``tty`` query values (HTTP 400). Request each TTY
    separately and merge; per-TTY results are cached to avoid repeat round-trips.
    """
    cache_key = f"rxnorm:related:{rxcui}:{tty}"
    cached = get_cached(cache_key, source="rxnorm")
    if cached is not None:
        return cached

    ttys = [part.strip() for part in (tty or "").split("+") if part.strip()]
    if not ttys:
        return {}

    related: dict = {}
    any_success = False
    for single_tty in ttys:
        single_key = f"rxnorm:related:{rxcui}:{single_tty}"
        single_cached = get_cached(single_key, source="rxnorm")
        if single_cached is not None:
            part = single_cached
            any_success = True
        else:
            part = _fetch_related_single_tty(rxcui, single_tty)
            if part is None:
                continue
            set_cached(single_key, "rxnorm", part)
            any_success = True
        for group_tty, names in part.items():
            related[group_tty] = names

    # Only cache the combined key when at least one TTY fetch succeeded so
    # transient failures can be retried.
    if any_success:
        set_cached(cache_key, "rxnorm", related)
    return related


def get_allrelated_concepts(rxcui: str, tty: str = "MIN+SCD+SBD") -> list[dict]:
    """
    RxNorm graph traversal: fetch related combination/clinical concepts.

    Used to discover multi-ingredient products (3+ active ingredients) without
    relying on a hardcoded pair list.
    """
    cache_key = f"rxnorm:allrelated:{rxcui}:{tty}"
    cached = get_cached(cache_key, source="rxnorm")
    if cached is not None:
        return cached

    url = f"{RXNORM_BASE}/rxcui/{rxcui}/allrelated.json"
    params = {"tty": tty}

    try:
        response = requests.get(url, params=params, timeout=10)
        response.raise_for_status()
        data = response.json()
    except requests.RequestException:
        set_cached(cache_key, "rxnorm", [])
        return []

    concepts = []
    for group in data.get("allRelatedGroup", {}).get("conceptGroup", []):
        group_tty = group.get("tty")
        for concept in group.get("conceptProperties", []):
            concepts.append({
                "rxcui": concept.get("rxcui"),
                "name": concept.get("name"),
                "tty": group_tty,
            })

    set_cached(cache_key, "rxnorm", concepts)
    wait_for_rxnorm_slot(REQUEST_DELAY_SECONDS)
    return concepts


def resolve_to_ingredient(name: str) -> str | None:
    """Resolve a medication name to its ingredient-level RxCUI (TTY = IN).

    Constraint stores key on ingredient RxCUIs, but raw names resolve to
    whatever concept matches — "Coumadin" hits a brand (BN), "warfarin 5 mg
    tablet" a clinical drug (SCD). This always walks the resolved concept up
    to its ingredient so patient med entries and label-derived constraints
    key on the same RxCUI; otherwise findings silently never fire.

    Returns None (never raises) on no-match, network failure, or malformed
    response. Definitive no-matches are cached; transient failures are not.

    For med-list entry and knowledge-base ingestion only — never call in bulk
    at request time (each uncached name costs up to two network round-trips).
    """
    name = (name or "").strip()
    if not name:
        return None
    try:
        rxcui = _get_rxcui(name)
        if not rxcui:
            return None
        return _get_ingredient_rxcui(rxcui)
    except Exception:
        return None


def _get_ingredient_rxcui(rxcui: str) -> str | None:
    """Return the first ingredient (TTY=IN) RxCUI related to a concept."""
    rxcuis = _get_ingredient_rxcuis(rxcui)
    return rxcuis[0] if rxcuis else None


def _get_ingredient_rxcuis(rxcui: str) -> list[str]:
    """Return ALL ingredient (TTY=IN) RxCUIs related to any RxNorm concept.

    Combination products (e.g. lisinopril/HCTZ) relate to multiple
    ingredients; single-ingredient drugs return one. Unlike _get_related,
    this keeps the RxCUIs instead of just concept names. Successful
    responses (including 'no IN relation') are cached; network failures
    are not, so they can be retried.
    """
    cache_key = f"rxnorm:ingredient_rxcuis:{rxcui}"
    cached = get_cached(cache_key, source="rxnorm")
    if cached is not None:
        return list(cached.get("rxcuis") or [])

    url = f"{RXNORM_BASE}/rxcui/{rxcui}/related.json"
    try:
        response = requests.get(url, params={"tty": "IN"}, timeout=10)
        response.raise_for_status()
        data = response.json()
    except requests.RequestException:
        return []

    ingredients: list[str] = []
    for group in data.get("relatedGroup", {}).get("conceptGroup", []) or []:
        if group.get("tty") != "IN":
            continue
        for concept in group.get("conceptProperties", []) or []:
            value = concept.get("rxcui")
            if value and str(value) not in ingredients:
                ingredients.append(str(value))

    set_cached(cache_key, "rxnorm", {"rxcuis": ingredients})
    wait_for_rxnorm_slot(REQUEST_DELAY_SECONDS)
    return ingredients


def get_ingredients_for_rxcui(rxcui: str) -> set[str]:
    """Return normalized active ingredients for any RxNorm concept."""
    cache_key = f"rxnorm:ingredients:{rxcui}"
    cached = get_cached(cache_key, source="rxnorm")
    if cached is not None:
        return set(cached)

    related = _get_related(rxcui)
    ingredients = {item.strip().lower() for item in related.get("IN", []) if item}

    properties = _get_properties(rxcui)
    name = (properties.get("name") or "").strip().lower()
    if name:
        ingredients.add(name)
        for part in re.split(r"\s*(?:/| and | with |\+)\s*", name):
            part = part.strip().lower()
            if len(part) > 2:
                ingredients.add(part)

    result = sorted(ingredients)
    set_cached(cache_key, "rxnorm", result)
    return set(result)
