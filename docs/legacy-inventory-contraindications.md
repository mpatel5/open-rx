# Legacy inventory — contraindication finding family

**Status:** Legacy producer removed — Clinical Intelligence sole producer  
**Designated producer:** `backend/services/intelligence/families/contraindications.py`  
**Shared utilities:** `backend/services/clinical/contraindication_detection.py`  
**Static knowledge:** `backend/services/knowledge/contraindication_rules.py`, `backend/services/knowledge/contraindication_catalog.py`

## Architecture (three layers)

| Layer | Responsibility | Module |
|-------|----------------|--------|
| **Knowledge** | Curated rules, triggers, label cues | `knowledge/contraindication_rules.py`, `knowledge/contraindication_catalog.py` |
| **Clinical** | Patient-state matching, label scan, rule applicability, dedup | `clinical/contraindication_detection.py` |
| **Intelligence** | Findings, evidence, CI metadata, ownership filtering | `families/contraindications.py` |

## Ownership boundaries

| Finding type | Owner |
|--------------|-------|
| Medication prohibited (pregnancy, anuria, severe renal, etc.) | Contraindications |
| Dose adjustment / monitoring | Renal / hepatic / pregnancy dosing |
| Breastfeeding management | Lactation guidance |
| Allergy conflict / cross-reactivity | Allergies only |

## Retirement checklist

- [x] `evaluate_contraindication_findings` in Clinical Intelligence pipeline
- [x] Generator stops calling `check_contraindications`
- [x] Knowledge split: `contraindication_rules.py`, `contraindication_catalog.py`
- [x] Detection extracted to `clinical/contraindication_detection.py`
- [x] Delete `check_contraindications` and `safety/contraindications.py`
- [x] Allergy hypersensitivity path removed from detection (no `label_hypersensitivity` twins)
- [x] Legacy producer import count = 0
- [x] Structural allergy-boundary test in CI parity suite
