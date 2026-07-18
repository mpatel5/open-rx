"""
OpenRx Module: Allergies

Philosophy
----------
Do not compare two labels. Compare the patient's allergy against the
medication's DailyMed label.

Flow:
1. Patient allergy string
2. Normalize with RxNorm → ingredients / names / useful synonyms
   (class *names* like "penicillin" are label search strings only)
3. Retrieve that medication's DailyMed label
4. Search Contraindications, Hypersensitivity, Warnings & Precautions
5. Is the normalized allergen (or synonym) mentioned in that med's label?
6. Yes → finding with supporting text + DailyMed section evidence
7. No → no finding

Same-ingredient identity (patient allergic to amoxicillin and the med IS
amoxicillin) still flags without requiring the word "allergy" on the label.

HARDCODED
----------
• CROSS_SENSITIVITY_PHRASES and recommendation prose templates
• Sulfonamide severity / confidence heuristics
• Clinical allergy abbreviations (PCN, Pen VK, …) for RxNorm lookup / search
• MED-RT disease-tag denylist (never used as label search terms)

CURATED
-------
• data/reference/catalogs/sulfonamide_allergy.json (antimicrobial vs non-antimicrobial)

DYNAMIC
-------
• RxNorm allergy → ingredient + synonym resolution (search terms only)
• DailyMed hypersensitivity / contraindication / warnings label scan
• No MED-RT / RxNorm class-set intersection for allergy findings
• No MedlinePlus / openFDA allergy matching
"""

from __future__ import annotations

import re

from backend.services.normalization.rxnorm import lookup_drug_name
from backend.pipeline.cache import get_label_sections
from backend.services.findings.emitter import emit_allergy_finding
from backend.reference_db import (
    SULFONAMIDE_GROUP_ANTIMICROBIAL,
    SULFONAMIDE_GROUP_NON_ANTIMICROBIAL,
    load_sulfonamide_allergy_catalog,
    sulfonamide_allergy_group_ids,
)

REACTION_SUFFIXES = [
    " rash", " hives", " anaphylaxis", " swelling", " itching",
    " nausea", " vomiting", " dizziness", " shock", " intolerance",
]

NON_ALLERGEN_TERMS = frozenset({
    "labs", "lab", "weight", "wt", "kg", "pregnant", "breastfeeding",
    "no", "yes", "none", "nkda", "nka", "unknown", "field", "value",
    "allergen", "reaction", "allergy", "allergies", "drug", "drugs",
    "medication", "medications", "condition", "conditions",
    "rash", "hives", "anaphylaxis", "swelling", "itching", "intolerance",
    "nausea", "vomiting", "dizziness", "shock", "urticaria", "angioedema",
})

MIN_SUBSTRING_ALLERGEN_LEN = 4

ALLERGY_SECTION_KEYS = ("contraindications", "warnings", "boxed_warning", "hypersensitivity")

HYPERSENSITIVITY_CONTEXT = (
    "hypersensitivity", "allergic", "anaphylaxis", "contraindicated",
    "cross-sensitivity", "cross sensitivity", "cross-reactive", "cross reactive",
    "history of allergy", "serious skin reaction",
)

# Messy clinical allergy strings → preferred RxNorm / label query.
ALLERGY_LOOKUP_ALIASES: dict[str, str] = {
    "pcn": "penicillin",
    "pen vk": "penicillin v",
    "pen-vk": "penicillin v",
    "penicillin vk": "penicillin v",
    "penicillin v k": "penicillin v",
    "amox": "amoxicillin",
    "augmentin": "amoxicillin",
}

# Always-on label search expansions after alias / cleanup (not cross-reactivity tables).
ALLERGY_LABEL_EXPANSIONS: dict[str, frozenset[str]] = {
    "pcn": frozenset({"penicillin", "penicillins"}),
    "pen vk": frozenset({"penicillin", "penicillins", "penicillin v"}),
    "pen-vk": frozenset({"penicillin", "penicillins", "penicillin v"}),
    "penicillin vk": frozenset({"penicillin", "penicillins", "penicillin v"}),
    "penicillin": frozenset({"penicillin", "penicillins"}),
    "penicillins": frozenset({"penicillin", "penicillins"}),
    "amox": frozenset({"amoxicillin"}),
    "amoxicillin": frozenset({"amoxicillin"}),
}

