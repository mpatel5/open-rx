"""Regimen-level allergy intake options (DailyMed → MedlinePlus double-check).

Role split (intake + findings):
- DailyMed = primary for which allergy chips are clinically relevant +
  evidence for findings
- MedlinePlus = secondary validation / gap-fill for chip *option generation*
  (patient-education text). Soft-extracts class concepts only when the page
  discusses hypersensitivity/allergy; identity gates MP-only acceptance so
  unrelated meds cannot invent chips from MedlinePlus alone. Never suppresses
  a DailyMed-derived chip when MedlinePlus is unavailable.
- Classic-allergen identity = tertiary fallback when both DailyMed allergy
  sections and MedlinePlus soft-extract are thin (e.g. empty SPL + no MP page)
- RxNorm = name cleanup / ingredient identity / same-ingredient matches /
  fallback autocomplete for the "Other medication" path only
- Do NOT use RxNorm MED-RT classes to decide which allergy chips appear

Findings enrichment in clinical/allergy_detection.py still uses MedlinePlus only after a
DailyMed/ingredient finding exists — that path is unchanged.

This module builds patient-facing questionnaire chips after the full
medication list is entered.
"""

from __future__ import annotations

import re
from typing import Any

from backend.services.clinical.allergy_detection import (
    ALLERGY_SECTION_KEYS,
    MEDLINEPLUS_ALLERGY_CUES,
    NON_DRUG_CLASS_SEARCH_TERMS,
    NON_DRUG_CLASS_SUBSTRINGS,
    _get_label_sections_for_med,
    _is_plausible_allergen,
)

# Friendly labels shared by label-language and ingredient-identity paths.
_PENICILLIN_LABEL = "Penicillin or related antibiotics"
_SULFA_LABEL = "Sulfa antibiotics"
_ACE_LABEL = "ACE inhibitors"

