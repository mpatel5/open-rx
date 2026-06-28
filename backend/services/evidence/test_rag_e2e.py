import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent.parent))

from backend.services.optimization.guidelines import check_guideline_adherence

# Sample medications already normalized (mimic what rxnorm.py returns)
meds = [
    {"raw_name": "lisinopril 10mg", "generic_name": "lisinopril",
     "status": "found", "related": {"IN": ["lisinopril"]}},
    {"raw_name": "metoprolol 25mg", "generic_name": "metoprolol",
     "status": "found", "related": {"IN": ["metoprolol"]}},
    {"raw_name": "metformin 500mg", "generic_name": "metformin",
     "status": "found", "related": {"IN": ["metformin"]}},
]
patient = {"conditions": ["Heart Failure", "Type 2 Diabetes"], "age": 65}

result = check_guideline_adherence(meds, patient)
evidence = result.get("guideline_evidence", [])
print(f"Retrieved {len(evidence)} guideline chunks.")
for e in evidence[:3]:
    print(f"  [{e['similarity']}] {e['document_title']}: {e['text'][:100]}")

assert len(evidence) > 0, "Expected at least one guideline chunk"
assert any(e["similarity"] >= 0.4 for e in evidence), "Expected at least one high-sim result"
print("PASS")