# MED-RT / RxClass disease and non-pharmacologic tags — never search labels for these.
# (Shared "Drug Hypersensitivity" tags previously caused labetalol + penicillin FPs.)
NON_DRUG_CLASS_SEARCH_TERMS = frozenset({
    "drug hypersensitivity",
    "hypersensitivity",
    "anaphylaxis",
    "adverse reaction",
    "adverse reactions",
    "drug allergy",
    "allergy",
    "allergies",
    "immunologic",
    "immune system",
})

_CLASS_NAME_SUFFIXES = (
    " antibacterial",
    " antibiotic",
    " antibiotics",
    " agents",
    " agent",
    " inhibitors",
    " inhibitor",
    " agonists",
    " agonist",
    " antagonists",
    " antagonist",
    " derivatives",
    " derivative",
)


def _normalize(value: str | None) -> str:
    if not value:
        return ""
    return value.strip().lower()


def _clean_allergy_label(allergy: str) -> str:
    cleaned = allergy.strip()
    cleaned = cleaned.split("(")[0].strip()
    # Preserve known hyphenated aliases (e.g. Pen-VK) before reaction stripping.
    if _normalize(cleaned) not in ALLERGY_LOOKUP_ALIASES and cleaned.count("-") == 1:
        cleaned = cleaned.split("-")[0].strip()
    lower = cleaned.lower()
    for suffix in REACTION_SUFFIXES:
        if lower.endswith(suffix):
            cleaned = cleaned[: -len(suffix)].strip()
    return cleaned


def _is_plausible_allergen(allergy: str) -> bool:
    cleaned = _normalize(_clean_allergy_label(allergy))
    if not cleaned or cleaned in NON_ALLERGEN_TERMS:
        return False
    if len(cleaned) < 3:
        return False
    if re.search(r"\b(egfr|gfr|scr|creatinine|potassium|mmol|ml/min)\b", cleaned):
        return False
    return True


def _split_ingredient_tokens(value: str | None) -> set[str]:
    norm = _normalize(value)
    if not norm:
        return set()
    if " / " in norm:
        return {part.strip() for part in norm.split(" / ") if part.strip()}
    return {norm}


def _get_ingredients(med: dict) -> set[str]:
    related = med.get("related", {})
    ingredients = related.get("IN", [])
    normalized: set[str] = set()
    for item in ingredients:
        normalized |= _split_ingredient_tokens(item)
    for item in med.get("ingredients") or []:
        normalized |= _split_ingredient_tokens(item)
    if normalized:
        return normalized
    return _split_ingredient_tokens(med.get("generic_name") or med.get("raw_name"))


def _get_drug_classes(med: dict) -> set[str]:
    """Med class tags — used only by curated sulfonamide catalog matching."""
    classes = med.get("related_concepts") or med.get("drug_classes") or []
    return {_normalize(item) for item in classes if item}


def _class_name_to_search_terms(class_name: str) -> set[str]:
    """Turn a pharmacologic class name into DailyMed search strings (not set-intersection)."""
    norm = _normalize(class_name)
    if not norm or norm in NON_DRUG_CLASS_SEARCH_TERMS:
        return set()
    if any(bad in norm for bad in ("hypersensitivity", "anaphylaxis", "adverse reaction")):
        return set()

    terms = {norm}
    stem = norm
    for suffix in _CLASS_NAME_SUFFIXES:
        if stem.endswith(suffix):
            stem = stem[: -len(suffix)].strip()
            break
    if stem and stem not in NON_DRUG_CLASS_SEARCH_TERMS and len(stem) >= 3:
        terms.add(stem)
        if not stem.endswith("s") and len(stem) >= 4:
            terms.add(f"{stem}s")
    return {term for term in terms if term and len(term) >= 3}


