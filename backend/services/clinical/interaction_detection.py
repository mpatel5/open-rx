"""
Neutral drug-drug interaction detection utilities for Clinical Intelligence.

Reusable mechanics: ingredient normalization, pair generation, bidirectional
label scanning, duplicate suppression, and interaction report assembly.

The authoritative finding producer is
``backend.services.intelligence.families.interactions``.
"""

from __future__ import annotations

import re
from collections import defaultdict

from backend.pipeline.cache import get_openfda_label_sections
from backend.services.findings.emitter import emit_interaction_finding
from backend.services.knowledge.interaction_rules import (
    ACE_INGREDIENTS,
    ANTICOAGULANT_INGREDIENTS,
    ARB_INGREDIENTS,
    INTERACTION_KEYWORDS,
    LABEL_SECTION_SEVERITY,
    NEGATIVE_INTERACTION_PHRASES,
    SEVERITY_PRIORITY,
    THIAZIDE_INGREDIENTS,
    TMP_SMX_INGREDIENTS,
)
from backend.services.normalization.rxnorm import _clean_lookup_name
from backend.services.reports.clinical_text import truncate_excerpt


def _normalize(value: str | None) -> str:
    if not value:
        return ""
    return value.strip().lower()


def _normalize_ingredient_token(value: str | None) -> str:
    norm = _normalize(value)
    if not norm:
        return ""
    cleaned = _clean_lookup_name(norm).strip().lower()
    return cleaned or norm


def _split_ingredient_tokens(value: str | None) -> set[str]:
    norm = _normalize(value)
    if not norm:
        return set()
    if " / " in norm:
        parts = {part.strip() for part in norm.split(" / ") if part.strip()}
    else:
        parts = {norm}
    return {
        token
        for part in parts
        for token in [_normalize_ingredient_token(part)]
        if token
    }


def _get_ingredients(med: dict) -> set[str]:
    related = med.get("related", {})
    ingredients = related.get("IN", [])

    if not ingredients:
        fallback = med.get("generic_name") or med.get("raw_name")
        ingredients = [fallback]

    normalized: set[str] = set()
    for item in ingredients:
        normalized |= _split_ingredient_tokens(item)
    if not normalized:
        normalized |= _split_ingredient_tokens(med.get("generic_name"))
    return normalized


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

    text = " ".join(text.split())
    text = re.sub(
        r"^(CONTRAINDICATIONS|WARNINGS|DRUG INTERACTIONS|BOXED WARNING)[:\s-]*",
        "",
        text,
        flags=re.IGNORECASE,
    ).strip()

    if len(text) <= max_length:
        return text

    cutoff = text.rfind(" ", 0, max_length)

    if cutoff == -1:
        cutoff = max_length

    return text[:cutoff].rstrip() + "..."


def _classes_text(med_info: dict) -> str:
    return " ".join(med_info.get("drug_classes") or []).lower()


def _drug_class_label(ingredient: str, med_info: dict) -> str:
    display = (med_info.get("raw_name") or med_info.get("generic_name") or "").strip()
    if display:
        display = re.sub(r"\s+\d+(\.\d+)?\s*(mg|mcg|g|ml|units?).*$", "", display, flags=re.I).strip()
        if display and display != display.lower():
            return display
        if display:
            return display.title()

    classes = _classes_text(med_info)
    ingredient_l = ingredient.lower()

    if "ace inhibitor" in classes or ingredient_l in ACE_INGREDIENTS:
        return "ACE inhibitor"
    if "angiotensin ii receptor" in classes or ingredient_l in ARB_INGREDIENTS:
        return "ARB"
    if "thiazide" in classes or ingredient_l in THIAZIDE_INGREDIENTS:
        return "Thiazide diuretic"
    if "loop diuretic" in classes:
        return "Loop diuretic"
    if "beta-adrenergic" in classes or "beta blocker" in classes:
        return "Beta blocker"
    if "biguanide" in classes or ingredient_l == "metformin":
        return "Biguanide"
    if "sulfonamide" in classes and "trimethoprim" not in ingredient_l:
        return "Sulfonamide antibiotic"
    if "trimethoprim" in ingredient_l or "sulfamethoxazole" in ingredient_l:
        return "TMP-SMX"
    if "statin" in classes or "hmg-coa" in classes:
        return "Statin"
    if "vitamin k antagonist" in classes or ingredient_l == "warfarin":
        return "Anticoagulant"

    display = med_info.get("raw_name") or ingredient
    if display and display != display.lower():
        return display
    return ingredient.replace("-", " ").title()


