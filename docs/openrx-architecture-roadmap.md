# OpenRx Architecture Roadmap

**Branch:** `feature/clinical-intelligence`  
**Milestone:** `v0.9.0-governed-runtime`  
**Last updated:** 2026-07-25

This document is the high-level architecture roadmap. Family-level migration detail lives in
[clinical-intelligence-migration.md](./clinical-intelligence-migration.md).

**Post-milestone program charter:** [openrx-completion-charter.md](./openrx-completion-charter.md) —
canonical plan for all remaining work (Phases 3.2–3.7). Execute against the charter, not ad-hoc tasks.

---

## Phase 1 — Clinical Intelligence Migration ✅ Complete

Migrated all deterministic medication safety engines into the Clinical Intelligence (CI) architecture.

**Completed CI families (1–11):**

| # | Family |
|---|--------|
| 1 | Duplicate therapy |
| 2 | Allergies |
| 3 | Drug interactions |
| 4 | Contraindications |
| 5 | Renal dosing |
| 6 | Hepatic dosing |
| 7 | Pregnancy dosing |
| 8 | Lactation guidance |
| 9 | Reproductive safety |
| 10 | Geriatric safety |
| 11 | Deprescribing |

**Checkpoint:** `clinical-intelligence-migration-complete` @ `3c3b685`

---

## Phase 2 — Governed Guideline Intelligence ✅ Complete

### Guideline repository

| Milestone | Status |
|-----------|--------|
| 64 guideline PDFs mapped | ✅ |
| 39 current guideline packages governed | ✅ |
| Evidence packages generated (`data/evidence/`) | ✅ |
| Embeddings index built (55,103 chunks) | ✅ |

**Indexing:** governed evidence packages → `openrx_guidelines.db` (local SQLite + sentence-transformer embeddings).  
**Scripts:** `scripts/ingest_downloads_guidelines_intake.py`, `scripts/index_evidence_guidelines.py`  
**Report:** `data/mappings/guideline_evidence_index_report.json`

### Condition-routed retrieval

Implemented condition-aware routing across all 39 indexed guideline packages via
`data/reference/guideline_routes/guideline_routes.json` (41 routes).

Retrieval is scoped to clinically relevant packages instead of scanning the full corpus (~55k chunks).

**Coverage domains include:** critical care, infectious disease, orthopedics, HIV, CKD, chronic pain, preventive medicine, pregnancy.

**Coverage tests:** `tests/test_guideline_evidence_routes.py` — every indexed `guideline_id` is reachable from at least one route.

### Clinical Intelligence Family #12 — Guideline Gaps

**Commit:** `bf48753` — *Clinical Intelligence Family #12: Guideline Gaps*

First CI family that consumes the governed guideline corpus end-to-end.

```
Patient
    ↓
Clinical Intelligence
    ↓
Resolve Guideline Routes
    ↓
Condition-Routed RAG
    ↓
Guideline Comparison
    ↓
Guideline Gap Findings
    ↓
Clinical Report
```

**Implemented:**

- Patient context integration
- Active route resolution (`condition_router.py`)
- Guideline retrieval (`guidelines_retriever.py`)
- Recommendation comparison (`guideline_optimizer_rules.py` + RAG evidence)
- Missing therapy / monitoring / preventive opportunity detection
- CI finding generation (`families/guideline_gaps.py`)

### Legacy guideline optimizer retirement

**Commit:** `dca6ae1` — *Retire legacy guideline optimizer producer*

Retired the legacy guideline optimizer as a **finding producer**. Guideline-based clinical findings are now produced exclusively through the CI pipeline.

**Parity validation** (`tests/test_guideline_gaps_parity.py`):

- Rule IDs, severity, categories, recommendations
- Provenance and report structure
- Therapeutic alternatives preserved

**Production cleanup:**

