# Clinical Intelligence migration report

**Branch:** `feature/clinical-intelligence`  
**Slice completed:** 1–4 (architecture, Match/Compare workflows, Infer graph, Alternative Engine scaffold)  
**Status:** Slice 5 registry + Slice 6 ingest tooling added; legacy engines still active

## Slice 1 — Architecture skeleton (complete)

### What changed

- Added immutable `KnowledgeRecord` and `KnowledgeBundle` (`backend/models/knowledge_record.py`)
- Added `FindingExplanation` explainability contract (`backend/models/finding_explanation.py`)
- Added `ReasoningGraph` model for Infer stage (`backend/models/reasoning_graph.py`)
- Added consumer-agnostic `KnowledgeLayer` with `KnowledgeQuery` API
- Extracted `PolicyEngine` wrapping governed policy snapshots and `rank_findings`
- Added `ClinicalIntelligencePipeline` with stages: Normalize → Calculate → Resolve Knowledge → Match/Compare (legacy adapter) → Merge → Infer (pass-through)
- Wired `build_clinical_report()` through pipeline + policy without changing legacy engine execution

### Why

Establishes the frozen architecture: Knowledge → Clinical Intelligence → Policy → Findings, while strangling legacy engines incrementally.

### Migration status

| Component | Status |
|-----------|--------|
| Knowledge Layer | Operational (DailyMed label sections, RxNorm identity) |
| Clinical Intelligence Pipeline | Operational (legacy adapter underneath) |
| Policy Engine | Extracted from generator |
| ReasoningGraph / Infer | Model + pass-through stage only |
| Alternative Engine | Not started |
| Legacy engines | Still active via `LegacyClinicalAdapter` |

### Remaining legacy components

- `backend/services/safety/*` — interactions, allergies, contraindications, duplicate therapy
- `backend/services/optimization/*` — deprescribing, guideline optimizer, therapeutic alternatives
- `backend/services/knowledge/governed_evaluator.py` — criteria evaluation (to become Match/Compare core)
- Curated JSON catalogs under `data/reference/`

### Next steps (Slice 2+)

1. ~~Route pregnancy contraindication and warfarin+NSAID through generic Match/Compare~~ **Done (Slice 2)**
2. Implement Infer reasoning graph with governed patterns
3. Scaffold Alternative Engine (Finding-triggered)
4. Strangle legacy engines per parity gates
5. Batch ingest guideline PDFs to staging knowledge records

## Test results (Slice 1)

- `tests/test_clinical_intelligence_slice1.py`: 5 passed
- Full suite: 1016 passed, 2 failed (pre-existing, unrelated to this slice)
  - `tests/test_medication_question.py::test_cozaar_missed_dose_uses_label_not_gap`
  - `tests/test_provenance_policy.py::test_source_extracted_requires_complete_provenance`
