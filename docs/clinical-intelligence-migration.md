# Clinical Intelligence migration report

**Branch:** `feature/clinical-intelligence`  
**Slices completed:** 1–4 (architecture, Match/Compare workflows, Infer graph, Alternative Engine scaffold)  
**Status:** Slice 5 registry + Slice 6 ingest tooling added; legacy engines still active  
**Slice 1 rollback tag:** `clinical-intelligence-slice1-complete` → `30856aa`

## Migration dashboard

| Component | Legacy | New Pipeline | Parity | Legacy Removed |
|-----------|--------|--------------|--------|----------------|
| Pregnancy CI | ✅ | ✅ | ✅ | ❌ |
| Warfarin + NSAID | ✅ | ✅ | ✅ | ❌ |
| Allergies | ✅ | ❌ | — | ❌ |
| Duplicate Therapy | ✅ | ❌ | — | ❌ |
| Renal dosing | ✅ | ❌ | — | ❌ |
| Hepatic dosing | ✅ | ❌ | — | ❌ |
| Pregnancy dosing | ✅ | ❌ | — | ❌ |
| Pediatric dosing | ✅ | ❌ | — | ❌ |
| Lactation | ✅ | ❌ | — | ❌ |
| Deprescribing | ✅ | ❌ | — | ❌ |
| Geriatric safety | ✅ | ❌ | — | ❌ |
| Guideline optimization | ✅ | ❌ | — | ❌ |
| Therapeutic alternatives | ✅ | Scaffold | — | ❌ |
| Infer graph (`clinical_infer_v1`) | — | ✅ | Partial | — |

**Alternative Engine:** scaffold complete under `backend/services/alternatives/`; **not wired** to `generator.py`. Infer may set `triggers_alternative_engine: true` on findings; execution is intentionally deferred.

---

## Slice 1 — Architecture skeleton (complete)

Behaviorally compatible milestone — tagged `clinical-intelligence-slice1-complete`.

### What changed

- Added immutable `KnowledgeRecord` and `KnowledgeBundle` (`backend/models/knowledge_record.py`)
- Added `FindingExplanation` explainability contract (`backend/models/finding_explanation.py`)
- Added `ReasoningGraph` model for Infer stage (`backend/models/reasoning_graph.py`)
- Added consumer-agnostic `KnowledgeLayer` with `KnowledgeQuery` API
- Extracted `PolicyEngine` wrapping governed policy snapshots and `rank_findings`
- Added `ClinicalIntelligencePipeline` with stages: Normalize → Calculate → Resolve Knowledge → Match/Compare (legacy adapter) → Merge → Infer
- Wired `build_clinical_report()` through pipeline + policy without changing legacy engine execution

### Migration status (Slice 1)

| Component | Status |
|-----------|--------|
| Knowledge Layer | Operational (DailyMed label sections, RxNorm identity) |
| Clinical Intelligence Pipeline | Operational (legacy adapter underneath) |
| Policy Engine | Extracted from generator |
| ReasoningGraph | Model implemented |
| Infer | Implemented in Slice 3 (`clinical_infer_v1`) |
| Alternative Engine | Scaffold complete (Slice 4); not wired to production |
| Legacy engines | Still active via `LegacyClinicalAdapter` |

### Remaining legacy components

- `backend/services/safety/*` — interactions, allergies, contraindications, duplicate therapy
- `backend/services/optimization/*` — deprescribing, guideline optimizer, therapeutic alternatives
- `backend/services/knowledge/governed_evaluator.py` — criteria evaluation (becoming Match/Compare core)
- Curated JSON catalogs under `data/reference/`

---

## Slice 2 — Generic Match/Compare (complete)

- Pregnancy contraindication (`crit_ace_inhibitor_pregnancy`) via Match/Compare
- Warfarin + NSAID interaction (`crit_warfarin_nsaid_bleeding`) via Match/Compare
- Parity verified against legacy paths (`test_phase1e_*_parity.py`, `test_clinical_intelligence_slice2.py`)

---

## Slice 3 — Infer reasoning graph (complete)

- Governed graph: `data/knowledge_snapshots/infer_graphs/clinical_infer_v1.json`
- Patterns: CNS depressant fall risk, CKD+NSAID+ACE AKI risk, actionable-alternative signal
- Evaluator: `backend/services/intelligence/infer_graph.py`

---

## Slice 4 — Alternative Engine (scaffold complete)

Workflow implemented but **not connected** to report generation:

```
Finding → triggers_alternative_engine = true → (no execution yet)
```

Review contracts and safety-screening path before wiring into `generator.py`.

---

## Next development milestone

Migrate additional domains through the generic pipeline **one at a time** with parity validation:

1. Allergies
2. Duplicate therapy
3. Renal / hepatic dosing
4. Pregnancy / lactation dosing
5. Deprescribing / geriatric
6. Guideline optimization

---

## Test results

| Suite | Result |
|-------|--------|
| `test_clinical_intelligence_slice1.py` | 5 passed |
| `test_clinical_intelligence_slice2.py` | 3 passed |
| `test_clinical_intelligence_slice3.py` | 4 passed |
| `test_clinical_intelligence_slice4.py` | 2 passed |
| Full `tests/` | **1026 passed**, **1 failed** (pre-existing) |

### Pre-existing failure

- `tests/test_provenance_policy.py::test_source_extracted_requires_complete_provenance`

Confirmed failing on base commit `bdc906d` and on branch HEAD.
