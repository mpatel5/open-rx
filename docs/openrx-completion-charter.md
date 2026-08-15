# OpenRx Completion Charter (Post-v0.9.0)

**Milestone tag:** `v0.9.0-governed-runtime`  
**Branch:** `feature/clinical-intelligence`  
**Last updated:** 2026-07-31  
**Status:** Active program charter

This document is the **program charter** for all remaining OpenRx work after the
governed Clinical Intelligence platform milestone. Contributors should
execute against this charter rather than ad-hoc task lists.

Related docs:

- [openrx-architecture-roadmap.md](./openrx-architecture-roadmap.md) — high-level phases
- [governed-guideline-criteria.md](./governed-guideline-criteria.md) — Phase 3.1 contract
- [governed-guideline-migration-coverage.md](./governed-guideline-migration-coverage.md) — migration registry
- [clinical-intelligence-migration.md](./clinical-intelligence-migration.md) — CI family ownership

---

## Current state

The governed Clinical Intelligence platform is **complete**. The architecture is
considered **stable**.

### Completed

- Clinical Intelligence Families 1–12
- Governed criterion lifecycle (contract, extraction, promotion, activation)
- Immutable knowledge snapshots
- Registry-driven governed runtime
- Migration registry with parity audit trail
- Registry-controlled governed execution
- All 15 legacy guideline catalog rules retired (`catalog_retired`)
- `guideline_optimizer_rules.json` frozen as historical / parity reference only

### Architectural constraint

**Do not redesign or replace existing governed infrastructure.**

Future work must build on the existing platform:

```
Clinical Guidelines → Evidence Extraction → Candidate Criteria → Review
    → Promotion → Knowledge Snapshots → Migration Registry
    → Registry-Driven Runtime → Clinical Intelligence → Policy → Reports
```

---

## Development principles

Continue following the existing engineering style:

1. **One architectural responsibility per commit** — no large mixed commits
2. **Every feature behind regression tests**
3. **Preserve backward compatibility** unless explicitly retiring legacy code
4. **Never bypass the governed knowledge lifecycle**
5. **Clinical findings originate only from Clinical Intelligence families**
6. **Recommendations originate only from downstream recommendation families** (Phase 3.2+)
7. **No hardcoded clinical knowledge** — use snapshots, registry, and governed criteria
8. **Eliminate repetitive engineering** — if a pattern repeats (new domain, family wiring,
   registry integration, report consumption), build reusable abstractions so new clinical
   content is primarily a governance task, not a software task

### Commit discipline

Every architectural checkpoint:

```
One checkpoint → One commit → Tests passing → Documentation updated
```

Every architectural commit should include:

- Implementation
- Tests
- Documentation
- Roadmap / charter progress update

---

## Remaining roadmap

### Phase 3.2 — Clinical Recommendation Engine (Family #13)

Replaces the remaining legacy therapeutic alternatives implementation.

**Do not build another optimizer.** Build a first-class Clinical Recommendation family.

#### 3.2a — Recommendation contract

Introduce a canonical model. Example shape:

```text
ClinicalRecommendation
  id
  type
  priority
  category
  action
  targetMedication
  replacementMedication
  rationale
  supportingFindings[]
  evidence[]
  provenance[]
  confidence
  estimatedBenefit
  estimatedRisk
  costImpact
  patientFacingSummary
  providerSummary
```

This object becomes the **canonical recommendation model**.

- Do **not** emit report text directly from producers
- Reports consume `ClinicalRecommendation` objects

#### 3.2b — Family #13 producer

Implement the Clinical Recommendation family.

| Inputs | Outputs |
|--------|---------|
| Guideline gaps | `ClinicalRecommendation[]` |
| Drug interactions | |
| Contraindications | |
| Renal / hepatic / pregnancy / lactation | |
| Cost / formulary | |
| Patient context | |

Every recommendation must contain provenance.

Scaffold exists: `backend/services/alternatives/` — extend and wire, do not duplicate.

#### 3.2c — Pipeline integration

Register Family #13. Pipeline becomes:

```text
Knowledge
    ↓
Detection
    ↓
Families 1–12 (findings)
    ↓
Family 13 (recommendations)
    ↓
Policy
    ↓
Reports
    ↓
LLM explanation
```

Generator must consume recommendation objects.

#### 3.2d — Report integration

Provider report, patient report, API, and CLI must all render from `ClinicalRecommendation[]`.

No duplicated recommendation logic across surfaces.

#### 3.2e — Legacy retirement

Retire `therapeutic_alternatives.py` after parity validation.

---

### Phase 3.3 — Knowledge Management UI

Backend lifecycle already exists. Implement operational UI.

