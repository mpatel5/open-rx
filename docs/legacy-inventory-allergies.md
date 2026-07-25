# Legacy inventory — allergy finding family

**Status:** Legacy production path retired — Clinical Intelligence sole producer  
**Designated producer:** `backend/services/intelligence/families/allergies.py`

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
  → merge_findings (strips legacy allergy duplicates)
  → PolicyEngine
generator.py
  → allergy_report from ci_result.allergy_report (not legacy safety checks)
```

## Retired production path

```
generator._run_regimen_safety_checks → check_allergy_conflicts  ❌ removed
LegacyClinicalAdapter → adapt_allergy_report via medication_safety_report  ❌ excluded
```

## Source files

| File | Role |
|------|------|
| `backend/services/intelligence/families/allergies.py` | **Sole producer** — wraps matching, enriches provenance |
| `backend/services/intelligence/stages/allergies.py` | Pipeline stage |
| `backend/services/safety/allergies.py` | Implementation detail (`check_allergy_conflicts`) — delete after utils extracted |
| `backend/services/reports/generator.py` | Uses CI `allergy_report` only |
| `backend/services/findings/adapters.py` | `adapt_allergy_report` (adapter for findings shape) |
| `backend/services/adaptive/engine.py` | Uses `evaluate_allergy_findings` |
| `backend/services/optimization/regimen_analyzer.py` | Uses `evaluate_allergy_report` |

## Knowledge sources (not curated rule catalogs)

- DailyMed label sections (CI, warnings, boxed, hypersensitivity)
- MedlinePlus patient drug pages
- RxNorm ingredient identity (normalization only)
- No curated cross-reactivity JSON at runtime

## Shared utilities (remain until all consumers migrate)

`_normalize`, `_get_ingredients`, `_get_label_sections_for_med`, `_build_allergy_profile` — imported by 15+ modules. **Do not delete `allergies.py` until utilities are extracted.**

## Tests

| File | Coverage |
|------|----------|
| `tests/test_allergy_ci_parity.py` | CI vs legacy parity, merge dedupe, generator retirement |
| `tests/test_allergy_conflicts.py` | Matching logic (implementation detail) |
| `tests/test_allergy_intake.py` | Profile building |
| `tests/test_allergy_parsing.py` | Plausibility |

## Retirement checklist

- [x] `evaluate_allergy_findings` in Clinical Intelligence pipeline
- [x] Generator stops calling `check_allergy_conflicts`
- [x] Legacy adapter excludes allergy from `medication_safety_report` path
- [x] `adaptive/engine.py` and `regimen_analyzer.py` use CI module
- [x] Parity tests: legacy report vs CI findings
- [ ] Full suite green
- [ ] Extract shared utils from `allergies.py`
- [ ] Delete `check_allergy_conflicts` from `allergies.py`
