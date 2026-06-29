import re

import numpy as np

from backend.services.evidence.condition_router import metadata_matches_route, resolve_active_routes
from backend.services.evidence.guidelines_db import load_all_embeddings, chunk_count
from backend.services.evidence.guidelines_embedder import embed_text
from backend.services.reports.clinical_text import truncate_excerpt

_INDEX = None

RECOMMENDATION_MARKERS = (
    "recommend",
    "should",
    "preferred",
    "initiate",
    "avoid",
    "is indicated",
    "not recommended",
)


def _get_index():
    global _INDEX
    if _INDEX is not None:
        return _INDEX
    if chunk_count() == 0:
        print("WARNING: Guidelines index is empty. Run build_guideline_index.py first.")
        return None
    _INDEX = load_all_embeddings()
    return _INDEX


def _extract_recommendation_hint(text: str) -> str | None:
    for sentence in re.split(r"(?<=[.;])\s+", text or ""):
        cleaned = sentence.strip()
        if not cleaned:
            continue
        lower = cleaned.lower()
        if any(marker in lower for marker in RECOMMENDATION_MARKERS):
            return truncate_excerpt(cleaned, max_length=220)
    return None


def _medication_names(medications: list[dict], limit: int = 4) -> list[str]:
    names: list[str] = []
    for med in medications:
        if med.get("status") != "found":
            continue
        name = med.get("generic_name") or med.get("raw_name")
        if name and name not in names:
            names.append(name)
        if len(names) >= limit:
            break
    return names


def _build_route_query(route: dict, medications: list[dict], patient: dict | None) -> str:
    parts = [route.get("query_focus") or route.get("display_name") or ""]
    parts.extend(_medication_names(medications, limit=3))
    return " ".join(part for part in parts if part).strip()


def _top_scored_indices(scores: np.ndarray, top_k: int, min_similarity: float) -> list[int]:
    if scores.size == 0:
        return []
    capped = min(top_k, scores.size)
    if scores.size <= capped:
        order = np.argsort(scores)[::-1]
    else:
        partition = np.argpartition(scores, -capped)[-capped:]
        order = partition[np.argsort(scores[partition])[::-1]]
    selected: list[int] = []
    for rank_idx in order:
        if scores[rank_idx] < min_similarity:
            break
        selected.append(int(rank_idx))
        if len(selected) >= top_k:
            break
    return selected


def _route_row_indices(route: dict, index: dict) -> list[int] | None:
    """Return pre-partitioned row indices for a route, or None to scan the full corpus."""
    filters = route.get("indexed_sources") or []
    if not filters:
        return None

    by_guideline_id = index.get("by_guideline_id") or {}
    metadatas = index["metadatas"]
    indices: set[int] = set()
    needs_scan = False

    for rule in filters:
        rule_guideline_id = (rule.get("guideline_id") or "").lower()
        if rule_guideline_id:
            indices.update(by_guideline_id.get(rule_guideline_id, []))
        url_part = (rule.get("source_url_contains") or "").lower()
        title_part = (rule.get("document_title_contains") or "").lower()
        if url_part or title_part:
            needs_scan = True

    if needs_scan:
        for row_idx, meta in enumerate(metadatas):
            if metadata_matches_route(meta, route):
                indices.add(row_idx)

    return sorted(indices)


