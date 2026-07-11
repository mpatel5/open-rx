"""Structured evidence objects for frontend consumption."""

from __future__ import annotations

from datetime import datetime

from backend.services.reports.evidence_metadata import evidence_hierarchy_label
from backend.services.reports.evidence_provenance import enrich_evidence_for_display

_SOURCE_TYPE_LABELS = {
    "label": "Drug Label",
    "guideline": "Clinical Guideline",
    "monitoring_standard": "Monitoring standard",
    "retrieved": "Literature",
    "monograph": "Drug Monograph",
    "database": "Clinical Database",
}

# Named public / society sources that may honestly carry a "Clinical Guideline"
# type label. Bare "guideline" without one of these is too vague for diligence.
_NAMED_GUIDELINE_MARKERS = (
    "fda", "cdc", "uspstf", "nih", "dailymed", "openfda",
    "acc", "aha", "ada", "kdigo", "ags", "beers", "nccn", "who",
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


# Authoritative home for each evidence source, used when the row itself has no
# document-specific URL, so every citation stays verifiable. Internal engine
# assessments (e.g. "OpenRx Clinical Assessment") deliberately have no link.
_SOURCE_FALLBACK_URLS: list[tuple[str, str]] = [
    ("dailymed", "https://dailymed.nlm.nih.gov/dailymed/"),
    ("openfda", "https://open.fda.gov/"),
    ("fda", "https://dailymed.nlm.nih.gov/dailymed/"),
    ("acc/aha", "https://www.acc.org/Guidelines"),
    ("ada/kdigo", "https://diabetesjournals.org/care"),
    ("kdigo", "https://kdigo.org/guidelines/"),
    ("ada", "https://diabetesjournals.org/care"),
    ("beers", "https://agsjournals.onlinelibrary.wiley.com/doi/10.1111/jgs.18372"),
    ("lexicomp", "https://online.lexi.com/"),
    ("clinicalkey", "https://www.clinicalkey.com/"),
    ("lactmed", "https://www.ncbi.nlm.nih.gov/books/NBK501922/"),
    ("mothertobaby", "https://mothertobaby.org/fact-sheets/"),
    ("uspstf", "https://www.uspreventiveservicestaskforce.org/uspstf/recommendation-topics"),
    ("cha", "https://www.mdcalc.com/calc/801/cha2ds2-vasc-score-atrial-fibrillation-stroke-risk"),
]


def _fallback_url(source: str) -> str | None:
    lower = (source or "").lower()
    for key, url in _SOURCE_FALLBACK_URLS:
        if key in lower:
            return url
    return None


def _source_type_label(source: str, source_type: str) -> str:
    """Prefer concrete provenance labels; avoid bare 'Clinical Guideline'."""
    if source_type in _SOURCE_TYPE_LABELS and source_type != "guideline":
        return _SOURCE_TYPE_LABELS[source_type]
    if source_type == "guideline":
        lower = (source or "").lower()
        if any(marker in lower for marker in _NAMED_GUIDELINE_MARKERS):
            return "Clinical Guideline"
        # Unnamed / internal monitoring-style rows must not claim guideline status.
        if "monitoring" in lower:
            return "Monitoring standard"
        return "Clinical reference"
    return source_type.replace("_", " ").title()


def build_evidence_object(item: dict) -> dict:
    """Normalize a raw evidence row into a frontend-ready evidence object."""
    enriched = enrich_evidence_for_display([item])[0] if item else {}
    source = enriched.get("source") or "Clinical reference"
    source_type = enriched.get("source_type") or enriched.get("type") or "guideline"
    return {
        "source": source,
        "type": _source_type_label(source, source_type),
        "quality": _quality_stars(enriched),
        "year": _evidence_year(enriched),
        "url": enriched.get("reference_url") or enriched.get("url") or _fallback_url(source),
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
