"""
OpenRx Module: Allergies

Philosophy
----------
Do not compare two labels. Compare the patient's allergy against the
medication's DailyMed label.

Intake role split (see allergy_intake.py):
- DailyMed = primary chip concepts + label evidence for findings
- MedlinePlus = secondary chip double-check / gap-fill (intake) + finding enrichment
- RxNorm = ingredient identity / Other autocomplete / optional free-text normalize
- Never use MED-RT class-set intersection for findings or chip generation

Flow:
    1. Patient allergy (string or structured intake record)
    2. Resolve search terms by input_method:
       - label_derived_option → stored concept + DailyMed expansions (no RxNorm rename)
       - rxnorm_autocomplete → rxcui / normalized_name / ingredients
       - patient_reported_text → raw text; best-effort RxNorm only if needed for matching
    3. Retrieve that medication's DailyMed label
    4. Search Contraindications, Hypersensitivity, Warnings & Precautions
    5. Is the allergen (or synonym) mentioned in that med's label?
    6. Yes → finding with supporting text + DailyMed section evidence
    7. No → no finding
    8. When a finding exists → MedlinePlus secondary enrichment (patient education,
       soft consistency flag). Never creates or suppresses findings.

Same-ingredient identity (patient allergic to amoxicillin and the med IS
amoxicillin) still flags without requiring the word "allergy" on the label.

HARDCODED
----------
• Clinical allergy abbreviations (PCN, Pen VK, sulfa, …) for RxNorm lookup / label search
• MED-RT disease-tag denylist (never used as label search terms)

DYNAMIC
-------
• RxNorm allergy → ingredient + synonym resolution (search terms only)
• DailyMed hypersensitivity / contraindication / warnings label scan
• MedlinePlus Connect — secondary patient-education enrichment only
  (never gates generate / no-find; DailyMed alone decides existence)
• No MED-RT / RxNorm class-set intersection for allergy findings
• No curated cross-reactivity tables (including sulfonamide catalogs)
• No openFDA allergy matching; MedlinePlus never creates or suppresses findings
"""

from __future__ import annotations

import re

from backend.services.normalization.rxnorm import lookup_drug_name
from backend.pipeline.cache import get_label_sections
from backend.services.findings.emitter import emit_allergy_finding

# Soft sanity cues on MedlinePlus patient pages (enrichment only).
MEDLINEPLUS_ALLERGY_CUES = (
    "hypersensitivity",
    "allergic",
    "allergy",
    "allergies",
    "anaphylaxis",
    "rash",
    "hives",
    "swelling",
    "itching",
    "urticaria",
    "angioedema",
    "allergic reaction",
    "serious allergic",
)

REACTION_SUFFIXES = [
    " rash", " hives", " anaphylaxis", " swelling", " itching",
    " nausea", " vomiting", " dizziness", " shock", " intolerance",
]

NON_ALLERGEN_TERMS = frozenset({
    "labs", "lab", "weight", "wt", "kg", "pregnant", "pregnancy",
    "lactation", "lactating", "breastfeeding", "breast feeding",
    "no", "yes", "none", "nkda", "nka", "unknown", "field", "value",
    "allergen", "reaction", "allergy", "allergies", "drug", "drugs",
    "medication", "medications", "condition", "conditions",
    "rash", "hives", "anaphylaxis", "swelling", "itching", "intolerance",
    "nausea", "vomiting", "dizziness", "shock", "urticaria", "angioedema",
    # MED-RT DISEASE / PE tags must never become patient allergy entries
    # (e.g. stored "Pregnancy" or "Drug Hypersensitivity" as an allergen).
    "drug hypersensitivity", "hypersensitivity", "adverse reaction",
    "adverse reactions", "drug allergy", "indication", "indications",
    "contraindication", "contraindications", "immunologic", "immune system",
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
    "sulfa": "sulfonamide",
    "sulfa drugs": "sulfonamide",
    "sulfa drug": "sulfonamide",
    "sulfa antibiotic": "sulfonamide",
    "sulfa antibiotics": "sulfonamide",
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
    "sulfa": frozenset({"sulfonamide", "sulfonamides", "sulfa"}),
    "sulfa drugs": frozenset({"sulfonamide", "sulfonamides", "sulfa"}),
    "sulfa drug": frozenset({"sulfonamide", "sulfonamides", "sulfa"}),
    "sulfonamide": frozenset({"sulfonamide", "sulfonamides", "sulfa"}),
    "sulfonamides": frozenset({"sulfonamide", "sulfonamides", "sulfa"}),
}

# MED-RT / RxClass disease and non-pharmacologic tags — never search labels for these.
# (Shared "Drug Hypersensitivity" tags previously caused labetalol + penicillin FPs.
#  Pregnancy / lactation / indication-style DISEASE tags leak via MED-RT ci_with /
#  may_treat and must never be stored or matched as allergen classes.)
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
    "pregnancy",
    "pregnant",
    "lactation",
    "lactating",
    "breastfeeding",
    "breast feeding",
    "indication",
    "indications",
    "contraindication",
    "contraindications",
})