def _static_label_expansions(cleaned: str) -> set[str]:
    norm = _normalize(cleaned)
    terms: set[str] = set(ALLERGY_LABEL_EXPANSIONS.get(norm, frozenset()))
    alias = ALLERGY_LOOKUP_ALIASES.get(norm)
    if alias:
        terms.add(_normalize(alias))
        terms |= set(ALLERGY_LABEL_EXPANSIONS.get(_normalize(alias), frozenset()))
    if "penicillin" in norm:
        terms.update({"penicillin", "penicillins"})
    return terms


def _allergy_lookup_queries(cleaned: str) -> list[str]:
    norm = _normalize(cleaned)
    queries: list[str] = []
    seen: set[str] = set()

    def _add(query: str) -> None:
        key = _normalize(query)
        if not key or key in seen:
            return
        seen.add(key)
        queries.append(key)

    _add(norm)
    alias = ALLERGY_LOOKUP_ALIASES.get(norm)
    if alias:
        _add(alias)
    first = cleaned.split()[0] if cleaned.split() else ""
    if len(first) >= 2:
        _add(first)
        first_alias = ALLERGY_LOOKUP_ALIASES.get(_normalize(first))
        if first_alias:
            _add(first_alias)
    return queries


def _extract_profile_terms_from_med(med: dict) -> tuple[set[str], set[str], set[str]]:
    """Reuse regimen RxNorm row: ingredients for identity, class names → label search only."""
    ingredients: set[str] = set()
    search_terms: set[str] = set()
    generic = _normalize(med.get("generic_name"))
    if generic:
        ingredients.add(generic)
        search_terms.add(generic)
    synonym = _normalize(med.get("synonym"))
    if synonym:
        search_terms.add(synonym)
    for item in med.get("related", {}).get("IN", []):
        if item:
            ingredients.add(_normalize(item))
            search_terms.add(_normalize(item))
    for item in med.get("related_concepts") or med.get("drug_classes") or []:
        search_terms |= _class_name_to_search_terms(item)
    rxcuis = {str(item) for item in med.get("ingredient_rxcuis") or [] if item}
    return ingredients, search_terms, rxcuis


def _build_med_ingredient_index(medications: list[dict]) -> dict[str, dict]:
    index: dict[str, dict] = {}
    for med in medications:
        if med.get("status") != "found":
            continue
        for key in _get_ingredients(med):
            index.setdefault(key, med)
        generic = _normalize(med.get("generic_name") or med.get("raw_name"))
        if generic:
            index.setdefault(generic, med)
    return index


def _resolve_allergy_from_medications(
    cleaned: str,
    med_index: dict[str, dict],
) -> tuple[set[str], set[str], set[str]] | None:
    if _is_sulfonamide_allergen_label(cleaned):
        return None

    for query in _allergy_lookup_queries(cleaned):
        if len(query) < 2:
            continue
        if query in med_index:
            return _extract_profile_terms_from_med(med_index[query])
        if len(query) < MIN_SUBSTRING_ALLERGEN_LEN:
            continue
        for key, med in med_index.items():
            if query in key or key in query:
                return _extract_profile_terms_from_med(med)
    return None


def _sulfonamide_allergen_synonyms(catalog: dict | None = None) -> set[str]:
    catalog = catalog or load_sulfonamide_allergy_catalog()
    groups = catalog.get("groups") or {}
    return {_normalize(term) for term in groups.get("allergen_synonyms", {}).get("terms", [])}


def _is_broad_sulfonamide_allergy(cleaned: str, catalog: dict | None = None) -> bool:
    catalog = catalog or load_sulfonamide_allergy_catalog()
    norm = _normalize(cleaned)
    if not norm:
        return False

    synonyms = _sulfonamide_allergen_synonyms(catalog)
    if norm in synonyms:
        return True

    padded = f" {norm} "
    for synonym in synonyms:
        if len(synonym) < 4:
            continue
        if norm == synonym or norm.startswith(f"{synonym} ") or padded.find(f" {synonym} ") >= 0:
            return True
    return False


