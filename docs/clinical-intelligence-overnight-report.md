# Clinical Intelligence Overnight Migration Report

**Date:** 2026-07-25  
**Branch:** `feature/clinical-intelligence`  
**Pushed:** No (local commits only)

## Summary

Implemented Slices 1–4 of the frozen Clinical Intelligence architecture with backward-compatible wiring through `build_clinical_report()`. Slice 5 registry and Slice 6 staging ingest tooling added. All new tests pass; full suite: **1025 passed**, 2 pre-existing unrelated failures.

## Architecture delivered

```
Knowledge Layer → Clinical Intelligence → Policy Engine → Findings → Alternative Engine
```

| Component | Status |
|-----------|--------|
| Immutable `KnowledgeRecord` / `KnowledgeBundle` | ✅ |
| Consumer-agnostic `KnowledgeLayer` | ✅ |
| `ClinicalIntelligencePipeline` | ✅ |
| `PolicyEngine` | ✅ |
| `ReasoningGraph` + `FindingExplanation` | ✅ |
| Generic Match/Compare (pregnancy CI, warfarin+NSAID) | ✅ |
| Infer reasoning graph (`clinical_infer_v1`) | ✅ |
| Alternative Engine scaffold | ✅ |
| Legacy strangler registry | ✅ (Slice 5 start) |
| Batch staging ingest script | ✅ (Slice 6 tooling) |

## Commits

Run `git log --oneline feature/clinical-intelligence` for hashes. Expected commit themes:

- models (KnowledgeRecord, FindingExplanation, ReasoningGraph)
- Knowledge Layer
- Policy Engine
- Clinical Intelligence pipeline + generator wire
- Slice 1 tests + docs
- Slice 2 Match/Compare workflows
- Slice 3 Infer graph
- Slice 4 Alternative Engine
- Slice 5 strangler registry
- Slice 6 batch ingest script

## Test results

| Suite | Result |
|-------|--------|
| `test_clinical_intelligence_slice1.py` | 5 passed |
| `test_clinical_intelligence_slice2.py` | 3 passed |
| `test_clinical_intelligence_slice3.py` | 4 passed |
| `test_clinical_intelligence_slice4.py` | 2 passed |
| Full `tests/` | 1025 passed, 2 failed (pre-existing) |

### Pre-existing failures (not introduced by this work)

1. `tests/test_medication_question.py::test_cozaar_missed_dose_uses_label_not_gap`
2. `tests/test_provenance_policy.py::test_source_extracted_requires_complete_provenance`

## Remaining legacy components

- `backend/services/safety/interactions.py`
- `backend/services/safety/contraindications.py`
- `backend/services/safety/allergies.py`
- `backend/services/optimization/deprescribing.py`
- `backend/services/optimization/guideline_optimizer.py`
- `backend/services/optimization/therapeutic_alternatives.py`
- Curated JSON catalogs under `data/reference/`

## Recommended next steps

1. Activate Alternative Engine from `generator.py` when `infer_actionable_alternative` or contraindication findings fire
2. Expand `GENERIC_WORKFLOW_CRITERION_IDS` with additional governed criteria as parity tests land
3. Move infer graph patterns into governed policy snapshots
4. Run `scripts/batch_ingest_guidelines_staging.py` against `Guidelines/**/source.pdf` in a controlled environment
5. Fix pre-existing test failures before merge
6. Enable governed snapshot in staging and expand parallel parity coverage

## Blockers

None for Slice 1–4 scope. Full legacy deletion blocked until per-domain parity is green per constitution.

## Uncommitted changes

Unrelated workspace files (frontend, rxnorm, active.json) remain outside this branch work — not staged.
