# Governed Guideline Criteria Contract

**Phase:** 3.1a  
**Status:** Contract defined; Family #12 runtime unchanged  
**Last updated:** 2026-07-25

This document defines the governed guideline recommendation contract — the schema
profile, validation rules, and lifecycle vocabulary that Phase 3.1b–3.1d build on.

---

## Architectural principle

Phase 3 is **not** “let the RAG model decide whether care violates a guideline.”

It is:

> Use guideline evidence to create reviewed, versioned, executable criteria, then
> evaluate those criteria deterministically.

RAG assists extraction and evidence discovery. **Approved knowledge snapshots** are
the governed boundary for executable clinical knowledge.

---

## Three concepts (must stay separate)

| Concept | Meaning | Primary fields |
|---------|---------|----------------|
| **Clinical eligibility** | What must be true about the patient before the recommendation applies | `applicability`, `requiresConditionKeywords`, `exclusions`, `routeId`, `matchedCondition` |
| **Recommended action** | What care should occur when the patient is eligible | `sourceAction`, `sourceLanguage`, `sourceDerivedRecommendation.recommendationAction`, `recommendationClass`, `evidenceLevel` |
| **Gap interpretation** | How to detect and present a finding when the action is absent or concurrent exposure requires review | `evaluatorDerivation`, catalog match fields (`absentRxclassKeywords`, …), `automaticGapEvaluationEligible` |

Conflating eligibility with gap detection is the primary source of brittle guideline
logic. The contract enforces separation at the profile layer even when legacy catalog
criteria store all three in a flat JSON object.

---

## Base type

Guideline criteria are a **profile** over the existing `StructuredCriterion` type
(`backend/models/structured_criterion.py`). No separate storage format is introduced
in 3.1a.

Supported `criterionType` values:

- `guideline_gap` — missing therapy, monitoring, or preventive opportunity
- `guideline_optimization` — suboptimal but not strictly absent therapy

Profiling code: `backend/models/guideline_criterion.py` → `profile_guideline_criterion()`

---

## Contract fields

| Contract field | Snapshot JSON field(s) | Required |
|----------------|------------------------|----------|
| `criterion_id` | `id` | Yes |
| `knowledge_snapshot_id` | `knowledgeSnapshotId` | Yes |
| `criterion_type` | `criterionType` | Yes |
| Clinical eligibility | `applicability`, `requiresConditionKeywords`, `exclusions` | Yes (expression may be empty for catalog bridge) |
| Recommended action | `sourceAction`, `sourceLanguage` | Yes |
| Gap interpretation | `evaluatorDerivation` and/or catalog match fields | Yes |
| `evidence_ids` | `evidenceIds` | Yes |
| `lifecycle_status` | `lifecycleStatus` | Yes |
| `validation_method` | `validationMethod` | Yes |
| `review_status` | Derived from `lifecycleStatus` + `clinicalReviewStatus` | Yes |
| `guideline_id` | `sourceProvenance.labelSetId` or `catalogSourceId` | Source-extracted: yes; legacy: optional |
| `guideline_version` | `sourceProvenance.sourceVersion` | Source-extracted: yes |
| `recommendation_class` | `sourceProvenance.recommendationClass`, `sourceStrength` | Recommended |
| `evidence_level` | `sourceProvenance.evidenceLevel` | Recommended |
| `source_section` | `sourceProvenance.sourceSection` | Source-extracted: yes |
| `source_pages` | `sourceProvenance.sourcePages` | Optional |
| `source_quote_hash` | `sourceProvenance.criterionContentHash` or `documentHash` | Source-extracted: yes |
| `effective_date` | `effectiveDate`, `sourceProvenance.publicationDate` | Optional |
| `retired_date` | `retiredDate` | Optional |
| `provenance_kind` | `provenanceClassification` | Yes |

---

## Review lifecycle

Extraction pipeline states map to governed review vocabulary:

