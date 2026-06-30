"""Structured evidence objects for frontend consumption."""

from __future__ import annotations

from datetime import datetime

from backend.services.reports.evidence_metadata import evidence_hierarchy_label
from backend.services.reports.evidence_provenance import enrich_evidence_for_display

_SOURCE_TYPE_LABELS = {
    "label": "Drug Label",
    "guideline": "Clinical Guideline",
    "retrieved": "Literature",
    "monograph": "Drug Monograph",
    "database": "Clinical Database",
}

_STARS_BY_TIER = {
    "FDA labeling": "★★★★★",
    "Society guideline": "★★★★★",
    "Drug monograph": "★★★★☆",
    "Clinical review": "★★★☆☆",
    "Observational": "★★★☆☆",
}


def _evidence_year(item: dict) -> int | None:
    for key in ("year", "freshness_date", "updated", "publication_date"):
        value = item.get(key)
        if value is None:
            continue
        text = str(value)
        if len(text) >= 4 and text[:4].isdigit():
            return int(text[:4])
    return datetime.now().year


def _quality_stars(item: dict) -> str:
    if item.get("evidence_strength"):
        return str(item["evidence_strength"])
    if item.get("confidence") == "high":
        return "★★★★★"
    if item.get("confidence") == "moderate":
        return "★★★★☆"
    hierarchy = evidence_hierarchy_label(
        item.get("evidence_tier"),
        source_type=item.get("source_type") or item.get("source_type_label"),
    )
    tier_name = hierarchy.get("tier") or ""
    return _STARS_BY_TIER.get(tier_name, hierarchy.get("stars") or "★★★☆☆")


_CANONICAL_EVIDENCE_KEYS: list[tuple[str, str | None]] = [
    ("fda dailymed", "FDA DailyMed"),
    ("dailymed spl", "FDA DailyMed"),
    ("dailymed", "FDA DailyMed"),
    ("fda labeling", "FDA DailyMed"),
    ("openfda", "FDA DailyMed"),
    ("fda", "FDA DailyMed"),
    ("clinicalkey", "ClinicalKey"),
    ("lexicomp", "Lexicomp"),
    ("ada standards", "ADA"),
    ("ada/kdigo", "ADA/KDIGO"),
    ("ada", "ADA"),
    ("kdigo", "KDIGO"),
    ("acc/aha", "ACC/AHA"),
    ("beers", "AGS Beers"),
    ("ags beers", "AGS Beers"),
    ("critical contraindication catalog", None),
    ("derived clinical logic", None),
    ("clinical reference validation", None),
    ("dailymed_spl", "FDA DailyMed"),
    ("society guideline", None),
    ("clinical monitoring standard", "Clinical monitoring"),
    ("sulfonamide allergy", None),
    ("class overview", None),
    ("guideline / clinical review", "Guideline review"),
]


def dedupe_evidence_source_names(sources: list[str] | None) -> list[str]:
    """Collapse noisy duplicate evidence labels to a short canonical list."""
    canonical: list[str] = []
    seen: set[str] = set()
    for raw in sources or []:
        text = (raw or "").strip()
        if not text:
            continue
        lower = text.lower()
        label: str | None = None
        skip = False
        for key, mapped in _CANONICAL_EVIDENCE_KEYS:
            if key in lower:
                if mapped is None:
                    skip = True
                else:
                    label = mapped
                break
        if skip:
            continue
        if label is None:
            label = text.split("(")[0].split("—")[0].strip()
            if len(label) > 36:
                label = label[:36].rstrip()
        if label and label not in seen:
            seen.add(label)
            canonical.append(label)
    return canonical


def build_evidence_object(item: dict) -> dict:
    """Normalize a raw evidence row into a frontend-ready evidence object."""
    enriched = enrich_evidence_for_display([item])[0] if item else {}
    source = enriched.get("source") or "Clinical reference"
    source_type = enriched.get("source_type") or enriched.get("type") or "guideline"
    return {
        "source": source,
        "type": _SOURCE_TYPE_LABELS.get(source_type, source_type.replace("_", " ").title()),
        "quality": _quality_stars(enriched),
        "year": _evidence_year(enriched),
        "url": enriched.get("reference_url") or enriched.get("url"),
        "excerpt": (
            enriched.get("clinician_summary")
            or enriched.get("evidence_excerpt")
            or enriched.get("citation")
            or enriched.get("summary")
        ),
        "section": enriched.get("section"),
        "recommendation_ref": enriched.get("recommendation_ref"),
        "evidence_grade": enriched.get("evidence_grade"),
    }


def build_evidence_objects(items: list[dict] | None) -> list[dict]:
    return [build_evidence_object(item) for item in (items or []) if item]
