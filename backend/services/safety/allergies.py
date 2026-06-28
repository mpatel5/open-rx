"""
Allergy conflict detection — label- and guideline-referenced (no hardcoded drug lists).

  1. RxNorm resolution of stated allergy → ingredients + drug classes
  2. Direct ingredient / RxClass overlap with active medications
  3. FDA DailyMed SPL + openFDA hypersensitivity / contraindication scanning
"""

from __future__ import annotations

import re

from backend.services.normalization.rxnorm import lookup_drug_name
from backend.pipeline.cache import get_label_sections, get_openfda_label_sections

REACTION_SUFFIXES = [
    " rash", " hives", " anaphylaxis", " swelling", " itching",
    " nausea", " vomiting", " dizziness", " shock", " intolerance",
]

ALLERGY_SECTION_KEYS = ("contraindications", "warnings", "boxed_warning", "hypersensitivity")

HYPERSENSITIVITY_CONTEXT = (
    "hypersensitivity", "allergic", "anaphylaxis", "contraindicated",
    "cross-sensitivity", "cross sensitivity", "cross-reactive", "cross reactive",
    "history of allergy", "serious skin reaction",
)


def _normalize(value: str | None) -> str:
    if not value:
        return ""
    return value.strip().lower()


def _clean_allergy_label(allergy: str) -> str:
    cleaned = allergy.strip()
    cleaned = cleaned.split("(")[0].strip()
    if cleaned.count("-") == 1:
        cleaned = cleaned.split("-")[0].strip()
    lower = cleaned.lower()
    for suffix in REACTION_SUFFIXES:
        if lower.endswith(suffix):
            cleaned = cleaned[: -len(suffix)].strip()
    return cleaned


def _get_ingredients(med: dict) -> set[str]:
    related = med.get("related", {})
    ingredients = related.get("IN", [])
    normalized = {_normalize(item) for item in ingredients if item}
    for item in med.get("ingredients") or []:
        if item:
            normalized.add(_normalize(item))
    if normalized:
        return normalized
    fallback = _normalize(med.get("generic_name") or med.get("raw_name"))
    return {fallback} if fallback else set()


def _get_drug_classes(med: dict) -> set[str]:
    classes = med.get("related_concepts") or med.get("drug_classes") or []
    return {_normalize(item) for item in classes if item}


def _extract_profile_terms_from_med(med: dict) -> tuple[set[str], set[str]]:
    ingredients: set[str] = set()
    classes: set[str] = set()
    generic = _normalize(med.get("generic_name"))
    if generic:
        ingredients.add(generic)
    for item in med.get("related", {}).get("IN", []):
        if item:
            ingredients.add(_normalize(item))
    for item in med.get("related_concepts") or med.get("drug_classes") or []:
        if item:
            classes.add(_normalize(item))
    return ingredients, classes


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
) -> tuple[set[str], set[str]] | None:
    queries = {_normalize(cleaned)}
    first = cleaned.split()[0] if cleaned.split() else ""
    if len(first) >= 2:
        queries.add(_normalize(first))

    for query in queries:
        if len(query) < 2:
            continue
        if query in med_index:
            return _extract_profile_terms_from_med(med_index[query])
        for key, med in med_index.items():
            if query in key or key in query:
                return _extract_profile_terms_from_med(med)
    return None


def _expand_allergy_via_rxnorm(
    allergy: str,
    medications: list[dict] | None = None,
) -> tuple[set[str], set[str]]:
    cleaned = _clean_allergy_label(allergy)
    if not cleaned or len(cleaned) < 2:
        return set(), set()

    if medications:
        from_meds = _resolve_allergy_from_medications(cleaned, _build_med_ingredient_index(medications))
        if from_meds is not None:
            return from_meds

    ingredients: set[str] = set()
    classes: set[str] = set()

    for query in {_normalize(cleaned), _normalize(cleaned.split()[0])}:
        if len(query) < 2:
            continue
        result = lookup_drug_name(query, log_label="allergy RxNorm")
        if result.get("status") != "found":
            continue
        generic = _normalize(result.get("generic_name"))
        if generic:
            ingredients.add(generic)
        for item in result.get("related", {}).get("IN", []):
            if item:
                ingredients.add(_normalize(item))
        for item in result.get("related_concepts", []):
            if item:
                classes.add(_normalize(item))

    return ingredients, classes


def _build_allergy_profile(allergy: str, medications: list[dict] | None = None) -> dict:
    rx_ings, rx_classes = _expand_allergy_via_rxnorm(allergy, medications)
    cleaned = _normalize(_clean_allergy_label(allergy))
    return {
        "original": allergy,
        "label": cleaned,
        "ingredients": rx_ings | ({cleaned} if cleaned else set()),
        "classes": rx_classes,
    }


def _ingredient_match(profile: dict, ingredient: str) -> str | None:
    ingredient = _normalize(ingredient)
    for term in profile["ingredients"]:
        if not term:
            continue
        if term == ingredient or term in ingredient or ingredient in term:
            return term
    return None


