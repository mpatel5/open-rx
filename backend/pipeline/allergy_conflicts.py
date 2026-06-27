"""
Allergy Conflict Detection

Four complementary strategies (deterministic, auditable):

  1. Curated keyword + RxNorm expansion maps
  2. ISMP / CPIC structured cross-reactivity tables
  3. DailyMed SPL + openFDA label hypersensitivity section scanning
  4. Direct ingredient / drug-class text overlap
"""

import re

from backend.data.allergy_cross_reactivity import CROSS_REACTIVITY_RULES
from backend.pipeline.normalize import lookup_drug_name

# Allergen keyword -> related ingredient names (cross-reactivity / same-class).
ALLERGEN_INGREDIENT_MAP = {
    "penicillin": {
        "penicillin", "penicillin g", "penicillin v", "penicillin g potassium",
        "penicillin g sodium", "penicillin g procaine",
        "amoxicillin", "amoxicillin clavulanate", "ampicillin", "ampicillin sulbactam",
        "piperacillin", "piperacillin tazobactam", "nafcillin", "oxacillin",
        "dicloxacillin", "cloxacillin", "flucloxacillin", "ticarcillin",
    },
    "pcn": {
        "penicillin", "amoxicillin", "ampicillin", "piperacillin", "nafcillin",
    },
    "beta-lactam": {
        "penicillin", "amoxicillin", "ampicillin", "piperacillin", "cephalexin",
        "cefazolin", "ceftriaxone", "meropenem", "ertapenem", "aztreonam",
    },
    "cephalosporin": {
        "cephalexin", "cefazolin", "cefuroxime", "ceftriaxone", "ceftazidime",
        "cefepime", "cefdinir", "cefpodoxime", "cefprozil", "ceftibuten",
        "cefadroxil", "cefotetan", "cefoxitin", "cefixime", "ceftobiprole",
    },
    "cephalexin": {"cephalexin", "cefazolin", "cefuroxime", "ceftriaxone"},
    "carbapenem": {"meropenem", "imipenem", "ertapenem", "doripenem"},
    "monobactam": {"aztreonam"},
    "fluoroquinolone": {
        "ciprofloxacin", "levofloxacin", "moxifloxacin", "ofloxacin",
        "gemifloxacin", "delafloxacin", "norfloxacin",
    },
    "quinolone": {
        "ciprofloxacin", "levofloxacin", "moxifloxacin", "ofloxacin", "norfloxacin",
    },
    "macrolide": {
        "azithromycin", "clarithromycin", "erythromycin", "fidaxomicin",
    },
    "tetracycline": {
        "doxycycline", "minocycline", "tetracycline", "tigecycline", "demeclocycline",
    },
    "aminoglycoside": {
        "gentamicin", "tobramycin", "amikacin", "neomycin", "streptomycin", "plazomicin",
    },
    "sulfa": {
        "sulfamethoxazole", "sulfasalazine", "sulfadiazine", "sulfisoxazole",
        "sulfacetamide", "hydrochlorothiazide", "furosemide", "bumetanide",
        "torsemide", "metolazone", "indapamide", "chlorthalidone",
        "sumatriptan", "celecoxib", "probenecid", "dapsone",
    },
    "sulfonamide": {
        "sulfamethoxazole", "sulfasalazine", "sulfadiazine", "hydrochlorothiazide",
        "furosemide", "celecoxib", "dapsone",
    },
    "trimethoprim": {"trimethoprim", "sulfamethoxazole"},
    "aspirin": {"aspirin", "salicylate", "salsalate", "magnesium salicylate"},
    "salicylate": {"aspirin", "salicylate", "salsalate", "diflunisal"},
    "nsaid": {
        "ibuprofen", "naproxen", "ketorolac", "indomethacin", "meloxicam",
        "diclofenac", "aspirin", "celecoxib", "piroxicam", "sulindac",
        "ketoprofen", "flurbiprofen", "nabumetone", "etodolac", "oxaprozin",
    },
    "codeine": {
        "codeine", "morphine", "hydrocodone", "hydromorphone", "oxycodone",
        "oxymorphone", "fentanyl", "tramadol", "tapentadol", "methadone",
        "buprenorphine", "nalbuphine", "butorphanol",
    },
    "morphine": {
        "morphine", "codeine", "hydrocodone", "hydromorphone", "oxycodone", "heroin",
    },
    "opioid": {
        "morphine", "codeine", "hydrocodone", "oxycodone", "fentanyl", "tramadol",
        "methadone", "buprenorphine", "hydromorphone", "oxymorphone",
    },
    "iodine": {"iodine", "povidone-iodine", "amiodarone", "iodixanol", "iohexol"},
    "contrast": {"iodixanol", "iohexol", "iopamidol", "ioversol", "barium sulfate"},
    "latex": set(),
    "shellfish": set(),
    "egg": set(),
    "ace inhibitor": {
        "lisinopril", "enalapril", "ramipril", "benazepril", "captopril",
        "quinapril", "fosinopril", "moexipril", "perindopril", "trandolapril",
    },
    "arb": {
        "losartan", "valsartan", "irbesartan", "candesartan", "olmesartan",
        "telmisartan", "azilsartan", "eprosartan",
    },
    "statin": {
        "simvastatin", "atorvastatin", "rosuvastatin", "pravastatin",
        "lovastatin", "fluvastatin", "pitavastatin",
    },
    "benzodiazepine": {
        "diazepam", "lorazepam", "alprazolam", "clonazepam", "midazolam",
        "temazepam", "triazolam", "oxazepam", "chlordiazepoxide",
    },
    "local anesthetic": {
        "lidocaine", "bupivacaine", "ropivacaine", "mepivacaine", "procaine", "benzocaine",
    },
    "procaine": {"procaine", "lidocaine", "benzocaine"},
}

