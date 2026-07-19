"""Regimen-level allergy intake options from DailyMed labels.

Role split (intake + findings):
- DailyMed = which allergy chips are clinically relevant + evidence for findings
- RxNorm = name cleanup / ingredient identity / same-ingredient matches /
  fallback autocomplete for the "Other medication" path only
- Do NOT use RxNorm MED-RT classes to decide which allergy chips appear

Clinical allergy *findings* still scan DailyMed in allergies.py.
This module builds patient-facing questionnaire chips after the full
medication list is entered — not per-medication interrupt prompts.
"""

from __future__ import annotations

import re
from typing import Any

from backend.services.safety.allergies import (
    ALLERGY_SECTION_KEYS,
    NON_DRUG_CLASS_SEARCH_TERMS,
    NON_DRUG_CLASS_SUBSTRINGS,
    _get_label_sections_for_med,
    _is_plausible_allergen,
)

# Strip only verbosity suffixes for patient-facing labels. Keep inhibitors /
# agonists / antagonists — those are the recognizable class identity (e.g. ACE Inhibitors).
_CLASS_NAME_SUFFIXES = (
    " antibacterial",
    " antibiotic",
    " antibiotics",
    " agents",
    " agent",
    " derivatives",
    " derivative",
)

_PAREN_CLASS = re.compile(r"\(([^)]+)\)\s*$")

# Morphological cues that a label is a pharmacologic / therapeutic class.
_CLASS_MORPHOLOGY = (
    "inhibitor",
    "agonist",
    "antagonist",
    "antibiotic",
    "antibacterial",
    "blocker",
    "diuretic",
    "statin",
    "penicillin",
    "cephalosporin",
    "sulfonamide",
    "biguanide",
    "retinoid",
    "derivative",
    " agent",
    " agents",
)

# Label-language → friendly chip. Patterns must appear in DailyMed text for the
# patient's meds; this is not an OpenRx curated med→class catalog.
_LABEL_CONCEPT_PATTERNS: tuple[tuple[re.Pattern[str], str, str], ...] = (
    (
        re.compile(
            r"\b(?:penicillin|penicillins|beta[\s\-]?lactam|beta[\s\-]?lactams)\b",
            re.I,
        ),
        "penicillin",
        "Penicillin or related antibiotics",
    ),
    (
        re.compile(
            r"\b(?:sulfonamide|sulfonamides|sulfa(?:\s+drug|\s+drugs|\s+antibiotic|"
            r"\s+antibiotics)?)\b",
            re.I,
        ),
        "sulfa",
        "Sulfa antibiotics",
    ),
    (
        re.compile(
            r"\b(?:ACE\s+inhibitors?|angiotensin[\s\-]?converting\s+enzyme\s+inhibitors?)\b",
            re.I,
        ),
        "ace_inhibitors",
        "ACE inhibitors",
    ),
    (
        re.compile(
            r"\b(?:angiotensin\s*(?:II|2)?\s*receptor\s+(?:blockers?|antagonists?)"
            r"|ARBs?)\b",
            re.I,
        ),
        "arb",
        "Angiotensin receptor blockers",
    ),
    (
        re.compile(r"\b(?:cephalosporin|cephalosporins)\b", re.I),
        "cephalosporin",
        "Cephalosporin antibiotics",
    ),
    (
        re.compile(r"\b(?:fluoroquinolone|fluoroquinolones|quinolone|quinolones)\b", re.I),
        "fluoroquinolone",
        "Fluoroquinolone antibiotics",
    ),
    (
        re.compile(r"\b(?:NSAID|NSAIDs|nonsteroidal\s+anti[\s\-]?inflammatory)\b", re.I),
        "nsaid",
        "NSAIDs",
    ),
    (
        re.compile(r"\b(?:aspirin|salicylate|salicylates)\b", re.I),
        "salicylate",
        "Aspirin or salicylates",
    ),
    (
        re.compile(r"\b(?:opioid|opioids|opiate|opiates)\b", re.I),
        "opioid",
        "Opioid medications",
    ),
    (
        re.compile(r"\b(?:statin|statins|HMG[\s\-]?CoA\s+reductase\s+inhibitors?)\b", re.I),
        "statin",
        "Statins",
    ),
)

# Prefer ingredient / brand for Other allergy autocomplete; dose forms are noise.
_PREFERRED_ALLERGY_TTY_RANK = {
    "IN": 0,
    "PIN": 1,
    "MIN": 2,
    "BN": 3,
}
_DOSE_FORM_TTY = frozenset({
    "SCD", "SCDC", "SBD", "SBDC", "BPCK", "GPCK", "SCDF", "SBDF", "SCDG", "SBDG",
})


