"""
Curated drug-drug interaction catalog — DISABLED as a decision source.

Historical note: ``curated_drug_interactions.json`` used to silently trigger or
overlay DDI findings (severity / management / clinical text). Interaction
findings must now come only from FDA DailyMed / openFDA label scanning.
MedlinePlus may enrich presentation; it is never sole authority.

This module retains matching helpers for offline validation scripts and tests
of matching logic. Production ``check_interactions`` does not call
``apply_curated_overlay`` or ``find_curated_only_pairs``.
"""

from __future__ import annotations

from functools import lru_cache

from backend.reference_db import load_curated_drug_interactions_catalog
from backend.services.normalization.rxcui_match import rxcui_intersects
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
    if rxcui_intersects(side.get("ingredient_rxcuis"), med_info):
        return True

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
    return tuple(load_curated_drug_interactions_catalog().get("pairs") or [])


def find_curated_pair(
    ingredient_a: str,
    ingredient_b: str,
    med_a: dict,
    med_b: dict,
) -> dict | None:
    """Offline/catalog helper only — not used to generate interaction findings."""
    best: dict | None = None
    best_rank = -1
    for entry in _catalog_pairs():
        if not _pair_matches_entry(ingredient_a, ingredient_b, med_a, med_b, entry):
            continue
        rank = _SEVERITY_RANK.get(entry.get("severity", "needs_review"), 0)
        if rank > best_rank:
            best = entry
            best_rank = rank
    return best


def resolve_curated_evidence(entry: dict) -> dict:
    return resolve_rule_evidence(entry, load_curated_drug_interactions_catalog())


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
    """No-op: curated catalog must not alter interaction findings."""
    del ingredient_a, ingredient_b, med_a, med_b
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


def find_curated_only_pairs(
    ingredient_to_med: dict[str, dict],
) -> list[tuple[str, str, dict]]:
    """Disabled: never invent findings from the curated catalog alone."""
    del ingredient_to_med
    return []
