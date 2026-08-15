# Substance-related risk evidence phase 2

This document describes the governed evidence ingestion layer for the `substance_related_risk` Clinical Intelligence family.

## Reused OpenRx patterns

| Pattern | Location |
|---------|----------|
| DailyMed SPL ingestion | `backend/services/knowledge/ingestion/spl_document.py` |
| Guideline PDF/HTML ingestion | `backend/services/knowledge/ingestion/guideline_pipeline.py` |
| Governed source registry | `backend/services/knowledge/ingestion/source_registry.py` |
| RxNorm / RxClass matching | `backend/services/knowledge/medication_concept_matcher.py` |
| Expression evaluation | `backend/services/knowledge/expression_evaluator.py` |
| Snapshot loader / parallel mode | `backend/services/knowledge/snapshot.py` |
| Canonical findings | `backend/models/finding.py`, `substance_related_risk/finding_emitter.py` |
| CI registry / pipeline | `backend/services/intelligence/registry.py`, `pipeline.py` |
| Report serialization | `backend/services/reports/substance_related_risk_report.py` |

## Source roles

| Source | Role |
|--------|------|
| openFDA Drug Label API | Evidence discovery and label evidence (offline sync only) |
| openFDA Drug Event API | Research-only safety signals |
| FDA guidance / safety communications | Medication and substance safety evidence |
| CDC guidance | Clinical recommendations and risk mitigation |
| NIDA screening instruments | Validated screening instruments |
| SAMHSA intervention pathways | Intervention and referral pathways |

## openFDA production configuration

- API key environment variable: `OPENRX_OPENFDA_API_KEY`
- Loaded only from environment (`backend/services/knowledge/sources/openfda/config.py`)
- Never logged or serialized in artifacts (`redact_sensitive_url`, preflight checks)
- Production sync requires key: `sync_openfda_labels(require_api_key=True)` / `sync_openfda_events(require_api_key=True)`
- Preflight: `preflight_openfda_production_sync()` returns redaction-safe status
- HTTPS required for all governed HTTP requests
- Fixture-based tests work without a real API key

## Duplication risks

- **Legacy `backend/services/evidence/openfda.py`** still supports patient-time label/FAERS lookups. New governed sync is offline-only and must not be called from patient evaluation.
- **DailyMed vs openFDA labels**: openFDA label sync stores `related_dailymed_source_id` on evidence records when a SPL relationship is known. openFDA and DailyMed must not be treated as independent corroborating sources for the same passage.

## Governed products

1. **Clinical criteria** — approved labels and CDC/FDA guidance only
2. **Safety signals** — openFDA adverse events, `research_only`, never runtime rules
3. **Screening / intervention workflows** — NIDA / SAMHSA derived, never diagnoses

## Staging snapshot

`snap_2026_08_substance_evidence_v1` is inactive. Parallel evaluation:

```bash
export OPENRX_GOVERNED_PARALLEL=1
export OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT=snap_2026_08_substance_evidence_v1
```

Parallel staging report evaluation:

```bash
export OPENRX_SUBSTANCE_PARALLEL_STAGING=1
export OPENRX_SUBSTANCE_STAGING_SNAPSHOT=snap_2026_08_substance_evidence_v1
```

## Licensing status

| Source | Status | Notes |
|--------|--------|-------|
| openFDA | `openfda_terms_of_use` | Offline sync only |
| FDA safety communications | `public_domain` | U.S. government work |
| CDC guidance | `public_domain_verified` | Attribution required |
| NIDA TAPS (`inst_nida_taps_v1`) | `public_domain_verified` | Attribution required; **active** in `snap_2026_08_guideline_taps_combined_v1` |
| SAMHSA SBIRT (`pathway_samhsa_sbirt_v1`) | `pending_license_review` | Third-party content review required |

## Remaining blockers

- NIDA TAPS: keep `active: true` after TAPS-combined snapshot rebuilds (builder candidate path forces inactive)
- SAMHSA SBIRT: per-document license review, third-party content resolution
- CDC/FDA candidate recommendations: clinical review before activation
- Promote reviewed substance-evidence candidates from staging (`snap_2026_08_substance_evidence_v3`) to production when approved
