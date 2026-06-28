import numpy as np
from sentence_transformers import SentenceTransformer

model = SentenceTransformer("all-MiniLM-L6-v2")
print("Embedding model loaded.")


def embed_text(text: str) -> np.ndarray:
    return model.encode(text, convert_to_numpy=True).astype(np.float32)


def embed_chunks(chunks: list) -> list:
    texts = [c["chunk_text"] for c in chunks]
    embeddings = model.encode(texts, batch_size=64, show_progress_bar=True, convert_to_numpy=True)
    for chunk, emb in zip(chunks, embeddings):
        chunk["embedding"] = emb.astype(np.float32)
    print(f"Embedded {len(chunks)} chunks.")
    return chunks