def _class_match(profile: dict, med_classes: set[str]) -> str | None:
    if not profile["classes"]:
        return None
    for class_keyword in profile["classes"]:
        for med_class in med_classes:
            if class_keyword in med_class or med_class in class_keyword:
                return class_keyword
    return None


def _scan_terms(profile: dict) -> list[str]:
    terms = set(profile.get("ingredients", set())) | {profile.get("label", "")}
    return sorted(term for term in terms if term and len(term) >= 3)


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
                    "source": source,
                    "reference_url": reference_url,
                    "recommendation": (
                        f"FDA label for {drug_name} mentions '{profile['original']}' "
                        f"in the {section_name} section."
                    ),
                }
    return None


def _scan_openfda(profile: dict, sections: dict, med: dict, ingredient: str) -> dict | None:
    if not sections:
        return None
    drug_name = med.get("generic_name") or med.get("raw_name")
    terms = _scan_terms(profile)
    for section_name, values in sections.items():
        if section_name not in {"contraindications", "warnings", "boxed_warning"}:
            continue
        for value in values or []:
            text = value if isinstance(value, str) else " ".join(value)
            sentence = _find_allergy_sentence(text, terms)
            if sentence:
                return {
                    "allergy": profile["original"],
                    "medication": drug_name,
                    "raw_name": med.get("raw_name"),
                    "rxcui": med.get("rxcui"),
                    "match_type": "openfda_label",
                    "matched_value": ingredient,
                    "section": section_name,
                    "evidence": sentence,
                    "label_excerpt": sentence,
                    "severity": "high",
                    "source": "openFDA drug label",
                    "recommendation": (
                        f"FDA label {section_name} for {drug_name} mentions "
                        f"'{profile['original']}' in a hypersensitivity context."
                    ),
                }
    return None


def _append_conflict(conflicts: list[dict], seen: set, conflict: dict) -> None:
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
    conflicts.append(conflict)


def check_allergy_conflicts(
    medications: list[dict],
    allergies: list[str],
    *,
    dailymed_cache: dict[str, dict] | None = None,
    label_sections_cache: dict[str, dict] | None = None,
) -> dict:
    if not allergies:
        return {
            "allergy_conflict_count": 0,
            "conflicts": [],
            "note": "No allergies documented in upload.",
        }

    profiles = [_build_allergy_profile(allergy, medications) for allergy in allergies]
    conflicts: list[dict] = []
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

        drug_name = med.get("generic_name") or med.get("raw_name")
        label_sections = _get_label_sections_for_med(
            med,
            dose_documents,
            dailymed_cache=dailymed_cache,
            label_sections_cache=label_sections_cache,
        )

        for allergy, profile in zip(allergies, profiles):
            # FDA label cross-check for direct allergy overlap
            matched_ingredient = None
            for ingredient in _get_ingredients(med):
                hit = _ingredient_match(profile, ingredient)
                if hit:
                    matched_ingredient = hit
                    break

            matched_class = None if matched_ingredient else _class_match(profile, _get_drug_classes(med))

            if matched_ingredient or matched_class:
                label_hit = _scan_label_sections(profile, label_sections, med)
                match_type = "ingredient" if matched_ingredient else "drug_class"
                matched_value = matched_ingredient or matched_class
                _append_conflict(conflicts, seen, {
                    "allergy": profile["original"],
                    "medication": drug_name,
                    "raw_name": med.get("raw_name"),
                    "rxcui": med.get("rxcui"),
                    "match_type": match_type,
                    "matched_value": matched_value,
                    "resolved_allergen_terms": sorted(profile["ingredients"])[:10],
                    "severity": "high",
                    "source": "RxNorm + FDA label",
                    "reference_url": label_sections.get("_reference_url"),
                    "label_excerpt": label_hit.get("label_excerpt") if label_hit else None,
                    "recommendation": (
                        f"Patient reports '{profile['original']}'. "
                        f"RxNorm {match_type} match on '{matched_value}'"
                        + (f"; label: {label_hit['evidence'][:100]}" if label_hit else " — review FDA label.")
                    ),
                })
            else:
                label_only = _scan_label_sections(profile, label_sections, med)
                if label_only:
                    _append_conflict(conflicts, seen, label_only)

        for profile in profiles:
            for ingredient in _get_ingredients(med):
                openfda_hit = _scan_openfda(
                    profile,
                    get_openfda_label_sections(ingredient),
                    med,
                    ingredient,
                )
                if openfda_hit:
                    _append_conflict(conflicts, seen, openfda_hit)
                    break

    return {
        "allergy_conflict_count": len(conflicts),
        "conflicts": conflicts,
        "allergies_evaluated": len(profiles),
        "coverage_note": (
            "Allergies evaluated via RxNorm ingredient/class resolution and FDA DailyMed/openFDA "
            "hypersensitivity sections — no hardcoded drug lists."
        ),
    }
