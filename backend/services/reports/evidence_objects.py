"""Structured evidence objects for frontend consumption."""

from __future__ import annotations

from datetime import datetime

from backend.services.evidence.guideline_urls import lookup_guideline_url
from backend.services.reports.evidence_metadata import evidence_hierarchy_label
from backend.services.reports.evidence_provenance import enrich_evidence_for_display
from backend.services.reports.shippable_sources import (
    apply_shippable_source_guard,
    guideline_type_label,
)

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
    # Licensed aggregators — never surface as shippable citation labels.
    ("clinicalkey", None),
    ("lexicomp", None),
    ("uptodate", None),
    ("micromedex", None),
    ("pharmacist-curated", None),
    ("pharmacist curated", None),
    ("ada standards", "ADA"),
    ("ada/kdigo", "ADA/KDIGO"),
    ("ada", "ADA"),
    ("kdigo", "KDIGO"),
    ("acc/aha", "ACC/AHA"),
    ("beers", "AGS Beers"),
    ("ags beers", "AGS Beers"),
    ("uspstf", "USPSTF"),
    ("cdc", "CDC"),
    ("lactmed", "LactMed"),
    ("mothertobaby", "MotherToBaby"),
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


# Authoritative home for each *shippable* evidence source. Paywalled aggregator
# URLs are intentionally omitted — the shippable-source guard strips those names.
_SOURCE_FALLBACK_URLS: list[tuple[str, str]] = [
    ("dailymed", "https://dailymed.nlm.nih.gov/dailymed/"),
    ("openfda", "https://open.fda.gov/"),
    ("fda", "https://dailymed.nlm.nih.gov/dailymed/"),
    ("uspstf", "https://www.uspreventiveservicestaskforce.org/uspstf/recommendation-topics"),
    ("cdc", "https://www.cdc.gov/"),
    ("acc/aha", "https://www.acc.org/guidelines"),
    ("ada/kdigo", "https://diabetesjournals.org/care/issue/49/Supplement_1"),
    ("kdigo", "https://kdigo.org/guidelines/"),
    ("ada", "https://diabetesjournals.org/care/issue/49/Supplement_1"),
    ("beers", "https://geriatricscareonline.org/toc/american-geriatrics-society-updated-beers-criteria/CL001"),
    ("lactmed", "https://www.ncbi.nlm.nih.gov/books/NBK501922/"),
    ("mothertobaby", "https://mothertobaby.org/fact-sheets/"),
    ("pubmed", "https://pubmed.ncbi.nlm.nih.gov/"),
    ("cha", "https://www.mdcalc.com/calc/801/cha2ds2-vasc-score-atrial-fibrillation-stroke-risk"),
]


def _fallback_url(source: str) -> str | None:
    lower = (source or "").lower()
    guideline_url = lookup_guideline_url(label=source)
    if guideline_url:
        return guideline_url
    for key, url in _SOURCE_FALLBACK_URLS:
        if key in lower:
            return url
    return None


def build_evidence_object(item: dict) -> dict | None:
    """Normalize a raw evidence row into a frontend-ready evidence object.

    Applies the shippable-source guard so licensed aggregator names never ship
    as the visible citation.
    """
    enriched = enrich_evidence_for_display([item])[0] if item else {}
    guarded = apply_shippable_source_guard(enriched)
    if not guarded:
        return None
    source = guarded.get("source") or "Clinical reference"
    source_type = guarded.get("source_type") or guarded.get("type") or "guideline"
    type_label = guarded.get("type") or guideline_type_label(source, str(source_type))
    return {
        "source": source,
        "type": type_label,
        "quality": _quality_stars(guarded),
        "year": _evidence_year(guarded),
        "url": guarded.get("reference_url") or guarded.get("url") or _fallback_url(source),
        "excerpt": (
            guarded.get("clinician_summary")
            or guarded.get("evidence_excerpt")
            or guarded.get("citation")
            or guarded.get("summary")
        ),
        "section": guarded.get("section"),
        "recommendation_ref": guarded.get("recommendation_ref"),
        "evidence_grade": guarded.get("evidence_grade"),
        "shippable": True,
    }


def build_evidence_objects(items: list[dict] | None) -> list[dict]:
    objects: list[dict] = []
    for item in items or []:
        if not item:
            continue
        obj = build_evidence_object(item)
        if obj:
            objects.append(obj)
    return objects
