# Legacy inventory — allergy finding family

**Status:** Legacy producer removed — Clinical Intelligence sole producer  
**Designated producer:** `backend/services/intelligence/families/allergies.py`  
**Shared utilities:** `backend/services/clinical/allergy_detection.py`

## Finding types emitted today

| Finding | Category | Engine | Match types |
|---------|----------|--------|-------------|
| Allergy conflict | `allergy` | `clinical_intelligence` | `dailymed_label`, `ingredient`, `ingredient_rxcui`, `medlineplus_allergy` |
| Allergy caution | `allergy` (caution flag) | `clinical_intelligence` | `allergy_caution` |

## Production path (current)

```
ClinicalIntelligencePipeline.run
  → run_allergy_stage (stages/allergies.py)
  → evaluate_allergy_findings (families/allergies.py)
  → detect_allergy_conflicts (clinical/allergy_detection.py)
  → merge_findings (strips legacy allergy duplicates)
  → PolicyEngine
generator.py
  → allergy_report from ci_result.allergy_report (not legacy safety checks)
```

## Retired production path

```
generator._run_regimen_safety_checks → check_allergy_conflicts  ❌ removed
backend/services/safety/allergies.py                              ❌ deleted
```

## Source files

| File | Role |
|------|------|
| `backend/services/intelligence/families/allergies.py` | **Sole producer** — enriches detection with CI metadata |
| `backend/services/clinical/allergy_detection.py` | Neutral detection utilities (normalization, profiles, label/MP scan) |
| `backend/services/intelligence/stages/allergies.py` | Pipeline stage |
| `backend/services/reports/generator.py` | Uses CI `allergy_report` only |
| `backend/services/findings/adapters.py` | `adapt_allergy_report` (adapter for findings shape) |
| `backend/services/adaptive/engine.py` | Uses `evaluate_allergy_findings` |
| `backend/services/optimization/regimen_analyzer.py` | Uses `evaluate_allergy_report` |

## Knowledge sources (not curated rule catalogs)

- DailyMed label sections (CI, warnings, boxed, hypersensitivity)
- MedlinePlus patient drug pages
- RxNorm ingredient identity (normalization only)
- No curated cross-reactivity JSON at runtime

## Tests

| File | Coverage |
|------|----------|
| `tests/test_allergy_ci_parity.py` | CI behavior, merge dedupe, generator retirement, zero legacy imports |
| `tests/test_allergy_conflicts.py` | Detection logic (neutral module) |
| `tests/test_allergy_intake.py` | Profile building |
| `tests/test_allergy_parsing.py` | Plausibility |

## Retirement checklist

- [x] `evaluate_allergy_findings` in Clinical Intelligence pipeline
- [x] Generator stops calling `check_allergy_conflicts`
- [x] Legacy adapter excludes allergy from `medication_safety_report` path
- [x] `adaptive/engine.py` and `regimen_analyzer.py` use CI module
- [x] Parity tests converted to CI-authoritative behavioral tests
- [x] Full suite green
- [x] Shared utils extracted to `clinical/allergy_detection.py`
- [x] Delete `check_allergy_conflicts` and `safety/allergies.py`
- [x] Legacy producer import count = 0
- [ ] Extract class patterns to Knowledge Layer (governed knowledge follow-up)