def retrieve_guidelines(
    query: str,
    top_k: int = 5,
    *,
    metadata_filter=None,
    row_indices: list[int] | None = None,
    min_similarity: float = 0.30,
) -> list:
    index = _get_index()
    if index is None:
        return []

    ids = index["ids"]
    texts = index["texts"]
    metadatas = index["metadatas"]
    matrix = index["matrix"]

    if row_indices is not None:
        if not row_indices:
            return []
        matrix = matrix[row_indices]
        texts = [texts[i] for i in row_indices]
        metadatas = [metadatas[i] for i in row_indices]
        ids = [ids[i] for i in row_indices]
    elif metadata_filter is not None:
        eligible = [i for i, meta in enumerate(metadatas) if metadata_filter(meta)]
        if not eligible:
            return []
        matrix = matrix[eligible]
        texts = [texts[i] for i in eligible]
        metadatas = [metadatas[i] for i in eligible]
        ids = [ids[i] for i in eligible]

    query_vec = embed_text(query).astype(np.float32)
    query_norm = query_vec / np.linalg.norm(query_vec)

    matrix_f32 = matrix.astype(np.float32)
    norms = np.linalg.norm(matrix_f32, axis=1, keepdims=True)
    matrix_norm = matrix_f32 / np.where(norms == 0, 1, norms)
    scores = matrix_norm @ query_norm

    results = []
    for rank_idx in _top_scored_indices(scores, top_k, min_similarity):
        metadata = metadatas[rank_idx]
        text = texts[rank_idx]
        results.append({
            "source_url": metadata["source_url"],
            "document_title": metadata["document_title"],
            "category": metadata["category"],
            "guideline_id": metadata.get("guideline_id"),
            "text": text,
            "similarity": round(float(scores[rank_idx]), 3),
            "recommendation_hint": _extract_recommendation_hint(text),
            "excerpt_display": truncate_excerpt(text),
        })
    return results


def _format_route_result(
    route: dict,
    *,
    query: str,
    evidence: list[dict],
    status: str,
) -> dict:
    return {
        "route_id": route.get("route_id"),
        "matched_condition": route.get("matched_condition"),
        "display_name": route.get("display_name"),
        "society": route.get("society"),
        "guideline_title": route.get("guideline_title"),
        "query": query,
        "status": status,
        "evidence_count": len(evidence),
        "evidence": evidence,
    }


def retrieve_for_patient(
    medications: list,
    conditions: list,
    patient: dict | None = None,
    *,
    active_routes: list[dict] | None = None,
    top_k_per_route: int = 3,
    max_routes: int = 5,
) -> dict:
    if active_routes is None:
        active_routes = resolve_active_routes(conditions, patient)
    if not active_routes:
        return {
            "routing_mode": "condition_routed",
            "active_route_count": 0,
            "routes": [],
            "guideline_evidence": [],
        }

    index = _get_index()
    routed_results: list[dict] = []
    flat_evidence: list[dict] = []
    seen_chunk_keys: set[tuple] = set()

    for route in active_routes[:max_routes]:
        query = _build_route_query(route, medications, patient)
        row_indices = _route_row_indices(route, index) if index else None
        evidence = retrieve_guidelines(
            query,
            top_k=top_k_per_route,
            row_indices=row_indices,
        )
        status = "retrieved" if evidence else "source_not_indexed"

        for item in evidence:
            chunk_key = (
                item.get("source_url"),
                item.get("excerpt_display") or item.get("text", "")[:120],
            )
            if chunk_key in seen_chunk_keys:
                continue
            seen_chunk_keys.add(chunk_key)
            flat_evidence.append({
                **item,
                "route_id": route.get("route_id"),
                "matched_condition": route.get("matched_condition"),
                "society": route.get("society"),
                "guideline_title": route.get("guideline_title"),
            })

        routed_results.append(_format_route_result(
            route,
            query=query,
            evidence=evidence,
            status=status,
        ))

    flat_evidence.sort(key=lambda item: item.get("similarity", 0), reverse=True)

    return {
        "routing_mode": "condition_routed",
        "active_route_count": len(routed_results),
        "routes": routed_results,
        "guideline_evidence": flat_evidence[: max_routes * top_k_per_route],
    }


def retrieve_for_patient_legacy(medications: list, conditions: list) -> list:
    """Backward-compatible flat list for callers expecting the old shape."""
    return retrieve_for_patient(medications, conditions).get("guideline_evidence") or []


if __name__ == "__main__":
    results = retrieve_guidelines("lisinopril heart failure ACE inhibitor")
    for result in results:
        print(result["similarity"], result["document_title"], result["text"][:120])
