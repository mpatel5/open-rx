# Clinical Intelligence migration report

**Branch:** `feature/clinical-intelligence`  
**Architecture roadmap:** [openrx-architecture-roadmap.md](./openrx-architecture-roadmap.md)  
**Phase 1 (CI migration):** ✅ Complete — families 1–11  
**Phase 2 (Guideline intelligence):** ✅ Complete — repository, indexing, routing, Family #12, legacy optimizer retirement (`bf48753`, `dca6ae1`)  
**Phase 3 (Evidence-derived CI):** Phase 3.1 ✅ complete (`v0.9.0-governed-runtime`); Phase 3.2+ per [openrx-completion-charter.md](./openrx-completion-charter.md)  
**Slice 1 rollback tag:** `clinical-intelligence-slice1-complete` → `30856aa`

## Migration dashboard

The canonical platform map for CI-owned finding families lives in
`backend/services/intelligence/registry.py` (`CLINICAL_INTELLIGENCE_REGISTRY`).
Documentation and architectural tests derive family membership from that registry — do not
maintain a second manually curated list of the same twelve families.

<!-- CI_REGISTRY_TABLE -->

| Family | CI producer | Legacy disabled | Legacy removed | Shared utils extracted |
|--------|-------------|-----------------|----------------|------------------------|
| Allergies | ✅ | ✅ | ✅ | ✅ |
| Duplicate therapy | ✅ | ✅ | ✅ | ✅ |
| Contraindications | ✅ | ✅ | ✅ | ✅ |
| Interactions | ✅ | ✅ | ✅ | ✅ |
| Renal dose adjustments | ✅ | ✅ | ✅ | ✅ |
| Hepatic dosing | ✅ | ✅ | ✅ | ✅ |
| Pregnancy dose adjustments | ✅ | ✅ | ✅ | ✅ |
| Reproductive safety | ✅ | ✅ | ✅ | ✅ |
| Lactation medication guidance | ✅ | ✅ | ✅ | ✅ |
| Geriatric safety | ✅ | ✅ | ✅ | ✅ |
| Deprescribing | ✅ | ✅ | ✅ | — |
| Guideline gaps / optimization | ✅ | ✅ | ✅ | — |
| Therapeutic alternatives | Family #13 | ✅ | ✅ |

**Phase 2 complete.** **Phase 3.1 complete.** **Phase 3.2 complete.** **Phase 3.3–3.5 in progress** — see [knowledge-management-ui.md](./knowledge-management-ui.md), [recommendation-governance.md](./recommendation-governance.md), [content-expansion-bridge-to-source.md](./content-expansion-bridge-to-source.md).

For each retired dose family (renal, hepatic, pregnancy dose), describe status as:

- Production ownership migrated ✅
- Governed knowledge migration partial ⏳
- Legacy producer deletion pending ⏳

| Component | Legacy | New Pipeline | Parity | Legacy Removed |
|-----------|--------|--------------|--------|----------------|
| Pregnancy CI (governed slice) | ✅ | ✅ | ✅ | ❌ |
| Infer graph (`clinical_infer_v1`) | — | ✅ | Partial | — |

**Alternative Engine:** scaffold complete under `backend/services/alternatives/`; **not wired** to `generator.py`. Infer may set `triggers_alternative_engine: true` on findings; execution is intentionally deferred.

---

## Finding Ownership and Legacy Retirement

This section is the governing document for the remainder of the migration.

### Core rule

**Every clinical finding has exactly one designated producer.**

A producer is the code path that is authoritative for emitting a finding. Two systems must never compete to produce the same finding in production output.

The **unit of deletion is the producer of a finding**, not necessarily the source file. For example, `contraindications.py` is not "the pregnancy module" — it currently produces many contraindication findings. Only the ACE-inhibitor-in-pregnancy slice has migrated; deleting the entire file would remove unmigrated functionality.

### Ownership transition

When a finding family migrates:

1. **Clinical Intelligence** becomes the designated producer.
2. **Legacy stops emitting** that finding (not merely deduped at merge time).
3. **Reports continue unchanged** — same finding IDs, severity, and clinical meaning.
4. **Parity tests** verify the transition before legacy emission is disabled.
5. **Legacy implementation for that finding** is removed once nothing references it.

```
Parity complete → Legacy disabled for finding → Parity re-verified → Legacy code removed → Full suite
```

### Deletion checklist

Do **not** delete legacy code until **all** items are true for that finding family:

| # | Criterion |
|---|-----------|
| 1 | The new pipeline reproduces all existing behavior for that finding family |
| 2 | Existing tests pass unchanged |
| 3 | Parity tests pass (legacy vs new, then new-only after legacy disabled) |
| 4 | Clinical Intelligence is the **only** producer in production output |
| 5 | Legacy path no longer emits that finding |
| 6 | Nothing imports the legacy code path for that finding |
| 7 | `generator.py` uses only the new pipeline for that finding family |
| 8 | No configuration or registry still references the legacy path |