_CLINICAL_EFFECT_CUES = (
    "clinical impact",
    "clinical implication",
    "respiratory depression",
    "cns depression",
    "central nervous system",
    "sedation",
    "serotonin syndrome",
    "hypotension",
    "hyperkalemia",
    "hypoglycemia",
    "bleeding",
    "hemorrhage",
    "qt prolongation",
    "toxicity",
    "neuromuscular",
    "muscle relaxant",
    "concomitant use",
    "combined",
    "increases the risk",
    "increase the risk",
    "may enhance",
    "may potentiate",
    "may increase",
    "avoid concomitant",
    "limit dosage",
    "monitor patients",
)


def _is_examples_list_sentence(text: str) -> bool:
    """True when a label sentence is mainly an Examples: enumeration, not the warning."""
    cleaned = " ".join((text or "").split()).strip()
    if not cleaned:
        return False
    lower = cleaned.lower()
    if re.match(r"^examples?\b", lower):
        return True
    # Structured labels often glue the prior intervention to the examples line.
    if re.search(r"\bexamples?\s*[:\-]", lower) and not any(
        cue in lower for cue in (
            "clinical impact",
            "clinical implication",
            "respiratory depression",
            "serotonin syndrome",
            "increases the risk",
            "increase the risk",
        )
    ):
        return True
    return False


def _sentence_clinical_score(text: str) -> int:
    lower = (text or "").lower()
    if not lower.strip():
        return -100
    score = 0
    if _is_examples_list_sentence(lower):
        score -= 50
    for cue in _CLINICAL_EFFECT_CUES:
        if cue in lower:
            score += 3
    if "intervention" in lower:
        score += 2
    return score


def _clinical_context_excerpt(sentences: list[str], index: int) -> str:
    """Prefer nearby Clinical Impact / risk language over bare Examples lists."""
    if index < 0 or index >= len(sentences):
        return ""
    matched = sentences[index].strip()
    if not _is_examples_list_sentence(matched):
        return matched

    window = []
    for lookback in range(1, 5):
        prior_idx = index - lookback
        if prior_idx < 0:
            break
        prior = sentences[prior_idx].strip()
        if not prior:
            continue
        window.insert(0, prior)
        if _sentence_clinical_score(prior) > 0:
            # Keep the clinical sentence; drop pure examples from the patient-facing excerpt.
            return prior
    if window:
        best = max(window, key=_sentence_clinical_score)
        if _sentence_clinical_score(best) > _sentence_clinical_score(matched):
            return best
    return matched


