"""
Curated drug-drug interaction pairs (pharmacist-authored, Lexicomp/UpToDate-validated).

Supplements openFDA label scanning with structured severity, mechanism, and management.
"""

from __future__ import annotations

from functools import lru_cache

from backend.reference_db import load_curated_drug_interactions_catalog
from backend.services.normalization.rxcui_match import rxcui_intersects
from backend.services.safety.class_overview_interaction_loader import (
    is_boilerplate_text,
    load_class_overview_interaction_pairs,
    interaction_pair_quality_score,
)
from backend.services.reports.evidence_metadata import resolve_rule_evidence

_SEVERITY_RANK = {"high": 3, "moderate": 2, "low": 1, "needs_review": 0}

_CYP3A4_INHIBITOR_CLASS = "cytochrome p450 3a4 inhibitor"
_STATIN_INGREDIENTS = frozenset({
    "simvastatin", "lovastatin", "atorvastatin", "rosuvastatin",
    "pravastatin", "pitavastatin", "fluvastatin",
})


def _classes_text(med_info: dict) -> str:
    classes = med_info.get("drug_classes") or []
    return " ".join(str(item) for item in classes).lower()


def _side_has_cyp3a4_class(side: dict) -> bool:
    return any(
        _CYP3A4_INHIBITOR_CLASS in (keyword or "").lower()
        for keyword in side.get("rxclass_keywords") or []
    )


def _side_matches(side: dict, ingredient: str, med_info: dict) -> bool:
    # RxCUI-first: when both the catalog side and the medication carry
    # ingredient-level RxCUIs (TTY=IN), an intersection is a definitive match —
    # immune to brand names, salt forms, and spelling variants. Absence of
    # RxCUI data on either side falls through to name/class matching, so
    # partially-enriched catalogs never lose matches during the transition.
    if rxcui_intersects(side.get("ingredient_rxcuis"), med_info):
        return True

    # Class-membership RxCUIs (e.g. every SSRI ingredient) resolved at
    # ingestion time. Mirrors the text-path statin exclusion: statins are
    # CYP3A4 *victims*, so a statin must not satisfy the inhibitor side.
    ingredient_l = ingredient.lower()
    if rxcui_intersects(side.get("class_member_rxcuis"), med_info):
        if not (_side_has_cyp3a4_class(side) and ingredient_l in _STATIN_INGREDIENTS):
            return True

    rxclass_matches = False
    for keyword in side.get("rxclass_keywords") or []:
        kw = keyword.lower()
        if _CYP3A4_INHIBITOR_CLASS in kw and ingredient_l in _STATIN_INGREDIENTS:
            continue
        if kw in _classes_text(med_info):
            rxclass_matches = True
            break

    ingredient_matches = False
    for keyword in side.get("ingredient_keywords") or []:
        kw = keyword.lower()
        if not kw or kw in {"years", "mean", "ssris", "nsaids"}:
            continue
        if ingredient_l == kw or kw in ingredient_l:
            ingredient_matches = True
            break

    if side.get("rxclass_keywords"):
        return rxclass_matches or ingredient_matches
    return ingredient_matches


def _entry_has_matchable_partner(entry: dict) -> bool:
    return bool(
        entry.get("ingredient_b_keywords")
        or entry.get("rxclass_b_keywords")
        or entry.get("partner_ingredient_keywords")
        or entry.get("partner_rxclass_keywords")
        or entry.get("ingredient_b_rxcuis")
        or entry.get("rxclass_b_member_rxcuis")
    )


def _normalize_entry_sides(entry: dict) -> tuple[dict, dict]:
    side_a = {
        "ingredient_keywords": entry.get("ingredient_a_keywords") or entry.get("class_ingredient_keywords"),
        "rxclass_keywords": entry.get("rxclass_a_keywords") or entry.get("class_rxclass_keywords"),
        "ingredient_rxcuis": entry.get("ingredient_a_rxcuis"),
        "class_member_rxcuis": entry.get("rxclass_a_member_rxcuis"),
    }
    side_b = {
        "ingredient_keywords": entry.get("ingredient_b_keywords") or entry.get("partner_ingredient_keywords"),
        "rxclass_keywords": entry.get("rxclass_b_keywords") or entry.get("partner_rxclass_keywords"),
        "ingredient_rxcuis": entry.get("ingredient_b_rxcuis"),
        "class_member_rxcuis": entry.get("rxclass_b_member_rxcuis"),
    }
    return side_a, side_b


def _pair_matches_entry(
    ingredient_a: str,
    ingredient_b: str,
    med_a: dict,
    med_b: dict,
    entry: dict,
) -> bool:
    if not _entry_has_matchable_partner(entry):
        return False
    side_a, side_b = _normalize_entry_sides(entry)
    forward = (
        _side_matches(side_a, ingredient_a, med_a)
        and _side_matches(side_b, ingredient_b, med_b)
    )
    reverse = (
        _side_matches(side_a, ingredient_b, med_b)
        and _side_matches(side_b, ingredient_a, med_a)
    )
    return forward or reverse


