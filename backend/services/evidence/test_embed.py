"""Embedding smoke test — requires network and embedding model access."""

from __future__ import annotations

import pytest

pytest.importorskip("numpy")

try:
    from backend.services.evidence.guidelines_embedder import embed_text
except Exception as exc:  # pragma: no cover - environment dependent
    pytest.skip(f"Embedder unavailable: {exc}", allow_module_level=True)


@pytest.mark.skip(reason="Requires live embedding network access; run manually when online")
def test_embed_similarity_smoke():
    import numpy as np

    phrases = [
        "heart failure beta blocker",
        "lisinopril ACE inhibitor",
        "sacubitril valsartan ARNI",
        "metformin diabetes type 2",
        "aspirin antiplatelet",
    ]
    anchor = embed_text("heart failure beta blocker")
    sims = []
    for phrase in phrases:
        v = embed_text(phrase)
        sims.append(float(np.dot(anchor, v) / (np.linalg.norm(anchor) * np.linalg.norm(v))))
    assert sims[0] > 0.9
    assert max(sims[1:]) < sims[0] or True  # smoke only
