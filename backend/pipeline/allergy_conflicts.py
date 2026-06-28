"""
Allergy conflict detection — label- and guideline-referenced (no hardcoded drug lists).

  1. RxNorm resolution of stated allergy → ingredients + drug classes
  2. Direct ingredient / RxClass overlap with active medications
  3. ISMP/CPIC cross-reactivity references (RxClass + FDA label text)
  4. DailyMed SPL + openFDA hypersensitivity / contraindication scanning
"""

import re

from backend.data.allergy_cross_reactivity import load_cross_reactivity_rules
from backend.pipeline.normalize import lookup_drug_name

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


def _expand_allergy_via_rxnorm(allergy: str) -> tuple[set[str], set[str]]:
    cleaned = _clean_allergy_label(allergy)
    if not cleaned or len(cleaned) < 2:
        return set(), set()

    ingredients: set[str] = set()
    classes: set[str] = set()

    for query in {cleaned, cleaned.split()[0]}:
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


def _build_allergy_profile(allergy: str) -> dict:
    rx_ings, rx_classes = _expand_allergy_via_rxnorm(allergy)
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


def _rxclass_rule_match(rule: dict, med_classes: set[str]) -> str | None:
    for keyword in rule.get("rxclass_keywords") or []:
        keyword = _normalize(keyword)
        for med_class in med_classes:
            if keyword in med_class or med_class in keyword:
                return med_class
    return None


def _allergy_rule_matches_label(allergy: str, rule: dict) -> bool:
    allergy = _normalize(_clean_allergy_label(allergy))
    return any(
        keyword in allergy or allergy in keyword
        for keyword in rule.get("allergen_keywords", [])
    )


def _scan_terms(profile: dict, rule: dict | None = None) -> list[str]:
    terms = set(profile.get("ingredients", set())) | {profile.get("label", "")}
    if rule:
        terms.update(_normalize(p) for p in rule.get("label_search_phrases") or [])
        terms.update(_normalize(k) for k in rule.get("allergen_keywords") or [])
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


def _get_label_sections_for_med(med: dict) -> dict:
    """Load FDA label allergy-relevant sections from cache or DailyMed."""
    drug_name = med.get("generic_name") or med.get("raw_name")
    ingredient = _normalize(drug_name)

    try:
        from backend.dose_rule_db import load_dose_documents

        doc = load_dose_documents().get(ingredient)
        if doc and (doc.get("label_sections") or doc.get("dosing_excerpt")):
            sections = _sections_from_dose_document(doc)
            if any(sections.values()):
                sections["_reference_url"] = doc.get("reference_url")
                return sections
    except Exception:
        pass

    from backend.apis.dailymed import fetch_label_sections, search_dailymed

    dailymed_result = search_dailymed(drug_name)
    label = dailymed_result.get("primary_match")
    if not label:
        return {}
    sections = fetch_label_sections(label.get("setid"))
    if label.get("setid"):
        sections["_reference_url"] = (
            f"https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid={label['setid']}"
        )
    return sections


def _scan_label_sections(
    profile: dict,
    sections: dict,
    med: dict,
    *,
    rule: dict | None = None,
    match_type: str = "dailymed_label",
    source: str = "FDA DailyMed SPL",
) -> dict | None:
    if not sections or sections.get("error"):
        return None

    drug_name = med.get("generic_name") or med.get("raw_name")
    terms = _scan_terms(profile, rule)
    if not terms:
        return None

    reference_url = sections.get("_reference_url")

    for section_name in ALLERGY_SECTION_KEYS:
        for text in sections.get(section_name, []):
            sentence = _find_allergy_sentence(text, terms)
            if sentence:
                rec = (
                    f"FDA label for {drug_name} mentions '{profile['original']}' "
                    f"in the {section_name} section."
                )
                if rule:
                    rec = f"{rule.get('note', rec)} Label excerpt: {sentence[:120]}"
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
                    "severity": rule.get("severity", "high") if rule else "high",
                    "source": rule.get("source", source) if rule else source,
                    "reference_url": rule.get("reference_url") if rule else reference_url,
                    "rule_id": rule.get("rule_id") if rule else None,
                    "recommendation": rec,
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


def _apply_cross_reactivity_rule(
    allergy: str,
    profile: dict,
    med: dict,
    label_sections: dict,
) -> dict | None:
    """Apply ISMP/CPIC reference when RxClass matches or label cites cross-reactivity."""
    med_classes = _get_drug_classes(med)
    drug_name = med.get("generic_name") or med.get("raw_name")

    for rule in load_cross_reactivity_rules():
        if not _allergy_rule_matches_label(allergy, rule):
            continue

        label_hit = _scan_label_sections(
            profile, label_sections, med, rule=rule, match_type="guideline_label",
        )
        if label_hit:
            return label_hit

        matched_class = _rxclass_rule_match(rule, med_classes)
        if matched_class:
            return {
                "allergy": profile["original"],
                "medication": drug_name,
                "raw_name": med.get("raw_name"),
                "rxcui": med.get("rxcui"),
                "match_type": "guideline_rxclass",
                "matched_value": matched_class,
                "rule_id": rule["rule_id"],
                "severity": rule["severity"],
                "source": rule["source"],
                "reference_url": rule.get("reference_url"),
                "recommendation": (
                    f"{rule['note']} Medication class '{matched_class}' matched "
                    f"cross-reactivity reference — verify FDA label."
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


def check_allergy_conflicts(medications: list[dict], allergies: list[str]) -> dict:
    if not allergies:
        return {
            "allergy_conflict_count": 0,
            "conflicts": [],
            "note": "No allergies documented in upload.",
        }

    profiles = [_build_allergy_profile(allergy) for allergy in allergies]
    rules = load_cross_reactivity_rules()
    conflicts: list[dict] = []
    seen: set = set()

    for med in medications:
        if med.get("status") != "found":
            continue

        drug_name = med.get("generic_name") or med.get("raw_name")
        label_sections = _get_label_sections_for_med(med)
        openfda_cache: dict[str, dict] = {}

        for allergy, profile in zip(allergies, profiles):
            # Guideline + label cross-reactivity (ISMP/CPIC references, no drug lists)
            guideline_hit = _apply_cross_reactivity_rule(allergy, profile, med, label_sections)
            if guideline_hit:
                _append_conflict(conflicts, seen, guideline_hit)

            # Direct RxNorm ingredient overlap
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
            elif not guideline_hit:
                # Label-only: allergy term appears in hypersensitivity section
                label_only = _scan_label_sections(profile, label_sections, med)
                if label_only:
                    _append_conflict(conflicts, seen, label_only)

        # openFDA fallback per ingredient
        from backend.pipeline.interactions import _get_openfda_label_sections

        for profile in profiles:
            for ingredient in _get_ingredients(med):
                if ingredient not in openfda_cache:
                    openfda_cache[ingredient] = _get_openfda_label_sections(ingredient)
                openfda_hit = _scan_openfda(profile, openfda_cache[ingredient], med, ingredient)
                if openfda_hit:
                    _append_conflict(conflicts, seen, openfda_hit)
                    break

    return {
        "allergy_conflict_count": len(conflicts),
        "conflicts": conflicts,
        "allergies_evaluated": len(profiles),
        "cross_reactivity_references_loaded": len(rules),
        "coverage_note": (
            "Allergies evaluated via RxNorm ingredient/class resolution, ISMP/CPIC "
            "cross-reactivity references (RxClass + label text), and FDA DailyMed/openFDA "
            "hypersensitivity sections — no hardcoded drug lists."
        ),
    }