# Allergen keyword -> drug class substrings (RxClass / related_concepts matching).
ALLERGEN_CLASS_KEYWORDS = {
    "penicillin": ["penicillin", "beta-lactam"],
    "pcn": ["penicillin", "beta-lactam"],
    "beta-lactam": ["beta-lactam", "penicillin", "cephalosporin", "carbapenem"],
    "cephalosporin": ["cephalosporin"],
    "fluoroquinolone": ["fluoroquinolone", "quinolone"],
    "quinolone": ["quinolone", "fluoroquinolone"],
    "macrolide": ["macrolide"],
    "tetracycline": ["tetracycline"],
    "aminoglycoside": ["aminoglycoside"],
    "sulfa": ["sulfonamide", "thiazide", "loop diuretic", "sulfonylurea"],
    "sulfonamide": ["sulfonamide"],
    "nsaid": ["nonsteroidal anti-inflammatory", "cyclooxygenase inhibitor"],
    "aspirin": ["salicylate", "nonsteroidal anti-inflammatory"],
    "opioid": ["opioid", "opiate"],
    "codeine": ["opioid", "opiate"],
    "morphine": ["opioid", "opiate"],
    "statin": ["hmg-coa reductase inhibitor", "statin"],
    "ace inhibitor": ["ace inhibitor", "angiotensin converting enzyme"],
    "arb": ["angiotensin receptor blocker", "angiotensin ii receptor"],
    "benzodiazepine": ["benzodiazepine"],
    "local anesthetic": ["local anesthetic"],
}

REACTION_SUFFIXES = [
    " rash", " hives", " anaphylaxis", " swelling", " itching",
    " nausea", " vomiting", " dizziness", " shock", " intolerance",
]


def _normalize(value: str | None) -> str:
    if not value:
        return ""
    return value.strip().lower()


def _clean_allergy_label(allergy: str) -> str:
    """Strip common reaction descriptors so 'Penicillin (rash)' resolves to penicillin."""
    cleaned = allergy.strip()
    cleaned = cleaned.split("(")[0].strip()
    cleaned = cleaned.split("-")[0].strip() if cleaned.count("-") == 1 else cleaned

    lower = cleaned.lower()
    for suffix in REACTION_SUFFIXES:
        if lower.endswith(suffix):
            cleaned = cleaned[: -len(suffix)].strip()

    return cleaned


def _get_ingredients(med: dict) -> set[str]:
    related = med.get("related", {})
    ingredients = related.get("IN", [])

    normalized = {_normalize(item) for item in ingredients if item}

    if normalized:
        return normalized

    fallback = _normalize(med.get("generic_name") or med.get("raw_name"))
    return {fallback} if fallback else set()


def _get_drug_classes(med: dict) -> set[str]:
    classes = med.get("related_concepts") or med.get("drug_classes") or []
    return {_normalize(item) for item in classes if item}


