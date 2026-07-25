# Legacy inventory — contraindication finding family

**Status:** Legacy production path retired — Clinical Intelligence sole producer  
**Designated producer:** `backend/services/intelligence/families/contraindications.py`

## Finding categories emitted today

| Category | Triggers / sources | Match types |
|----------|-------------------|-------------|
| Pregnancy contraindication | `pregnancy` trigger | `curated_rule`, `label_contraindication` |
| Renal contraindication | `severe_renal_impairment` (eGFR < 30) | `curated_rule`, `label_contraindication` |
| Anuria | `anuria` condition | `curated_rule`, `label_contraindication` |
| Hepatic contraindication | `hepatic_impairment` | `label_contraindication` |
| Hyperkalemia | `hyperkalemia` lab/condition | `label_contraindication` |
| FDA label contraindications | Active patient triggers × DailyMed CI/boxed | `label_contraindication` |
| Curated critical rules | `critical_contraindication_rules.json` | `curated_rule` |

**Out of scope for this family (separate modules):**

- Lactation → `lactation.py` (next reproductive-safety migration)
- Pregnancy dosing adjustments → `pregnancy_dosing.py`
- Renal dose adjustments → dosing / `label_engine.py`
- Hepatic dose adjustments → dosing
- Guideline-derived contraindications → not enabled in `contraindications.py`
- Allergy conflicts → allergy family (retired)

## Production path (current)

```
ClinicalIntelligencePipeline.run
  → run_contraindication_stage
  → evaluate_contraindication_findings
  → merge (strips legacy/governed contraindication duplicates)
generator.py
  → contraindication_report from ci_result only
```

## Retired production path

```
generator._run_regimen_safety_checks → check_contraindications  ❌ removed
LegacyClinicalAdapter → adapt via medication_safety_report contraindications  ❌ excluded
```

## Source files

| File | Role |
|------|------|
| `backend/services/intelligence/families/contraindications.py` | **Sole producer** |
| `backend/services/intelligence/stages/contraindications.py` | Pipeline stage |
| `backend/services/safety/contraindications.py` | Implementation detail — extract utils then delete producer |
| `data/reference/contraindications/critical_contraindication_rules.json` | Curated rules catalog |
| `backend/services/reports/generator.py` | CI report only |
| `backend/services/optimization/regimen_analyzer.py` | `evaluate_contraindication_report` |

## Retirement checklist

- [x] `evaluate_contraindication_findings` in Clinical Intelligence pipeline
- [x] Generator stops calling `check_contraindications`
- [x] Legacy adapter excludes contraindications from medication_safety_report path
- [x] `regimen_analyzer.py` uses CI module
- [x] Parity tests per trigger category
- [ ] Full suite green
- [ ] Extract shared utils from `contraindications.py`
- [ ] Delete `check_contraindications` producer from legacy module
