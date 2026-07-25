# Recommendation Governance (Phase 3.4)

**Status:** Active  
**Contract:** `backend/models/recommendation_contract.py`  
**Governance:** `backend/services/recommendations/governance.py`

Family #13 recommendations expose structured governance fields for reuse across surfaces.

## Governance fields

| Field | Purpose |
|-------|---------|
| `confidence` | Evidence strength for the recommendation |
| `priority` | Clinical urgency (`high` / `moderate` / `low`) |
| `type` / `category` / `action` | Structured classification |
| `supportingFindings` | Finding IDs from families 1–12 |
| `evidence` / `provenance` | Traceability |
| `estimatedBenefit` / `estimatedRisk` | Clinical trade-off summary |
| `costImpact` | Optional financial context |
| `patientFacingSummary` / `providerSummary` | Surface-specific copy |

## Surfaces

`build_governed_recommendations_report()` serializes each recommendation for:

- **provider** — clinician summary + rationale
- **patient** — plain-language `patientFacingSummary`
- **api** — canonical contract payload + governance metadata
- **fhir** — lightweight `ClinicalRecommendation` resource shape

The clinical report payload includes `clinical_recommendations_report.governed` with all four surface bundles. The patient report consumes governed patient summaries.

## Related docs

- [clinical-recommendation-contract.md](./clinical-recommendation-contract.md)
