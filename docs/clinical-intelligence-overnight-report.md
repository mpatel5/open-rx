# Clinical Intelligence Overnight Migration Report

**Date:** 2026-07-25  
**Branch:** `feature/clinical-intelligence`  
**Pushed:** No (local commits only)  
**Slice 1 rollback tag:** `clinical-intelligence-slice1-complete` → `30856aa`

## Summary

Implemented Slices 1–4 of the frozen Clinical Intelligence architecture with backward-compatible wiring through `build_clinical_report()`. Slice 5 registry and Slice 6 staging ingest tooling added. All new CI tests pass. Full suite: **1026 passed**, **1 failed** (pre-existing).

The **Alternative Engine is scaffolded only** — it is not wired into `generator.py` or production report output. Findings may set `triggers_alternative_engine: true` via the Infer graph; no alternative execution runs yet.

## Architecture delivered

```
Knowledge Layer → Clinical Intelligence → Policy Engine → Findings → Alternative Engine (scaffold)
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
| Alternative Engine scaffold | ✅ (not wired to production) |
| Legacy strangler registry | ✅ (Slice 5 start) |
| Batch staging ingest script | ✅ (Slice 6 tooling) |

## Commits

Sixteen commits from `21939d5` through `2b880e3` on `feature/clinical-intelligence` (base: `bdc906d`). Run `git log --oneline bdc906d..HEAD` for the full list.

| Theme | Commits |
|-------|---------|
| Models | `21939d5` |
| Knowledge Layer | `4133a6b` |
| Policy Engine | `db3fb84` |
| Clinical Intelligence pipeline | `688cbb3` |
| Generator wire | `517980d` |
| Slice 1 tests + docs | `1194d25`, `30856aa` |
| Slice 2 Match/Compare | `e305f17`, `932edb3` |
| Slice 3 Infer graph | `701b801`, `cfbc3ef` |
| Slice 4 Alternative Engine scaffold | `449ff85`, `1d5ed13` |
| Slice 5 strangler registry | `e720247` |
| Slice 6 batch ingest script | `046acdf` |
| Overnight report | `2b880e3` |

## Test results

| Suite | Result |
|-------|--------|
| `test_clinical_intelligence_slice1.py` | 5 passed |
| `test_clinical_intelligence_slice2.py` | 3 passed |
| `test_clinical_intelligence_slice3.py` | 4 passed |
| `test_clinical_intelligence_slice4.py` | 2 passed |
| Full `tests/` | **1026 passed**, **1 failed** (pre-existing) |

### Pre-existing failure (not introduced by this work)

- `tests/test_provenance_policy.py::test_source_extracted_requires_complete_provenance`

Verified on base commit `bdc906d` and on `feature/clinical-intelligence` HEAD.

## Alternative Engine status

```
Finding → triggers_alternative_engine = true → (no execution yet)
```

The engine exists under `backend/services/alternatives/` and is covered by Slice 4 unit tests only. Do **not** wire into `generator.py` until contracts and safety-screening paths are reviewed.

## Remaining legacy components

- `backend/services/safety/interactions.py`
- `backend/services/safety/contraindications.py`
- `backend/services/safety/allergies.py`
- `backend/services/optimization/deprescribing.py`
- `backend/services/optimization/guideline_optimizer.py`
- `backend/services/optimization/therapeutic_alternatives.py`
- Curated JSON catalogs under `data/reference/`

## Recommended next steps

1. Review implementation; push `feature/clinical-intelligence` for PR review
2. Migrate additional domains (allergies, duplicate therapy, renal/hepatic, etc.) one at a time with parity validation
3. After contract review, wire Alternative Engine from `generator.py`
4. Expand `GENERIC_WORKFLOW_CRITERION_IDS` as parity tests land
5. Move infer graph patterns into governed policy snapshots
6. Fix `test_source_extracted_requires_complete_provenance` before merge
7. Run `scripts/batch_ingest_guidelines_staging.py` in a controlled staging environment

## Blockers

None for Slices 1–4 scope. Full legacy deletion blocked until per-domain parity is green per constitution.