# Label / patient-education language → friendly chip. Patterns must appear in
# DailyMed (primary) or MedlinePlus hypersensitivity-context text (secondary);
# this is not an OpenRx curated med→class catalog.
_LABEL_CONCEPT_PATTERNS: tuple[tuple[re.Pattern[str], str, str], ...] = (
    (
        re.compile(
            r"\b(?:penicillin|penicillins|beta[\s\-]?lactam|beta[\s\-]?lactams)\b",
            re.I,
        ),
        "penicillin",
        _PENICILLIN_LABEL,
    ),
    (
        re.compile(
            r"\b(?:sulfonamide|sulfonamides|sulfa(?:\s+drug|\s+drugs|\s+antibiotic|"
            r"\s+antibiotics)?)\b",
            re.I,
        ),
        "sulfa",
        _SULFA_LABEL,
    ),
    (
        re.compile(
            r"\b(?:ACE\s+inhibitors?|angiotensin[\s\-]?converting\s+enzyme\s+inhibitors?)\b",
            re.I,
        ),
        "ace_inhibitors",
        _ACE_LABEL,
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

# When the entered med *is* a classic allergen (or contains that ingredient),
# offer the class chip (and gate DailyMed/MedlinePlus label language so
# cross-reactivity mentions on unrelated labels cannot invent chips).
# Matched against normalized medication display names — not RxNorm MED-RT.
_IDENTITY_CONCEPT_PATTERNS: tuple[tuple[re.Pattern[str], str, str], ...] = (
    (
        re.compile(
            r"\b(?:"
            r"penicillin|"
            r"amoxicillin|ampicillin|dicloxacillin|nafcillin|oxacillin|"
            r"piperacillin|ticarcillin|cloxacillin|methicillin|"
            r"augmentin|unasyn|zosyn|"
            r"pcn|pen[\s\-]?vk"
            r")\b",
            re.I,
        ),
        "penicillin",
        _PENICILLIN_LABEL,
    ),
    (
        re.compile(
            r"\b(?:"
            r"sulfamethoxazole|sulfadiazine|sulfisoxazole|sulfacetamide|"
            r"sulfonamide|sulfonamides|"
            r"bactrim|septra|tmp[\s\-]?smx|co[\s\-]?trimoxazole"
            r")\b",
            re.I,
        ),
        "sulfa",
        _SULFA_LABEL,
    ),
    (
        re.compile(
            r"\b(?:"
            r"lisinopril|enalapril|ramipril|benazepril|captopril|"
            r"fosinopril|moexipril|perindopril|quinapril|trandolapril"
            r")\b",
            re.I,
        ),
        "ace_inhibitors",
        _ACE_LABEL,
    ),
    (
        re.compile(
            r"\b(?:"
            r"losartan|valsartan|irbesartan|olmesartan|candesartan|"
            r"telmisartan|azilsartan|eprosartan"
            r")\b",
            re.I,
        ),
        "arb",
        "Angiotensin receptor blockers",
    ),
    (
        re.compile(
            r"\b(?:"
            r"cephalexin|cefuroxime|ceftriaxone|cefdinir|cefepime|"
            r"cefazolin|cefpodoxime|cefixime|keflex"
            r")\b",
            re.I,
        ),
        "cephalosporin",
        "Cephalosporin antibiotics",
    ),
    (
        re.compile(
            r"\b(?:"
            r"ciprofloxacin|levofloxacin|moxifloxacin|ofloxacin|"
            r"delafloxacin|gemifloxacin|norfloxacin|ciloxan|cipro"
            r")\b",
            re.I,
        ),
        "fluoroquinolone",
        "Fluoroquinolone antibiotics",
    ),
    (
        re.compile(
            r"\b(?:"
            r"ibuprofen|naproxen|diclofenac|meloxicam|indomethacin|"
            r"ketorolac|piroxicam|celecoxib|nabumetone|etodolac|"
            r"advil|motrin|aleve"
            r")\b",
            re.I,
        ),
        "nsaid",
        "NSAIDs",
    ),
    (
        re.compile(
            r"\b(?:"
            r"aspirin|acetylsalicylic|salicylate|salicylic|"
            r"bayer|ecotrin"
            r")\b",
            re.I,
        ),
        "salicylate",
        "Aspirin or salicylates",
    ),
    (
        re.compile(
            r"\b(?:"
            r"morphine|oxycodone|hydrocodone|hydromorphone|oxymorphone|"
            r"fentanyl|codeine|tramadol|methadone|buprenorphine|"
            r"tapentadol|meperidine|percocet|vicodin|norco|oxycontin|"
            r"dilaudid|ms[\s\-]?contin"
            r")\b",
            re.I,
        ),
        "opioid",
        "Opioid medications",
    ),
    (
        re.compile(
            r"\b(?:"
            r"atorvastatin|simvastatin|rosuvastatin|pravastatin|"
            r"lovastatin|fluvastatin|pitavastatin|"
            r"lipitor|crestor|zocor"
            r")\b",
            re.I,
        ),
        "statin",
        "Statins",
    ),
)

# Always offered for self-report (not inferred from regimen labels).
_COMMON_ALLERGY_CHIPS: tuple[dict[str, Any], ...] = (
    {
        "id": "penicillin",
        "label": _PENICILLIN_LABEL,
        "kind": "class",
        "source": "common",
        "medications": [],
    },
    {
        "id": "sulfa",
        "label": _SULFA_LABEL,
        "kind": "class",
        "source": "common",
        "medications": [],
    },
    {
        "id": "salicylate",
        "label": "Aspirin or salicylates",
        "kind": "class",
        "source": "common",
        "medications": [],
    },
    {
        "id": "nsaid",
        "label": "NSAIDs",
        "kind": "class",
        "source": "common",
        "medications": [],
    },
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


def _is_non_drug_class_label(norm: str) -> bool:
    if not norm or norm in NON_DRUG_CLASS_SEARCH_TERMS:
        return True
    return any(bad in norm for bad in NON_DRUG_CLASS_SUBSTRINGS)


def _section_blob(sections: dict[str, Any] | None) -> str:
    parts: list[str] = []
    for key in ALLERGY_SECTION_KEYS:
        value = (sections or {}).get(key)
        if isinstance(value, list):
            parts.extend(str(item) for item in value if item)
        elif value:
            parts.append(str(value))
    return "\n".join(parts)


def _concept_dict(concept_id: str, friendly: str, *, source: str) -> dict[str, str]:
    return {
        "id": concept_id,
        "label": friendly,
        "kind": "class",
        "source": source,
    }


def _format_chip_source(sources: set[str]) -> str:
    """Collapse per-med evidence layers into the option source string."""
    has_dm = "DailyMed" in sources
    has_mp = "MedlinePlus" in sources
    if has_dm and has_mp:
        return "DailyMed+MedlinePlus"
    if has_dm:
        return "DailyMed"
    if has_mp:
        return "MedlinePlus"
    if "identity" in sources:
        return "identity"
    return "DailyMed"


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
        found[concept_id] = _concept_dict(concept_id, friendly, source="DailyMed")
    return list(found.values())


def extract_allergen_concepts_from_medlineplus(mp_text: str) -> list[dict[str, str]]:
    """
    Soft-extract class concepts from MedlinePlus patient-education text.

    Secondary only: requires hypersensitivity/allergy cues in the blob so a
    bare drug-class title does not invent chips. Callers must still gate
    MedlinePlus-only concepts with classic-allergen identity.
    """
    blob = str(mp_text or "")
    if not blob.strip():
        return []

    lowered = blob.lower()
    if not any(cue in lowered for cue in MEDLINEPLUS_ALLERGY_CUES):
        return []

    found: dict[str, dict[str, str]] = {}
    for pattern, concept_id, friendly in _LABEL_CONCEPT_PATTERNS:
        if not pattern.search(blob):
            continue
        found[concept_id] = _concept_dict(concept_id, friendly, source="MedlinePlus")
    return list(found.values())


def extract_allergen_concepts_from_med_identity(med_name: str) -> list[dict[str, str]]:
    """
    Classic-allergen identity for tertiary fallback and MedlinePlus gating.

    Covers penicillins/aminopenicillins, sulfa antibiotics, and ACE inhibitors
    when DailyMed + MedlinePlus are both thin, and gates MP-only acceptance so
    unrelated meds cannot invent chips. Does not use RxNorm MED-RT class tags.
    """
    norm = _normalize(med_name)
    if not norm:
        return []

    found: dict[str, dict[str, str]] = {}
    for pattern, concept_id, friendly in _IDENTITY_CONCEPT_PATTERNS:
        if not pattern.search(norm):
            continue
        found[concept_id] = _concept_dict(concept_id, friendly, source="identity")
    return list(found.values())


def _medlineplus_text_blob(record: dict[str, Any] | None) -> str:
    if not record:
        return ""
    parts = [
        str(record.get(key) or "")
        for key in ("summary_excerpt", "title", "document_title")
    ]
    return "\n".join(part for part in parts if part.strip())


def _fetch_medlineplus_for_med(med_name: str) -> dict[str, Any] | None:
    """Best-effort MedlinePlus Connect fetch; never raises into chip generation."""
    try:
        from backend.services.evidence.medlineplus import fetch_medlineplus_drug

        return fetch_medlineplus_drug(str(med_name or "").strip())
    except Exception:
        return None


def _merge_concepts_for_med(
    *,
    daily_med: list[dict[str, str]],
    medlineplus: list[dict[str, str]],
    identity: list[dict[str, str]],
) -> list[dict[str, str]]:
    """
    Identity gates both DailyMed and MedlinePlus class language.

    Label text often mentions unrelated classes (cross-reactivity). Only accept
    a class chip when the medication itself matches that class identity.
    DailyMed/MedlinePlus then upgrade the evidence source.
    """
    dm_by_id = {c["id"]: c for c in daily_med}
    mp_by_id = {c["id"]: c for c in medlineplus}
    id_by_id = {c["id"]: c for c in identity}

    merged: dict[str, dict[str, Any]] = {}

    for cid, concept in id_by_id.items():
        sources: set[str] = {"identity"}
        if cid in dm_by_id:
            sources = {"DailyMed"}
            if cid in mp_by_id:
                sources.add("MedlinePlus")
        elif cid in mp_by_id:
            sources = {"MedlinePlus"}
        merged[cid] = {
            "id": cid,
            "label": concept["label"],
            "kind": "class",
            "source": _format_chip_source(sources),
        }

    return list(merged.values())


def _load_med_packet(name: str) -> dict[str, Any]:
    """Load DailyMed allergy sections (+ optional MedlinePlus text) for a med.

    RxNorm may still normalize medication *list* names elsewhere; chip concepts
    come from DailyMed (primary), MedlinePlus soft-extract (secondary), and
    classic-allergen identity (tertiary) — never MED-RT.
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

    mp_record = _fetch_medlineplus_for_med(display or name)

    return {
        "medication": display,
        "sections": sections,
        "label_blob": _section_blob(sections),
        "medlineplus_blob": _medlineplus_text_blob(mp_record),
    }


def resolve_allergy_options(medications: list[str]) -> dict[str, Any]:
    """
    Build one multi-select allergy questionnaire for the full regimen.

    Per medication: DailyMed Contraindications / Hypersensitivity / Warnings
    (primary), then MedlinePlus patient-education soft-extract as a double-check
    / gap-fill, then classic-allergen identity as tertiary fallback. RxNorm
    MED-RT classes never decide which chips appear. Disease tags (Pregnancy,
    Hypersensitivity, etc.) are never offered.
    """
    med_names = [str(m or "").strip() for m in (medications or []) if str(m or "").strip()]
    concepts: dict[str, dict[str, Any]] = {}
    supporting_meds: dict[str, list[str]] = {}
    source_layers: dict[str, set[str]] = {}

    def _register(concept: dict[str, str], med_name: str) -> None:
        cid = concept["id"]
        layer = str(concept.get("source") or "DailyMed")
        # Expand combined sources into layers for regimen-level merge.
        if layer == "DailyMed+MedlinePlus":
            layers = {"DailyMed", "MedlinePlus"}
        else:
            layers = {layer}
        source_layers.setdefault(cid, set()).update(layers)

        if cid not in concepts:
            concepts[cid] = {
                "id": cid,
                "label": concept["label"],
                "kind": "class",
                "source": _format_chip_source(source_layers[cid]),
                "medications": [],
            }
        else:
            concepts[cid]["source"] = _format_chip_source(source_layers[cid])

        supporting_meds.setdefault(cid, [])
        if med_name not in supporting_meds[cid]:
            supporting_meds[cid].append(med_name)

    for name in med_names:
        packet = _load_med_packet(name)
        blob = packet["label_blob"]
        display = packet["medication"] or name

        identity_concepts: dict[str, dict[str, str]] = {}
        for concept in extract_allergen_concepts_from_med_identity(display):
            identity_concepts[concept["id"]] = concept
        if display != name:
            for concept in extract_allergen_concepts_from_med_identity(name):
                identity_concepts.setdefault(concept["id"], concept)

        merged = _merge_concepts_for_med(
            daily_med=extract_allergen_concepts_from_label(blob),
            medlineplus=extract_allergen_concepts_from_medlineplus(
                packet.get("medlineplus_blob") or ""
            ),
            identity=list(identity_concepts.values()),
        )
        for concept in merged:
            _register(concept, name)

    options: list[dict[str, Any]] = []
    # Always offer common self-report classes first.
    common_ids = {chip["id"] for chip in _COMMON_ALLERGY_CHIPS}
    for chip in _COMMON_ALLERGY_CHIPS:
        option = dict(chip)
        # If regimen evidence also supports this common chip, attach meds/source.
        if chip["id"] in concepts:
            option["medications"] = supporting_meds.get(chip["id"], [])
            option["source"] = concepts[chip["id"]].get("source") or "common"
        options.append(option)

    # Stable-ish order for additional regimen-matched classes.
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
    ordered_ids = [cid for cid in preferred_order if cid in concepts and cid not in common_ids]
    ordered_ids.extend(
        sorted(cid for cid in concepts if cid not in ordered_ids and cid not in common_ids)
    )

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