Then: remove legacy code → run full suite → commit.

**Do not wait** until the entire migration is finished. Delete per finding family as soon as the checklist is complete.

**Do not delete** shared infrastructure (`governed_evaluator.py`, DailyMed cache, `LegacyClinicalAdapter`) until every consumer has migrated. Extract reusable pieces into the new pipeline first; delete shared modules when imports reach zero.

### Finding ownership registry

The canonical registry is `CLINICAL_INTELLIGENCE_REGISTRY` in
`backend/services/intelligence/registry.py`. Each entry records:

- `finding_family`
- `producer_module`
- `stage_module`
- `report_attribute`
- `engine` (`clinical_intelligence`)

Call `validate_clinical_intelligence_registry()` from tests or diagnostics to verify wiring.
`render_registry_markdown_table()` generates the platform map for documentation regression tests.

Remaining unmigrated finding producers:

| Finding family | Criterion / signal | Designated producer | Legacy module (today) | Parity | Legacy disabled | Legacy removed |
|----------------|-------------------|---------------------|----------------------|--------|-----------------|----------------|
| Therapeutic alternatives | curated swaps | Family #13 (`clinical_recommendations`) | `recommendations/producer.py` | `clinical_recommendations_report` | ✅ | ✅ |
| Inferred: CNS fall risk | `infer_cns_depressant_fall_risk` | Clinical Intelligence (Infer) | — | Partial | N/A | N/A |
| Inferred: AKI risk triple | `infer_aki_risk_triple` | Clinical Intelligence (Infer) | — | Partial | N/A | N/A |
| Inferred: actionable alternative | `infer_actionable_alternative` | Clinical Intelligence (Infer) | — | Partial | N/A | N/A |

**Legend:** ✅ complete · ⏳ in progress · ❌ not started · — not applicable

### What "legacy disabled" means

| State | Meaning |
|-------|---------|
| ❌ | Legacy still emits this finding; may be the only producer |
| ⏳ | New pipeline produces finding; legacy still emits but output is deduped at merge (transitional — **not done**) |
| ✅ | Legacy no longer emits this finding; Clinical Intelligence is sole producer |

Target state for every migrated row: **Legacy disabled = ✅**, then remove legacy code paths.

### Migration order (recommended)

Migrate vertically by finding family. Delete legacy code for each family immediately after the deletion checklist passes.

1. **Allergies** — ✅ legacy removed (`clinical/allergy_detection.py`)
2. **Duplicate therapy** — ✅ legacy removed (`clinical/duplicate_therapy_detection.py`)
3. **Interactions** — ✅ legacy removed (`knowledge/interaction_*`, `clinical/interaction_detection.py`)
4. **Contraindications** — ✅ legacy removed (`knowledge/contraindication_*`, `clinical/contraindication_detection.py`)
5. **Renal dose adjustments** — ✅ legacy removed (`knowledge/renal_dosing_*`, `clinical/renal_function.py`, `clinical/renal_dosing_detection.py`)
6. **Hepatic dosing** — ✅ legacy removed (`knowledge/hepatic_dosing_*`, `clinical/hepatic_context.py`, `clinical/hepatic_dosing_detection.py`)
7. **Pregnancy dose adjustments** — ✅ legacy removed (`knowledge/pregnancy_dosing_*`, `clinical/pregnancy_context.py`, `clinical/pregnancy_dosing_detection.py`)
8. **Lactation medication guidance** — ✅ legacy removed (`knowledge/lactation_*`, `clinical/lactation_context.py`, `clinical/lactation_detection.py`)
9. **Reproductive safety** — ✅ legacy removed (`knowledge/reproductive_safety_*`, `clinical/reproductive_safety_context.py`, `clinical/reproductive_safety_detection.py`)
10. **Geriatric safety** — ✅ legacy removed (`knowledge/geriatric_*`, `clinical/geriatric_context.py`, `clinical/geriatric_detection.py`); `backend/services/safety/` deleted

**Generator cleanup (Milestone A):** transition scaffolding removed — CI is sole source for retired families; generator reads reports directly from `ClinicalIntelligenceResult`.

**Completed post-sprint:**
11. **Deprescribing** — ✅ CI Family #11; synthesizes from upstream CI findings.
12. **Guideline gaps** — ✅ CI Family #12; consumes governed corpus via condition-routed RAG (`bf48753`, `dca6ae1`).

**Phase 3:**
13. **Therapeutic alternatives** — Family #13; consumes findings, guidelines, contraindications, cost, formulary.

### Architecture (steady state — Phase 2 complete)