# Substring cues for MED-RT disease / reproductive / hypersensitivity noise.
# Shared with allergy intake chips / Other autocomplete so denylists do not drift.
NON_DRUG_CLASS_SUBSTRINGS = (
    "hypersensitivity",
    "anaphylaxis",
    "adverse reaction",
    "allergy",
    "pregnancy",
    "pregnant",
    "lactation",
    "lactating",
    "breastfeed",
    "breast feed",
    "contraindication",
    "indication",
)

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


def _is_non_drug_class_term(norm: str) -> bool:
    """True for MED-RT disease / PE / hypersensitivity tags, not drug classes."""
    if not norm:
        return True
    if norm in NON_DRUG_CLASS_SEARCH_TERMS or norm in NON_ALLERGEN_TERMS:
        return True
    return any(bad in norm for bad in NON_DRUG_CLASS_SUBSTRINGS)


def _is_plausible_allergen(allergy: str) -> bool:
    cleaned = _normalize(_clean_allergy_label(allergy))
    if not cleaned or cleaned in NON_ALLERGEN_TERMS:
        return False
    # Reject MED-RT disease tags if they were stored as allergies (e.g. "Pregnancy").
    if cleaned in NON_DRUG_CLASS_SEARCH_TERMS:
        return False
    if any(bad in cleaned for bad in (
        "pregnancy", "pregnant", "lactation", "lactating",
        "breastfeed", "breast feed", "hypersensitivity",
    )):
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


def _class_name_to_search_terms(class_name: str) -> set[str]:
    """Turn a pharmacologic class name into DailyMed search strings (not set-intersection)."""
    norm = _normalize(class_name)
    if _is_non_drug_class_term(norm):
        return set()

    terms = {norm}
    stem = norm
    for suffix in _CLASS_NAME_SUFFIXES:
        if stem.endswith(suffix):
            stem = stem[: -len(suffix)].strip()
            break
    if stem and not _is_non_drug_class_term(stem) and len(stem) >= 3:
        terms.add(stem)
        if not stem.endswith("s") and len(stem) >= 4:
            terms.add(f"{stem}s")
    return {
        term for term in terms
        if term and len(term) >= 3 and not _is_non_drug_class_term(term)
    }


def _static_label_expansions(cleaned: str) -> set[str]:
    norm = _normalize(cleaned)
    terms: set[str] = set(ALLERGY_LABEL_EXPANSIONS.get(norm, frozenset()))
    alias = ALLERGY_LOOKUP_ALIASES.get(norm)
    if alias:
        terms.add(_normalize(alias))
        terms |= set(ALLERGY_LABEL_EXPANSIONS.get(_normalize(alias), frozenset()))
    if "penicillin" in norm:
        terms.update({"penicillin", "penicillins"})
    if "sulfa" in norm or "sulfonamide" in norm:
        terms.update({"sulfonamide", "sulfonamides", "sulfa"})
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


def _allergy_display_label(allergy: str | dict | None) -> str:
    """Patient-facing / matching label from a string or structured allergy record."""
    if isinstance(allergy, dict):
        for key in ("allergy", "reported_allergen", "normalized_name"):
            value = allergy.get(key)
            if value:
                return str(value).strip()
        return ""
    return str(allergy or "").strip()


def _allergy_input_method(allergy: str | dict | None) -> str:
    if not isinstance(allergy, dict):
        return "legacy_string"
    method = str(allergy.get("input_method") or "").strip().lower()
    if method:
        return method
    source = str(allergy.get("source") or "").strip().lower()
    if source in {"dailymed", "daily med"}:
        return "label_derived_option"
    if allergy.get("rxcui") or allergy.get("normalized_name"):
        return "rxnorm_autocomplete"
    return "legacy_string"


