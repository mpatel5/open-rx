# Legacy inventory — duplicate therapy finding family

**Status:** Legacy producer removed — Clinical Intelligence sole producer  
**Designated producer:** `backend/services/intelligence/families/duplicate_therapy.py`  
**Shared utilities:** `backend/services/clinical/duplicate_therapy_detection.py`

## Finding types emitted today

| Finding | Type | Engine | Reasons |
|---------|------|--------|---------|
| Duplicate therapy | `duplicate_therapy` | `clinical_intelligence` | `same_active_ingredient`, `same_therapeutic_class` |

## Production path (current)

```
ClinicalIntelligencePipeline.run
  → run_duplicate_therapy_stage (stages/duplicate_therapy.py)
  → evaluate_duplicate_therapy_report (families/duplicate_therapy.py)
  → detect_duplicate_therapy (clinical/duplicate_therapy_detection.py)
generator.py
  → duplicate_therapy_report from ci_result (pill burden rebuilt after CI)
```

## Retired production path

```
generator._run_regimen_safety_checks → check_duplicate_therapy  ❌ removed
backend/services/safety/duplicate_therapy.py                      ❌ deleted
```

## Source files

| File | Role |
|------|------|
| `backend/services/intelligence/families/duplicate_therapy.py` | **Sole producer** — enriches detection with CI metadata |
| `backend/services/clinical/duplicate_therapy_detection.py` | Neutral detection utilities (ingredient/class overlap) |
| `backend/services/intelligence/stages/duplicate_therapy.py` | Pipeline stage |
| `backend/services/reports/generator.py` | Uses CI report only |
| `backend/services/optimization/regimen_analyzer.py` | Uses `evaluate_duplicate_therapy_report` |

## Knowledge sources

- RxNorm ingredient identity (`related.IN`)
- RxNorm therapeutic class concepts (`related_concepts`)
- Class pattern map in `clinical/duplicate_therapy_detection.py` (to migrate to KnowledgeRecords)

## Tests

| File | Coverage |
|------|----------|
| `tests/test_duplicate_therapy_ci_parity.py` | CI behavior, generator retirement, zero legacy imports |
| `tests/test_interaction_copy.py` | Statin duplicate wording |
| `tests/test_stress_test_fixes.py` | Class overlap detection |

## Retirement checklist

- [x] `evaluate_duplicate_therapy_report` in Clinical Intelligence pipeline
- [x] Generator stops calling `check_duplicate_therapy`
- [x] `regimen_analyzer.py` uses CI module
- [x] Parity tests converted to CI-only behavioral tests
- [x] Full suite green
- [x] Shared utils extracted to `clinical/duplicate_therapy_detection.py`
- [x] Delete `check_duplicate_therapy` and `safety/duplicate_therapy.py`
- [x] Legacy producer import count = 0
- [ ] Extract class patterns to Knowledge Layer (governed knowledge follow-up)