| View | Purpose |
|------|---------|
| Candidate queue | Pending extraction review |
| Review | Clinical review of candidates |
| Promotion | Approve criteria into snapshots |
| Activation | Explicit snapshot activation |
| Rollback | Deactivate / revert snapshots |
| Snapshot history | Version audit |
| Provenance explorer | Source span → criterion trace |
| Registry status | Migration state per rule |
| Feature flag status | Runtime authority flags |
| Parity status | Last verified equivalence |
| Migration history | Lifecycle audit trail |

---

### Phase 3.4 — Recommendation governance

Recommendations should eventually support structured fields for reuse across surfaces:

- Confidence, priority, estimated benefit / risk, cost impact
- Recommendation type, supporting findings, evidence, provenance

Consumers: provider UI, patient UI, REST API, FHIR, future mobile apps.

---

### Phase 3.5 — Content expansion

**No new architecture.** Use the existing governed lifecycle:

```text
PDF → Extraction → Candidate → Review → Promotion → Snapshot → Registry → Runtime
```

Convert bridge criteria (`crit_guideline_*`) to source-extracted criteria (`crit_src_*`)
domain by domain. This is a content-governance exercise on the stable platform.

---

### Phase 3.6 — Production operations

See [production-operations.md](./production-operations.md).

- Default active snapshot: `snap_2026_08_guideline_taps_combined_v1`
  (15 guideline-optimizer criteria + 3 AGS Beers deprescribing + NIDA TAPS)
- Guideline-only base: `snap_2026_08_guideline_combined_v1`
- Production feature flags default ON at API startup
- Governed-only guideline gaps (frozen catalog suppressed)
- Health monitoring via `GET /api/knowledge/health`
- Rollback via KM API snapshot deactivate
- See [production-operations.md](./production-operations.md) for Beers/TAPS rebuild caveats

---

### Phase 3.7 — SPARC deliverables

Generate presentation and documentation artifacts:

- Architecture diagram (eight-layer model)
- Knowledge lifecycle diagram
- Clinical Intelligence diagram
- Governed runtime diagram
- Recommendation pipeline diagram
- Migration lifecycle diagram
- Knowledge Management screenshots
- Clinical workflow screenshots
- Technical Design Document updates
- Video script and demo scenarios

---

## Frozen legacy catalog

`data/reference/guideline_routes/guideline_optimizer_rules.json` is **frozen**.

| Role | Allowed |
|------|---------|
| Historical reference | ✅ |
| Regression / parity baseline | ✅ |
| Parity test fixtures | ✅ |
| Active production edits | ❌ |
| New clinical knowledge | ❌ |

New guideline changes flow only through the governed lifecycle. Never edit the legacy
catalog to add or change clinical behavior.

---

## Success criteria

The project is **complete** when:

- [x] All 12 Clinical Intelligence finding families exist and own production emission
- [ ] Family #13 (Clinical Recommendation Engine) wired end-to-end; reports consume `ClinicalRecommendation[]`
- [ ] No legacy therapeutic recommendation or report-layer rewrite path remains
- [x] Clinical findings flow through governed snapshots + migration registry where applicable
- [ ] Knowledge Management UI operates the full extraction → activation lifecycle
- [x] New guideline ingestion requires no architectural changes (governed lifecycle in place)
- [ ] Reports render entirely from canonical findings and canonical recommendations
- [x] `guideline_optimizer_rules.json` retained only as historical / parity reference
- [x] Platform supports ongoing clinical expansion through governed content rather than new infrastructure

See [architecture.md](./architecture.md#remaining-work-prioritized-checklist) for the prioritized checklist.

---

## Execution priority

| Priority | Phase | Rationale |
|----------|-------|-----------|
| 1 | 3.2 Family #13 | Natural consumer of governed findings; only unwired CI family |
| 2 | 3.3 Knowledge Management UI | Operationalizes existing backend; strong demo value |
| 3 | 3.5 Content expansion | Ongoing; no architecture required |
| 4 | 3.6 Production ops | Deployment hardening |
| 5 | 3.7 SPARC deliverables | Presentation layer on stable platform |

Phase 3.4 (recommendation governance fields) evolves alongside 3.2 — implement the
contract in 3.2a, enrich fields incrementally as report and API consumers require them.

---

## Execution notes

When working from this charter:

1. Read this document and the linked phase-specific docs before starting a checkpoint
2. Pick the next unchecked checkpoint in priority order
3. Implement one architectural responsibility, commit, test, document
4. Do not git push unless explicitly instructed
5. Do not redesign governed infrastructure, the migration registry, or Family #12 runtime
6. Prefer registry-driven, family-driven, and contract-driven patterns over one-off code
7. If implementing a third similar slice, abstract the pattern first
