# Legacy inventory — interaction finding family

**Status:** Legacy production path retired — Clinical Intelligence sole producer  
**Designated producer:** `backend/services/intelligence/families/interactions.py`

## Architecture (three layers — keep separate)

| Layer | Responsibility | Implementation (today) |
|-------|----------------|------------------------|
| **Knowledge** | DailyMed/openFDA interaction statements | `get_openfda_label_sections` via `check_interactions` |
| **Matching** | Generic ingredient-pair matcher (no drug-specific branches) | `_find_label_interactions`, ingredient normalization |
| **Clinical interpretation** | Severity, ranking, presentation | Policy Engine downstream; governed criterion IDs mapped in CI family |

Match/Compare workflow slices must **not** assign interaction severity. Severity remains Policy Engine responsibility.

## Finding categories emitted today

| Signal | Source | Notes |
|--------|--------|-------|
| Ingredient ↔ ingredient | FDA label scan | Primary path |
| Brand → generic normalization | RxNorm / raw-name tokenization | Prevents duplicate pair checks |
| Combination products | Multi-ingredient `related.IN` | e.g. TMP-SMX |
| Governed warfarin + NSAID | `crit_warfarin_nsaid_bleeding` | Criterion ID mapped when pair matches |
| All other label-detected pairs | `category: interaction` | Generic matcher — same path as warfarin+NSAID |

**Out of scope for this family:**

- Curated interaction catalog triggers (retired from production path)
- Renal/hepatic dose adjustments → dosing modules
- Duplicate therapy → duplicate therapy family (retired)

## Production path (current)

```
ClinicalIntelligencePipeline.run
  → run_interaction_stage
  → evaluate_interaction_findings
  → merge (strips legacy/governed interaction duplicates)
generator.py
  → interaction_report from ci_result only
```

## Retired production path

```
generator._run_regimen_safety_checks → check_interactions  ❌ removed
Match/Compare generic workflow → crit_warfarin_nsaid_bleeding  ❌ removed from GENERIC_WORKFLOW_CRITERION_IDS
```

## Source files

| File | Role |
|------|------|
| `backend/services/intelligence/families/interactions.py` | **Sole producer** |
| `backend/services/intelligence/stages/interactions.py` | Pipeline stage |
| `backend/services/safety/interactions.py` | Implementation detail — extract utils then delete producer |
| `backend/services/reports/generator.py` | CI report only |
| `backend/services/optimization/regimen_analyzer.py` | `evaluate_interaction_report` |

## Retirement checklist

- [x] `evaluate_interaction_findings` in Clinical Intelligence pipeline
- [x] Generator stops calling `check_interactions`
- [x] `regimen_analyzer.py` uses CI module
- [x] Merge strips legacy/governed interaction duplicates
- [x] Parity tests (ingredient, brand/generic, combo, bidirectional, severity, provenance, negatives)
- [ ] Full suite green
- [ ] Extract shared utils from `interactions.py`
- [ ] Delete `check_interactions` producer from legacy module
