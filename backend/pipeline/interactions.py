"""
Drug Interaction Checker
Uses openFDA drug label data as an open/public evidence source.

MVP approach:
- Use RxNorm-normalized ingredients from the medication list.
- Query openFDA label data for each ingredient.
- Search FDA label sections for evidence of interactions.
"""

import re
from collections import defaultdict

import requests

from backend.db_cache import get_cached, set_cached

OPENFDA_LABEL_URL = "https://api.fda.gov/drug/label.json"

# FDA labels often describe interactions using common clinical language.
# These keywords help distinguish true interaction statements from
# simple medication mentions.
#
# Future:
# Replace keyword filtering with NLP-based relationship extraction.
INTERACTION_KEYWORDS = [
    "interaction", "interactions", "interact",
    "drug interaction", "drug interactions",
    "concomitant", "concomitant use",
    "coadministration", "co-administration",
    "co-administered", "coadministered",
    "combined use",
    "avoid", "avoid use",
    "contraindicated", "contraindication",
    "not recommended",
    "monitor", "monitor closely", "monitoring",
    "adjust dose", "dose adjustment",
    "increased risk", "increase the risk", "risk of",
    "may increase", "may decrease", "may enhance",
    "may potentiate", "potentiate",
    "plasma concentrations", "serum concentrations",
    "auc", "cmax", "clearance", "metabolism",
    "cyp", "inhibitor", "inducer",
    "bleeding", "hemorrhage", "qt prolongation",
    "serotonin syndrome", "hypotension", "hyperkalemia",
    "hypoglycemia", "renal impairment", "toxicity",
]

NEGATIVE_INTERACTION_PHRASES = [
    "no meaningful clinically important",
    "no clinically important",
    "no significant interaction",
    "no pharmacokinetic interaction",
    "no interaction was observed",
    "did not affect",
    "did not alter",
    "no effect on",
]


def _normalize(value: str | None) -> str:
    if not value:
        return ""
    return value.strip().lower()


def _get_ingredients(med: dict) -> set[str]:
    related = med.get("related", {})
    ingredients = related.get("IN", [])

    if not ingredients:
        fallback = med.get("generic_name") or med.get("raw_name")
        ingredients = [fallback]

    return {
        _normalize(item)
        for item in ingredients
        if _normalize(item)
    }


def _get_openfda_label_sections(ingredient: str) -> dict:
    cache_key = f"openfda_label:{ingredient.lower().strip()}"

    # Check local cache first before calling the FDA API.
    cached = get_cached(cache_key, source="openFDA")
    if cached is not None:
        return cached

    query = f'openfda.generic_name:"{ingredient}"'
    params = {
        "search": query,
        "limit": 1,
    }

    try:
        response = requests.get(OPENFDA_LABEL_URL, params=params, timeout=10)

        if response.status_code == 404:
            result = {}
            set_cached(cache_key, "openFDA", result)
            return result

        response.raise_for_status()
        data = response.json()
        results = data.get("results", [])

        if not results:
            result = {}
            set_cached(cache_key, "openFDA", result)
            return result

        label = results[0]

        result = {
            "drug_interactions": label.get("drug_interactions", []),
            "warnings": label.get("warnings", []),
            "boxed_warning": label.get("boxed_warning", []),
            "contraindications": label.get("contraindications", []),
        }

        set_cached(cache_key, "openFDA", result)
        return result

    except requests.RequestException:
        return {}


def _section_text(value) -> str:
    if isinstance(value, list):
        return " ".join(value).lower()
    if isinstance(value, str):
        return value.lower()
    return ""


def _summarize_evidence(text: str, max_length: int = 250) -> str:
    """
    Produce a concise FDA evidence snippet for reports while
    preserving the important clinical language.
    """
    if not text:
        return ""

    # collapse whitespace
    text = " ".join(text.split())

    if len(text) <= max_length:
        return text

    cutoff = text.rfind(" ", 0, max_length)

    if cutoff == -1:
        cutoff = max_length

    return text[:cutoff].rstrip() + "..."

def _is_negative_interaction_statement(sentence: str) -> bool:
    s = sentence.lower()

    return any(
        phrase in s
        for phrase in NEGATIVE_INTERACTION_PHRASES
    )

def _has_interaction_language(sentence: str) -> bool:
    """
    A medication mention alone is not enough.

    Example:
        "Patients taking warfarin should..."
    does not necessarily imply an interaction.

    We require interaction-related language in the same sentence.
    """
    normalized_sentence = sentence.lower()

    return any(
        keyword in normalized_sentence
        for keyword in INTERACTION_KEYWORDS
    )


