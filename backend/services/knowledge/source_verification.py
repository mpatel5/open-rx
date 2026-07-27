"""Knowledge source URL verification — governance workflow for originalSourceUrl."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from backend.models.knowledge_source import KnowledgeSource
from backend.services.evidence.knowledge_source_registry import (
    VERIFIED_PUBLICATION_URLS,
    load_registry,
    save_registry,
)
from backend.services.evidence.publication_url import (
    classify_invalid_source_url,
    extract_publication_details_from_pdf,
    resolve_pdf_path,
)

_REPO_ROOT = Path(__file__).resolve().parents[3]
VERIFICATION_PATH = _REPO_ROOT / "data" / "knowledge_sources" / "verification.json"
SNAPSHOT_ROOT = _REPO_ROOT / "data" / "knowledge_snapshots" / "snapshots"

VerificationAction = Literal[
    "verify",
    "replace_and_verify",
    "needs_review",
    "invalid",
]

STATUS_SORT_ORDER = {
    "invalid": 0,
    "needs_review": 1,
    "missing": 2,
    "verified": 3,
}

URL_METHOD_LABELS = {
    "verified_publication": "Verified publisher",
    "pdf_extraction": "PDF extraction",
    "ingestion_metadata": "Ingestion metadata",
    "manual_entry": "Manual entry",
    "missing": "Missing",
}


def _now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _load_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _save_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def load_verification_store() -> dict[str, Any]:
    payload = _load_json(VERIFICATION_PATH)
    return payload if isinstance(payload.get("sources"), dict) else {"sources": {}}


def save_verification_store(store: dict[str, Any]) -> None:
    _save_json(VERIFICATION_PATH, store)


def _overlay_for(source_id: str, store: dict[str, Any] | None = None) -> dict[str, Any]:
    store = store or load_verification_store()
    return dict((store.get("sources") or {}).get(source_id) or {})


def effective_url_method(source: KnowledgeSource, overlay: dict[str, Any] | None = None) -> str:
    overlay = overlay or {}
    if overlay.get("sourceUrlMethod"):
        return str(overlay["sourceUrlMethod"])
    if source.sourceUrlMethod:
        return str(source.sourceUrlMethod)
    if source.sourceId in VERIFIED_PUBLICATION_URLS:
        return "verified_publication"
    if source.originalSourceUrl:
        return "pdf_extraction"
    return "missing"


def compute_verification_status(
    source: KnowledgeSource,
    overlay: dict[str, Any] | None = None,
) -> str:
    overlay = overlay or {}
    manual = overlay.get("manualStatus")
    if manual in {"invalid", "needs_review"}:
        return manual

    if not source.originalSourceUrl:
        return "missing"

    if classify_invalid_source_url(source.originalSourceUrl):
        return "invalid"

    if overlay.get("sourceUrlVerified") is True:
        return "verified"

    method = effective_url_method(source, overlay)
    if method == "pdf_extraction":
        return "needs_review"
    return "needs_review"


def _evidence_count(source_id: str) -> int:
    return len(_evidence_items(source_id))


def _evidence_items(source_id: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for evidence_path in sorted(SNAPSHOT_ROOT.glob("*/evidence/*.json")):
        snapshot_id = evidence_path.parent.parent.name
        try:
            raw = json.loads(evidence_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if str(raw.get("sourceId") or raw.get("source_id") or "") != source_id:
            continue
        items.append({
            "snapshotId": snapshot_id,
            "evidenceId": evidence_path.stem,
            "criterionId": raw.get("criterionId") or raw.get("criterion_id"),
            "sourceTitle": raw.get("sourceTitle") or raw.get("source_title") or "",
            "relativePath": str(evidence_path.relative_to(_REPO_ROOT)),
        })
    return items


def resolve_source_pdf_path(source_id: str) -> Path:
    registry = load_registry()
    source = registry.get(source_id)
    if not source:
        raise FileNotFoundError(f"knowledge_source_not_found:{source_id}")
    if not source.localPdf:
        raise FileNotFoundError(f"knowledge_source_pdf_missing:{source_id}")
    pdf_path = resolve_pdf_path(source.localPdf, _REPO_ROOT)
    if not pdf_path or not pdf_path.is_file():
        raise FileNotFoundError(f"knowledge_source_pdf_missing:{source_id}")
    resolved = pdf_path.resolve()
    repo_root = _REPO_ROOT.resolve()
    if repo_root not in resolved.parents and resolved != repo_root:
        raise FileNotFoundError(f"knowledge_source_pdf_invalid:{source_id}")
    return resolved


def _serialize_source_row(
    source: KnowledgeSource,
    overlay: dict[str, Any],
) -> dict[str, Any]:
    status = compute_verification_status(source, overlay)
    method = effective_url_method(source, overlay)
    return {
        "sourceId": source.sourceId,
        "source": source.guideline or source.sourceId,
        "organization": source.organization,
        "version": source.version,
        "originalSourceUrl": source.originalSourceUrl,
        "doi": source.doi,
        "urlMethod": method,
        "urlMethodLabel": URL_METHOD_LABELS.get(method, method.replace("_", " ").title()),
        "verificationStatus": status,
        "sourceUrlVerified": bool(overlay.get("sourceUrlVerified")),
        "lastVerified": overlay.get("sourceUrlVerifiedAt"),
        "sourceUrlVerifiedBy": overlay.get("sourceUrlVerifiedBy"),
        "navigationUrl": source.navigationUrl,
        "localPdf": source.localPdf,
        "snapshotIds": source.snapshotIds,
        "evidenceCount": _evidence_count(source.sourceId),
        "invalidReason": classify_invalid_source_url(source.originalSourceUrl),
        "governanceStatus": source.status,
    }


def list_knowledge_sources_for_dashboard() -> dict[str, Any]:
    registry = load_registry(refresh=True)
    store = load_verification_store()
    rows = [
        _serialize_source_row(source, _overlay_for(source_id, store))
        for source_id, source in registry.items()
    ]
    rows.sort(
        key=lambda row: (
            STATUS_SORT_ORDER.get(row["verificationStatus"], 99),
            row["source"].lower(),
            row["sourceId"],
        )
    )
    summary = {
        "total": len(rows),
        "verified": sum(1 for row in rows if row["verificationStatus"] == "verified"),
        "needs_review": sum(1 for row in rows if row["verificationStatus"] == "needs_review"),
        "invalid": sum(1 for row in rows if row["verificationStatus"] == "invalid"),
        "missing": sum(1 for row in rows if row["verificationStatus"] == "missing"),
    }
    return {"summary": summary, "sources": rows}


def get_knowledge_source_detail(source_id: str) -> dict[str, Any]:
    registry = load_registry()
    source = registry.get(source_id)
    if not source:
        raise FileNotFoundError(f"knowledge_source_not_found:{source_id}")

    store = load_verification_store()
    overlay = _overlay_for(source_id, store)
    pdf_path = resolve_pdf_path(source.localPdf, _REPO_ROOT)
    pdf_details = extract_publication_details_from_pdf(pdf_path)

    row = _serialize_source_row(source, overlay)
    row.update({
        "documentTitle": source.guideline,
        "publisher": source.publisher,
        "publicationDate": source.publicationDate,
        "ingestionMetaFile": source.ingestionMetaFile,
        "retrievedAt": source.retrievedAt,
        "pdfExtractionPage": source.pdfExtractionPage or pdf_details.get("pdfExtractionPage"),
        "extractionContext": source.extractionContext or pdf_details.get("extractionContext"),
        "pdfExtractionCandidateUrl": pdf_details.get("originalSourceUrl"),
        "urlHistory": overlay.get("urlHistory") or [],
        "evidenceItems": _evidence_items(source_id),
        "canReview": True,
    })
    return row


def _update_registry_url(source_id: str, new_url: str | None) -> None:
    registry = load_registry(refresh=True)
    source = registry.get(source_id)
    if not source:
        raise FileNotFoundError(f"knowledge_source_not_found:{source_id}")
    source.originalSourceUrl = new_url
    if new_url:
        from backend.services.evidence.publication_url import _normalize_doi

        source.doi = _normalize_doi(new_url) or source.doi
    save_registry(registry)


def apply_verification_action(
    source_id: str,
    *,
    action: VerificationAction,
    reviewer_identity: str,
    new_original_source_url: str | None = None,
    reason: str | None = None,
    source_url_method: str | None = None,
) -> dict[str, Any]:
    registry = load_registry(refresh=True)
    if source_id not in registry:
        raise FileNotFoundError(f"knowledge_source_not_found:{source_id}")

    store = load_verification_store()
    sources = store.setdefault("sources", {})
    overlay = dict(sources.get(source_id) or {})
    source = registry[source_id]
    now = _now_iso()

    if action == "verify":
        overlay["sourceUrlVerified"] = True
        overlay["sourceUrlMethod"] = source_url_method or effective_url_method(source, overlay)
        overlay["sourceUrlVerifiedAt"] = now
        overlay["sourceUrlVerifiedBy"] = reviewer_identity
        overlay.pop("manualStatus", None)

    elif action == "replace_and_verify":
        if not new_original_source_url:
            raise ValueError("new_original_source_url_required")
        previous = source.originalSourceUrl
        history = list(overlay.get("urlHistory") or [])
        history.append({
            "previousOriginalSourceUrl": previous,
            "newOriginalSourceUrl": new_original_source_url,
            "changedAt": now,
            "changedBy": reviewer_identity,
            "reason": reason or "",
        })
        overlay["urlHistory"] = history
        _update_registry_url(source_id, new_original_source_url)
        source = registry[source_id]
        overlay["sourceUrlVerified"] = True
        overlay["sourceUrlMethod"] = source_url_method or "manual_entry"
        overlay["sourceUrlVerifiedAt"] = now
        overlay["sourceUrlVerifiedBy"] = reviewer_identity
        overlay.pop("manualStatus", None)

    elif action == "needs_review":
        overlay["sourceUrlVerified"] = False
        overlay["manualStatus"] = "needs_review"
        overlay.pop("sourceUrlVerifiedAt", None)
        overlay.pop("sourceUrlVerifiedBy", None)

    elif action == "invalid":
        overlay["sourceUrlVerified"] = False
        overlay["manualStatus"] = "invalid"
        overlay.pop("sourceUrlVerifiedAt", None)
        overlay.pop("sourceUrlVerifiedBy", None)

    else:
        raise ValueError(f"unsupported_action:{action}")

    sources[source_id] = overlay
    save_verification_store(store)
    return get_knowledge_source_detail(source_id)