def _is_plausible_allergen_entry(allergy: str | dict | None) -> bool:
    return _is_plausible_allergen(_allergy_display_label(allergy))


def _build_allergy_profile_from_label_chip(
    allergy: dict,
    medications: list[dict] | None = None,
) -> dict:
    """
    Label-derived chips: store/match the concept as-is. No RxNorm rename of chip text.
    DailyMed expansions + optional regimen med identity still apply.
    """
    cleaned = _clean_allergy_label(_allergy_display_label(allergy))
    cleaned_norm = _normalize(cleaned)
    ingredients: set[str] = {cleaned_norm} if cleaned_norm else set()
    search_terms: set[str] = set(ingredients) | _static_label_expansions(cleaned)
    rxcuis: set[str] = set()

    # If the chip text matches a regimen med ingredient, reuse that identity.
    if medications:
        from_meds = _resolve_allergy_from_medications(
            cleaned,
            _build_med_ingredient_index(medications),
        )
        if from_meds is not None:
            med_ings, med_terms, med_rxcuis = from_meds
            ingredients |= med_ings
            search_terms |= med_terms
            rxcuis |= med_rxcuis

    return {
        "original": cleaned or _allergy_display_label(allergy),
        "label": cleaned_norm,
        "ingredients": ingredients,
        "label_search_terms": {
            term for term in search_terms
            if term and not _is_non_drug_class_term(_normalize(term))
        },
        "ingredient_rxcuis": rxcuis,
        "input_method": "label_derived_option",
        "source": allergy.get("source") or "DailyMed",
    }


def _build_allergy_profile_from_rxnorm_entry(
    allergy: dict,
    medications: list[dict] | None = None,
) -> dict:
    """Other path with explicit RxNorm selection — use rxcui / normalized name."""
    reported = str(allergy.get("reported_allergen") or "").strip()
    normalized = str(allergy.get("normalized_name") or "").strip()
    rxcui = str(allergy.get("rxcui") or "").strip()
    cleaned = _clean_allergy_label(normalized or reported)
    cleaned_norm = _normalize(cleaned)

    ingredients: set[str] = set()
    search_terms: set[str] = set()
    rxcuis: set[str] = set()
    if cleaned_norm:
        ingredients.add(cleaned_norm)
        search_terms.add(cleaned_norm)
    if reported:
        search_terms.add(_normalize(reported))
    if rxcui:
        rxcuis.add(rxcui)
        result = lookup_drug_name(
            normalized or reported or rxcui,
            log_label="allergy RxNorm entry",
        )
        if result.get("status") == "found":
            generic = _normalize(result.get("generic_name"))
            if generic:
                ingredients.add(generic)
                search_terms.add(generic)
            for item in result.get("related", {}).get("IN", []) or []:
                if item:
                    ingredients.add(_normalize(item))
                    search_terms.add(_normalize(item))
            for item in result.get("related", {}).get("BN", []) or []:
                if item:
                    search_terms.add(_normalize(item))
            for item in result.get("ingredient_rxcuis") or []:
                if item:
                    rxcuis.add(str(item))

    search_terms |= _static_label_expansions(cleaned)
    if medications:
        from_meds = _resolve_allergy_from_medications(
            cleaned,
            _build_med_ingredient_index(medications),
        )
        if from_meds is not None:
            med_ings, med_terms, med_rxcuis = from_meds
            ingredients |= med_ings
            search_terms |= med_terms
            rxcuis |= med_rxcuis

    return {
        "original": reported or cleaned or normalized,
        "label": cleaned_norm,
        "ingredients": ingredients,
        "label_search_terms": {
            term for term in (ingredients | search_terms)
            if term and not _is_non_drug_class_term(_normalize(term))
        },
        "ingredient_rxcuis": rxcuis,
        "input_method": "rxnorm_autocomplete",
        "source": "RxNorm",
    }


def _build_allergy_profile_from_patient_text(
    allergy: dict,
    medications: list[dict] | None = None,
) -> dict:
    """
    Explicit can't-find-it free text: match cautiously with raw text first;
    best-effort RxNorm only when needed for ingredient identity.
    """
    reported = str(
        allergy.get("reported_allergen")
        or allergy.get("original_typed_text")
        or allergy.get("allergy")
        or ""
    ).strip()
    cleaned = _clean_allergy_label(reported)
    # Prefer regimen / RxNorm expansion for matching, but keep original text
    # as a primary label search term.
    profile = _build_allergy_profile(cleaned, medications)
    profile["original"] = reported or cleaned
    profile["input_method"] = "patient_reported_text"
    profile["source"] = "patient"
    if cleaned:
        profile["label_search_terms"] = set(profile.get("label_search_terms") or set())
        profile["label_search_terms"].add(_normalize(cleaned))
    return profile


