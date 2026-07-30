"""Retrieve pregnancy/breastfeeding evidence from the guideline RAG index.

Patient-facing Source links for reproductive safety should come from indexed
RAG chunks (MotherToBaby / DailyMed), not curated rule catalogs.
"""

from __future__ import annotations

from typing import Callable


def _url_title_filter(*needles: str) -> Callable[[dict], bool]:
    lowered = tuple(n.lower() for n in needles if n)

    def _matches(meta: dict) -> bool:
        blob = f"{meta.get('source_url') or ''} {meta.get('document_title') or ''}".lower()
        return any(needle in blob for needle in lowered)

    return _matches


def _prefer_drug_hit(hits: list[dict], drug_name: str) -> dict | None:
    if not hits:
        return None
    key = (drug_name or "").strip().lower()
    if not key:
        return hits[0]
    for hit in hits:
        blob = f"{hit.get('source_url') or ''} {hit.get('document_title') or ''} {hit.get('text') or ''}".lower()
        if key in blob:
            return hit
    return hits[0]


def retrieve_reproductive_evidence(
    drug_name: str,
    *,
    topic: str,
    top_k: int = 5,
    min_similarity: float = 0.28,
) -> dict | None:
    """
    Return the best RAG hit for a drug + reproductive topic.

    topic: \"pregnancy\" | \"breastfeeding\"
    """
    name = (drug_name or "").strip()
    if not name:
        return None

    if topic == "breastfeeding":
        query = f"{name} breastfeeding lactation milk infant exposure"
        metadata_filter = _url_title_filter("mothertobaby.org", "MotherToBaby", "dailymed.nlm.nih.gov")
    else:
        query = f"{name} pregnancy birth defects miscarriage prenatal exposure"
        metadata_filter = _url_title_filter("mothertobaby.org", "MotherToBaby", "dailymed.nlm.nih.gov")

    try:
        from backend.services.evidence.guidelines_retriever import retrieve_guidelines
    except Exception:
        return None

    try:
        hits = retrieve_guidelines(
            query,
            top_k=top_k,
            metadata_filter=metadata_filter,
            min_similarity=min_similarity,
        )
    except Exception:
        return None

    hit = _prefer_drug_hit(hits or [], name)
    if not hit:
        return None

    text = hit.get("text") or ""
    excerpt = (
        hit.get("recommendation_hint")
        or hit.get("excerpt_display")
        or text[:500]
    )
    source_url = hit.get("source_url") or ""
    title = hit.get("document_title") or ""
    if "mothertobaby" in f"{source_url} {title}".lower():
        source_label = "MotherToBaby"
    elif "dailymed" in f"{source_url} {title}".lower():
        source_label = "FDA DailyMed"
    else:
        source_label = title or "Guideline evidence"

    return {
        "source": source_label,
        "reference_url": source_url,
        "document_title": title,
        "excerpt": excerpt,
        "text": text,
        "similarity": hit.get("similarity"),
        "guideline_id": hit.get("guideline_id"),
        "match_type": "guideline_rag",
    }