def _normalize(value: str | None) -> str:
    if not value:
        return ""
    cleaned = re.sub(r"[^a-z0-9\s\-]", " ", value.strip().lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def _allergen_id(label: str) -> str:
    return _normalize(label)


def _is_non_drug_class_label(norm: str) -> bool:
    if not norm or norm in NON_DRUG_CLASS_SEARCH_TERMS:
        return True
    return any(bad in norm for bad in NON_DRUG_CLASS_SUBSTRINGS)


def _looks_like_drug_class(raw: str, cleaned: str) -> bool:
    """True when the label is morphologically a drug class (not a disease tag)."""
    if _PAREN_CLASS.search(str(raw or "")):
        return True
    blob = f"{_normalize(raw)} {_normalize(cleaned)}"
    if any(token in blob for token in _CLASS_MORPHOLOGY):
        return True
    # Chemical class plurals / stems like "Penicillins", "Biguanides", "Retinoids".
    lower = cleaned.lower()
    if (
        lower.endswith("ins")
        or lower.endswith("ides")
        or lower.endswith("ines")
        or lower.endswith("oids")
    ):
        return True
    return False


def _clean_class_display(raw: str) -> str | None:
    """Turn a MED-RT / RxClass name into a short patient-facing allergen label."""
    text = str(raw or "").strip()
    if not text:
        return None
    norm = _normalize(text)
    if _is_non_drug_class_label(norm):
        return None

    paren = _PAREN_CLASS.search(text)
    if paren:
        short = paren.group(1).strip()
        if len(short) >= 3 and not _is_non_drug_class_label(_normalize(short)):
            return short

    display = text
    lower = display.lower()
    for suffix in _CLASS_NAME_SUFFIXES:
        if lower.endswith(suffix):
            display = display[: -len(suffix)].strip()
            break
    display = display.strip(" ,;-")
    if not display or len(display) < 3:
        return None
    if _is_non_drug_class_label(_normalize(display)):
        return None
    return display


def pharmacologic_allergy_label(related_concepts: list[str] | None) -> str | None:
    """
    Prefer a real RxNorm/MED-RT pharmacologic class name for allergy UX.

    Returns None when no suitable class is available (caller should use med name).
    """
    candidates: list[tuple[int, int, int, str]] = []
    for item in related_concepts or []:
        cleaned = _clean_class_display(item)
        if not cleaned:
            continue
        if not _looks_like_drug_class(str(item or ""), cleaned):
            continue
        # Prefer parenthetical short names, then morphologically class-like, then shorter.
        priority = 0 if _PAREN_CLASS.search(str(item or "")) else 1
        candidates.append((priority, len(cleaned), cleaned.lower(), cleaned))
    if not candidates:
        return None
    candidates.sort(key=lambda row: (row[0], row[1], row[2]))
    return candidates[0][3]


def resolve_early_allergy_labels(medications: list[str]) -> list[dict[str, Any]]:
    """
    Per-medication RxNorm class labels (legacy helper / tests).

    Prefer resolve_allergy_options() for the post–med-list questionnaire.
    """
    from backend.services.normalization.rxnorm import lookup_drug_name

    items: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for raw in medications or []:
        name = str(raw or "").strip()
        if not name:
            continue

        allergen_label = name
        source = "medication"
        try:
            hit = lookup_drug_name(name, log_label="early allergy", full_metadata=True)
        except Exception:
            hit = {"status": "not_found"}

        if hit.get("status") == "found":
            class_label = pharmacologic_allergy_label(hit.get("related_concepts") or [])
            if class_label:
                allergen_label = class_label
                source = "rxnorm"

        allergen_id = _allergen_id(allergen_label) or _allergen_id(name)
        if not allergen_id or allergen_id in seen_ids:
            continue
        seen_ids.add(allergen_id)
        items.append(
            {
                "medication": name,
                "allergen_label": allergen_label,
                "allergen_id": allergen_id,
                "source": source,
            }
        )
    return items


def _section_blob(sections: dict[str, Any] | None) -> str:
    parts: list[str] = []
    for key in ALLERGY_SECTION_KEYS:
        value = (sections or {}).get(key)
        if isinstance(value, list):
            parts.extend(str(item) for item in value if item)
        elif value:
            parts.append(str(value))
    return "\n".join(parts)


def extract_allergen_concepts_from_label(label_text: str) -> list[dict[str, str]]:
    """
    Pull allergy-relevant class concepts from DailyMed section text.

    Caller should pass Contraindications / Hypersensitivity / Warnings text.
    """
    blob = str(label_text or "")
    if not blob.strip():
        return []

    found: dict[str, dict[str, str]] = {}
    for pattern, concept_id, friendly in _LABEL_CONCEPT_PATTERNS:
        if not pattern.search(blob):
            continue
        found[concept_id] = {
            "id": concept_id,
            "label": friendly,
            "kind": "class",
            "source": "DailyMed",
        }
    return list(found.values())


def _load_med_packet(name: str) -> dict[str, Any]:
    """Load DailyMed allergy sections for a medication name.

    RxNorm may still normalize medication *list* names elsewhere; chip concepts
    come only from DailyMed label text — never MED-RT class names.
    """
    from backend.services.med_name_normalize import normalize_medication_name

    norm = normalize_medication_name(name)
    display = norm["display_name"] or str(name or "").strip()
    med = {
        "raw_name": display,
        "generic_name": (display or "").lower(),
    }

    sections: dict[str, Any] = {}
    try:
        sections = _get_label_sections_for_med(med) or {}
    except Exception:
        sections = {}

    return {
        "medication": display,
        "sections": sections,
        "label_blob": _section_blob(sections),
    }


def resolve_allergy_options(medications: list[str]) -> dict[str, Any]:
    """
    Build one multi-select allergy questionnaire for the full regimen.

    Options are grounded only in DailyMed Contraindications / Hypersensitivity /
    Warnings text for the entered meds. RxNorm MED-RT classes never decide which
    chips appear. Disease tags (Pregnancy, Hypersensitivity, etc.) are never offered.
    """
    med_names = [str(m or "").strip() for m in (medications or []) if str(m or "").strip()]
    concepts: dict[str, dict[str, Any]] = {}
    supporting_meds: dict[str, list[str]] = {}

    for name in med_names:
        packet = _load_med_packet(name)
        blob = packet["label_blob"]

        for concept in extract_allergen_concepts_from_label(blob):
            cid = concept["id"]
            if cid not in concepts:
                concepts[cid] = {
                    "id": cid,
                    "label": concept["label"],
                    "kind": "class",
                    "source": "DailyMed",
                    "medications": [],
                }
            supporting_meds.setdefault(cid, [])
            if name not in supporting_meds[cid]:
                supporting_meds[cid].append(name)

    options: list[dict[str, Any]] = []
    # Stable-ish order: penicillin, sulfa, ACE first when present, then others.
    preferred_order = (
        "penicillin",
        "sulfa",
        "ace_inhibitors",
        "arb",
        "cephalosporin",
        "fluoroquinolone",
        "nsaid",
        "salicylate",
        "opioid",
        "statin",
    )
    ordered_ids = [cid for cid in preferred_order if cid in concepts]
    ordered_ids.extend(sorted(cid for cid in concepts if cid not in ordered_ids))

    for cid in ordered_ids:
        option = dict(concepts[cid])
        option["medications"] = supporting_meds.get(cid, [])
        # Final denylist guard (Pregnancy etc. must never appear).
        if not _is_plausible_allergen(option["label"]):
            continue
        if _is_non_drug_class_label(_normalize(option["label"])):
            continue
        options.append(option)

    if med_names:
        options.append(
            {
                "id": "current_list",
                "label": "Any medication in your current list",
                "kind": "medication",
                "source": "regimen",
                "medications": list(med_names),
            }
        )

    options.append(
        {
            "id": "other",
            "label": "Another medication",
            "kind": "other",
            "source": "static",
            "medications": [],
        }
    )
    options.append(
        {
            "id": "nkda",
            "label": "No known drug allergies",
            "kind": "nkda",
            "source": "static",
            "medications": [],
        }
    )

    return {"options": options, "medications": med_names}


def _collapse_to_ingredient_or_brand(rxcui: str, tty: str | None, display: str) -> dict[str, Any] | None:
    """Prefer IN/BN identity; collapse SCD/SBD dose forms to their ingredient."""
    from backend.services.normalization.rxnorm import (
        _get_ingredient_rxcuis,
        _get_properties,
        _get_related,
    )

    term_type = (tty or "").upper()
    name = (display or "").strip()
    if not rxcui:
        return None

    if term_type in _DOSE_FORM_TTY or term_type not in _PREFERRED_ALLERGY_TTY_RANK:
        related = _get_related(rxcui, tty="IN+BN")
        ingredients = related.get("IN") or []
        brands = related.get("BN") or []
        ingredient_rxcuis = _get_ingredient_rxcuis(rxcui) or []
        if ingredients:
            in_rxcui = str(ingredient_rxcuis[0]) if ingredient_rxcuis else rxcui
            in_props = _get_properties(in_rxcui) if ingredient_rxcuis else {}
            return {
                "rxcui": in_rxcui,
                "name": (in_props.get("name") or ingredients[0]).strip(),
                "normalized_name": ingredients[0].strip(),
                "term_type": in_props.get("tty") or "IN",
                "reported_allergen": name or ingredients[0],
            }
        if brands:
            return {
                "rxcui": rxcui,
                "name": brands[0].strip(),
                "normalized_name": brands[0].strip(),
                "term_type": "BN",
                "reported_allergen": name or brands[0],
            }
        if term_type in _DOSE_FORM_TTY:
            return None

    if term_type not in _PREFERRED_ALLERGY_TTY_RANK:
        return None
    if not name or not _is_plausible_allergen(name):
        return None
    return {
        "rxcui": str(rxcui),
        "name": name,
        "normalized_name": name,
        "term_type": term_type,
        "reported_allergen": name,
    }


def rank_allergy_autocomplete_candidates(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Rank/filter RxNorm rows for Other allergy autocomplete.

    Ingredient (IN) and brand (BN) win; strength/dose forms are collapsed or dropped.
    """
    ranked: list[tuple[int, float, str, dict[str, Any]]] = []
    seen: set[str] = set()

    for item in candidates or []:
        rxcui = str(item.get("rxcui") or "").strip()
        display = str(item.get("normalized_name") or item.get("name") or "").strip()
        tty = item.get("term_type") or item.get("tty")
        if not rxcui and not display:
            continue
        collapsed = _collapse_to_ingredient_or_brand(rxcui, tty, display)
        if not collapsed:
            continue
        key = _normalize(collapsed.get("normalized_name") or collapsed.get("name"))
        if not key or key in seen:
            continue
        if _is_non_drug_class_label(key) or not _is_plausible_allergen(collapsed["name"]):
            continue
        seen.add(key)
        tty_rank = _PREFERRED_ALLERGY_TTY_RANK.get(
            str(collapsed.get("term_type") or "").upper(),
            9,
        )
        score = float(item.get("score") or 0)
        ranked.append((tty_rank, -score, key, collapsed))

    ranked.sort(key=lambda row: (row[0], row[1], row[2]))
    return [row[3] for row in ranked]


def suggest_allergy_allergens(query: str, *, limit: int = 8) -> dict[str, Any]:
    """
    RxNorm autocomplete for the Other allergy text box only.

    Patient must pick a suggestion (or explicitly save as patient-reported text).
    Prefer ingredient and brand concepts over tablet strength / dose forms.
    """
    from backend.services.normalization.rxnorm import (
        REQUEST_DELAY_SECONDS,
        _approximate_term_candidates,
        _get_properties,
        _local_fuzzy_med_names,
        _match_term,
        _spelling_suggestions,
        lookup_drug_name,
        wait_for_rxnorm_slot,
    )

    text = str(query or "").strip()
    if len(text) < 1:
        return {"query": text, "suggestions": [], "source": "rxnorm"}

    match_term = _match_term(text)
    raw_candidates = _approximate_term_candidates(
        match_term,
        max_entries=max(limit * 4, 12),
    )

    if not raw_candidates:
        for suggestion in _spelling_suggestions(match_term):
            raw_candidates.extend(
                _approximate_term_candidates(suggestion, max_entries=limit * 2)
            )
            if raw_candidates:
                break

    if not raw_candidates:
        for local_name, score in _local_fuzzy_med_names(match_term, n=limit):
            hit = lookup_drug_name(local_name, log_label="allergy autocomplete", full_metadata=False)
            if hit.get("status") == "found" and hit.get("rxcui"):
                raw_candidates.append({
                    "rxcui": hit["rxcui"],
                    "normalized_name": hit.get("generic_name") or local_name,
                    "score": score,
                    "term_type": hit.get("term_type"),
                })

    enriched: list[dict[str, Any]] = []
    seen_rxcui: set[str] = set()
    for item in raw_candidates:
        rxcui = str(item.get("rxcui") or "")
        if not rxcui or rxcui in seen_rxcui:
            continue
        seen_rxcui.add(rxcui)
        props = _get_properties(rxcui)
        display = (props.get("name") or item.get("normalized_name") or "").strip()
        if not display:
            continue
        enriched.append({
            "rxcui": rxcui,
            "normalized_name": display,
            "score": float(item.get("score") or 0),
            "term_type": props.get("tty") or item.get("term_type"),
        })
        if len(enriched) >= max(limit * 3, 12):
            break
        wait_for_rxnorm_slot(REQUEST_DELAY_SECONDS)

    suggestions = rank_allergy_autocomplete_candidates(enriched)[: max(1, limit)]
    return {
        "query": text,
        "suggestions": suggestions,
        "source": "rxnorm",
    }
