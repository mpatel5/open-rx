"""Annotate medication autocomplete with long route/form labels from RxNorm.

Name-match order is preserved — this module never adjusts scores. Related
RxNorm SCD/SBD/DF strings (and light name heuristics) yield parenthetical
display labels such as ``(oral tablet)`` or ``(IV injection)``. The clean
``name`` stays unlabeled for pick / storage.
"""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from backend.db_cache import get_cached, set_cached

# Cap live RxNorm enrichment per autocomplete request (cache absorbs repeats).
_MAX_LIVE_LOOKUPS = 40

# Expand SPL-style abbreviations so RxNorm can resolve PIN → SCD/DF.
_PEN_ABBREV_EXPAND_RE = re.compile(
    r"^pen\s+([gv])(?:\s+(potas\w*|sodium))?\b",
    re.I,
)

# (label, pattern) — first match across form strings wins (prefer specific oral).
_LABEL_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("oral tablet", re.compile(r"\boral\s+tablet\b|\btablet\b", re.I)),
    ("oral capsule", re.compile(r"\boral\s+capsule\b|\bcapsule\b", re.I)),
    ("oral suspension", re.compile(r"\boral\s+suspension\b|\bsuspension\b", re.I)),
    ("oral solution", re.compile(r"\boral\s+solution\b", re.I)),
    (
        "intramuscular injection",
        re.compile(r"\bintramuscular\b|(?<![a-z])im(?![a-z])", re.I),
    ),
    (
        "subcutaneous injection",
        re.compile(r"\bsubcutaneous\b|(?<![a-z])s[cq](?![a-z])", re.I),
    ),
    (
        "IV injection",
        re.compile(
            r"\bintravenous\b|(?<![a-z])iv(?![a-z])|\binfusion\b|"
            r"\binjectable\s+(?:solution|product)\b|\binjection\b",
            re.I,
        ),
    ),
]

# Offline / bare-name fallbacks when RxNorm forms are unavailable.
_NAME_LABEL_RULES: list[tuple[str, re.Pattern[str]]] = [
    (
        "IV injection",
        re.compile(r"\bpen(?:icillin)?\s*g\s+sodium\b", re.I),
    ),
    (
        "oral tablet",
        re.compile(r"\bpen(?:icillin)?\s*v(?:\s+pot|\b)", re.I),
    ),
    (
        "oral tablet",
        re.compile(r"\bpen(?:icillin)?\s*g\s+potas", re.I),
    ),
]

_ROUTE_FROM_LABEL = {
    "oral tablet": "oral",
    "oral capsule": "oral",
    "oral suspension": "oral",
    "oral solution": "oral",
    "intramuscular injection": "intramuscular",
    "subcutaneous injection": "subcutaneous",
    "IV injection": "intravenous",
}


def expand_lookup_name(name: str) -> str:
    """Expand abbreviated penicillin-style names for RxNorm lookup."""
    cleaned = (name or "").strip()
    if not cleaned:
        return cleaned
    m = _PEN_ABBREV_EXPAND_RE.match(cleaned.lower())
    if not m:
        return cleaned
    letter = m.group(1).lower()
    salt = (m.group(2) or "").lower()
    if salt.startswith("potas"):
        salt = "potassium"
    if salt:
        return f"penicillin {letter} {salt}"
    return f"penicillin {letter}"


def dose_form_label_from_texts(texts: list[str] | None) -> str | None:
    """Pick the best long form/route label from SCD/SBD/DF (or name) strings."""
    cleaned = [t for t in (texts or []) if (t or "").strip()]
    if not cleaned:
        return None
    # Prefer related RxNorm strings over the bare display name when both exist.
    ordered = cleaned[1:] + cleaned[:1] if len(cleaned) > 1 else cleaned
    for label, pattern in _LABEL_RULES:
        for text in ordered:
            if pattern.search(text):
                return label
    return None


def dose_form_label_from_name(name: str) -> str | None:
    """Name-only label heuristics (e.g. penicillin salt patterns)."""
    raw = (name or "").strip()
    if not raw:
        return None
    for label, pattern in _NAME_LABEL_RULES:
        if pattern.search(raw):
            return label
    return dose_form_label_from_texts([raw])


def format_labeled_display(name: str, dose_form_label: str | None) -> str:
    """Build UI display: ``Name (oral tablet)`` or plain ``Name`` when unknown."""
    cleaned = (name or "").strip()
    if not cleaned:
        return ""
    label = (dose_form_label or "").strip()
    if not label:
        return cleaned
    return f"{cleaned} ({label})"


def route_hint_for_label(dose_form_label: str | None) -> str | None:
    if not dose_form_label:
        return None
    return _ROUTE_FROM_LABEL.get(dose_form_label)


