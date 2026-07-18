"""Resolve early allergy prompt labels from RxNorm (not OpenRx class catalogs)."""

from __future__ import annotations

import re
from typing import Any

from backend.services.safety.allergies import NON_DRUG_CLASS_SEARCH_TERMS

_CLASS_NAME_SUFFIXES = (
    " antibacterial",
    " antibiotic",
    " antibiotics",
    " agents",
    " agent",
    " inhibitors",
    " inhibitor",
    " agonists",
    " agonist",
    " antagonists",
    " antagonist",
    " derivatives",
    " derivative",
)

_PAREN_CLASS = re.compile(r"\(([^)]+)\)\s*$")


def _normalize(value: str | None) -> str:
    if not value:
        return ""
    cleaned = re.sub(r"[^a-z0-9\s\-]", " ", value.strip().lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def _allergen_id(label: str) -> str:
    return _normalize(label)


def _clean_class_display(raw: str) -> str | None:
    """Turn a MED-RT / RxClass name into a short patient-facing allergen label."""
    text = str(raw or "").strip()
    if not text:
        return None
    norm = _normalize(text)
    if not norm or norm in NON_DRUG_CLASS_SEARCH_TERMS:
        return None
    if any(bad in norm for bad in ("hypersensitivity", "anaphylaxis", "adverse reaction", "allergy")):
        return None

    paren = _PAREN_CLASS.search(text)
    if paren:
        short = paren.group(1).strip()
        if len(short) >= 3 and _normalize(short) not in NON_DRUG_CLASS_SEARCH_TERMS:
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
    if _normalize(display) in NON_DRUG_CLASS_SEARCH_TERMS:
        return None
    return display


def pharmacologic_allergy_label(related_concepts: list[str] | None) -> str | None:
    """
    Prefer a real RxNorm/MED-RT pharmacologic class name for early allergy UX.

    Returns None when no suitable class is available (caller should use med name).
    """
    candidates: list[tuple[int, str]] = []
    for item in related_concepts or []:
        cleaned = _clean_class_display(item)
        if not cleaned:
            continue
        # Prefer parenthetical short names (priority 0) then shorter stems.
        priority = 0 if _PAREN_CLASS.search(str(item or "")) else 1
        candidates.append((priority, cleaned))
    if not candidates:
        return None
    candidates.sort(key=lambda row: (row[0], len(row[1]), row[1].lower()))
    return candidates[0][1]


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