def _resolve_sulfonamide_allergy_groups(cleaned: str, catalog: dict | None = None) -> tuple[bool, list[str]]:
    catalog = catalog or load_sulfonamide_allergy_catalog()
    groups = catalog.get("groups") or {}
    norm = _normalize(cleaned)
    if not norm:
        return False, []

    if _is_broad_sulfonamide_allergy(cleaned, catalog):
        return True, sulfonamide_allergy_group_ids(catalog)

    matched_groups: list[str] = []
    for group_id in sulfonamide_allergy_group_ids(catalog):
        for ingredient in groups[group_id].get("ingredient_keywords") or []:
            ingredient_norm = _normalize(ingredient)
            if norm == ingredient_norm or ingredient_norm in norm.split():
                matched_groups.append(group_id)
    if matched_groups:
        return True, sorted(set(matched_groups))

    return False, []


def _is_sulfonamide_allergen_label(cleaned: str) -> bool:
    is_sulfa, _ = _resolve_sulfonamide_allergy_groups(cleaned)
    return is_sulfa


def _try_build_sulfonamide_profile(allergy: str, cleaned: str) -> dict | None:
    catalog = load_sulfonamide_allergy_catalog()
    is_sulfa, active_groups = _resolve_sulfonamide_allergy_groups(cleaned, catalog)
    if not is_sulfa:
        return None

    groups = catalog.get("groups") or {}
    group_catalog: dict[str, dict] = {}
    match_ingredients: set[str] = set()
    match_rxclass: set[str] = set()
    for group_id in active_groups:
        group = groups.get(group_id) or {}
        group_ings = {_normalize(ingredient) for ingredient in group.get("ingredient_keywords") or []}
        group_rxclass = [_normalize(keyword) for keyword in group.get("rxclass_keywords") or []]
        group_catalog[group_id] = {
            "ingredients": group_ings,
            "rxclass_keywords": group_rxclass,
        }
        match_ingredients.update(group_ings)
        match_rxclass.update(group_rxclass)

    label = _normalize(cleaned)
    ingredients = set(match_ingredients) | ({label} if label else set())
    return {
        "original": allergy,
        "label": label,
        "ingredients": ingredients,
        "label_search_terms": set(ingredients),
        "sulfonamide_mode": True,
        "sulfonamide_groups": active_groups,
        "sulfonamide_group_catalog": group_catalog,
        "sulfonamide_broad_allergy": _is_broad_sulfonamide_allergy(cleaned, catalog),
        "sulfonamide_ingredients": match_ingredients,
        "sulfonamide_rxclass_keywords": sorted(match_rxclass),
        "sulfonamide_reference_url": catalog.get("reference_url"),
    }


def _match_ingredient_against_catalog(ingredient: str, catalog_terms: set[str]) -> str | None:
    ingredient = _normalize(ingredient)
    if ingredient in catalog_terms:
        return ingredient
    for term in catalog_terms:
        if term == ingredient:
            return term
        if re.search(rf"\b{re.escape(term)}\b", ingredient):
            return term
    return None


def _sulfonamide_match_severity(profile: dict, group_id: str) -> tuple[str, str]:
    """Return (severity, confidence) for a sulfonamide catalog hit."""
    if group_id == SULFONAMIDE_GROUP_ANTIMICROBIAL:
        return "high", "high"
    if profile.get("sulfonamide_broad_allergy"):
        return "low", "cautionary"
    return "high", "high"


def _sulfonamide_recommendation(
    profile: dict,
    drug_name: str,
    sulfa_hit: dict,
) -> str:
    group_id = sulfa_hit["sulfonamide_group"]
    matched = sulfa_hit["matched_value"]
    if sulfa_hit["confidence"] == "cautionary":
        return (
            f"Patient reports '{profile['original']}'. {drug_name} contains a non-antimicrobial "
            f"sulfonamide moiety ({matched}). Immunologic cross-reactivity with sulfonamide "
            "antibiotics is generally not expected — use caution, not automatic contraindication."
        )
    return (
        f"Patient reports '{profile['original']}'. {drug_name} matches antimicrobial sulfonamide "
        f"class ({matched}). Review for contraindication or alternative."
    )


