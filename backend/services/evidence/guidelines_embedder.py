import numpy as np

_MODEL = None


def _get_model():
    global _MODEL
    if _MODEL is None:
        from sentence_transformers import SentenceTransformer

        _MODEL = SentenceTransformer("all-MiniLM-L6-v2")
    return _MODEL


def embed_text(text: str) -> np.ndarray:
    return _get_model().encode(text, convert_to_numpy=True).astype(np.float32)


def embed_chunks(chunks: list) -> list:
    model = _get_model()
    texts = [c["chunk_text"] for c in chunks]
    embeddings = model.encode(texts, batch_size=64, show_progress_bar=True, convert_to_numpy=True)
    for chunk, emb in zip(chunks, embeddings):
        chunk["embedding"] = emb.astype(np.float32)
    print(f"Embedded {len(chunks)} chunks.")
    return chunks
