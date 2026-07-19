"""Soft-rank medication autocomplete toward common outpatient dose forms.

Name matching stays the primary score. Related RxNorm SCD/SBD/DF (and the
candidate name itself) only nudge rank: oral / IM / SC up, clear IV down.
Unknown or unavailable forms stay neutral so offline / test runs still work.
"""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Literal

from backend.db_cache import get_cached, set_cached

Preference = Literal["boost", "demote", "neutral"]

# Score deltas applied after name matching (soft rank — never hard-filters).
_BOOST_DELTA = 0.14
_DEMOTE_DELTA = -0.32

# Cap live RxNorm enrichment per autocomplete request (cache absorbs repeats).
_MAX_LIVE_LOOKUPS = 40

_BOOST_RE = re.compile(
    r"("
    r"\boral\s+tablet\b|\boral\s+capsule\b|\boral\s+suspension\b|\boral\s+solution\b|"
    r"\btablet\b|\bcapsule\b|\bsuspension\b|"
    r"\bintramuscular\b|\bsubcutaneous\b|"
    r"\bim\b|\bsc\b|\bsq\b"
    r")",
    re.I,
)

_DEMOTE_CLEAR_RE = re.compile(
    r"("
    r"\bintravenous\b|\binfusion\b|"
    r"(?<![a-z])iv(?![a-z])"
    r")",
    re.I,
)

# Injectable solution is demoted only when the same string also looks IV.
_INJECTABLE_SOLUTION_RE = re.compile(r"\binjectable\s+solution\b", re.I)


def classify_form_text(text: str) -> Preference:
    """Classify a single name / SCD / DF string as boost, demote, or neutral."""
    raw = (text or "").strip()
    if not raw:
        return "neutral"
    lower = raw.lower()

    boost = bool(_BOOST_RE.search(lower))
    demote = bool(_DEMOTE_CLEAR_RE.search(lower))
    # Injectable solution only demotes when the same string also looks IV.
    if _INJECTABLE_SOLUTION_RE.search(lower) and (
        "intravenous" in lower
        or "infusion" in lower
        or re.search(r"(?<![a-z])iv(?![a-z])", lower)
    ):
        demote = True
    # Bare "injection" without oral/IM/SC leans hospital — soft demote.
    if re.search(r"\binjection\b", lower) and not boost:
        demote = True

    if boost and demote:
        # Product available in outpatient forms → prefer outpatient.
        return "boost"
    if boost:
        return "boost"
    if demote:
        return "demote"
    return "neutral"


def classify_form_strings(texts: list[str] | None) -> Preference:
    """Aggregate preference across related concept strings for one medication."""
    prefs = [classify_form_text(t) for t in (texts or []) if (t or "").strip()]
    if not prefs:
        return "neutral"
    if "boost" in prefs:
        return "boost"
    if "demote" in prefs:
        return "demote"
    return "neutral"


def _dose_form_hint(forms: list[str], preference: Preference) -> str | None:
    if preference == "neutral" or not forms:
        return None
    # Prefer the most specific matching form string for UI hints later.
    for form in forms:
        pref = classify_form_text(form)
        if pref == preference:
            return form
    return forms[0]


def _route_hint(forms: list[str], preference: Preference) -> str | None:
    blob = " ".join(forms).lower()
    if preference == "boost":
        if "intramuscular" in blob or re.search(r"(?<![a-z])im(?![a-z])", blob):
            return "intramuscular"
        if "subcutaneous" in blob or re.search(r"(?<![a-z])s[cq](?![a-z])", blob):
            return "subcutaneous"
        if "oral" in blob or "tablet" in blob or "capsule" in blob or "suspension" in blob:
            return "oral"
    if preference == "demote":
        if "intravenous" in blob or "infusion" in blob or re.search(r"(?<![a-z])iv(?![a-z])", blob):
            return "intravenous"
        if "injection" in blob:
            return "injectable"
    return None