| Review status | Typical `lifecycleStatus` | Meaning |
|---------------|---------------------------|---------|
| `candidate` | `extracted`, `validation_pending` | Extracted, not yet clinically reviewed |
| `reviewed` | `technically_validated`, `validated` | Structurally and clinically reviewed, not yet promoted |
| `approved` | `active` | May produce patient-time findings when snapshot is active |
| `rejected` | `rejected` | Will not be promoted |
| `superseded` | `superseded`, `retired` | Replaced or withdrawn |

Raw RAG output must **not** skip directly to `approved`. The governed boundary is the
approved knowledge snapshot.

---

## Provenance classes

| Class | Origin | Production eligibility |
|-------|--------|------------------------|
| `source_extracted` | Guideline ingestion pipeline | Yes, when lifecycle is `active` and provenance is complete |
| `legacy_migrated` | `guideline_optimizer_rules.json` via `import_guideline_optimizer_criteria()` | Transitional bridge only; catalog-authored knowledge |
| `manually_authored_test_only` | Hand-authored proof slices | Test/staging only |

---

## Validation

Validation module: `backend/services/knowledge/guideline_criterion_validation.py`

| Function | Use |
|----------|-----|
| `validate_structured_criterion_base()` | Parse as `StructuredCriterion` |
| `validate_guideline_criterion_contract()` | Full contract; optional `require_source_provenance=True` for promotion |
| `validate_guideline_criterion_compatibility()` | Lenient check for existing snapshot criteria |

Fixtures: `tests/fixtures/guideline_criteria/`

---

## Current snapshot inventory (3.1a baseline)

**Legacy catalog bridge (15):** `snap_2026_07_clinical_v1/criteria/crit_guideline_*`  
Imported from `guideline_optimizer_rules.json`; `provenanceClassification=legacy_migrated`.

**Source-extracted proof slice (1):**  
`crit_src_4_2_1_oral_anticoagulation_for_stroke_prevention_acc_aha_af_2023_acca9055` in
`snap_2026_08_guideline_af_v1`; `provenanceClassification=source_extracted`.

**Family #12 today (unchanged in 3.1a):**

```
Condition-routed RAG → evaluate_guideline_optimizer_rules() → CI findings
```

**Target (3.1c):**

```
Active knowledge snapshot → governed_evaluator → CI findings
```

---

## Phase 3.1 sequence

| Checkpoint | Scope | Runtime changes |
|------------|-------|-----------------|
| **3.1a** ✅ | Contract, validation, fixtures, compatibility tests | None |
| **3.1b** ✅ | Candidate extraction pipeline; reviewable artifacts only | None |
| **3.1c-1** ✅ | Governed promotion gate; immutable snapshots; explicit activation | None |
| **3.1c-2** ✅ | Family #12 AF governed runtime with catalog fallback + shadow parity | Opt-in via `OPENRX_GUIDELINE_GAPS_GOVERNED_AF` |
| **3.1d** | Catalog retirement program (incremental) | Per-rule registry; catalog deleted only when all rules `catalog_retired` |

---

## Phase 3.1b — Candidate extraction pipeline

Extraction may propose clinical knowledge, but only human-reviewed **promotion** may make it
executable.

```
sections.json
    ↓
Recommendation candidate extraction  (`guideline_candidate_extractor.py`)
    ↓
Normalization                        (`guideline_candidate_normalizer.py`)
    ↓
Contract validation                  (`guideline_candidate_validation.py`)
    ↓
Reviewable candidate artifact        (`GuidelineCriterionCandidate`)
```

Orchestration: `backend/services/knowledge/guideline_candidate_pipeline.py`

- Candidates use `knowledgeSnapshotId=candidate_unpromoted` and never activate snapshots.
- Operational review states: `candidate`, `reviewed`, `rejected`.
- `approved` is reserved for the separate promotion gate (3.1c+).
- Optional persistence: `data/knowledge_candidates/{guideline_id}/candidates/*.json`

