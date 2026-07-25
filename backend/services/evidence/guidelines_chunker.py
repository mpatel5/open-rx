from typing import List


def chunk_text(text: str, chunk_size: int = 500, chunk_overlap: int = 50) -> List[str]:
    # Normalize: split on double-newlines, then rejoin on spaces
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    words = " ".join(paragraphs).split()

    chunks = []
    start = 0
    while start < len(words):
        end = start
        length = 0
        while end < len(words) and length < chunk_size:
            length += len(words[end]) + 1  # +1 for space
            end += 1

        chunk = " ".join(words[start:end])
        if len(chunk) >= 100:
            chunks.append(chunk)

        if end >= len(words):
            break
        next_start = end - chunk_overlap
        if next_start <= start:
            next_start = start + 1
        start = next_start

    return chunks


def chunk_document(raw_result: dict) -> List[dict]:
    if not raw_result.get("raw_text") or "error" in raw_result:
        return []

    chunks = chunk_text(raw_result["raw_text"])
    return [
        {
            "source_url": raw_result["url"],
            "document_title": raw_result["title"],
            "category": raw_result["category"],
            "guideline_id": raw_result.get("guideline_id"),
            "chunk_text": chunk,
            "chunk_index": i,
        }
        for i, chunk in enumerate(chunks)
    ]


def chunk_all(raw_results: list) -> list:
    all_chunks = []
    doc_count = 0
    for result in raw_results:
        chunks = chunk_document(result)
        if chunks:
            doc_count += 1
            all_chunks.extend(chunks)

    print(f"Chunked {doc_count} documents → {len(all_chunks)} total chunks")
    return all_chunks
