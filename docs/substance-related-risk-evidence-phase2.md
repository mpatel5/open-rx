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

## Architectural note on path layout

The user-facing layout references `backend/knowledge/sources/openfda/`. OpenRx implements this under `backend/services/knowledge/sources/` to align with the existing `backend/services/knowledge/ingestion/` tree.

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

## Licensing blockers

- Full NIDA instrument text and SAMHSA pathway reproduction require license review before `active: true`.
- openFDA API key optional but recommended for production sync (`OPENRX_OPENFDA_API_KEY`).

## Remaining work

- Wire report generator for `substance_related_risk_report`
- Promote reviewed candidates from staging to active snapshot
- Resource provider interface for configurable referral destinations