def _class_match_keywords(med_classes: set[str], keywords: list[str]) -> str | None:
    """Curated sulfonamide rxclass keyword helper (not MED-RT allergy intersection)."""
    for keyword in keywords:
        keyword = _normalize(keyword)
        if not keyword:
            continue
        for med_class in med_classes:
            if keyword in med_class or med_class in keyword:
                return med_class
    return None


def _match_med_against_sulfonamide_profile(med: dict, profile: dict) -> dict | None:
    group_catalog = profile.get("sulfonamide_group_catalog") or {}
    check_order = [SULFONAMIDE_GROUP_ANTIMICROBIAL, SULFONAMIDE_GROUP_NON_ANTIMICROBIAL]
    active_groups = [group_id for group_id in check_order if group_id in profile.get("sulfonamide_groups", [])]

    for group_id in active_groups:
        group_data = group_catalog.get(group_id) or {}
        catalog_ings = group_data.get("ingredients") or set()
        for ingredient in _get_ingredients(med):
            hit = _match_ingredient_against_catalog(ingredient, catalog_ings)
            if hit:
                severity, confidence = _sulfonamide_match_severity(profile, group_id)
                return {
                    "match_type": "sulfonamide_ingredient",
                    "matched_value": hit,
                    "sulfonamide_group": group_id,
                    "severity": severity,
                    "confidence": confidence,
                }

        med_classes = _get_drug_classes(med)
        for keyword in group_data.get("rxclass_keywords") or []:
            class_hit = _class_match_keywords(med_classes, [keyword])
            if class_hit:
                severity, confidence = _sulfonamide_match_severity(profile, group_id)
                return {
                    "match_type": "sulfonamide_class",
                    "matched_value": keyword,
                    "sulfonamide_group": group_id,
                    "severity": severity,
                    "confidence": confidence,
                }
    return None


def _expand_allergy_via_rxnorm(
    allergy: str,
    medications: list[dict] | None = None,
) -> tuple[set[str], set[str], set[str]]:
    """
    Resolve allergy → (ingredients, label_search_terms, ingredient_rxcuis).

    Class / related_concept names become label search strings only — never used
    for MED-RT class-set intersection against the medication.
    """
    cleaned = _clean_allergy_label(allergy)
    if not _is_plausible_allergen(cleaned):
        return set(), set(), set()

    if medications:
        from_meds = _resolve_allergy_from_medications(cleaned, _build_med_ingredient_index(medications))
        if from_meds is not None:
            ingredients, search_terms, rxcuis = from_meds
            search_terms |= _static_label_expansions(cleaned)
            return ingredients, search_terms, rxcuis

    ingredients: set[str] = set()
    search_terms: set[str] = set()
    rxcuis: set[str] = set()

    alias_targets = {_normalize(v) for v in ALLERGY_LOOKUP_ALIASES.values()}
    for query in _allergy_lookup_queries(cleaned):
        if len(query) < 2:
            continue
        # Allow short clinical aliases (PCN) and their expansions through RxNorm.
        if (
            len(query) < MIN_SUBSTRING_ALLERGEN_LEN
            and query not in ALLERGY_LOOKUP_ALIASES
            and query not in alias_targets
        ):
            continue
        result = lookup_drug_name(query, log_label="allergy RxNorm")
        if result.get("status") != "found":
            continue
        generic = _normalize(result.get("generic_name"))
        if generic:
            ingredients.add(generic)
            search_terms.add(generic)
        synonym = _normalize(result.get("synonym"))
        if synonym:
            search_terms.add(synonym)
        for item in result.get("related", {}).get("IN", []):
            if item:
                ingredients.add(_normalize(item))
                search_terms.add(_normalize(item))
        for item in result.get("related", {}).get("BN", []) or []:
            if item:
                search_terms.add(_normalize(item))
        for item in result.get("related_concepts", []):
            search_terms |= _class_name_to_search_terms(item)
        for item in result.get("ingredient_rxcuis") or []:
            if item:
                rxcuis.add(str(item))

    search_terms |= _static_label_expansions(cleaned)
    return ingredients, search_terms, rxcuis