def _infer_clinical_effect(text: str, pair_label: str) -> str:
    lower = text.lower()
    pair_lower = pair_label.lower()

    if "hypotension" in lower or re.search(r"\bblood pressure\b", lower):
        if "ace inhibitor" in pair_lower and "thiazide" in pair_lower:
            return (
                "May produce excessive hypotension, especially after ACE inhibitor "
                "initiation or dose increase."
            )
        if any(word in lower for word in ("initiat", "first dose", "starting dose")):
            return "May produce excessive hypotension, especially after drug initiation."
        return "May produce excessive hypotension."

    if "hyperkalemia" in lower or re.search(r"\bpotassium\b", lower):
        return "May increase serum potassium."

    if "hypoglycemia" in lower or "hypoglycemic" in lower:
        return "May increase hypoglycemia risk."

    if any(word in lower for word in ("renal", "creatinine", "kidney", "egfr")):
        return "May worsen renal function."

    if any(word in lower for word in ("bleeding", "hemorrhage", "haemorrhage")):
        return "May increase bleeding risk."

    if "serotonin syndrome" in lower:
        return "May increase serotonin syndrome risk."

    if "qt prolongation" in lower or "qtc" in lower:
        return "May prolong the QT interval."

    if "lactic acidosis" in lower:
        return "May increase lactic acidosis risk."

    if "angioedema" in lower:
        return "May increase angioedema risk."

    if "respiratory depression" in lower:
        if any(token in pair_lower for token in ("benzodiazepine", "alprazolam", "lorazepam", "clonazepam", "diazepam")):
            return (
                "May increase risk of serious respiratory depression, sedation, "
                "coma, or death when combined with an opioid."
            )
        if "muscle" in pair_lower or "cyclobenzaprine" in pair_lower:
            return (
                "May enhance respiratory depression when an opioid is combined "
                "with a skeletal muscle relaxant."
            )
        return "May increase risk of respiratory depression and sedation."

    if any(word in lower for word in ("cns depression", "central nervous system", "sedation")):
        return "May increase CNS depression and sedation risk."

    if "neuromuscular" in lower or "muscle relaxant" in lower:
        return (
            "May enhance neuromuscular blockade / respiratory depression with "
            "concurrent opioid and muscle-relaxant therapy."
        )

    if "toxicity" in lower:
        return "May increase toxicity risk."

    cleaned = re.sub(
        r"^(CONTRAINDICATIONS|WARNINGS|DRUG INTERACTIONS|BOXED WARNING)[:\s-]*",
        "",
        text,
        flags=re.IGNORECASE,
    ).strip()
    # Never surface bare Examples enumerations as the clinical reason.
    if _is_examples_list_sentence(cleaned):
        return f"Concurrent use of {pair_label} requires clinical review per FDA labeling."
    first_clause = re.split(r"[.;]", cleaned)[0].strip()
    if first_clause and len(first_clause) > 30 and not _is_examples_list_sentence(first_clause):
        return truncate_excerpt(first_clause, max_length=220)
    return f"Concurrent use of {pair_label} requires clinical review per FDA labeling."


def _build_clinical_significance(
    ingredient_a: str,
    ingredient_b: str,
    med_a: dict,
    med_b: dict,
    evidence: list[dict],
) -> dict[str, str]:
    label_a = _drug_class_label(ingredient_a, med_a)
    label_b = _drug_class_label(ingredient_b, med_b)
    pair_label = f"{label_a} + {label_b}"
    # Prefer the highest-ranked clinical excerpt, not a join that can let a
    # secondary Examples-adjacent theme override the primary warning.
    top = evidence[0] if evidence else {}
    text = str(top.get("raw_excerpt") or top.get("summary") or "")
    if not text:
        text = " ".join(
            item.get("raw_excerpt") or item.get("summary") or ""
            for item in evidence
        )
    significance = _infer_clinical_effect(text, pair_label)
    return {
        "pair_label": pair_label,
        "clinical_significance": significance,
    }


def _build_interaction_evidence_summary(
    severity: str,
    pair_matches: list[dict],
    clinical_significance: str,
) -> dict:
    sections = sorted({
        (match.get("section") or "").replace("_", " ")
        for match in pair_matches
        if match.get("section")
    })
    level = severity.replace("_", " ").title() if severity else "Needs review"
    if level.lower() == "Needs review".lower():
        level = "Needs review"

    theme = clinical_significance.strip().rstrip(".")
    if theme.lower().startswith("may "):
        theme = theme[4:]
    theme = theme[0].lower() + theme[1:] if theme else "interaction risk"

    if len(sections) > 1:
        evidence = f"Multiple FDA label sections describe {theme}."
    elif len(sections) == 1:
        evidence = f"FDA {sections[0]} section describes {theme}."
    else:
        evidence = f"FDA label describes {theme}."

    return {
        "source": "FDA Label",
        "level": level,
        "evidence": evidence,
        "section_count": len(sections),
    }


def _dailymed_reference_url(ingredient: str, setid: str | None = None) -> str:
    from backend.services.evidence.dailymed import normalize_dailymed_reference_url
    return normalize_dailymed_reference_url(setid=setid, ingredient=ingredient)


