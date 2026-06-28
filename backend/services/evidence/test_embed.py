import numpy as np
from backend.services.evidence.guidelines_embedder import embed_text

phrases = [
    "heart failure beta blocker",
    "lisinopril ACE inhibitor",
    "sacubitril valsartan ARNI",
    "metformin diabetes type 2",
    "aspirin antiplatelet",
]

anchor = embed_text("heart failure beta blocker")

print(f"{'Phrase':<35} {'Cosine Sim':>10}")
print("-" * 47)
for phrase in phrases:
    v = embed_text(phrase)
    sim = np.dot(anchor, v) / (np.linalg.norm(anchor) * np.linalg.norm(v))
    print(f"{phrase:<35} {sim:>10.4f}")