def _build_allergy_profile(allergy: str, medications: list[dict] | None = None) -> dict:
    cleaned = _clean_allergy_label(allergy)
    sulfa_profile = _try_build_sulfonamide_profile(allergy, cleaned)
    if sulfa_profile is not None:
        return sulfa_profile

    rx_ings, search_terms, rx_rxcuis = _expand_allergy_via_rxnorm(allergy, medications)
    cleaned_norm = _normalize(cleaned)
    ingredients = rx_ings | ({cleaned_norm} if cleaned_norm else set())
    label_search_terms = (
        set(ingredients)
        | set(search_terms)
        | _static_label_expansions(cleaned)
    )
    return {
        "original": allergy,
        "label": cleaned_norm,
        "ingredients": ingredients,
        "label_search_terms": label_search_terms,
        "ingredient_rxcuis": rx_rxcuis,
    }


def _ingredient_match(profile: dict, ingredient: str) -> str | None:
    ingredient = _normalize(ingredient)
    for term in profile["ingredients"]:
        if not term:
            continue
        if len(term) < MIN_SUBSTRING_ALLERGEN_LEN:
            if term == ingredient:
                return term
            continue
        if term == ingredient or term in ingredient or ingredient in term:
            return term
    return None


def _scan_terms(profile: dict) -> list[str]:
    terms = set(profile.get("label_search_terms") or set())
    if not terms:
        terms = set(profile.get("ingredients", set())) | {profile.get("label", "")}
    # Never scan labels for disease-tag noise even if it slipped into a profile.
    terms = {
        term for term in terms
        if term and len(term) >= 3 and _normalize(term) not in NON_DRUG_CLASS_SEARCH_TERMS
    }
    return sorted(terms)


def _find_allergy_sentence(text: str, terms: list[str]) -> str | None:
    if not text:
        return None
    for sentence in re.split(r"(?<=[.;])\s+", text):
        sentence_lower = sentence.lower()
        if not any(word in sentence_lower for word in HYPERSENSITIVITY_CONTEXT):
            continue
        if any(term in sentence_lower for term in terms):
            return sentence.strip()[:280]
    return None


def _sections_from_dose_document(doc: dict) -> dict:
    """Convert cached DailyMed sections to allergy scan format."""
    sections = {key: [] for key in ALLERGY_SECTION_KEYS}
    raw = doc.get("label_sections") or {}
    mapping = {
        "contraindications": "contraindications",
        "warnings": "warnings",
        "boxed_warning": "boxed_warning",
        "hypersensitivity": "hypersensitivity",
    }
    for src_key, dest_key in mapping.items():
        text = raw.get(src_key)
        if text:
            sections[dest_key].append(text)
    for key in ("warnings", "contraindications"):
        for text in sections.get(key, []):
            if any(h in text.lower() for h in ("hypersensitivity", "anaphylaxis", "allergic")):
                sections["hypersensitivity"].append(text)
    return sections


