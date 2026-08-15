# OpenRx architecture

This document describes how OpenRx turns a patient medication list into ranked, auditable clinical findings and reports.

**Constitution (principles, invariants, governed policy):** [constitution.md](./constitution.md)

## Agreed principles

1. **Authoritative evidence sources are plural, per domain** — not a single “source of truth.” Each clinical domain declares which external sources may ground findings.
2. **JSON may trigger, route, normalize, score, and test** — curated catalogs are control-plane data. They must **not** be treated as authoritative clinical evidence. Authoritative text comes from labeled sources (DailyMed, MotherToBaby, LactMed, society guidelines, CPIC, etc.).
3. **Every finding declares domain + provenance** — `evidence_domain`, `evidence_source`, and optional document/version/URL on the canonical `Finding` envelope (`backend/models/finding.py`, `backend/models/evidence_domains.py`). Carry `organization` / `section` when available (`Evidence.section` today; top-level Finding organization/section are Phase 2+). The Evidence Acquisition Engine feeds the versioned documents those fields cite.
4. **Calculation Engine is foundational** — dosing calculators, scores, and lab-derived metrics are a shared service layer, not a clinical evidence domain.
5. **Evidence Acquisition is foundational** — peer to Calculation, Interview, and Evidence Retrieval. Ask “What is the best **authorized** acquisition method?” — not “How do I bypass 403?”
6. **Migrate in phases** — see [Migration phases](#migration-phases) below. Phase 0/2 plumbing (this document + finding provenance) lands first; catalog removal is later.
7. **Clinical policy is versioned, not coded** — severity mapping, source hierarchy, and conflict-resolution rules live in **governed clinical-policy snapshots** under `data/knowledge_snapshots/policy_snapshots/`, activated via `active_policy_snapshot_id` in `data/knowledge_snapshots/active.json`. Application code loads and executes policy; it does not define it. See [constitution.md](./constitution.md#policy-vs-implementation).

## Four pillars

OpenRx separates **acquiring** evidence, **retrieving** it, **computing** findings, and **explaining** them:

| Pillar | Responsibility |
|--------|----------------|
| **Evidence Acquisition Engine** | Authorized ingest (APIs, bulk downloads, PMC, licensed sources, uploads) → normalize, version, chunk, embed, index into partitions |
| **Evidence Retrieval Service (Hybrid RAG)** | Scoped search: domain → organization → version → section → vectors — not one giant undifferentiated DB |
| **Deterministic Clinical Engine** | Patient data + retrieved evidence → structured findings |
| **LLM Communication Layer** | Explain findings for clinicians/patients; does not invent evidence |

Full connector tiers, source metadata, and partition layout: [evidence_acquisition.md](./evidence_acquisition.md).

## Target clinical architecture (frozen — Clinical Intelligence refactor)

Migration tracker: [clinical-intelligence-migration.md](./clinical-intelligence-migration.md) · Roadmap: [openrx-architecture-roadmap.md](./openrx-architecture-roadmap.md) (Phase 1–2 ✅, Phase 3.1 ✅, Phase 3.2+ current)

```
               Knowledge Layer
────────────────────────────────────────
 DailyMed │ Guidelines │ RxNorm │ MedlinePlus │ Cost Plus │ …
────────────────────────────────────────
        Immutable Knowledge Records
                    │
         Clinical Intelligence
────────────────────────────────────────
 Normalize → Calculate → Resolve Knowledge
      → Match → Compare → Infer → Merge
────────────────────────────────────────
              Policy Engine
────────────────────────────────────────
 Severity │ Ranking │ Confidence │ Conflicts │ Ordering
────────────────────────────────────────
            Clinical Findings
                    │
         Alternative Engine (Finding-triggered)
                    │
    Provider Report │ Patient Report │ LLM Explanation
```

**Invariants:** Knowledge records are immutable. Clinical Intelligence never assigns severity. Policy never reads source documents. Alternative Engine requires a parent Finding.

Production findings flow through `ClinicalIntelligencePipeline` (12 CI families). `LegacyClinicalAdapter` remains for governed-snapshot merge and optional `OPENRX_GOVERNED_PARALLEL=1` parity only — legacy catalog producers are retired for all CI families.

## Target clinical architecture (prior diagram)

```
Patient
   │
   ▼
Clinical Orchestrator
   │
   ├── Calculation Engine          (foundational: eGFR, Child-Pugh, mg/kg, scores)
   ├── Interview Engine            (foundational: intake / clarification)
   ├── Evidence Acquisition        (foundational: authorized ingest → versioned partitions)
   └── Evidence Retrieval          (foundational: hybrid RAG over acquired docs)
          │
          ▼
   Domain Engines                  (Deterministic Clinical Engine)
    ├─ Medication Safety
    ├─ Reproductive Safety
    ├─ Guideline Optimization
    ├─ Pharmacogenomics
    ├─ Cost
    └─ Patient Education
          │
          ▼
   Recommendation Orchestrator
          │
          ▼
   LLM Communication               (explains engine findings; does not invent evidence)
```
### Domain → authoritative evidence sources

| Domain | Authoritative sources |
|--------|------------------------|
| Medication Safety | DailyMed (initially) |
| Reproductive Safety | DailyMed, MotherToBaby, LactMed, TERIS |
| Guideline Optimization | Society guidelines via RAG (authoritative text from society portals / published guidelines; JSON registry is seed/routing metadata only) |
| Pharmacogenomics | CPIC |
| Cost | Cost Plus, CMS, formularies |
| Patient Education | MedlinePlus |

Curated JSON (Beers, STOPP-inspired rules, DDI catalogs, contraindication catalogs, guideline optimizer rules) was used for **routing and scoring** during migration. CI families 1–12 now own production finding emission; remaining curated JSON is report-layer text or historical reference only.

---

## Clinical pipeline today (canonical path)

The live report path runs **Clinical Intelligence** (`backend/services/intelligence/pipeline.py`) and merges findings onto one presentation spine. Twelve CI families (allergies through guideline gaps) own production finding emission. Governed knowledge snapshots under `data/knowledge_snapshots/` back guideline-gap and other governed criteria when active.

```
Patient + medication list
        │
        ▼
Normalization (RxNorm)
        │
        ▼
ClinicalIntelligencePipeline
 ├─ normalize → calculate → resolve_knowledge
 ├─ CI family stages (allergies, interactions, contraindications, renal/hepatic dosing,
 │   pregnancy, reproductive, lactation, geriatric, deprescribing, guideline gaps)
 ├─ match → compare (generic Match/Compare slices)
 ├─ governed evaluator merge (LegacyClinicalAdapter — snapshot criteria when active)
 ├─ merge → infer → clinical recommendations
        │
        ▼
emit_finding()             backend/services/findings/emitter.py
  (+ evidence_domain / evidence_source provenance defaults)
        │
        ▼
Canonical Finding          backend/models/finding.py
        │
        ▼
Evidence validation        backend/services/findings/validation.py
        │
        ▼
Ranking                    backend/services/findings/ranking.py
        │
        ▼
Explainability             backend/services/findings/explainability.py
  (monitoring, alternatives, consequences, follow-up — from source data only)
        │
        ▼
Audit metadata             backend/services/findings/audit.py
  (rule_id, engine, patient_context_used, evidence_snapshot, emitted_at,
   source_version, retrieval metrics for RAG)
        │
        ▼
Reports / API              backend/services/reports/
  findings_catalog → executive summary → ranked sections → public view
```

**Still outside CI / in progress:** recommendation text rewrites (`clinical_recommendation.py`,
`monitoring_care_plan.py`), therapeutic alternatives wiring (Family #13 scaffold), pharmacogenomics
domain engine, full Patient Education domain engine. See
[phase-1-hardcoded-clinical-removal-audit.md](./phase-1-hardcoded-clinical-removal-audit.md).

### Design rules

1. **Evidence at emit time** — Every `Finding` must carry traceable `Evidence` (source, URL, citation or excerpt) when created. Engines copy clinical text from DailyMed/openFDA labels, retrieved guideline chunks, or (during migration) curated rule payloads that themselves cite an authoritative URL.
2. **Domain + provenance on every finding** — Prefer explicit `evidence_domain` / `evidence_source`; otherwise infer from category, match type, evidence source text, and URL (e.g. DailyMed allergy/label → `Medication Safety · DailyMed`). Include organization/section when the retrieved document supplies them (see [evidence_acquisition.md](./evidence_acquisition.md)).
3. **JSON is not clinical authority** — Catalogs may decide *whether* to fire and *how* to prioritize; the finding’s clinical claim should still point at an authoritative source URL whenever one exists.
4. **One priority order** — `rank_findings()` runs once in the report generator. Executive summary, immediate actions, and detailed sections all slice the same ranked list (`backend/services/findings/presentation.py`).
5. **Explainability from sources** — Optional fields (`monitoring`, `alternatives`, `potential_consequence`, `follow_up`) are extracted from rule payloads and attached catalogs, not generated ad hoc.
6. **Audit at emit time** — Each finding records which rule/engine fired, which patient facts triggered it, a frozen evidence snapshot, and (for guideline RAG) retrieval metrics (`route`, `chunks_retrieved`, `chunks_used`, `similarity_scores`, `retriever`, `index_version`).

### Migration phases

| Phase | Intent | Status |
|-------|--------|--------|
| **0 / 2** | Architecture contract + finding provenance fields + calm UI surfacing of domain · source | **Complete** |
| **1** | CI migration: retire curated catalog producers; governed snapshots authoritative | **Complete** for CI families 1–12 (zero-legacy cutover). Remaining legacy catalogs are recommendation text, monitoring schedules, and similar report-layer artifacts — see [phase-1-hardcoded-clinical-removal-audit.md](./phase-1-hardcoded-clinical-removal-audit.md) |
| **3** | Expand evidence acquisition connectors; knowledge management UI; source-derived criteria expansion | **In progress** (Phase 3.2–3.5 per [openrx-completion-charter.md](./openrx-completion-charter.md)) |
| **4** | Recommendation Orchestrator + LLM Communication fully separated from evidence retrieval; Calculation / Interview / Evidence Acquisition / Evidence Retrieval as explicit foundational services | Target |

Do **not** reintroduce curated catalog producers for retired CI families.

---

## Remaining work (prioritized checklist)

**Platform status:** Findings path is stable (CI families 1–12 → policy → reports). Remaining work is
recommendations, operations, content growth, and structural cleanup. Full phase detail:
[openrx-completion-charter.md](./openrx-completion-charter.md).

### Priority 1 — Clinical Recommendation Engine (Phase 3.2, Family #13)

- [ ] Define canonical `ClinicalRecommendation` contract (3.2a)
- [ ] Implement Family #13 producer — extend `backend/services/alternatives/`, inputs from findings + patient context (3.2b)
- [ ] Wire Family #13 into `ClinicalIntelligencePipeline` / `generator.py` (3.2c)
- [ ] Render provider, patient, API, and CLI reports from `ClinicalRecommendation[]` only (3.2d)
- [ ] Retire `therapeutic_alternatives.py` and report-layer rewrite modules after parity (3.2e)
- [ ] Wire Alternative Engine scaffold (`triggers_alternative_engine` → execution)

### Priority 2 — Knowledge Management UI (Phase 3.3)

- [ ] Candidate queue, clinical review, promotion, activation, rollback
- [ ] Snapshot history, provenance explorer, registry status, parity status views

### Priority 3 — Content expansion (Phase 3.5)

- [ ] Convert remaining bridge criteria (`crit_guideline_*`) → source-extracted (`crit_src_*`) via governed lifecycle
- [ ] Expand evidence packages domain by domain (no new architecture — use existing PDF → snapshot path)

### Priority 4 — Production operations (Phase 3.6)

- [ ] Default active snapshot + production feature flags documented and enforced
- [ ] Health monitoring (`GET /api/knowledge/health`) and rollback runbooks operational

### Priority 5 — SPARC deliverables (Phase 3.7)

- [ ] Architecture / lifecycle diagrams, TDD updates, demo scenarios

### Ongoing — report-layer legacy retirement

Retire hardcoded clinical text once Family #13 consumes findings. Audit:
[phase-1-hardcoded-clinical-removal-audit.md](./phase-1-hardcoded-clinical-removal-audit.md).

- [ ] `clinical_recommendation.py` — per-drug rewrite templates
- [ ] `monitoring_care_plan.py` — hardcoded monitoring schedules
- [ ] `recommendation_engine.py` — follow-up profiles and priority heuristics
- [ ] `interaction_copy.py`, `shared_decision_making.py` — recommendation prose

### Phase 4 — structural target (not started)

- [ ] Recommendation Orchestrator separated from evidence retrieval
- [ ] LLM Communication Layer isolated (explain findings only; never invent evidence)
- [ ] Calculation, Interview, Evidence Acquisition, Evidence Retrieval as explicit foundational service layers
- [ ] Evidence Acquisition connectors beyond registry stub (Tier 1–6 → `data/evidence/` partitions)

### Future domain engines

- [ ] Pharmacogenomics (CPIC) — first-class domain engine
- [ ] Patient Education (MedlinePlus) — first-class domain engine beyond conversational links
- [ ] Pediatric dosing — canonical `Finding` emit (label report exists today)
- [ ] Infer graph (`clinical_infer_v1`) — parity hardening

---

### Evidence Acquisition (summary)

Connector priority (prefer lower tier): **1** official API → **2** official bulk → **3** PMC XML → **4** official PDF via society portals → **5** licensed APIs → **6** manual upload. Registry: `data/reference/evidence_acquisition/source_connectors.json`. Partitioned stores: `data/evidence/`. Stub module: `backend/services/evidence/acquisition/`.

**Storage contract:** Raw documents enter through `Guidelines/` or another source-specific raw folder (`ISMP/` for ISMP PDFs). Processed source evidence lives in `data/evidence/`. Reviewed executable knowledge lives in `data/knowledge_snapshots/`. License agreements remain in `Licenses/` and are referenced from evidence metadata.

`guideline_society_portals.json` remains the **portal registry for Tier 4 discovery / connector config** — not a “scrape everything” plan. DailyMed bulk SPL is already Tier 2. MedlinePlus Connect is Patient Education (link/API), not scraping third-party body text.

Details: [evidence_acquisition.md](./evidence_acquisition.md).

### Guideline RAG sub-pipeline

Condition-routed retrieval is a custom stack (SQLite + sentence-transformers), not Haystack.
**Guideline gaps** are governed via `evaluate_governed_criteria()` and source-extracted criteria in
immutable snapshots — `guideline_optimizer_rules.json` is retired (all 15 rules `catalog_retired`).
The active production snapshot (`snap_2026_08_guideline_taps_combined_v1`) also includes three
**AGS Beers deprescribing** source-extracted criteria (`crit_src_beers_*`) merged into CI Family #11.
RAG enriches findings with retrieved chunks when the index and route match. Long-term retrieval
scopes align with `data/evidence/` partitions (domain → org → version → section → vector).

**Authoritative sources** for Guideline Optimization are society publications acquired via authorized connectors (Tier 4 PDF / Tier 5 licensed API / Tier 3 PMC when available), not curated JSON. The portal registry (`data/reference/guideline_routes/guideline_society_portals.json`) is **seed/routing metadata** for connector discovery — it must not be treated as clinical evidence text. Prefer authorized downloads from those hubs over HTML scraping. CPIC/DPWG portals are listed for PGx RAG seeds even though the CPIC clinical engine is a separate domain path; AGS Beers / STOPP/START portals map to Medication Safety (deprescribing). Beers evidence links use the Wiley abstract URL (`ags_beers_2023`); local `Guidelines/.../source.pdf` remains gitignored raw intake.

```
Patient conditions + labs
        │
        ▼
condition_router.py        data/reference/guideline_routes/guideline_routes.json
        │
        ▼
guidelines_retriever.py    embed query → cosine search → metadata filter by route
        │
        ▼
governed_evaluator.py      source-extracted criteria from active knowledge snapshot
        │
        ▼
run_guideline_gaps_stage() CI Family #12 — merge governed findings + RAG evidence
        │
        ▼
emit_catalog_rule_finding() + evidence_from_rag()
```

Index build (offline): `scripts/build_guideline_index.py` → crawler → chunker → embedder → `openrx_guidelines.db`. Society portal seeds load via `society_portal_sources()` (`--society-portals`; default off) without changing MotherToBaby / DailyMed seed paths.

### Key modules

| Stage | Location |
|-------|----------|
| Orchestration | `backend/pipeline/orchestrator.py` |
| Report assembly | `backend/services/reports/generator.py` |
| Finding model | `backend/models/finding.py` |
| Evidence domains | `backend/models/evidence_domains.py` |
| Emit + adapters | `backend/services/findings/emitter.py`, `adapters.py` |
| Catalog merge | `backend/services/reports/finding_catalog.py` |
| Public API shape | `backend/services/reports/public_view.py` |

### Engine → emit coverage

| Engine family | Primary module | Emit-time wired |
|---------------|----------------|-----------------|
| Interactions | `intelligence/stages/interactions.py` | Yes (CI Family #3) |
| Contraindications | `intelligence/stages/contraindications.py` | Yes (CI Family #4) |
| Allergies | `intelligence/stages/allergies.py` | Yes (CI Family #2) |
| Renal / hepatic | `intelligence/stages/renal_dosing.py`, `hepatic_dosing.py` | Yes (CI Families #5–6) |
| Pregnancy / lactation | `intelligence/stages/pregnancy_dosing.py`, `lactation_guidance.py` | Yes (CI Families #7–8) |
| Pediatric | `services/dosing/adjustments.py`, `label_engine.py` | Label report (not yet canonical Finding emit) |
| Deprescribing | `intelligence/stages/deprescribing.py` | Yes (CI Family #11) |
| Geriatric safety | `intelligence/stages/geriatric_safety.py` | Yes (CI Family #10) |
| Guideline gaps | `intelligence/stages/guideline_gaps.py` | Yes (CI Family #12 — governed + RAG) |

---

## Request flow

```
run.py / routes/analyze.py
        │
        ▼
execute_pipeline()              pipeline/orchestrator.py
        │
        ├── workflow.process_input()
        ├── normalization.rxnorm.normalize_medications()
        ├── optimization.costplus_loader.ensure_costplus_products()
        └── reports.generator.build_clinical_report()
              ├── services.safety.*          (engines above)
              ├── services.dosing.*          (renal, hepatic, pediatric, labs)
              ├── services.optimization.*    (guidelines, deprescribing, cost, pill burden)
              ├── collect_pipeline_findings()
              ├── rank_findings()
              ├── build_findings_catalog_from_findings()
              └── build_executive_summary() + public views
```

---

## Repository layout

```
open-rx/
├── run.py
├── requirements.txt
├── data/
│   ├── db/                         # Runtime SQLite (API caches + rules + catalogs)
│   │   ├── openrx_rxnorm_cache.db
│   │   ├── openrx_dailymed_cache.db
│   │   ├── openrx_openfda_cache.db
│   │   ├── openrx_guidelines.db        # Guideline RAG index (built offline)
│   │   ├── openrx_references.db
│   │   └── openrx_dose_rules.db
│   ├── evidence/                   # Partitioned RAG stores (acquisition targets)
│   ├── knowledge_snapshots/        # Governed knowledge + clinical-policy snapshots
│   │   ├── active.json
│   │   ├── policy_snapshots/       # Severity mapping, source hierarchy, conflict policy
│   │   └── snapshots/              # StructuredCriterion bundles
│   ├── reference/                  # Curated JSON (many catalogs retired; governed snapshots authoritative)
│   │   └── evidence_acquisition/
│   └── generated/
├── backend/
│   ├── models/finding.py           # Canonical Finding + Evidence + provenance
│   ├── models/evidence_domains.py  # Domain/source constants + inference
│   ├── services/
│   │   ├── normalization/          # RxNorm, matcher, sig_parser
│   │   ├── evidence/               # DailyMed, openFDA, guideline RAG + acquisition/
│   │   ├── safety/                 # Interactions, allergies, contraindications, …
│   │   ├── dosing/                 # Label engine, renal/hepatic/pediatric, calculators
│   │   ├── optimization/           # Guidelines, deprescribing, cost, formulary
│   │   ├── findings/               # emit, rank, explainability, audit, adapters
│   │   └── reports/                # Generator, formatter, public_view, catalog
│   └── pipeline/
│       ├── orchestrator.py
│       ├── cache.py
│       └── workflow.py
├── scripts/
│   └── build_guideline_index.py
├── tests/
└── docs/
    ├── architecture.md             # This file
    ├── evidence_acquisition.md     # Acquisition tiers, partitions, connectors
    └── patient-input.md
```
Empty placeholder modules from the product spec are **not** created until the feature exists.

---

## Patient input

Reproductive checks and dose-adjustment engines require documented **patient flags** (`pregnant`, `breastfeeding`) and **labs/vitals** (eGFR, Child-Pugh components, weight, height, TDM levels). See [patient-input.md](./patient-input.md) for field names, text phrases, and demo files.

---

## Import paths

Use `backend.services.*` for domain logic and `backend.pipeline.*` for orchestration.

- **`pipeline/`** — orchestration, request cache, input workflow only
- **`services/findings/`** — canonical finding pipeline (emit → rank → present)
- **`services/evidence/`** — external HTTP + SQLite caches + guideline RAG + `acquisition/` registry stub
- **`services/reports/`** — catalog, executive summary, formatter, public API shapes

For product context and MVP scope, see [OpenRx_Product_Spec.md](../OpenRx_Product_Spec.md). For acquisition strategy, see [evidence_acquisition.md](./evidence_acquisition.md).