def _expand_allergy_from_map(allergy: str) -> tuple[set[str], set[str]]:
    """Expand a free-text allergy using curated ingredient and class maps."""
    allergy = _normalize(allergy)
    ingredients = {allergy}
    classes = set()

    for key, mapped_ingredients in ALLERGEN_INGREDIENT_MAP.items():
        if key in allergy or allergy in key:
            ingredients.update(mapped_ingredients)

    for key, class_keywords in ALLERGEN_CLASS_KEYWORDS.items():
        if key in allergy or allergy in key:
            classes.update(class_keywords)

    return ingredients, classes


def _expand_allergy_via_rxnorm(allergy: str) -> tuple[set[str], set[str]]:
    """
    Resolve any allergy label through RxNorm so drug-name allergies
    (e.g. 'Ciprofloxacin') expand to active ingredients and classes.
    """
    cleaned = _clean_allergy_label(allergy)
    if not cleaned or len(cleaned) < 3:
        return set(), set()

    ingredients = set()
    classes = set()

    for query in {cleaned, cleaned.split()[0]}:
        if len(query) < 3:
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
    """Merge map-based and RxNorm-based expansion for one allergy entry."""
    map_ings, map_classes = _expand_allergy_from_map(allergy)
    rx_ings, rx_classes = _expand_allergy_via_rxnorm(allergy)
    cleaned = _normalize(_clean_allergy_label(allergy))

    return {
        "original": allergy,
        "label": cleaned,
        "ingredients": map_ings | rx_ings | ({cleaned} if cleaned else set()),
        "classes": map_classes | rx_classes,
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


def _allergy_rule_matches_label(allergy: str, rule: dict) -> bool:
    allergy = _normalize(_clean_allergy_label(allergy))
    return any(
        keyword in allergy or allergy in keyword
        for keyword in rule.get("allergen_keywords", [])
    )


def _apply_ismp_cpic_rules(allergy: str, med: dict) -> dict | None:
    """Apply structured ISMP/CPIC cross-reactivity rows."""
    drug_name = med.get("generic_name") or med.get("raw_name")
    med_ingredients = _get_ingredients(med)
    med_classes = _get_drug_classes(med)

    for rule in CROSS_REACTIVITY_RULES:
        if not _allergy_rule_matches_label(allergy, rule):
            continue

        for ingredient in med_ingredients:
            if ingredient in {_normalize(i) for i in rule.get("avoid_ingredients", [])}:
                return {
                    "allergy": allergy,
                    "medication": drug_name,
                    "raw_name": med.get("raw_name"),
                    "rxcui": med.get("rxcui"),
                    "match_type": "ismp_cpic_ingredient",
                    "matched_value": ingredient,
                    "rule_id": rule["rule_id"],
                    "severity": rule["severity"],
                    "source": rule["source"],
                    "recommendation": rule["note"],
                }

        for med_class in med_classes:
            for keyword in rule.get("avoid_class_keywords", []):
                if keyword in med_class:
                    return {
                        "allergy": allergy,
                        "medication": drug_name,
                        "raw_name": med.get("raw_name"),
                        "rxcui": med.get("rxcui"),
                        "match_type": "ismp_cpic_class",
                        "matched_value": med_class,
                        "rule_id": rule["rule_id"],
                        "severity": rule["severity"],
                        "source": rule["source"],
                        "recommendation": rule["note"],
                    }

    return None


def _scan_terms(profile: dict) -> list[str]:
    """Terms to search for inside FDA/DailyMed label text."""
    terms = set(profile.get("ingredients", set())) | {profile.get("label", "")}
    return sorted(term for term in terms if term and len(term) >= 4)


def _find_allergy_sentence(text: str, terms: list[str]) -> str | None:
    """
    Return the first label sentence that mentions an allergy term in a
    hypersensitivity / contraindication context.
    """
    if not text:
        return None

    context_words = (
        "hypersensitivity", "allergic", "anaphylaxis", "contraindicated",
        "cross-sensitivity", "cross sensitivity", "history of allergy",
    )

    for sentence in re.split(r"(?<=[.;])\s+", text):
        sentence_lower = sentence.lower()
        if not any(word in sentence_lower for word in context_words):
            continue

        for term in terms:
            if term in sentence_lower:
                return sentence.strip()[:250]

    return None


def _get_dailymed_sections_for_med(med: dict) -> dict:
    from backend.apis.dailymed import fetch_label_sections, search_dailymed

    drug_name = med.get("generic_name") or med.get("raw_name")
    dailymed_result = search_dailymed(drug_name)
    label = dailymed_result.get("primary_match")
    if not label:
        return {}

    return fetch_label_sections(label.get("setid"))


def _scan_cached_dailymed(profile: dict, sections: dict, med: dict) -> dict | None:
    if not sections or sections.get("error"):
        return None

    drug_name = med.get("generic_name") or med.get("raw_name")
    terms = _scan_terms(profile)
    if not terms:
        return None

    for section_name in ("contraindications", "warnings", "boxed_warning", "hypersensitivity"):
        for text in sections.get(section_name, []):
            sentence = _find_allergy_sentence(text, terms)
            if sentence:
                return {
                    "allergy": profile["original"],
                    "medication": drug_name,
                    "raw_name": med.get("raw_name"),
                    "rxcui": med.get("rxcui"),
                    "match_type": "dailymed_label",
                    "matched_value": section_name,
                    "section": section_name,
                    "evidence": sentence,
                    "severity": "high",
                    "source": "DailyMed SPL",
                    "recommendation": (
                        f"DailyMed label for {drug_name} mentions "
                        f"'{profile['original']}' in the {section_name} section."
                    ),
                }
    return None


def _scan_cached_openfda(profile: dict, sections: dict, med: dict, ingredient: str) -> dict | None:
    if not sections:
        return None

    drug_name = med.get("generic_name") or med.get("raw_name")
    terms = _scan_terms(profile)
    if not terms:
        return None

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


def check_allergy_conflicts(medications: list[dict], allergies: list[str]) -> dict:
    if not allergies:
        return {
            "allergy_conflict_count": 0,
            "conflicts": [],
            "note": "No allergies documented in upload.",
        }

    profiles = [_build_allergy_profile(allergy) for allergy in allergies]
    conflicts = []
    seen = set()

    for allergy in allergies:
        for med in medications:
            if med.get("status") != "found":
                continue

            drug_name = med.get("generic_name") or med.get("raw_name")

            # ISMP / CPIC structured cross-reactivity
            ismp_hit = _apply_ismp_cpic_rules(allergy, med)
            if ismp_hit:
                _append_conflict(conflicts, seen, ismp_hit)

    for profile in profiles:
        for med in medications:
            if med.get("status") != "found":
                continue

            drug_name = med.get("generic_name") or med.get("raw_name")
            med_classes = _get_drug_classes(med)
            matched_ingredient = None
            matched_class = None

            for ingredient in _get_ingredients(med):
                hit = _ingredient_match(profile, ingredient)
                if hit:
                    matched_ingredient = ingredient
                    break

            if not matched_ingredient:
                matched_class = _class_match(profile, med_classes)

            if matched_ingredient or matched_class:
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
                    "source": "OpenRx ingredient/class match",
                    "recommendation": (
                        f"Patient reports allergy to '{profile['original']}'. "
                        f"Review use of {drug_name} due to {match_type} match on '{matched_value}'."
                    ),
                })

    # Label scanning: fetch each med's DailyMed/openFDA sections once.
    from backend.pipeline.interactions import _get_openfda_label_sections

    for med in medications:
        if med.get("status") != "found":
            continue

        dailymed_sections = _get_dailymed_sections_for_med(med)
        openfda_cache: dict[str, dict] = {}

        for profile in profiles:
            dailymed_hit = _scan_cached_dailymed(profile, dailymed_sections, med)
            if dailymed_hit:
                _append_conflict(conflicts, seen, dailymed_hit)

            for ingredient in _get_ingredients(med):
                if ingredient not in openfda_cache:
                    openfda_cache[ingredient] = _get_openfda_label_sections(ingredient)

                openfda_hit = _scan_cached_openfda(
                    profile,
                    openfda_cache[ingredient],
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
        "ismp_cpic_rules_loaded": len(CROSS_REACTIVITY_RULES),
        "coverage_note": (
            "Allergies are evaluated with ISMP/CPIC cross-reactivity tables, RxNorm "
            "expansion, ingredient/class matching, and DailyMed/openFDA label "
            "hypersensitivity section scanning."
        ),
    }