def _get_label_sections_for_med(
    med: dict,
    dose_documents: dict | None = None,
    dailymed_cache: dict[str, dict] | None = None,
    label_sections_cache: dict[str, dict] | None = None,
) -> dict:
    """Load FDA label allergy-relevant sections from cache or DailyMed."""
    drug_name = med.get("generic_name") or med.get("raw_name")
    ingredient = _normalize(drug_name)

    if label_sections_cache:
        cached = label_sections_cache.get(ingredient)
        if cached and any(cached.get(k) for k in ALLERGY_SECTION_KEYS):
            return cached

    cached = get_label_sections(ingredient)
    if cached and any(cached.get(k) for k in ALLERGY_SECTION_KEYS):
        return cached

    try:
        if dose_documents is None:
            from backend.dose_rule_db import load_dose_documents

            dose_documents = load_dose_documents()

        doc = dose_documents.get(ingredient)
        if doc and (doc.get("label_sections") or doc.get("dosing_excerpt")):
            sections = _sections_from_dose_document(doc)
            if any(sections.values()):
                sections["_reference_url"] = doc.get("reference_url")
                return sections
    except Exception:
        pass

    from backend.services.evidence.dailymed import fetch_label_sections, search_dailymed

    dailymed_result = None
    if dailymed_cache:
        dailymed_result = dailymed_cache.get(ingredient)
    if dailymed_result is None:
        dailymed_result = search_dailymed(drug_name)
    label = dailymed_result.get("primary_match")
    if not label:
        return {}
    setid = label.get("setid")
    sections = get_label_sections(setid) if setid else None
    if not sections or sections.get("error"):
        sections = fetch_label_sections(setid) if setid else {}
    if setid:
        sections["_reference_url"] = (
            f"https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid={setid}"
        )
    return sections


def _scan_label_sections(
    profile: dict,
    sections: dict,
    med: dict,
    *,
    match_type: str = "dailymed_label",
    source: str = "FDA DailyMed SPL",
) -> dict | None:
    if not sections or sections.get("error"):
        return None

    drug_name = med.get("generic_name") or med.get("raw_name")
    terms = _scan_terms(profile)
    if not terms:
        return None

    reference_url = sections.get("_reference_url")

    for section_name in ALLERGY_SECTION_KEYS:
        for text in sections.get(section_name, []):
            sentence = _find_allergy_sentence(text, terms)
            if sentence:
                return {
                    "allergy": profile["original"],
                    "medication": drug_name,
                    "raw_name": med.get("raw_name"),
                    "rxcui": med.get("rxcui"),
                    "match_type": match_type,
                    "matched_value": section_name,
                    "section": section_name,
                    "evidence": sentence,
                    "label_excerpt": sentence,
                    "severity": "high",
                    "confidence": "high",
                    "source": source,
                    "reference_url": reference_url,
                    "resolved_allergen_terms": sorted(_scan_terms(profile))[:10],
                    "recommendation": (
                        f"FDA label for {drug_name} mentions '{profile['original']}' "
                        f"in the {section_name} section."
                    ),
                }
    return None


def _append_conflict(conflicts: list[dict], seen: set, conflict: dict, *, caution: bool = False) -> None:
    key = (
        conflict.get("allergy", "").lower(),
        conflict.get("rxcui"),
        conflict.get("match_type"),
        conflict.get("matched_value"),
        conflict.get("rule_id"),
    )
    if key in seen:
        return
    seen.add(key)
    conflicts.append(emit_allergy_finding(conflict, caution=caution))


def _direct_ingredient_conflict(
    profile: dict,
    med: dict,
    label_sections: dict,
) -> dict | None:
    """Same-drug identity: patient allergen ingredient is the medication itself."""
    drug_name = med.get("generic_name") or med.get("raw_name")
    matched_ingredient = None
    matched_rxcui = False
    profile_rxcuis = {str(item) for item in profile.get("ingredient_rxcuis") or [] if item}
    med_rxcuis = {str(item) for item in med.get("ingredient_rxcuis") or [] if item}
    if profile_rxcuis and med_rxcuis and (profile_rxcuis & med_rxcuis):
        matched_ingredient = sorted(profile_rxcuis & med_rxcuis)[0]
        matched_rxcui = True
    if not matched_ingredient:
        for ingredient in _get_ingredients(med):
            hit = _ingredient_match(profile, ingredient)
            if hit:
                matched_ingredient = hit
                break
    if not matched_ingredient:
        return None

    label_hit = _scan_label_sections(profile, label_sections, med)
    match_type = "ingredient_rxcui" if matched_rxcui else "ingredient"
    return {
        "allergy": profile["original"],
        "medication": drug_name,
        "raw_name": med.get("raw_name"),
        "rxcui": med.get("rxcui"),
        "match_type": match_type,
        "matched_value": matched_ingredient,
        "resolved_allergen_terms": sorted(profile["ingredients"])[:10],
        "severity": "high",
        "confidence": "high",
        "source": "RxNorm ingredient identity",
        "reference_url": label_sections.get("_reference_url"),
        "label_excerpt": label_hit.get("label_excerpt") if label_hit else None,
        "recommendation": (
            f"Patient reports '{profile['original']}'. "
            f"Medication ingredient matches allergen '{matched_ingredient}'"
            + (f"; label: {label_hit['evidence']}" if label_hit else ".")
        ),
    }