def _is_combination_product_false_positive(sentence: str, source: str, target: str) -> bool:
    s = sentence.lower()
    source = source.lower()
    target = target.lower()

    combo_phrases = [
        f"{source} and {target}",
        f"{target} and {source}",
        f"{source}/{target}",
        f"{target}/{source}",
        f"{source}-{target}",
        f"{target}-{source}",
    ]

    product_words = [
        "tablet", "tablets",
        "capsule", "capsules",
        "solution", "suspension",
        "product",
    ]

    return (
        any(phrase in s for phrase in combo_phrases)
        and any(word in s for word in product_words)
    )

def _compile_ingredient_pattern(ingredients: list[str],) -> re.Pattern | None:
    escaped = [re.escape(ingredient) for ingredient in ingredients if ingredient]

    if not escaped:
        return None

    return re.compile(
        r"\b(" + "|".join(escaped) + r")\b",
        re.IGNORECASE
    )


def _find_label_interactions(source_ingredient: str, sections: dict, all_ingredients: list[str],) -> list[dict]:
    """
    Scan one FDA label once and find mentions of any other ingredient
    in the patient's medication list.

    This replaces the older pair-by-pair scan approach.
    """
    matches = []


    targets = [
        ingredient
        for ingredient in all_ingredients
        if ingredient != source_ingredient
    ]

    target_pattern = _compile_ingredient_pattern(targets)

    if not target_pattern:
        return matches

    section_severity = {
        "boxed_warning": "high",
        "contraindications": "high",
        "drug_interactions": "moderate",
        "warnings": "low",
    }

    for section_name, value in sections.items():
        text = _section_text(value)

        # Sentence-level extraction gives clearer evidence than returning
        # an entire FDA label section.
        sentences = re.split(r"(?<=[.!?])\s+", text)

        for sentence in sentences:
            sentence = sentence.strip()

            if not sentence:
                continue

            if not _has_interaction_language(sentence):
                continue

            if _is_negative_interaction_statement(sentence):
                continue

            mentioned_targets = {
                match.group(0).lower()
                for match in target_pattern.finditer(sentence)
            }

            for target in mentioned_targets:
                if _is_combination_product_false_positive(
                    sentence,
                    source_ingredient,
                    target,
                ):
                    continue

                if section_name in {"contraindications", "boxed_warning"}:
                    interaction_terms = [
                        "concomitant",
                        "coadministered",
                        "combined with",
                        "interaction",
                        "interactions",
                        "avoid use with",
                        "should not be used with",
                    ]

                    if not any(term in sentence.lower() for term in interaction_terms):
                        continue

                matches.append({
                    "source_ingredient": source_ingredient,
                    "target_ingredient": target,
                    "section": section_name,
                    "severity": section_severity.get(section_name, "needs_review"),
                    "evidence_summary": _summarize_evidence(sentence),
                    "full_evidence": sentence,
                })

    return matches


def _highest_severity(matches: list[dict]) -> str:
    priority = {
        "high": 3,
        "moderate": 2,
        "low": 1,
        "needs_review": 0,
    }

    if not matches:
        return "needs_review"

    return max(
        matches,
        key=lambda item: priority.get(item.get("severity", "needs_review"), 0)
    ).get("severity", "needs_review")


def _overall_severity(interactions: list[dict]) -> str:
    if not interactions:
        return "none"

    priority = {
        "high": 3,
        "moderate": 2,
        "low": 1,
        "needs_review": 0,
    }

    return max(
        interactions,
        key=lambda item: priority.get(item.get("severity", "needs_review"), 0)
    ).get("severity", "needs_review")

def _top_evidence(matches: list[dict], limit: int = 3) -> list[dict]:
    priority = {
        "high": 3,
        "moderate": 2,
        "low": 1,
        "needs_review": 0,
    }

    seen = set()
    unique = []

    for match in sorted(
        matches,
        key=lambda item: (
            priority.get(item.get("severity", "needs_review"), 0),
            item.get("section", ""),
        ),
        reverse=True,
    ):
        key = (
            match.get("source_ingredient"),
            match.get("target_ingredient"),
            match.get("section"),
            match.get("evidence_summary") or match.get("full_evidence"),
        )

        if key in seen:
            continue

        seen.add(key)
        unique.append(match)

        if len(unique) >= limit:
            break

    return unique


