# Clinical Intelligence migration report

**Branch:** `feature/clinical-intelligence`  
**Slices completed:** 1–4 (architecture, Match/Compare workflows, Infer graph, Alternative Engine scaffold)  
**Status:** Slice 5 registry + Slice 6 ingest tooling added; legacy engines still active  
**Slice 1 rollback tag:** `clinical-intelligence-slice1-complete` → `30856aa`

## Migration dashboard

The canonical platform map for CI-owned finding families lives in
`backend/services/intelligence/registry.py` (`CLINICAL_INTELLIGENCE_REGISTRY`).
Documentation and architectural tests derive family membership from that registry — do not
maintain a second manually curated list of the same ten families.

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
| Deprescribing | ⏳ stage wired | ❌ | ❌ | — |
| Guideline optimization | ❌ | ❌ | ❌ |
| Therapeutic alternatives | Scaffold | ❌ | ❌ |

**Next up:** deprescribing → guidelines → alternatives (all consume stable CI findings).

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

Unmigrated families (still legacy producers):

| Finding family | Criterion / signal | Designated producer | Legacy module (today) | Parity | Legacy disabled | Legacy removed |
|----------------|-------------------|---------------------|----------------------|--------|-----------------|----------------|
| Deprescribing | `category: deprescribing` | CI stage wired ⏳ (empty report; legacy producer active) | `optimization/deprescribing.py` | — | ❌ | ❌ |
| Guideline gaps / optimization | `guideline_gap`, `guideline_optimization` | Legacy | `guideline_optimizer.py`, governed | — | ❌ | ❌ |
| Therapeutic alternatives | curated swaps | Legacy (scaffold: Alternative Engine) | `therapeutic_alternatives.py` | — | ❌ | ❌ |
| Inferred: CNS fall risk | `infer_cns_depressant_fall_risk` | Clinical Intelligence (Infer) | — | Partial | N/A | N/A |
| Inferred: AKI risk triple | `infer_aki_risk_triple` | Clinical Intelligence (Infer) | — | Partial | N/A | N/A |
| Inferred: actionable alternative | `infer_actionable_alternative` | Clinical Intelligence (Infer) | — | Partial | N/A | N/A |

**Legend:** ✅ complete · ⏳ in progress (parity or merge dedupe only — legacy still emits) · ❌ not started · — not applicable

⏳ on **Designated producer** for pregnancy CI and warfarin–NSAID means: generic Match/Compare produces the finding and merge prefers it, but legacy engines still run and still emit — **not deletion-ready**.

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

**Post-sprint roadmap:**
11. **Deprescribing** — synthesizes from migrated findings (duplicate therapy, interactions, renal/hepatic dosing, geriatric).
12. **Guideline optimization** — operates over stable CI findings + patient facts.
13. **Therapeutic alternatives** — last; consumes findings, guidelines, contraindications, cost, formulary. Not another reasoning engine.

### Architecture (target steady state)

```
Knowledge Layer
        ↓
Clinical Intelligence Families
        ↓
Merge
        ↓
Policy Engine
        ↓
Clinical Findings
        ↓
Optimization (deprescribing, geriatrics, guidelines)
        ↓
Alternatives
        ↓
Reports / API
```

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

- `backend/services/safety/*` — interactions, allergies, contraindications, duplicate therapy
- `backend/services/optimization/*` — deprescribing, guideline optimizer, therapeutic alternatives
- `backend/services/knowledge/governed_evaluator.py` — criteria evaluation (becoming Match/Compare core)
- Curated JSON catalogs under `data/reference/`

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

## Next development milestone

**Legacy Retirement Sprint** — turn eight **Legacy removed ⏳** into **✅** per [Legacy Retirement Sprint](#legacy-retirement-sprint-current-milestone).

After sprint: geriatrics → deprescribing → guideline optimization → therapeutic alternatives.

---

## Test results

| Suite | Result |
|-------|--------|
| `test_clinical_intelligence_slice1.py` | 5 passed |
| `test_clinical_intelligence_slice2.py` | 3 passed |
| `test_clinical_intelligence_slice3.py` | 4 passed |
| `test_clinical_intelligence_slice4.py` | 2 passed |
| Full `tests/` | **1124 passed**, 0 failed, 6 skipped, 1 xfailed (pre-existing) |

### Pre-existing failure

- `tests/test_provenance_policy.py::test_source_extracted_requires_complete_provenance`

Confirmed failing on base commit `bdc906d` and on branch HEAD.
