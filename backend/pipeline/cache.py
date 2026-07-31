"""
Request-scoped evidence cache shared across normalize, clinical, allergy, and combo paths.

Avoids duplicate RxNorm, DailyMed, label-section, and openFDA fetches within one pipeline run.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
from dataclasses import dataclass, field

_current: ContextVar[RequestEvidence | None] = ContextVar("openrx_request_evidence", default=None)


@dataclass
class RequestEvidence:
    rxnorm: dict[str, dict] = field(default_factory=dict)
    dailymed_search: dict[str, dict] = field(default_factory=dict)
    label_sections: dict[str, dict] = field(default_factory=dict)
    openfda: dict[str, dict] = field(default_factory=dict)
    medlineplus: dict[str, dict] = field(default_factory=dict)


def get_request_evidence() -> RequestEvidence | None:
    return _current.get()


def begin_request_evidence() -> RequestEvidence:
    evidence = RequestEvidence()
    _current.set(evidence)
    return evidence


def reset_request_evidence() -> None:
    _current.set(None)


def rxnorm_key(name: str, *, full_metadata: bool = True) -> str:
    mode = "full" if full_metadata else "lite"
    return f"{name.strip().lower()}:{mode}"


def store_rxnorm(name: str, result: dict, *, full_metadata: bool = True) -> None:
    evidence = get_request_evidence()
    if evidence is not None:
        evidence.rxnorm[rxnorm_key(name, full_metadata=full_metadata)] = result


def get_rxnorm(name: str, *, full_metadata: bool = True) -> dict | None:
    evidence = get_request_evidence()
    if evidence is None:
        return None
    return evidence.rxnorm.get(rxnorm_key(name, full_metadata=full_metadata))


def store_label_sections(key: str, sections: dict) -> None:
    evidence = get_request_evidence()
    if evidence is not None and sections:
        evidence.label_sections[key.strip().lower()] = sections


def get_label_sections(key: str) -> dict | None:
    evidence = get_request_evidence()
    if evidence is None:
        return None
    return evidence.label_sections.get(key.strip().lower())


def store_openfda(ingredient: str, sections: dict) -> None:
    evidence = get_request_evidence()
    if evidence is not None:
        evidence.openfda[ingredient.strip().lower()] = sections


def get_openfda(ingredient: str) -> dict | None:
    evidence = get_request_evidence()
    if evidence is None:
        return None
    return evidence.openfda.get(ingredient.strip().lower())


def get_openfda_label_sections(ingredient: str) -> dict:
    """Request-scoped openFDA label sections (interactions + allergy)."""
    key = ingredient.strip().lower()
    if not key:
        return {}

    cached = get_openfda(key)
    if cached is not None:
        return cached

    from backend.services.evidence.openfda import fetch_label_sections

    result = fetch_label_sections(ingredient)
    store_openfda(key, result)
    return result


def store_medlineplus(name: str, record: dict) -> None:
    evidence = get_request_evidence()
    if evidence is not None and record:
        evidence.medlineplus[name.strip().lower()] = record


def get_medlineplus(name: str) -> dict | None:
    evidence = get_request_evidence()
    if evidence is None:
        return None
    return evidence.medlineplus.get(name.strip().lower())


def get_medlineplus_drug_cached(
    drug_name: str,
    *,
    rxcui: str | None = None,
) -> dict | None:
    """Request-scoped MedlinePlus lookup — dedupes within one pipeline run."""
    key = (drug_name or "").strip().lower()
    if not key:
        return None
    cached = get_medlineplus(key)
    if cached is not None:
        return cached
    from backend.services.evidence.medlineplus import fetch_medlineplus_drug

    record = fetch_medlineplus_drug(drug_name, rxcui=rxcui)
    if record:
        store_medlineplus(key, record)
    return record


def prefetch_openfda_label_sections(ingredients: list[str]) -> None:
    """Warm openFDA label cache for all regimen ingredients in parallel."""
    unique = sorted({item.strip().lower() for item in ingredients if item.strip()})
    if not unique:
        return

    if len(unique) == 1:
        get_openfda_label_sections(unique[0])
        return

    workers = min(8, len(unique))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(get_openfda_label_sections, unique))