def check_interactions(medications: list[dict]) -> dict:
    # Normalize medications to active ingredients before checking interactions.
    #
    # Example:
    #   Lipitor      -> atorvastatin
    #   Atorvastatin -> atorvastatin
    #
    # This prevents duplicate interaction checks and keeps brand/generic
    # names evaluated consistently.
    ingredient_map = {}

    for med in medications:
        if isinstance(med, str):
            med = {
                "raw_name": med,
                "generic_name": med,
                "related": {"IN": [med]},
                "rxcui": None,
            }
        
        status = med.get("status")
        if status and status != "found":
            continue

                
        ingredients = _get_ingredients(med)

        for ingredient in ingredients:
            alias = med.get("raw_name") or med.get("generic_name")

            if ingredient not in ingredient_map:
                ingredient_map[ingredient] = {
                    "raw_name": alias,
                    "rxcui": med.get("rxcui"),
                    "ingredients": {ingredient},
                    "aliases": [alias],
                }
            elif alias and alias not in ingredient_map[ingredient]["aliases"]:
                ingredient_map[ingredient]["aliases"].append(alias)

    med_infos = list(ingredient_map.values())

    # Load each FDA label once per run.
    label_cache = {}

    for item in med_infos:
        for ingredient in item["ingredients"]:
            if ingredient not in label_cache:
                label_cache[ingredient] = _get_openfda_label_sections(ingredient)

    # Build ingredient -> medication metadata lookup.
    #
    # Example:
    #   atorvastatin -> {
    #       raw_name: "Lipitor",
    #       aliases: ["Lipitor", "Atorvastatin"]
    #   }
    #
    # This allows us to reconstruct medication names after evidence is found
    # at the ingredient level.
    ingredient_to_med = {}

    for med_info in med_infos:
        for ingredient in med_info["ingredients"]:
            ingredient_to_med[ingredient] = med_info

    all_ingredients = list(ingredient_to_med.keys())


    # Interaction graph:
    #
    # Key:
    #   ("ibuprofen", "warfarin")
    #
    # Value:
    #   [
    #       FDA evidence sentence 1,
    #       FDA evidence sentence 2,
    #       ...
    #   ]
    #
    # Multiple FDA sections may mention the same interaction.
    # We aggregate all evidence before assigning severity.
    pair_evidence = defaultdict(list)

    # Complexity Analysis
    #
    # Old approach:
    #   O(n² × label_text_scan)
    #
    # New approach:
    #   O(total FDA label text scanned + interaction evidence edges)
    #
    # Each FDA label is scanned only once.
    for source_ingredient in all_ingredients:
        sections = label_cache.get(source_ingredient, {})

        edges = _find_label_interactions(
            source_ingredient=source_ingredient,
            sections=sections,
            all_ingredients=all_ingredients,
        )

        for edge in edges:
            # Convert directional evidence into an undirected interaction pair.
            #
            # Example:
            #   warfarin -> ibuprofen
            #   ibuprofen -> warfarin
            #
            # Both become:
            #   ("ibuprofen", "warfarin")
            pair_key = tuple(sorted([
                edge["source_ingredient"],
                edge["target_ingredient"],
            ]))

            pair_evidence[pair_key].append(edge)

    interactions = []

    # Create final interaction records.
    #
    # At this point all FDA evidence has already been collected.
    # We now:
    #   1. Determine highest severity
    #   2. Generate risk description
    #   3. Build API/frontend/report response objects
    for pair_key, pair_matches in pair_evidence.items():
        ingredient_a, ingredient_b = pair_key

        med_a = ingredient_to_med[ingredient_a]
        med_b = ingredient_to_med[ingredient_b]

        severity = _highest_severity(pair_matches)

        if severity == "high":
            risk = (
                "Potential high-risk interaction based on FDA boxed warning "
                "or contraindication section"
            )
        elif severity == "moderate":
            risk = (
                "Potential interaction identified in FDA drug interactions section"
            )
        elif severity == "low":
            risk = (
                "Potential interaction mentioned in FDA warning section"
            )
        else:
            risk = (
                "Potential interaction mentioned in FDA label safety text"
            )

        interactions.append({
            "drug1": med_a["raw_name"],
            "drug1_aliases": med_a["aliases"],
            "drug2": med_b["raw_name"],
            "drug2_aliases": med_b["aliases"],
            "ingredients": [ingredient_a, ingredient_b],
            "severity": severity,
            "risk": risk,
            "evidence": _top_evidence(pair_matches),
            "evidence_count": len(pair_matches),
            "source": "openFDA drug label API",
            "recommendation": (
                "Review the FDA label sections and clinical context "
                "before continuing both medications."
            ),
        })

    return {
        "interaction_count": len(interactions),
        "interactions": interactions,
        "severity": _overall_severity(interactions),
    }