- Removed legacy guideline finding production from `check_guideline_adherence`
- Removed `adapt_guideline_gap_report` from `collect_pipeline_findings`
- Generator consumes only `ci_result.guideline_gaps_report`
- Structural regression guards in `tests/test_guideline_gaps_legacy_removal.py`

**Intentionally retained** (still production assets):

| Asset | Role |
|-------|------|
| `guideline_optimizer_rules.json` | Comparison knowledge catalog (until Phase 3) |
| `guideline_optimizer_rules.py` | Rule evaluation engine (used by CI Family #12) |
| `guideline_optimizer.py` | Optimization **scoring** only (`build_optimization_report`) — not a finding producer |

---

## Phase 3 — Evidence-Derived Clinical Intelligence 🔄 Current

Eliminate the remaining curated guideline rule catalog.

**Current architecture:**

```
Guideline PDF → RAG → guideline_optimizer_rules.json → Guideline Gaps
```

**Target architecture:**

```
Guideline PDF → Extraction → Knowledge Snapshot → Governed Criteria → Guideline Gaps
```

Instead of manually maintaining rule catalogs, OpenRx will generate governed clinical criteria directly from indexed guideline evidence.

**Benefits:** full provenance, version-controlled recommendations, easier guideline updates, reduced manual maintenance, stronger auditability.

### 3.1 Governed guideline criteria

| Checkpoint | Status | Deliverable |
|------------|--------|-------------|
| **3.1a** Guideline criterion contract | ✅ | `docs/governed-guideline-criteria.md`, `backend/models/guideline_criterion.py`, validation + compatibility tests |
| **3.1b** Evidence-to-criterion extraction | ✅ | Candidate pipeline (`guideline_candidate_pipeline.py`), reviewable artifacts, extraction governance tests |
| **3.1c-1** Governed promotion gate | ✅ | `guideline_candidate_promotion.py`, immutable snapshots, explicit activation |
| **3.1c-2** Family #12 runtime integration | ✅ | AF governed slice + catalog fallback + shadow parity (`OPENRX_GUIDELINE_GAPS_GOVERNED_AF`) |
| **3.1d** Catalog retirement program | ✅ | All 15 rules `catalog_retired`; registry-driven governed runtime |

- Extract executable criteria from indexed guideline evidence
- Build governed knowledge snapshots
- Replace curated JSON rule catalogs progressively
- Preserve provenance to source guideline sections

### 3.2 Clinical Intelligence Family #13 — Therapeutic Alternatives

Integrate guideline recommendations, existing CI findings, interactions, contraindications, renal/hepatic dosing, cost optimization, and patient context to generate evidence-based therapeutic alternatives.

**Scaffold:** `backend/services/alternatives/` (not yet wired to generator).

### 3.3 Knowledge management platform

Operational interface for maintaining the clinical knowledge base:

- Guideline uploads
- Metadata review
- Version management
- Approval workflow
- Processing status
- Update notifications
- Evidence management

---

## Current architecture

```
Clinical Knowledge
        │
        ▼
Condition Detection
        │
        ▼
Clinical Intelligence Families (1–12)
        │
        ▼
Policy Engine
        │
        ▼
Clinical Report
        │
        ▼
LLM Explanation
```

**Guideline evidence flow (Phase 2):**

```
Governed Repository
        │
        ▼
Evidence Packages
        │
        ▼
Embeddings (openrx_guidelines.db)
        │
        ▼
Condition-Routed Retrieval
        │
        ▼
CI Family #12 — Guideline Gaps
        │
        ▼
Patient-Specific Guideline Findings
```

---

## Overall assessment

Commits `bf48753` and `dca6ae1` mark more than feature completion — they retire the legacy guideline-finding architecture. From this point forward, guideline-based clinical findings are produced exclusively through the Clinical Intelligence pipeline using the governed evidence corpus.

That establishes a clean foundation for Phase 3, where the remaining curated rule catalog can be progressively replaced with evidence-derived, versioned clinical criteria.