def check_allergy_conflicts(
    medications: list[dict],
    allergies: list[str],
    *,
    dailymed_cache: dict[str, dict] | None = None,
    label_sections_cache: dict[str, dict] | None = None,
) -> dict:
    allergies = [item for item in allergies if _is_plausible_allergen(item)]
    if not allergies:
        return {
            "allergy_conflict_count": 0,
            "allergy_caution_count": 0,
            "conflicts": [],
            "cautions": [],
            "note": "No allergies documented in upload.",
        }

    profiles = [_build_allergy_profile(allergy, medications) for allergy in allergies]
    conflicts: list[dict] = []
    cautions: list[dict] = []
    seen: set = set()
    seen_cautions: set = set()

    dose_documents = None
    try:
        from backend.dose_rule_db import load_dose_documents

        dose_documents = load_dose_documents()
    except Exception:
        dose_documents = None

    for med in medications:
        if med.get("status") != "found":
            continue

        drug_name = med.get("generic_name") or med.get("raw_name")
        label_sections = _get_label_sections_for_med(
            med,
            dose_documents,
            dailymed_cache=dailymed_cache,
            label_sections_cache=label_sections_cache,
        )

        for allergy, profile in zip(allergies, profiles):
            if profile.get("sulfonamide_mode"):
                sulfa_hit = _match_med_against_sulfonamide_profile(med, profile)
                if not sulfa_hit:
                    continue
                label_hit = _scan_label_sections(profile, label_sections, med)
                entry = {
                    "allergy": profile["original"],
                    "medication": drug_name,
                    "raw_name": med.get("raw_name"),
                    "rxcui": med.get("rxcui"),
                    "match_type": sulfa_hit["match_type"],
                    "matched_value": sulfa_hit["matched_value"],
                    "sulfonamide_group": sulfa_hit["sulfonamide_group"],
                    "severity": sulfa_hit["severity"],
                    "confidence": sulfa_hit["confidence"],
                    "source": "Sulfonamide allergy catalog",
                    "reference_url": profile.get("sulfonamide_reference_url"),
                    "label_excerpt": label_hit.get("label_excerpt") if label_hit else None,
                    "recommendation": _sulfonamide_recommendation(profile, drug_name, sulfa_hit),
                }
                if sulfa_hit["confidence"] == "cautionary":
                    _append_conflict(cautions, seen_cautions, entry, caution=True)
                else:
                    _append_conflict(conflicts, seen, entry)
                continue

            # 1) Same-ingredient identity (clinically obvious; no MED-RT class overlap)
            direct = _direct_ingredient_conflict(profile, med, label_sections)
            if direct:
                _append_conflict(conflicts, seen, direct)
                continue

            # 2) DailyMed label mention of normalized allergen / synonyms
            label_only = _scan_label_sections(profile, label_sections, med)
            if label_only:
                _append_conflict(conflicts, seen, label_only)

    return {
        "allergy_conflict_count": len(conflicts),
        "allergy_caution_count": len(cautions),
        "conflicts": conflicts,
        "cautions": cautions,
        "allergies_evaluated": len(profiles),
        "coverage_note": (
            "Allergies evaluated via RxNorm allergen normalization (search terms), "
            "same-ingredient identity, curated sulfonamide crosswalk, and FDA DailyMed "
            "hypersensitivity / contraindication / warnings sections. "
            "No MED-RT class-overlap matching."
        ),
    }
