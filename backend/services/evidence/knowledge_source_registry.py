"""Build and resolve the Knowledge Source Registry from ingestion artifacts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from backend.models.knowledge_source import KnowledgeSource
from backend.services.evidence.guideline_registry import (
    GUIDELINE_REGISTRY,
    infer_source_id,
)
from backend.services.evidence.publication_url import (
    extract_official_publication_from_pdf,
    extract_publication_details_from_pdf,
    resolve_pdf_path,
)
from backend.services.evidence.publication_url import _normalize_doi as normalize_publication_doi

_REPO_ROOT = Path(__file__).resolve().parents[3]
EVIDENCE_ROOT = _REPO_ROOT / "data" / "evidence"
SNAPSHOT_ROOT = _REPO_ROOT / "data" / "knowledge_snapshots" / "snapshots"
REGISTRY_PATH = _REPO_ROOT / "data" / "knowledge_sources" / "registry.json"
META_FILENAMES = ("meta.json", "metadata.json")

# Verified publication URLs from official publisher/guideline organization pages.
# These take precedence over PDF text-layer extraction when PDFs contain footers,
# mirrors, or unrelated links.
VERIFIED_PUBLICATION_URLS: dict[str, str] = {
    "ags_beers_2023": "https://agsjournals.onlinelibrary.wiley.com/doi/abs/10.1111/jgs.18372",
    "fever_critically_ill_patients_2023": "https://www.idsociety.org/practice-guideline/new-fever-in-critically-ill-patients/",
    "migraine_prevention_pediatric_2019": "https://www.neurology.org/doi/10.1212/WNL.0000000000008105",
    "nephrology_kdigo_blood_pressure_in_ckd_2021": "https://www.sciencedirect.com/science/article/pii/S0085253820312709",
    "nephrology_kdigo_ckd_2024": "https://www.sciencedirect.com/science/article/pii/S0085253823007664",
    "stopp_start": "https://doi.org/10.1007/s41999-023-00777-y",
    "thyroid_eye_disease_2022": "https://journals.sagepub.com/doi/10.1089/thy.2022.0251",
}


def _load_json(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _retrieval_date(meta: dict[str, Any]) -> str:
    acquisition = meta.get("acquisition") or {}
    for key in ("acquired_at", "acquiredAt", "retrieved_at", "retrievedAt", "downloaded_at"):
        value = acquisition.get(key) or meta.get(key)
        if value:
            return str(value)
    return ""


def _local_pdf(package_path: Path, meta: dict[str, Any]) -> str | None:
    files = meta.get("files") or {}
    for name in (files.get("source"), "source.pdf"):
        if name and (package_path / str(name)).exists():
            candidate = package_path / str(name)
            if candidate.suffix.lower() == ".pdf":
                return str(candidate.relative_to(_REPO_ROOT))
    for key in ("local_source", "original_raw_path"):
        value = meta.get(key)
        if value and str(value).lower().endswith(".pdf"):
            return str(value)
    return None


def _meta_file(package_path: Path) -> str | None:
    for name in META_FILENAMES:
        candidate = package_path / name
        if candidate.exists():
            return str(candidate.relative_to(_REPO_ROOT))
    return None


def _source_id_from_meta(meta: dict[str, Any], package_path: Path) -> str:
    for key in ("guideline_id", "catalog_id", "document_slug"):
        value = meta.get(key)
        if value:
            return str(value)
    org = str(meta.get("organization_id") or "")
    slug = package_path.name
    if org:
        return f"{org}_{slug}"
    return slug


def knowledge_source_from_package(
    package_path: Path | str,
    *,
    meta: dict[str, Any] | None = None,
    source_id: str | None = None,
    local_pdf: str | None = None,
) -> KnowledgeSource:
    """Build one registry entry from an evidence package without scanning the full tree."""
    package = Path(package_path)
    if not package.is_absolute():
        package = _REPO_ROOT / package
    if meta is None:
        meta = {}
        for name in META_FILENAMES:
            candidate = package / name
            if candidate.exists():
                meta = _load_json(candidate) or {}
                break
    resolved_id = source_id or _source_id_from_meta(meta, package)
    manifest_index = _manifest_index()
    rel_package = str(package.relative_to(_REPO_ROOT))
    manifest = manifest_index.get(rel_package) or {}
    resolved_local_pdf = local_pdf or _local_pdf(package, meta) or manifest.get("destination_path")
    inferred = infer_source_id(
        title=str(meta.get("title") or ""),
        organization=str(meta.get("organization") or ""),
    )
    source = KnowledgeSource(
        sourceId=resolved_id,
        organization=str(meta.get("organization") or ""),
        guideline=str(meta.get("title") or meta.get("guideline_series") or package.name),
        version=str(meta.get("version") or meta.get("publication_year") or meta.get("effective_year") or ""),
        publicationDate=str(meta.get("published_date") or meta.get("downloaded_at") or ""),
        publisher=str(meta.get("organization_id") or meta.get("organization") or ""),
        navigationUrl=_navigation_for_source_id(
            inferred or resolved_id,
            title=meta.get("title", ""),
            organization=meta.get("organization", ""),
        ),
        localPdf=str(resolved_local_pdf) if resolved_local_pdf else None,
        contentHash=str(meta.get("document_hash") or meta.get("sha256") or meta.get("extracted_text_hash") or "") or None,
        ingestionMetaFile=_meta_file(package),
        retrievedAt=_retrieval_date(meta) or None,
        status="governed",
    )
    _resolve_original_source_url(source)
    return source


def upsert_knowledge_source_entry(
    registry: dict[str, KnowledgeSource],
    source_id: str,
    package_path: Path | str,
    *,
    local_pdf: str | None = None,
) -> KnowledgeSource:
    """Update a single source in an in-memory registry after ingest."""
    updated = knowledge_source_from_package(
        package_path,
        source_id=source_id,
        local_pdf=local_pdf,
    )
    registry[source_id] = updated
    _apply_canonical_corrections(registry)
    return updated


def _navigation_for_source_id(source_id: str, *, title: str = "", organization: str = "") -> str | None:
    entry = GUIDELINE_REGISTRY.get(source_id)
    if entry:
        return entry.get("navigationUrl")
    inferred = infer_source_id(title=title, organization=organization)
    if inferred and inferred in GUIDELINE_REGISTRY:
        return GUIDELINE_REGISTRY[inferred].get("navigationUrl")
    return None


def _manifest_index() -> dict[str, dict[str, Any]]:
    index: dict[str, dict[str, Any]] = {}
    for name in ("manual_guideline_import_manifest.json", "guidelines_raw_migration_manifest.json"):
        payload = _load_json(_REPO_ROOT / "data" / "mappings" / name) or {}
        for entry in payload.get("entries") or []:
            package = str(entry.get("evidence_package_path") or "").strip()
            if package and package not in index:
                entry = dict(entry)
                entry["_manifest_file"] = f"data/mappings/{name}"
                index[package] = entry
    return index


def _resolve_original_source_url(source: KnowledgeSource) -> str | None:
    """Resolve official publication URL: verified publisher URL, then PDF extraction."""
    verified = VERIFIED_PUBLICATION_URLS.get(source.sourceId)
    if verified:
        source.originalSourceUrl = verified
        source.doi = normalize_publication_doi(verified) or source.doi or ""
        source.sourceUrlMethod = "verified_publication"
        return verified

    pdf_path = resolve_pdf_path(source.localPdf, _REPO_ROOT)
    details = extract_publication_details_from_pdf(pdf_path)
    original_url = details.get("originalSourceUrl")
    if original_url:
        source.originalSourceUrl = original_url
        source.doi = details.get("doi") or source.doi or ""
        source.sourceUrlMethod = "pdf_extraction"
        source.pdfExtractionPage = details.get("pdfExtractionPage")
        source.extractionContext = details.get("extractionContext")
        return original_url

    ingestion_url = _ingestion_url_from_meta(source.ingestionMetaFile)
    if ingestion_url:
        source.sourceUrlMethod = "ingestion_metadata"
    else:
        source.sourceUrlMethod = "missing"
    source.originalSourceUrl = None
    return None


def _ingestion_url_from_meta(meta_file: str | None) -> str:
    if not meta_file:
        return ""
    path = _REPO_ROOT / meta_file
    if not path.exists():
        return ""
    meta = _load_json(path) or {}
    acquisition = meta.get("acquisition") or {}
    for key in ("source_url", "sourceUrl"):
        value = acquisition.get(key) or meta.get(key)
        if value and str(value).lower() not in {"null", "none"}:
            return str(value)
    return ""


def _apply_canonical_corrections(sources: dict[str, KnowledgeSource]) -> list[str]:
    """Apply metadata, navigation, and verified publication URL corrections."""
    notes: list[str] = []

    beers = sources.get("ags_beers_2023")
    if beers:
        beers.organization = beers.organization or "American Geriatrics Society"
        if not beers.guideline or beers.guideline == "beers_criteria_2023":
            beers.guideline = "AGS Beers Criteria"
        beers.version = beers.version or "2023"
        beers.localPdf = beers.localPdf or "Guidelines/medication_safety/ags/beers_criteria_2023/source.pdf"
        beers.ingestionMetaFile = beers.ingestionMetaFile or "data/evidence/medication_safety/ags/beers_criteria_2023/meta.json"
        beers.status = "governed"
        beers.navigationUrl = beers.navigationUrl or GUIDELINE_REGISTRY["ags_beers_2023"]["navigationUrl"]

    stopp = sources.get("stopp_start")
    if stopp:
        stopp.localPdf = stopp.localPdf or "Guidelines/medication_safety/eugs/stopp_start_criteria_v3_2023/source.pdf"
        stopp.ingestionMetaFile = stopp.ingestionMetaFile or "data/mappings/manual_guideline_import_manifest.json"
        stopp.navigationUrl = stopp.navigationUrl or GUIDELINE_REGISTRY["stopp_start"]["navigationUrl"]

    ada = sources.get("ada_soc")
    if ada:
        ada.navigationUrl = ada.navigationUrl or GUIDELINE_REGISTRY["ada_soc"]["navigationUrl"]
        ada.originalSourceUrl = None

    ada_kdigo = sources.get("ada_kdigo")
    if ada_kdigo:
        ada_kdigo.navigationUrl = ada_kdigo.navigationUrl or GUIDELINE_REGISTRY["ada_kdigo"]["navigationUrl"]
        ada_kdigo.originalSourceUrl = None

    af = sources.get("acc_aha_af_2023")
    if af:
        af.localPdf = af.localPdf or "Guidelines/cardiology/acc_aha/af_2023_acc_aha_accp_hrs/source.pdf"
        af.navigationUrl = af.navigationUrl or GUIDELINE_REGISTRY["acc_guidelines"]["navigationUrl"]

    for source_id, verified_url in VERIFIED_PUBLICATION_URLS.items():
        source = sources.get(source_id)
        if not source:
            continue
        source.originalSourceUrl = verified_url
        source.doi = normalize_publication_doi(verified_url) or source.doi or ""
        source.sourceUrlMethod = "verified_publication"
        notes.append(f"{source_id}: verified publisher originalSourceUrl")

    for source in sources.values():
        if source.sourceId in VERIFIED_PUBLICATION_URLS:
            continue
        if source.status in {"governed", "manifest_only"} and source.localPdf:
            if _resolve_original_source_url(source):
                notes.append(f"{source.sourceId}: originalSourceUrl from PDF publication link")

    if af and not af.originalSourceUrl:
        notes.append("acc_aha_af_2023: no official publication URL found on PDF")

    return notes


def build_knowledge_source_registry() -> dict[str, KnowledgeSource]:
    sources: dict[str, KnowledgeSource] = {}
    manifest_index = _manifest_index()

    for meta_name in META_FILENAMES:
        for meta_path in sorted(EVIDENCE_ROOT.glob(f"**/{meta_name}")):
            package_path = meta_path.parent
            rel_package = str(package_path.relative_to(_REPO_ROOT))
            meta = _load_json(meta_path) or {}
            source_id = _source_id_from_meta(meta, package_path)
            if source_id in sources:
                continue

            manifest = manifest_index.get(rel_package) or {}
            local_pdf = _local_pdf(package_path, meta) or manifest.get("destination_path")

            inferred = infer_source_id(
                title=str(meta.get("title") or ""),
                organization=str(meta.get("organization") or ""),
            )

            source = KnowledgeSource(
                sourceId=source_id,
                organization=str(meta.get("organization") or ""),
                guideline=str(meta.get("title") or meta.get("guideline_series") or package_path.name),
                version=str(meta.get("version") or meta.get("publication_year") or meta.get("effective_year") or ""),
                publicationDate=str(meta.get("published_date") or meta.get("downloaded_at") or ""),
                publisher=str(meta.get("organization_id") or meta.get("organization") or ""),
                navigationUrl=_navigation_for_source_id(inferred or source_id, title=meta.get("title", ""), organization=meta.get("organization", "")),
                localPdf=str(local_pdf) if local_pdf else None,
                contentHash=str(meta.get("document_hash") or meta.get("sha256") or meta.get("extracted_text_hash") or "") or None,
                ingestionMetaFile=_meta_file(package_path),
                retrievedAt=_retrieval_date(meta) or None,
                status="governed",
            )
            _resolve_original_source_url(source)
            sources[source_id] = source

    for package_path_str, entry in manifest_index.items():
        if any(s.localPdf and package_path_str in str(s.localPdf) for s in sources.values()):
            continue
        if package_path_str in {str(Path(p).relative_to(_REPO_ROOT)) for p in EVIDENCE_ROOT.glob("**/meta.json")}:
            continue
        title = str(entry.get("title") or Path(package_path_str).name)
        source_id = infer_source_id(title=title) or Path(package_path_str).name
        if source_id in sources:
            source_id = package_path_str.replace("/", "_").replace("data_evidence_", "")

        source = KnowledgeSource(
            sourceId=source_id,
            organization="",
            guideline=title,
            version="",
            localPdf=str(entry.get("destination_path") or ""),
            ingestionMetaFile=str(entry.get("_manifest_file") or ""),
            retrievedAt=str(entry.get("migration_timestamp") or "") or None,
            status="manifest_only",
        )
        _resolve_original_source_url(source)
        sources[source_id] = source

    for source_id, entry in GUIDELINE_REGISTRY.items():
        if source_id in sources:
            existing = sources[source_id]
            if not existing.navigationUrl:
                existing.navigationUrl = entry.get("navigationUrl")
            continue
        sources[source_id] = KnowledgeSource(
            sourceId=source_id,
            organization=entry.get("organization", ""),
            guideline=entry.get("title", ""),
            version=entry.get("version", ""),
            navigationUrl=entry.get("navigationUrl"),
            status="registry_navigation",
        )

    for evidence_path in SNAPSHOT_ROOT.glob("*/evidence/*.json"):
        raw = _load_json(evidence_path) or {}
        snapshot_id = evidence_path.parts[-3]
        source_id = raw.get("sourceId") or raw.get("source_id")
        if not source_id:
            source_id = infer_source_id(
                title=str(raw.get("sourceTitle") or ""),
                organization=str(raw.get("organization") or ""),
            )
        if not source_id:
            continue

        if source_id not in sources:
            sources[source_id] = KnowledgeSource(
                sourceId=source_id,
                organization=str(raw.get("organization") or ""),
                guideline=str(raw.get("sourceTitle") or source_id),
                version=str(raw.get("documentVersion") or raw.get("version") or ""),
                retrievedAt=str(raw.get("retrievedAt") or "") or None,
                status="legacy",
            )

        if snapshot_id not in sources[source_id].snapshotIds:
            sources[source_id].snapshotIds.append(snapshot_id)

    _apply_canonical_corrections(sources)
    return sources


def save_registry(sources: dict[str, KnowledgeSource] | None = None) -> Path:
    sources = sources or build_knowledge_source_registry()
    REGISTRY_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "registryVersion": "1",
        "sourceCount": len(sources),
        "sources": {source_id: source.to_dict() for source_id, source in sorted(sources.items())},
    }
    REGISTRY_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return REGISTRY_PATH


_registry_cache: dict[str, KnowledgeSource] | None = None


def load_registry(*, refresh: bool = False) -> dict[str, KnowledgeSource]:
    global _registry_cache
    if _registry_cache is not None and not refresh:
        return _registry_cache

    if REGISTRY_PATH.exists() and not refresh:
        payload = _load_json(REGISTRY_PATH) or {}
        _registry_cache = {
            source_id: KnowledgeSource(**{**entry, "sourceId": source_id})
            for source_id, entry in (payload.get("sources") or {}).items()
        }
        return _registry_cache

    _registry_cache = build_knowledge_source_registry()
    return _registry_cache


def resolve_knowledge_source(source_id: str | None) -> KnowledgeSource | None:
    if not source_id:
        return None
    registry = load_registry()
    return registry.get(source_id)


def knowledge_source_as_provenance(source: KnowledgeSource | None) -> dict[str, Any]:
    if not source:
        return {}
    return source.to_dict()


SOURCE_ID_ALIASES: dict[str, str] = {
    "acc_guidelines": "acc_aha_af_2023",
}


def normalize_evidence_source_id(source_id: str | None, *, title: str = "", organization: str = "") -> str | None:
    resolved = source_id or infer_source_id(title=title, organization=organization)
    if not resolved:
        return None
    context = f"{title} {organization}".lower()
    if resolved == "acc_guidelines" and "atrial fibrillation" in context:
        return "acc_aha_af_2023"
    return SOURCE_ID_ALIASES.get(resolved, resolved)