def _public_interaction_evidence(
    evidence: list[dict],
    *,
    reference_url: str | None = None,
) -> list[dict]:
    public = []
    for item in evidence:
        raw = item.get("raw_excerpt") or item.get("summary") or ""
        public.append({
            "section": item.get("section"),
            "severity": item.get("severity"),
            "summary": item.get("summary") or truncate_excerpt(raw),
            "excerpt_display": truncate_excerpt(raw),
            "source": item.get("source") or "FDA DailyMed",
            "url": item.get("url") or item.get("reference_url") or reference_url,
            "reference_url": item.get("reference_url") or item.get("url") or reference_url,
        })
    return public


def _format_interaction_evidence(matches: list[dict], limit: int = 3) -> list[dict]:
    priority = {
        "high": 3,
        "moderate": 2,
        "low": 1,
        "needs_review": 0,
    }

    seen = set()
    formatted = []

    for match in sorted(
        matches,
        key=lambda item: (
            priority.get(item.get("severity", "needs_review"), 0),
            int(item.get("match_quality") or _sentence_clinical_score(item.get("full_evidence") or "")),
            item.get("section", ""),
        ),
        reverse=True,
    ):
        key = (
            match.get("source_ingredient"),
            match.get("target_ingredient"),
            match.get("section"),
            match.get("full_evidence"),
        )

        if key in seen:
            continue

        seen.add(key)
        summary = match.get("evidence_summary") or _summarize_evidence(
            match.get("full_evidence", ""),
        )
        formatted.append({
            "section": match.get("section"),
            "severity": match.get("severity"),
            "summary": summary,
            "source": "FDA DailyMed",
            "raw_excerpt": match.get("full_evidence"),
            "url": match.get("url") or match.get("reference_url"),
            "reference_url": match.get("reference_url") or match.get("url"),
        })

        if len(formatted) >= limit:
            break

    return formatted


def _interaction_summary(
    ingredient_a: str,
    ingredient_b: str,
    severity: str,
    evidence: list[dict],
    med_a: dict | None = None,
    med_b: dict | None = None,
) -> str:
    med_a = med_a or {"raw_name": ingredient_a}
    med_b = med_b or {"raw_name": ingredient_b}
    clinical = _build_clinical_significance(
        ingredient_a, ingredient_b, med_a, med_b, evidence,
    )
    return clinical["clinical_significance"]


def _interaction_recommendation_steps(
    evidence: list[dict],
    severity: str,
    ingredient_a: str,
    ingredient_b: str,
) -> list[str]:
    """Derive discrete management steps from FDA label interaction evidence."""
    text = " ".join(
        item.get("raw_excerpt") or item.get("summary") or ""
        for item in evidence
    ).lower()

    steps: list[str] = []

    avoid_phrases = (
        "avoid concomitant",
        "do not coadminister",
        "do not co-administer",
        "should not be used together",
        "should not be used with",
        "do not use with",
        "contraindicated in patients receiving",
        "contraindicated with",
    )
    if any(phrase in text for phrase in avoid_phrases) or (
        severity == "high" and "contraindicated" in text
    ):
        steps.append("Avoid concomitant use.")
    elif "avoid use with" in text or "avoid concurrent" in text:
        steps.append("Avoid concurrent use unless benefits clearly outweigh risks.")

    if re.search(r"\b(blood pressure|bp|hypotension)\b", text):
        steps.append("Monitor blood pressure.")
        steps.append("Consider dose reduction if symptomatic hypotension develops.")

    if any(word in text for word in ("renal", "creatinine", "egfr", "kidney")):
        steps.append("Monitor serum creatinine.")

    if "potassium" in text or "hyperkalemia" in text:
        steps.append("Monitor potassium.")

    if any(word in text for word in ("renal", "creatinine", "egfr", "kidney", "potassium", "hyperkalemia")):
        steps.append("Repeat BMP in 1 week.")

    if any(word in text for word in ("glucose", "blood sugar", "hypoglycemia", "hypoglycemic")):
        steps.append("Monitor blood glucose.")

    if "inr" in text:
        steps.append("Monitor INR.")

    if any(word in text for word in ("bleeding", "hemorrhage", "anticoagulant")):
        steps.append("Monitor for bleeding.")

    if "serotonin syndrome" in text:
        steps.append("Monitor for signs of serotonin syndrome.")

    if "qt prolongation" in text or "qtc" in text:
        steps.append("Monitor QT interval.")

    if "monitor" in text and not any(step.lower().startswith("monitor") for step in steps):
        steps.append("Monitor closely per FDA label guidance.")

    if any(
        phrase in text
        for phrase in (
            "adjust dose",
            "dose adjustment",
            "reduce dose",
            "reduce the dose",
            "decrease dose",
            "dose reduction",
            "reduce by",
            "lower the dose",
        )
    ):
        steps.append("Consider dose adjustment.")
    elif "increase the dose" in text or "may require higher doses" in text:
        steps.append("Consider dose titration.")

    if (
        any(word in text for word in ("potentiates", "increased effect", "enhance"))
        and "hypoglycemia" in text
        and not any("glucose" in step.lower() for step in steps)
    ):
        steps.append("Increase glucose monitoring.")

    if severity == "high" and not any("avoid" in step.lower() for step in steps):
        steps.insert(
            0,
            "Review high-risk combination before continuing both medications.",
        )

    if not steps:
        steps.append(
            f"Review {ingredient_a} and {ingredient_b} FDA label interaction "
            "guidance before continuing both medications."
        )

    return list(dict.fromkeys(steps))