@lru_cache(maxsize=1)
def _catalog_pairs() -> tuple[dict, ...]:
    manual = load_curated_drug_interactions_catalog().get("pairs") or []
    from_class = list(load_class_overview_interaction_pairs())
    merged: dict[str, dict] = {}
    for entry in manual:
        merged[entry.get("pair_id") or ""] = entry
    for entry in from_class:
        pair_id = entry.get("pair_id") or ""
        existing = merged.get(pair_id)
        if existing is None or interaction_pair_quality_score(entry) >= interaction_pair_quality_score(existing):
            merged[pair_id] = entry
    return tuple(merged.values())


def _resolve_catalog_for_entry(entry: dict) -> dict:
    if entry.get("source_class_id") or entry.get("source_class"):
        return {
            "pairs": list(load_class_overview_interaction_pairs()),
            "evidence_defaults": {},
        }
    return load_curated_drug_interactions_catalog()


def find_curated_pair(
    ingredient_a: str,
    ingredient_b: str,
    med_a: dict,
    med_b: dict,
) -> dict | None:
    best: dict | None = None
    best_rank = -1
    best_quality = -999
    for entry in _catalog_pairs():
        if not _pair_matches_entry(ingredient_a, ingredient_b, med_a, med_b, entry):
            continue
        if is_boilerplate_text(entry.get("clinical_effect")) and not entry.get("partner_ingredient_keywords"):
            continue
        rank = _SEVERITY_RANK.get(entry.get("severity", "needs_review"), 0)
        quality = interaction_pair_quality_score(entry)
        if rank > best_rank or (rank == best_rank and quality > best_quality):
            best = entry
            best_rank = rank
            best_quality = quality
    return best


def resolve_curated_evidence(entry: dict) -> dict:
    catalog = _resolve_catalog_for_entry(entry)
    return resolve_rule_evidence(entry, catalog)


def merge_severity(openrx_severity: str, curated_severity: str | None) -> str:
    if not curated_severity:
        return openrx_severity
    if _SEVERITY_RANK.get(curated_severity, 0) >= _SEVERITY_RANK.get(openrx_severity, 0):
        return curated_severity
    return openrx_severity


def apply_curated_overlay(
    *,
    severity: str,
    risk: str,
    clinical_significance: str,
    recommendation_steps: list[str],
    evidence_summary: str,
    reference_url: str,
    source: str,
    ingredient_a: str,
    ingredient_b: str,
    med_a: dict,
    med_b: dict,
) -> dict:
    entry = find_curated_pair(ingredient_a, ingredient_b, med_a, med_b)
    if not entry:
        return {
            "severity": severity,
            "risk": risk,
            "clinical_significance": clinical_significance,
            "recommendation_steps": recommendation_steps,
            "evidence_summary": evidence_summary,
            "reference_url": reference_url,
            "source": source,
            "curated_pair_id": None,
        }

    resolved = resolve_curated_evidence(entry)
    severity = merge_severity(severity, entry.get("severity"))

    mechanism = entry.get("mechanism") or ""
    clinical_effect = entry.get("clinical_effect") or ""
    management = entry.get("management") or entry.get("recommendation") or ""

    if mechanism or clinical_effect:
        clinical_significance = " — ".join(
            part for part in [mechanism, clinical_effect] if part
        )

    if management:
        recommendation_steps = [management]

    if entry.get("clinical_effect"):
        evidence_summary = entry["clinical_effect"]
    elif resolved.get("citation"):
        evidence_summary = resolved["citation"]

    if resolved.get("reference_url"):
        reference_url = resolved["reference_url"]
    source = resolved.get("source") or "Curated interaction catalog"

    if entry.get("severity_lexicomp"):
        risk = (
            f"Lexicomp-classified {entry['severity_lexicomp']} interaction "
            f"(OpenRx severity: {severity})"
        )
    elif severity == "high":
        risk = "High-risk curated interaction pair"
    else:
        risk = "Curated interaction pair"

    return {
        "severity": severity,
        "risk": risk,
        "clinical_significance": clinical_significance,
        "recommendation_steps": recommendation_steps,
        "evidence_summary": evidence_summary,
        "reference_url": reference_url,
        "source": source,
        "curated_pair_id": entry.get("pair_id"),
        "curated_validation_status": (entry.get("validation") or {}).get("status"),
    }


def find_curated_only_pairs(
    ingredient_to_med: dict[str, dict],
) -> list[tuple[str, str, dict]]:
    """Pairs matched by curated catalog but not yet collected from FDA labels."""
    ingredients = list(ingredient_to_med.keys())
    found: list[tuple[str, str, dict]] = []
    seen: set[tuple[str, str]] = set()

    for index, ingredient_a in enumerate(ingredients):
        med_a = ingredient_to_med[ingredient_a]
        for ingredient_b in ingredients[index + 1 :]:
            if ingredient_a == ingredient_b:
                continue
            pair_key = tuple(sorted([ingredient_a, ingredient_b]))
            if pair_key in seen:
                continue
            entry = find_curated_pair(
                ingredient_a, ingredient_b,
                med_a, ingredient_to_med[ingredient_b],
            )
            if entry:
                seen.add(pair_key)
                found.append((ingredient_a, ingredient_b, entry))
    return found
