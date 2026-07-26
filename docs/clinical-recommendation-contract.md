# Clinical Recommendation Contract (Family #13)

**Status:** Active  
**Model:** `backend/models/recommendation_contract.py`  
**Producer:** `backend/services/recommendations/producer.py`  
**CI family:** `clinical_recommendations` (Family #13)

Family #13 emits canonical `ClinicalRecommendation` objects after Clinical Intelligence
finding families 1–12 complete. Reports, API payloads, and legacy `therapeutic_alternatives`
fields consume these objects — producers do not emit report text directly.

## Pipeline position

```text
Families 1–12 (findings) → merge → infer → Family #13 (recommendations) → Policy → Reports
```

## Contract fields

| Field | Purpose |
|-------|---------|
| `id` | Stable recommendation identifier |
| `type` | Recommendation type (`alternative_consideration`, `dose_review`, …) |
| `priority` | `high` / `moderate` / `low` |
| `category` | Clinical grouping (`therapeutic_alternative`, `guideline_optimization`, …) |
| `action` | Clinician action verb (`consider_alternative`, `deescalate`, …) |
| `targetMedication` | Medication being replaced or reviewed |
| `replacementMedication` | Suggested alternative (when applicable) |
| `rationale` | Clinical justification |
| `supportingFindings[]` | Finding IDs from families 1–12 |
| `evidence[]` | Canonical `Evidence` objects |
| `provenance[]` | Producer, catalog rule, finding family |
| `confidence` | `high` / `moderate` / `low` |
| `patientFacingSummary` / `providerSummary` | Surface-specific copy (reports derive from these) |

## Legacy compatibility

`ClinicalRecommendation.to_legacy_alternative()` maps to the historical
`therapeutic_alternatives` dict shape for backward-compatible report surfaces.

Production attach paths (`attach_therapeutic_alternatives_*`) are retired. Catalog rule
evaluation lives in `backend/services/recommendations/catalog.py`; Family #13 applies
recommendations via `backend/services/recommendations/apply.py`.

## Related docs

- [openrx-completion-charter.md](./openrx-completion-charter.md) — Phase 3.2 checklist
- [clinical-intelligence-migration.md](./clinical-intelligence-migration.md) — CI family registry