def _interaction_recommendation(
    evidence: list[dict],
    severity: str,
    ingredient_a: str,
    ingredient_b: str,
) -> str:
    return "\n".join(
        _interaction_recommendation_steps(evidence, severity, ingredient_a, ingredient_b),
    )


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

    section_severity = LABEL_SECTION_SEVERITY

    for section_name, value in sections.items():
        text = _section_text(value)

        # Sentence-level extraction gives clearer evidence than returning
        # an entire FDA label section.
        sentences = re.split(r"(?<=[.!?])\s+", text)

        for index, sentence in enumerate(sentences):
            sentence = sentence.strip()

            if not sentence:
                continue

            # Drug Interactions section text is already scoped to DDIs — do not
            # require INTERACTION_KEYWORDS (those miss real label sentences such
            # as MTX displacement / ACE + spironolactone potassium rises).
            if section_name != "drug_interactions" and not _has_interaction_language(sentence):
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

                evidence_sentence = _clinical_context_excerpt(sentences, index)
                matches.append({
                    "source_ingredient": source_ingredient,
                    "target_ingredient": target,
                    "section": section_name,
                    "severity": section_severity.get(section_name, "needs_review"),
                    "evidence_summary": _summarize_evidence(evidence_sentence),
                    "full_evidence": evidence_sentence,
                    "match_quality": _sentence_clinical_score(evidence_sentence),
                })

    matches.sort(
        key=lambda item: (
            SEVERITY_PRIORITY.get(item.get("severity", "needs_review"), 0),
            int(item.get("match_quality") or 0),
        ),
        reverse=True,
    )
    return matches


def _is_anticoagulant(ingredient: str, med_info: dict) -> bool:
    ingredient_l = ingredient.lower()
    if ingredient_l in ANTICOAGULANT_INGREDIENTS:
        return True
    classes = _classes_text(med_info)
    return "vitamin k antagonist" in classes or "anticoagulant" in classes


def _is_tmp_smx_component(ingredient: str, med_info: dict) -> bool:
    ingredient_l = ingredient.lower()
    if ingredient_l in TMP_SMX_INGREDIENTS:
        return True
    classes = _classes_text(med_info)
    return "sulfonamide" in classes and (
        "trimethoprim" in ingredient_l or "sulfamethoxazole" in ingredient_l
    )


def _apply_label_severity_overrides(
    ingredient_a: str,
    ingredient_b: str,
    med_a: dict,
    med_b: dict,
    severity: str,
) -> str:
    """Bump well-known high-risk pairs that FDA section mapping may under-rate.

    This is label-path severity calibration only — not a curated catalog trigger.
    """
    anticoag_sulfa = (
        (_is_anticoagulant(ingredient_a, med_a) and _is_tmp_smx_component(ingredient_b, med_b))
        or (_is_anticoagulant(ingredient_b, med_b) and _is_tmp_smx_component(ingredient_a, med_a))
    )
    if anticoag_sulfa:
        return "high"
    return severity