def _build_allergy_profile(allergy: str | dict, medications: list[dict] | None = None) -> dict:
    method = _allergy_input_method(allergy)
    if isinstance(allergy, dict):
        if method == "label_derived_option":
            return _build_allergy_profile_from_label_chip(allergy, medications)
        if method == "rxnorm_autocomplete":
            return _build_allergy_profile_from_rxnorm_entry(allergy, medications)
        if method == "patient_reported_text":
            return _build_allergy_profile_from_patient_text(allergy, medications)

    cleaned = _clean_allergy_label(_allergy_display_label(allergy))
    rx_ings, search_terms, rx_rxcuis = _expand_allergy_via_rxnorm(
        cleaned,
        medications,
    )
    cleaned_norm = _normalize(cleaned)
    ingredients = rx_ings | ({cleaned_norm} if cleaned_norm else set())
    label_search_terms = (
        set(ingredients)
        | set(search_terms)
        | _static_label_expansions(cleaned)
    )
    return {
        "original": _allergy_display_label(allergy) or cleaned,
        "label": cleaned_norm,
        "ingredients": ingredients,
        "label_search_terms": label_search_terms,
        "ingredient_rxcuis": rx_rxcuis,
        "input_method": method,
        "source": "legacy",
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
        if term and len(term) >= 3 and not _is_non_drug_class_term(_normalize(term))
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
                    "evidence_source": "DailyMed",
                    "reference_url": reference_url,
                    "resolved_allergen_terms": sorted(_scan_terms(profile))[:10],
                    "recommendation": (
                        f"FDA label for {drug_name} mentions '{profile['original']}' "
                        f"in the {section_name} section."
                    ),
                }
    return None


def _medlineplus_status_for_allergy(
    record: dict | None,
    profile: dict | None = None,
) -> str:
    """
    Soft consistency flag for UI — never used to suppress findings.

    supports   — MedlinePlus text mentions allergen terms or allergy cues
    unclear    — page exists but does not clearly discuss allergy
    unavailable — fetch failed / no page
    """
    if not record or not (record.get("reference_url") or record.get("database_url")):
        return "unavailable"

    text = _normalize(
        " ".join(
            str(record.get(key) or "")
            for key in ("summary_excerpt", "title", "document_title")
        )
    )
    if not text:
        return "unclear"

    allergen_terms: set[str] = set()
    if profile:
        allergen_terms |= {
            _normalize(term)
            for term in (profile.get("label_search_terms") or set())
            if term
        }
        allergen_terms |= {
            _normalize(term)
            for term in (profile.get("ingredients") or set())
            if term
        }
        for key in ("original", "label"):
            value = profile.get(key)
            if value:
                allergen_terms.add(_normalize(str(value)))
    allergen_terms = {
        term for term in allergen_terms
        if term and len(term) >= 3 and not _is_non_drug_class_term(term)
    }

    has_allergen = any(term in text for term in allergen_terms)
    has_allergy_cue = any(cue in text for cue in MEDLINEPLUS_ALLERGY_CUES)
    if has_allergen or has_allergy_cue:
        return "supports"
    return "unclear"


def enrich_allergy_finding_with_medlineplus(
    conflict: dict,
    profile: dict | None = None,
) -> dict:
    """
    Secondary enrichment after DailyMed / ingredient identity already established
    a finding. MedlinePlus failure or mismatch never drops the finding.
    """
    enriched = dict(conflict)
    med_name = conflict.get("medication") or conflict.get("raw_name") or ""
    rxcui = conflict.get("rxcui")
    record = None
    try:
        from backend.services.evidence.medlineplus import fetch_medlineplus_drug

        record = fetch_medlineplus_drug(
            str(med_name),
            rxcui=str(rxcui) if rxcui else None,
        )
    except Exception:
        record = None

    status = _medlineplus_status_for_allergy(record, profile)
    enriched["medlineplus_status"] = status

    url = None
    if record:
        url = record.get("reference_url") or record.get("database_url")
    if url:
        enriched["supporting_references"] = [{
            "source": "MedlinePlus",
            "title": (
                record.get("title")
                or record.get("document_title")
                or "Patient drug information"
            ),
            "url": url,
            "reference_url": url,
            "excerpt": record.get("summary_excerpt"),
            "role": "patient_education",
            "section": "Patient drug information",
        }]
    else:
        enriched["supporting_references"] = []
        enriched["medlineplus_status"] = "unavailable"

    return enriched


