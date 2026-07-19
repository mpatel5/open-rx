"""Resolve early allergy prompt labels from RxNorm (not OpenRx class catalogs)."""

from __future__ import annotations

import re
from typing import Any

from backend.services.safety.allergies import NON_DRUG_CLASS_SEARCH_TERMS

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

# Substrings that mark MED-RT disease / reproductive / hypersensitivity tags.
_NON_DRUG_CLASS_SUBSTRINGS = (
    "hypersensitivity",
    "anaphylaxis",
    "adverse reaction",
    "allergy",
    "pregnancy",
    "pregnant",
    "lactation",
    "lactating",
    "breastfeed",
    "breast feed",
    "contraindication",
    "indication",
)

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
    "derivative",
    " agent",
    " agents",
)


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
    return any(bad in norm for bad in _NON_DRUG_CLASS_SUBSTRINGS)


def _looks_like_drug_class(raw: str, cleaned: str) -> bool:
    """True when the label is morphologically a drug class (not a disease tag)."""
    if _PAREN_CLASS.search(str(raw or "")):
        return True
    blob = f"{_normalize(raw)} {_normalize(cleaned)}"
    if any(token in blob for token in _CLASS_MORPHOLOGY):
        return True
    # Chemical class plurals / stems like "Penicillins", "Biguanides".
    lower = cleaned.lower()
    if lower.endswith("ins") or lower.endswith("ides") or lower.endswith("ines"):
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
    Prefer a real RxNorm/MED-RT pharmacologic class name for early allergy UX.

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
    For each entered medication, resolve an early-allergy prompt label via RxNorm.

    Clinical allergy *findings* still use DailyMed labels (allergies.py).
    This helper is intake UX only: class name when RxNorm provides one, else the med.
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