# Backward-compatible alias for tests/callers that still import the old name.
_apply_curated_severity_overrides = _apply_label_severity_overrides


def _highest_severity(matches: list[dict]) -> str:
    if not matches:
        return "needs_review"

    return max(
        matches,
        key=lambda item: SEVERITY_PRIORITY.get(item.get("severity", "needs_review"), 0)
    ).get("severity", "needs_review")


def _overall_severity(interactions: list[dict]) -> str:
    if not interactions:
        return "none"

    return max(
        interactions,
        key=lambda item: SEVERITY_PRIORITY.get(item.get("severity", "needs_review"), 0)
    ).get("severity", "needs_review")


def _top_evidence(matches: list[dict], limit: int = 3) -> list[dict]:
    return _format_interaction_evidence(matches, limit=limit)


def detect_interactions(medications: list[dict]) -> dict:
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
            if not alias:
                alias = ingredient.replace("-", " ").title()

            drug_classes = med.get("related_concepts") or med.get("drug_classes") or []
            ingredient_rxcuis = [str(x) for x in med.get("ingredient_rxcuis") or [] if x]
            if ingredient not in ingredient_map:
                ingredient_map[ingredient] = {
                    "raw_name": alias,
                    "rxcui": med.get("rxcui"),
                    "ingredients": {ingredient},
                    "aliases": [alias],
                    "drug_classes": list(drug_classes),
                    "ingredient_rxcuis": ingredient_rxcuis,
                }
            else:
                if alias and alias not in ingredient_map[ingredient]["aliases"]:
                    ingredient_map[ingredient]["aliases"].append(alias)
                for item in drug_classes:
                    if item not in ingredient_map[ingredient]["drug_classes"]:
                        ingredient_map[ingredient]["drug_classes"].append(item)
                for item in ingredient_rxcuis:
                    if item not in ingredient_map[ingredient]["ingredient_rxcuis"]:
                        ingredient_map[ingredient]["ingredient_rxcuis"].append(item)

    med_infos = list(ingredient_map.values())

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
        sections = get_openfda_label_sections(source_ingredient)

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
    seen_med_pairs: set[tuple[str, str]] = set()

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
        if med_a["raw_name"] == med_b["raw_name"]:
            continue

        med_pair = tuple(sorted([med_a["raw_name"], med_b["raw_name"]]))
        if med_pair in seen_med_pairs:
            continue
        seen_med_pairs.add(med_pair)

        severity = _highest_severity(pair_matches)
        severity = _apply_label_severity_overrides(
            ingredient_a, ingredient_b, med_a, med_b, severity,
        )
        evidence = _top_evidence(pair_matches)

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

        recommendation_steps = _interaction_recommendation_steps(
            evidence, severity, ingredient_a, ingredient_b,
        )
        clinical = _build_clinical_significance(
            ingredient_a, ingredient_b, med_a, med_b, evidence,
        )
        evidence_summary = _build_interaction_evidence_summary(
            severity,
            pair_matches,
            clinical["clinical_significance"],
        )
        interactions.append(emit_interaction_finding({
            "drug1": med_a["raw_name"],
            "drug1_aliases": med_a["aliases"],
            "drug2": med_b["raw_name"],
            "drug2_aliases": med_b["aliases"],
            "ingredients": [ingredient_a, ingredient_b],
            "severity": severity,
            "pair_label": clinical["pair_label"],
            "clinical_significance": clinical["clinical_significance"],
            "summary": clinical["clinical_significance"],
            "risk": risk,
            "evidence_summary": evidence_summary,
            "reference_url": _dailymed_reference_url(ingredient_a),
            "source": "FDA DailyMed",
            "recommendation_steps": recommendation_steps,
            "recommendation": "\n".join(recommendation_steps),
        }, pair_matches=pair_matches))

    return {
        "interaction_count": len(interactions),
        "interactions": interactions,
        "severity": _overall_severity(interactions),
    }
