"""Substitutability tiers for cost optimization.

Tier 1 – Exact equivalent (automatic): same ingredient(s), strength, form, route,
and release profile; generic vs brand is the only intentional difference.

Tier 2 – Equivalent product (automatic): same clinical product identity as Tier 1
but a different manufacturer / authorized generic / AB-rated generic listing.

Tier 3 – Therapeutic alternatives (opt-in only): different molecule or class;
requires guideline support, evidence citation, confidence score, and must not be
in a do-not-therapeutically-substitute category. Wired separately via
``therapeutic_alternatives`` — never mixed into cheaper-equivalent suggestions.
"""

from __future__ import annotations

import re
from typing import Literal

from backend.services.optimization.costplus_loader import normalize_name

SubstitutabilityTier = Literal["tier_1_exact", "tier_2_equivalent_product", "tier_3_therapeutic"]

# Canonical release keys compared for Tier 1/2 equivalence.
RELEASE_IMMEDIATE = "immediate_release"
RELEASE_EXTENDED = "extended_release"
RELEASE_DELAYED = "delayed_release"
RELEASE_ENTERIC = "enteric_coated"

_RELEASE_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:er|xr|x\.?r\.?|cr|c\.?r\.?|sr|s\.?r\.?|extended[\s-]?release)\b", re.I), RELEASE_EXTENDED),
    (re.compile(r"\b(?:dr|d\.?r\.?|delayed[\s-]?release)\b", re.I), RELEASE_DELAYED),
    (re.compile(r"\b(?:ec|e\.?c\.?|enteric[\s-]?coated?)\b", re.I), RELEASE_ENTERIC),
    (re.compile(r"\b(?:ir|i\.?r\.?|immediate[\s-]?release)\b", re.I), RELEASE_IMMEDIATE),
)

# Medication classes / ingredients where automatic therapeutic substitution is inappropriate.
_NTI_INGREDIENTS = frozenset({
    "warfarin", "tacrolimus", "cyclosporine", "levothyroxine", "phenytoin",
    "lithium", "digoxin", "theophylline", "carbamazepine", "valproic acid",
    "valproate", "lamotrigine", "phenobarbital",
})

_BIOLOGIC_HINTS = frozenset({
    "infliximab", "adalimumab", "etanercept", "rituximab", "trastuzumab",
    "bevacizumab", "pembrolizumab", "nivolumab", "ustekinumab", "secukinumab",
})

_INSULIN_HINTS = frozenset({
    "insulin", "glargine", "detemir", "degludec", "lispro", "aspart", "glulisine",
})

_ANTIEPILEPTIC_HINTS = frozenset({
    "phenytoin", "carbamazepine", "valproic acid", "valproate", "lamotrigine",
    "levetiracetam", "oxcarbazepine", "topiramate", "gabapentin", "pregabalin",
})

_IMMUNOSUPPRESSANT_HINTS = frozenset({
    "tacrolimus", "cyclosporine", "mycophenolate", "azathioprine", "sirolimus",
    "everolimus",
})

_INHALER_DEVICE_FORMS = frozenset({
    "diskus", "ellipta", "respimat", "handihaler", "aerosphere", "redihaler",
    "flexhaler", "twisthaler", "neohaler", "breezhaler",
})

_EXCLUSION_RULES: tuple[tuple[str, frozenset[str], str], ...] = (
    ("narrow_therapeutic_index", _NTI_INGREDIENTS, "Narrow therapeutic index drug"),
    ("biologic", _BIOLOGIC_HINTS, "Biologic — biosimilar interchangeability requires explicit regulatory review"),
    ("insulin", _INSULIN_HINTS, "Insulin — product-specific substitution requires clinician review"),
    ("antiepileptic", _ANTIEPILEPTIC_HINTS, "Antiepileptic — many clinicians avoid switching stable patients"),
    ("immunosuppressant", _IMMUNOSUPPRESSANT_HINTS, "Immunosuppressant / transplant medication"),
)


def extract_release_profile(*texts: str | None) -> str:
    """Infer IR / ER / DR / EC release profile from medication or catalog text."""
    blob = " ".join(str(text or "") for text in texts if text).lower()
    if not blob.strip():
        return RELEASE_IMMEDIATE
    for pattern, key in _RELEASE_RULES:
        if pattern.search(blob):
            return key
    return RELEASE_IMMEDIATE


def release_profiles_equivalent(
    prescribed_release: str | None,
    catalog_release: str | None,
) -> bool:
    left = prescribed_release or RELEASE_IMMEDIATE
    right = catalog_release or RELEASE_IMMEDIATE
    return left == right


def _ingredient_tokens(medication: dict | None) -> set[str]:
    med = medication or {}
    tokens: set[str] = set()
    for item in (med.get("related") or {}).get("IN") or []:
        norm = normalize_name(item)
        if norm:
            tokens.add(norm)
    for item in med.get("ingredients") or []:
        norm = normalize_name(item)
        if norm:
            tokens.add(norm)
    for field in ("generic_name", "raw_name"):
        norm = normalize_name(med.get(field))
        if norm:
            tokens.add(norm.split()[0])
    return tokens


def substitution_exclusion_for_medication(medication: dict | None) -> dict | None:
    """Return exclusion metadata when automatic therapeutic substitution is unsafe."""
    med = medication or {}
    tokens = _ingredient_tokens(med)
    blob = " ".join(tokens)
    form_blob = normalize_name(med.get("prescribed_form") or med.get("form") or "")

    for category, hints, reason in _EXCLUSION_RULES:
        if tokens & hints or any(hint in blob for hint in hints):
            return {"category": category, "reason": reason}

    if any(device in form_blob for device in _INHALER_DEVICE_FORMS):
        return {
            "category": "complex_inhaler_device",
            "reason": "Complex inhaler device — technique and device-specific dosing differ",
        }

    release = extract_release_profile(
        med.get("raw_name"),
        med.get("generic_name"),
        med.get("prescribed_form"),
        med.get("form"),
    )
    if release != RELEASE_IMMEDIATE:
        return {
            "category": "modified_release",
            "reason": "Modified- or extended-release formulation — not interchangeable with IR",
        }

    return None


def allows_automatic_therapeutic_alternative(medication: dict | None) -> bool:
    """Tier 3 gate — False when medication is in a do-not-substitute category."""
    return substitution_exclusion_for_medication(medication) is None


def classify_catalog_match(
    row: dict,
    *,
    strength: str | None = None,
    form: str | None = None,
    route: str | None = None,
    release_profile: str | None = None,
    reference_brand_generic: str | None = None,
) -> SubstitutabilityTier | None:
    """Classify a catalog row that already passed ingredient/strength/form/route checks."""
    row_release = extract_release_profile(
        row.get("display_name"),
        row.get("medication_name"),
        row.get("form"),
        row.get("strength"),
    )
    if release_profile and not release_profiles_equivalent(release_profile, row_release):
        return None

    brand_generic = (row.get("brand_generic") or "").strip().lower()
    if reference_brand_generic:
        ref = reference_brand_generic.strip().lower()
        if ref != brand_generic:
            return "tier_2_equivalent_product"
    if brand_generic == "generic":
        return "tier_1_exact"
    return "tier_2_equivalent_product"


def tier_label(tier: SubstitutabilityTier | None) -> str | None:
    if tier == "tier_1_exact":
        return "Exact equivalent"
    if tier == "tier_2_equivalent_product":
        return "Equivalent product"
    if tier == "tier_3_therapeutic":
        return "Therapeutic alternative (clinician review required)"
    return None