def _append_conflict(
    conflicts: list[dict],
    seen: set,
    conflict: dict,
    *,
    caution: bool = False,
    profile: dict | None = None,
) -> None:
    # One allergy × one medication (rxcui / name) — never twin by match_type.
    key = (
        (conflict.get("allergy") or "").lower(),
        conflict.get("rxcui") or (conflict.get("medication") or "").lower(),
    )
    if key in seen:
        return
    seen.add(key)
    # Provenance is always DailyMed for allergy findings; MedlinePlus is
    # supporting enrichment only (never primary evidence_source).
    conflict = dict(conflict)
    conflict["evidence_source"] = "DailyMed"
    enriched = enrich_allergy_finding_with_medlineplus(conflict, profile)
    conflicts.append(emit_allergy_finding(enriched, caution=caution))


def _direct_ingredient_conflict(
    profile: dict,
    med: dict,
    label_sections: dict,
) -> dict | None:
    """Same-drug identity: patient allergen ingredient is the medication itself.

    When DailyMed hypersensitivity / CI text exists, that excerpt is primary
    clinical evidence. RxNorm identity is the matching mechanism — never the
    sole provenance label when a label section hit is available.
    """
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
    identity_note = (
        f"Patient reports '{profile['original']}'. "
        f"Medication ingredient matches allergen '{matched_ingredient}'."
    )
    if label_hit:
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
            # DailyMed label is primary clinical evidence; identity is mechanism.
            "source": "FDA DailyMed SPL",
            "evidence_source": "DailyMed",
            "section": label_hit.get("section"),
            "reference_url": (
                label_hit.get("reference_url")
                or label_sections.get("_reference_url")
            ),
            "label_excerpt": label_hit.get("label_excerpt"),
            "identity_mechanism": matched_ingredient,
            "recommendation": (
                f"{identity_note} FDA label: {label_hit['evidence']}"
            ),
        }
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
        # Keep finding even without label text; provenance stays DailyMed domain.
        "source": "RxNorm ingredient identity",
        "evidence_source": "DailyMed",
        "reference_url": label_sections.get("_reference_url"),
        "label_excerpt": None,
        "identity_mechanism": matched_ingredient,
        "recommendation": identity_note,
    }


def check_allergy_conflicts(
    medications: list[dict],
    allergies: list[str | dict],
    *,
    dailymed_cache: dict[str, dict] | None = None,
    label_sections_cache: dict[str, dict] | None = None,
) -> dict:
    allergies = [item for item in allergies if _is_plausible_allergen_entry(item)]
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

    dose_documents = None
    try:
        from backend.dose_rule_db import load_dose_documents

        dose_documents = load_dose_documents()
    except Exception:
        dose_documents = None

    for med in medications:
        if med.get("status") != "found":
            continue

        label_sections = _get_label_sections_for_med(
            med,
            dose_documents,
            dailymed_cache=dailymed_cache,
            label_sections_cache=label_sections_cache,
        )

        for profile in profiles:
            # 1) Same-ingredient identity (clinically obvious; no MED-RT class overlap)
            direct = _direct_ingredient_conflict(profile, med, label_sections)
            if direct:
                _append_conflict(conflicts, seen, direct, profile=profile)
                continue

            # 2) DailyMed label mention of normalized allergen / synonyms
            #    (MedlinePlus enrichment attaches only after this / ingredient hit)
            label_only = _scan_label_sections(profile, label_sections, med)
            if label_only:
                _append_conflict(conflicts, seen, label_only, profile=profile)

    return {
        "allergy_conflict_count": len(conflicts),
        "allergy_caution_count": len(cautions),
        "conflicts": conflicts,
        "cautions": cautions,
        "allergies_evaluated": len(profiles),
        "coverage_note": (
            "Allergies evaluated via stored intake concept / RxNorm allergen "
            "identity when selected, same-ingredient identity, and FDA DailyMed "
            "hypersensitivity / contraindication / warnings sections. "
            "MedlinePlus adds optional patient-education context and a soft "
            "consistency flag; it never creates or suppresses findings. "
            "No MED-RT class-overlap matching or curated cross-reactivity catalogs."
        ),
    }