def resolve_name_dose_forms(
    name: str,
    *,
    allow_network: bool = True,
) -> dict[str, Any]:
    """
    Resolve a medication name to related dose-form strings + soft preference.

    Cached under ``rxnorm:dose_forms:v1:<name>``. When RxNorm is unavailable
    or ``allow_network`` is False, falls back to classifying the bare name
    (often neutral) without raising.
    """
    cleaned = (name or "").strip()
    if not cleaned:
        return {
            "forms": [],
            "preference": "neutral",
            "dose_form_hint": None,
            "route_hint": None,
        }

    cache_key = f"rxnorm:dose_forms:v1:{cleaned.lower()}"
    cached = get_cached(cache_key, source="rxnorm")
    if isinstance(cached, dict) and "preference" in cached:
        return cached

    forms: list[str] = [cleaned]
    try:
        if allow_network:
            from backend.services.normalization.rxnorm import (
                _get_related,
                _get_rxcui,
            )

            rxcui = _get_rxcui(cleaned)
            if rxcui:
                related = _get_related(rxcui, tty="SCD+SBD+DF")
                for tty in ("DF", "SCD", "SBD"):
                    for item in related.get(tty) or []:
                        if item and item not in forms:
                            forms.append(item)
    except Exception:
        # Offline / rate-limit / malformed — keep name-only classification.
        pass

    preference = classify_form_strings(forms)
    result = {
        "forms": forms[1:] if len(forms) > 1 else [],
        "preference": preference,
        "dose_form_hint": _dose_form_hint(forms, preference),
        "route_hint": _route_hint(forms, preference),
    }
    # Cache network attempts (including empty/failed) so keystrokes do not
    # hammer RxNav. Do not write name-only offline classifications — that
    # would poison later enrichment when RxNorm becomes available.
    if allow_network:
        set_cached(cache_key, "rxnorm", result)
    return result


def preference_score_delta(preference: Preference) -> float:
    if preference == "boost":
        return _BOOST_DELTA
    if preference == "demote":
        return _DEMOTE_DELTA
    return 0.0


def apply_outpatient_soft_rank(
    suggestions: list[dict],
    *,
    allow_network: bool = True,
    max_live_lookups: int = _MAX_LIVE_LOOKUPS,
) -> list[dict]:
    """
    Adjust suggestion scores with outpatient form preference and re-sort.

    Mutates copies of suggestion dicts; never drops candidates (soft rank only).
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
        use_network = allow_network and rank_i < live_budget
        resolve_plan.append((orig_i, name, use_network))

    resolved: dict[int, dict[str, Any]] = {}

    def _one(orig_i: int, name: str, use_network: bool) -> tuple[int, dict[str, Any]]:
        # Name-only path when over budget: still classify the display string.
        if not use_network:
            cache_key = f"rxnorm:dose_forms:v1:{name.lower()}"
            cached = get_cached(cache_key, source="rxnorm") if name else None
            if isinstance(cached, dict) and "preference" in cached:
                return orig_i, cached
            preference = classify_form_text(name)
            return orig_i, {
                "forms": [],
                "preference": preference,
                "dose_form_hint": name if preference != "neutral" else None,
                "route_hint": _route_hint([name], preference),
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

    ranked: list[tuple[float, int, dict]] = []
    for orig_i, sug in enumerate(suggestions):
        meta = resolved.get(orig_i) or {
            "forms": [],
            "preference": "neutral",
            "dose_form_hint": None,
            "route_hint": None,
        }
        preference: Preference = meta.get("preference") or "neutral"
        if preference not in ("boost", "demote", "neutral"):
            preference = "neutral"
        base = float(sug.get("score") or 0)
        adjusted = base + preference_score_delta(preference)
        out = dict(sug)
        out["score"] = round(adjusted, 4)
        out["form_preference"] = preference
        if meta.get("dose_form_hint"):
            out["dose_form_hint"] = meta["dose_form_hint"]
        if meta.get("route_hint"):
            out["route_hint"] = meta["route_hint"]
        ranked.append((adjusted, orig_i, out))

    ranked.sort(
        key=lambda item: (
            -item[0],
            len((item[2].get("name") or "").lower()),
            (item[2].get("name") or "").lower(),
            item[1],
        )
    )
    return [item[2] for item in ranked]