```
Knowledge Layer
        ↓
Clinical Intelligence Families (1–12)
        ↓
Merge
        ↓
Policy Engine
        ↓
Clinical Findings
        ↓
Optimization scoring + Therapeutic alternatives (Phase 3)
        ↓
Reports / API
```

Guideline evidence: Repository → evidence packages → embeddings → condition-routed retrieval → CI Family #12 → findings.

### Anti-pattern to avoid

```
New Pipeline + Legacy Engine + Compatibility Adapter + Feature Flag + Parity Test
```

…for every domain indefinitely. Every bug with two implementations slows development. Migrate one finding family, disable legacy emission, delete legacy path, move on.

---

## Slice 1 — Architecture skeleton (complete)

Behaviorally compatible milestone — tagged `clinical-intelligence-slice1-complete`.

### What changed

- Added immutable `KnowledgeRecord` and `KnowledgeBundle` (`backend/models/knowledge_record.py`)
- Added `FindingExplanation` explainability contract (`backend/models/finding_explanation.py`)
- Added `ReasoningGraph` model for Infer stage (`backend/models/reasoning_graph.py`)
- Added consumer-agnostic `KnowledgeLayer` with `KnowledgeQuery` API
- Extracted `PolicyEngine` wrapping governed policy snapshots and `rank_findings`
- Added `ClinicalIntelligencePipeline` with stages: Normalize → Calculate → Resolve Knowledge → Match/Compare (legacy adapter) → Merge → Infer
- Wired `build_clinical_report()` through pipeline + policy without changing legacy engine execution

### Migration status (Slice 1)

| Component | Status |
|-----------|--------|
| Knowledge Layer | Operational (DailyMed label sections, RxNorm identity) |
| Clinical Intelligence Pipeline | Operational (legacy adapter underneath) |
| Policy Engine | Extracted from generator |
| ReasoningGraph | Model implemented |
| Infer | Implemented in Slice 3 (`clinical_infer_v1`) |
| Alternative Engine | Scaffold complete (Slice 4); not wired to production |
| Legacy engines | Still active via `LegacyClinicalAdapter` |

### Remaining legacy components

- `backend/services/recommendations/` — Family #13 producer, report builder, legacy apply helpers
- `backend/services/optimization/therapeutic_alternatives.py` — catalog rule engine (retained for parity; attach helpers deprecated)
- `backend/services/knowledge/governed_evaluator.py` — criteria evaluation (Match/Compare core; Phase 3 expansion)
- `guideline_optimizer_rules.json` — comparison catalog (retained until governed criteria replace it)
- `guideline_optimizer.py` — optimization **scoring** only (not a finding producer)

---

## Slice 2 — Generic Match/Compare (complete)

- Pregnancy contraindication (`crit_ace_inhibitor_pregnancy`) via Match/Compare
- Warfarin + NSAID interaction (`crit_warfarin_nsaid_bleeding`) via Match/Compare
- Parity verified against legacy paths (`test_phase1e_*_parity.py`, `test_clinical_intelligence_slice2.py`)

---

## Slice 3 — Infer reasoning graph (complete)

- Governed graph: `data/knowledge_snapshots/infer_graphs/clinical_infer_v1.json`
- Patterns: CNS depressant fall risk, CKD+NSAID+ACE AKI risk, actionable-alternative signal
- Evaluator: `backend/services/intelligence/infer_graph.py`

---

## Slice 4 — Alternative Engine (scaffold complete)

Workflow implemented but **not connected** to report generation:

```
Finding → triggers_alternative_engine = true → (no execution yet)
```

Review contracts and safety-screening path before wiring into `generator.py`.

---

## Next development milestone (Phase 3)

1. **Governed guideline criteria** — extract executable criteria from indexed evidence; replace `guideline_optimizer_rules.json` progressively.
2. **CI Family #13 — Therapeutic alternatives** — wire `backend/services/alternatives/` into generator.
3. **Knowledge management UI** — operational interface for guideline uploads, review, versioning, and ingestion status.

See [openrx-architecture-roadmap.md](./openrx-architecture-roadmap.md).

---

## Test results

| Suite | Result |
|-------|--------|
| Guideline gaps parity + retirement | `test_guideline_gaps_parity.py`, `test_guideline_gaps_legacy_removal.py`, `test_guideline_gaps_governed_runtime.py` |
| Guideline migration registry | `test_guideline_migration_registry.py` |
| CI registry (12 families) | `test_clinical_intelligence_registry.py` |
| Full `tests/` | **1478+ passed** (3 pre-existing DailyMed label failures; 8 skipped; 1 xfail) |

### Post-cutover cleanup (2026-07-31)

Removed transitional catalog-bridge parity tests that were permanently skipped after
zero-legacy cutover. See [`governed-guideline-migration-coverage.md`](./governed-guideline-migration-coverage.md#post-cutover-test-hygiene-2026-07-31).