Tests: `tests/test_guideline_candidate_pipeline.py`

---

## Phase 3.1c-1 — Governed promotion gate

Human-reviewed promotion is the only path from candidate artifact to executable knowledge.

```
reviewed candidate
    ↓
promotion validation
    ↓
approved StructuredCriterion
    ↓
new immutable knowledge snapshot (active=false)
    ↓
explicit activation
```

Modules:

- `backend/services/knowledge/guideline_candidate_promotion_validation.py`
- `backend/services/knowledge/guideline_candidate_promotion.py`

Promotion requirements:

- `review_status=reviewed`
- Complete source provenance
- Contract validation (strict for gap-eligible candidates)
- Unambiguous eligibility and recommended action fields
- New `snapshot_id` only — existing snapshots are never overwritten
- Candidate lineage via `promotionRecord.promotedFromCandidateId`
- Reviewer identity, review timestamp, promotion timestamp, and source hashes recorded
- Extraction pipeline cannot call promotion or activation
- Rollback via `rollback_guideline_snapshot_activation()` while retaining snapshot bundles

Tests: `tests/test_guideline_candidate_promotion.py`

---

## Phase 3.1c-2 — Family #12 governed AF runtime (narrow slice)

When `OPENRX_GUIDELINE_GAPS_GOVERNED_AF=1` and an active snapshot contains the
source-extracted AF anticoagulation criterion:

```
AF anticoagulation gap
    → governed_evaluator (authoritative)

All other guideline rules
    → evaluate_guideline_optimizer_rules (catalog fallback)
```

Shadow parity runs automatically when governed AF runtime is enabled, comparing
catalog and governed AF paths without making governed evaluation universally
authoritative across all guideline criteria.

Module: `backend/services/knowledge/guideline_gaps_governed_runtime.py`  
Wired through: `backend/services/clinical/guideline_gaps_production.py`

Tests: `tests/test_guideline_gaps_governed_runtime.py`

---

## Phase 3.1d — Migration coverage registry

Registry: `data/reference/guideline_migration/coverage_registry.json`  
Module: `backend/services/knowledge/guideline_migration_registry.py`  
Documentation: `docs/governed-guideline-migration-coverage.md`

Tracks per-rule migration status from `catalog_only` through `catalog_retired`.
Catalog rules are skipped at runtime only when their governed equivalent is
`governed_authoritative`.

Tests: `tests/test_guideline_migration_registry.py`

---

## Phase 3.1d-2 — Hyperkalemia shadow parity (catalog authoritative)

When `OPENRX_GUIDELINE_GAPS_GOVERNED_HYPERKALEMIA=1` and an active snapshot contains
`crit_guideline_hyperkalemia_raas_triple`:

```
Hyperkalemia RAAS triple
    → governed_evaluator (shadow only; parity report in governed_runtime)

Emitted findings
    → evaluate_guideline_optimizer_rules (catalog authoritative)
```

Governed hyperkalemia findings are **not** merged into the production finding list.
Shadow parity compares catalog and governed paths for observability before the
next checkpoint promotes governed evaluation to authoritative.

Flag: `OPENRX_GUIDELINE_GAPS_GOVERNED_HYPERKALEMIA`  
Registry state: `catalog_retired` for `hyperkalemia_raas_triple` (see `v0.9.0-governed-runtime`)

---

## Phase 3.1 complete — legacy catalog frozen

Phase 3.1 is complete as of tag `v0.9.0-governed-runtime`. All 15 catalog rules are
`catalog_retired` in the migration registry. Runtime execution is registry-driven.

`guideline_optimizer_rules.json` is **frozen** — historical reference and parity
fixtures only. New clinical knowledge must flow through the governed lifecycle
(documented in [openrx-completion-charter.md](./openrx-completion-charter.md)).

**Next program phase:** 3.2 Clinical Recommendation Engine (Family #13).
