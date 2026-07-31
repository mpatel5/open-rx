# Legacy inventory — interaction finding family

**Status:** Legacy producer removed — Clinical Intelligence sole producer  
**Designated producer:** `backend/services/intelligence/families/interactions.py`  
**Shared utilities:** `backend/services/clinical/interaction_detection.py`  
**Static knowledge:** `backend/services/knowledge/interaction_rules.py`, `backend/services/knowledge/interaction_catalog.py`

## Architecture (three layers)

| Layer | Responsibility | Module |
|-------|----------------|--------|
| **Knowledge** | Static catalogs, label cues, curated pair helpers (offline) | `knowledge/interaction_rules.py`, `knowledge/interaction_catalog.py` |
| **Clinical** | Ingredient normalization, pair generation, label scan, dedup | `clinical/interaction_detection.py` |
| **Intelligence** | Findings, evidence, CI metadata, report assembly | `families/interactions.py` |

## Production path (current)

```
ClinicalIntelligencePipeline.run
  → run_interaction_stage
  → evaluate_interaction_findings (families/interactions.py)
  → detect_interactions (clinical/interaction_detection.py)
  → merge (strips legacy/governed interaction duplicates)
generator.py
  → interaction_report from ci_result only
```

## Retired production path

```
generator._run_regimen_safety_checks → check_interactions  ❌ removed
backend/services/safety/interactions.py                      ❌ deleted
backend/services/safety/curated_interactions.py              ❌ moved to knowledge/
```

## Retirement checklist

- [x] `evaluate_interaction_findings` in Clinical Intelligence pipeline
- [x] Generator stops calling `check_interactions`
- [x] `regimen_analyzer.py` uses CI module
- [x] Merge strips legacy/governed interaction duplicates
- [x] Parity tests converted to CI-authoritative behavioral tests
- [x] Knowledge split: `interaction_rules.py`, `interaction_catalog.py`
- [x] Detection extracted to `clinical/interaction_detection.py`
- [x] Delete `check_interactions` and `safety/interactions.py`
- [x] Legacy producer import count = 0
- [ ] Governed knowledge migration for label interaction rules (follow-up)
