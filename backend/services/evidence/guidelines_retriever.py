import numpy as np

from backend.services.evidence.guidelines_db import load_all_embeddings, chunk_count
from backend.services.evidence.guidelines_embedder import embed_text

_INDEX = None  # (ids, texts, metadatas, matrix) loaded once on first call


def _get_index():
    global _INDEX
    if _INDEX is not None:
        return _INDEX
    if chunk_count() == 0:
        print("WARNING: Guidelines index is empty. Run build_guideline_index.py first.")
        return None
    _INDEX = load_all_embeddings()
    return _INDEX


def retrieve_guidelines(query: str, top_k: int = 5) -> list:
    index = _get_index()
    if index is None:
        return []

    ids, texts, metadatas, matrix = index

    query_vec = embed_text(query)
    query_norm = query_vec / np.linalg.norm(query_vec)

    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    matrix_norm = matrix / np.where(norms == 0, 1, norms)
    scores = matrix_norm @ query_norm

    top_indices = np.argsort(scores)[::-1][:top_k]

    results = []
    for i in top_indices:
        sim = float(scores[i])
        if sim < 0.30:
            continue
        results.append({
            "source_url": metadatas[i]["source_url"],
            "document_title": metadatas[i]["document_title"],
            "category": metadatas[i]["category"],
            "text": texts[i],
            "similarity": round(sim, 3),
        })
    return results


def retrieve_for_patient(medications: list, conditions: list) -> list:
    seen: dict = {}  # source_url -> best result dict

    for med in medications:
        if med.get("status") != "found":
            continue
        generic = med.get("generic_name") or med.get("raw_name")
        if not generic:
            continue
        for condition in conditions:
            query = f"{generic} {condition} clinical guideline treatment"
            for result in retrieve_guidelines(query, top_k=3):
                url = result["source_url"]
                if url not in seen or result["similarity"] > seen[url]["similarity"]:
                    seen[url] = result

    return sorted(seen.values(), key=lambda r: r["similarity"], reverse=True)[:8]


if __name__ == "__main__":
    results = retrieve_guidelines("lisinopril heart failure ACE inhibitor")
    for r in results:
        print(r["similarity"], r["document_title"], r["text"][:120])
