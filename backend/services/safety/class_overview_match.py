"""Match regimen medications to ingested ClinicalKey class overview entries."""

from __future__ import annotations

_JUNK_INGREDIENT_KEYWORDS = frozenset({
    "unspecified", "recover", "updrs", "irls", "cgi-i", "placebo", "baseline",
})


def _classes_text(med: dict) -> str:
    classes = med.get("drug_classes") or med.get("related_concepts") or []
    return " ".join(str(item) for item in classes).lower()


def _ingredient_blob(med: dict) -> str:
    parts: list[str] = []
    for item in med.get("related", {}).get("IN", []):
        if item:
            parts.append(str(item).lower())
    fallback = (med.get("generic_name") or med.get("raw_name") or "").lower()
    if fallback:
        parts.append(fallback)
    return " ".join(parts)


def med_matches_class_entry(med: dict, entry: dict) -> bool:
    if med.get("status") and med.get("status") != "found":
        return False

    blob = _ingredient_blob(med)
    for keyword in entry.get("class_ingredient_keywords") or []:
        token = str(keyword).lower()
        if token in _JUNK_INGREDIENT_KEYWORDS or len(token) < 4:
            continue
        if token in blob or blob in token:
            return True

    classes = _classes_text(med)
    for keyword in entry.get("class_rxclass_keywords") or []:
        if str(keyword).lower() in classes:
            return True
    return False


def matching_class_entries(med: dict, catalog_entries: list[dict]) -> list[dict]:
    return [entry for entry in catalog_entries if med_matches_class_entry(med, entry)]