def resolve_name_dose_forms(
    name: str,
    *,
    allow_network: bool = True,
) -> dict[str, Any]:
    """
    Resolve a medication name to related dose-form strings + display label.

    Cached under ``rxnorm:dose_forms:v7:<name>``. When RxNorm is unavailable
    or ``allow_network`` is False, falls back to name-only heuristics without
    raising.
    """
    cleaned = (name or "").strip()
    if not cleaned:
        return {
            "forms": [],
            "dose_form_label": None,
            "route_hint": None,
        }

    # v7: labels only (no soft-rank preference / score deltas).
    cache_key = f"rxnorm:dose_forms:v7:{cleaned.lower()}"
    cached = get_cached(cache_key, source="rxnorm")
    if isinstance(cached, dict) and "dose_form_label" in cached:
        return {
            "forms": cached.get("forms") or [],
            "dose_form_label": cached.get("dose_form_label"),
            "route_hint": cached.get("route_hint"),
        }

    forms: list[str] = [cleaned]
    try:
        if allow_network:
            from backend.services.normalization.rxnorm import (
                _get_related,
                _get_rxcui,
                get_allrelated_concepts,
            )

            lookup = expand_lookup_name(cleaned)
            rxcui = _get_rxcui(lookup)
            if not rxcui and lookup != cleaned:
                rxcui = _get_rxcui(cleaned)
            if rxcui:
                related = _get_related(rxcui, tty="SCD+SBD+DF")
                for tty in ("DF", "SCD", "SBD"):
                    for item in related.get(tty) or []:
                        if item and item not in forms:
                            forms.append(item)
                # Fallback when /related is empty: walk allrelated for SCD/SBD/DF.
                if len(forms) <= 1:
                    for concept in get_allrelated_concepts(rxcui, tty="SCD+SBD+DF"):
                        tty = (concept.get("tty") or "").upper()
                        item = (concept.get("name") or "").strip()
                        if tty in ("DF", "SCD", "SBD") and item and item not in forms:
                            forms.append(item)
    except Exception:
        # Offline / rate-limit / malformed — keep name-only classification.
        pass

    related_forms = forms[1:] if len(forms) > 1 else []
    name_label = dose_form_label_from_name(cleaned)
    # Pen G Sodium is IV from the salt alone — do not let related noise flip it.
    if name_label == "IV injection":
        label = "IV injection"
    else:
        label = dose_form_label_from_texts(forms) or name_label

    result = {
        "forms": related_forms,
        "dose_form_label": label,
        "route_hint": route_hint_for_label(label),
    }
    # Cache network attempts (including empty/failed) so keystrokes do not
    # hammer RxNav. Do not write name-only offline classifications — that
    # would poison later enrichment when RxNorm becomes available.
    if allow_network:
        set_cached(cache_key, "rxnorm", result)
    return result


def annotate_dose_form_labels(
    suggestions: list[dict],
    *,
    allow_network: bool = True,
    max_live_lookups: int = _MAX_LIVE_LOOKUPS,
) -> list[dict]:
    """
    Attach dose-form labels to suggestions without changing scores or order.

    ``name`` stays the clean medication name. ``display_name`` includes the
    parenthetical label when known.
    """
    if not suggestions:
        return []

    # Prefer cache hits; only spend live lookups on the highest name-score rows.
    ordered = sorted(
        enumerate(suggestions),
        key=lambda item: (-float(item[1].get("score") or 0), item[0]),
    )
    live_budget = max(0, int(max_live_lookups))
    resolve_plan: list[tuple[int, str, bool]] = []
    for rank_i, (orig_i, sug) in enumerate(ordered):
        name = (sug.get("name") or sug.get("display_name") or "").strip()
        # Strip a stale parenthetical if a caller already labeled display_name.
        name = re.sub(r"\s*\([^)]*\)\s*$", "", name).strip() or name
        use_network = allow_network and rank_i < live_budget
        resolve_plan.append((orig_i, name, use_network))

    resolved: dict[int, dict[str, Any]] = {}

    def _one(orig_i: int, name: str, use_network: bool) -> tuple[int, dict[str, Any]]:
        if not use_network:
            cache_key = f"rxnorm:dose_forms:v7:{name.lower()}"
            cached = get_cached(cache_key, source="rxnorm") if name else None
            if isinstance(cached, dict) and "dose_form_label" in cached:
                return orig_i, {
                    "forms": cached.get("forms") or [],
                    "dose_form_label": cached.get("dose_form_label"),
                    "route_hint": cached.get("route_hint"),
                }
            label = dose_form_label_from_name(name)
            return orig_i, {
                "forms": [],
                "dose_form_label": label,
                "route_hint": route_hint_for_label(label),
            }
        return orig_i, resolve_name_dose_forms(name, allow_network=True)

    workers = min(8, max(1, len(resolve_plan)))
    if len(resolve_plan) == 1:
        idx, meta = _one(*resolve_plan[0])
        resolved[idx] = meta
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [
                pool.submit(_one, orig_i, name, use_network)
                for orig_i, name, use_network in resolve_plan
            ]
            for future in as_completed(futures):
                try:
                    orig_i, meta = future.result()
                    resolved[orig_i] = meta
                except Exception:
                    continue

    out_rows: list[dict] = []
    for orig_i, sug in enumerate(suggestions):
        meta = resolved.get(orig_i) or {
            "forms": [],
            "dose_form_label": None,
            "route_hint": None,
        }
        clean = (sug.get("name") or "").strip()
        if not clean:
            clean = re.sub(
                r"\s*\([^)]*\)\s*$",
                "",
                (sug.get("display_name") or "").strip(),
            ).strip()
        label = meta.get("dose_form_label")
        out = dict(sug)
        out["name"] = clean
        out["display_name"] = format_labeled_display(clean, label)
        # Preserve original name-match score (no soft-rank deltas).
        out["score"] = sug.get("score")
        if label:
            out["dose_form_label"] = label
        else:
            out.pop("dose_form_label", None)
        if meta.get("route_hint"):
            out["route_hint"] = meta["route_hint"]
        else:
            out.pop("route_hint", None)
        out.pop("form_preference", None)
        out_rows.append(out)

    return out_rows
