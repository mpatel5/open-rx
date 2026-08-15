# Phase 1A — Clinical finding inventory and migration plan

Inventory-only deliverable for merge gate **1A**. No clinical behavior changes. Maps every clinician-facing finding type to its current trigger, recommendation source, evidence source, and migration status against the OpenRx architecture constitution (principle 3: no independently maintained clinical knowledge).

**Date:** 2026-07-24  
**Branch baseline:** `feature/guest-first-patient` (clinician Mission Control / Clinician Home work in progress)

> **Status update (2026-08-15):** This document is a point-in-time inventory. Guideline optimizer
> rules are now `catalog_retired` with source-extracted criteria in production. AGS Beers
> deprescribing criteria (`crit_src_beers_*`) are promoted into
> `snap_2026_08_guideline_taps_combined_v1`. See [production-operations.md](./production-operations.md)
> and [content-expansion-bridge-to-source.md](./content-expansion-bridge-to-source.md) for current state.
> Rows below that still say “Not started” for guideline/deprescribing reflect the 2026-07 audit, not today.

**Detailed removal inventory:** see [`phase-1-hardcoded-clinical-removal-audit.md`](./phase-1-hardcoded-clinical-removal-audit.md) (file/symbol-level table with migration status and "safe to remove" flags).

**Source-first migration plan (authoritative architecture):** see [`phase-1-source-first-migration-plan.md`](./phase-1-source-first-migration-plan.md). The transitional `catalog_importer` + `legacyRuleGates` path is a compatibility bridge only — not the final governed knowledge architecture.

---

## Executive summary

OpenRx today uses a **hybrid engine**: patient-specific execution against **curated JSON catalogs and Python heuristics**, with DailyMed/guideline evidence **attached after** the trigger fires. That satisfies "deterministic before generative" but **violates principle 3** — triggers, thresholds, class memberships, and recommendation prose live in application code or static JSON that nothing forces to track authoritative source updates.

The clearest test (invariant 8): disabling the active knowledge snapshot would **not** stop findings today, because extracted criteria are not yet the unit of truth.

**Recommended migration order:** renal contraindications (1D vertical slice) → interactions → contraindications/allergies → guideline optimizer → deprescribing/geriatric → recommendation registry monitoring templates.

---

## Finding path dependency map

```text
Patient + medications
  → execute_pipeline() / build_clinical_report()
      → Parallel safety engines
          interactions.py          (HARDCODED keywords, ACE_INGREDIENTS, class lists)
          allergies.py             (HARDCODED + DailyMed scan)
          contraindications.py     (curated catalog + label scan)
          dose_adjustment_report   (label threshold parsing)
          pregnancy_dosing.py      (label + MotherToBaby + guideline RAG)
          lactation.py             (label + LactMed + RAG)
          deprescribing.py         (CURATED Beers-style catalog)
          geriatric_safety.py      (CURATED + label)
          duplicate_therapy.py     (RxNorm class overlap — derived logic)
          guideline_optimizer.py   (CURATED guideline_optimizer_rules.json)
      → collect_pipeline_findings() → rank_findings()
      → build_findings_catalog_from_findings()
      → build_recommendation_registry() (+ _MONITORING_FOLLOWUPS templates)
      → build_frontend_summary() → extract_actions() → summary.actions[]
      → frontend clinicalMissionControl.js → Clinical Mission Control UI
```

**LLM boundary:** `generate_action_explanations()` adds `plain_language` only; does not create findings.

**Canonical internal model today:** `backend/models/finding.py` (`Finding` + `Evidence`) → catalog entries. **Not yet** the constitution's `ClinicalFinding` contract (Phase 1B).

---

## Audit table — clinician-facing finding types

| Finding type | Current trigger | Recommendation source | Evidence source | Unsourced clinical content? | Required authoritative source | Classification | Migration status |
|--------------|-----------------|----------------------|-----------------|------------------------------|------------------------------|----------------|------------------|
| Drug–drug interaction | Label sentence scan + `INTERACTION_KEYWORDS`, `ACE_INGREDIENTS`, curated DDI catalog (`interactions.py`) | `clinical_recommendation_text()` rewrites + engine templates | DailyMed / openFDA label excerpts | **Yes** — ingredient sets, keyword lists, severity heuristics in code | DailyMed Drug Interactions section | Hardcoded trigger + attached evidence | Not started |
| Allergy conflict | DailyMed + MedlinePlus label scan; sulfonamide crosswalk (`allergies.py`) | Engine-generated recommendation text | DailyMed, MedlinePlus (supporting) | Partial — matching heuristics, crosswalk JSON | DailyMed (primary) | Source-backed, hardcoded matching logic | Not started |
| Allergy caution | Same pipeline, lower severity | Templates | DailyMed / MedlinePlus | Partial | DailyMed | Source-backed, hardcoded matching | Not started |
| Contraindication (curated) | `contraindication_critical` catalog rules evaluated against patient conditions | Curated `recommendation` field in JSON | Catalog `evidence_defaults` + rule URLs | **Yes** — rule logic and prose in JSON | DailyMed Contraindications | Hardcoded trigger + attached evidence | Not started |
| Contraindication (label) | Label section scan for condition keywords | Parsed label language | DailyMed SPL | Partial — keyword matching in code | DailyMed | Source-backed, not StructuredCriterion | Not started |
| Renal dose adjustment | eGFR vs label-parsed thresholds (`dose_adjustment_report`) | `clinical_recommendation_text()` per-drug rewrites (metformin, simvastatin, etc.) | DailyMed Dosage / Renal sections | **Yes** — per-drug rewrite branches in `clinical_recommendation.py` | DailyMed | Hardcoded trigger + attached evidence | **1D target slice** |
| Hepatic dose adjustment | Child-Pugh / label rules | Label excerpts + overrides catalog | DailyMed + `clinical_dose_overrides` JSON | Partial | DailyMed | Mixed curated + label | Not started |
| Pregnancy safety | Label scan + MotherToBaby + guideline RAG (`pregnancy_dosing.py`) | Mixed templates + retrieved passages | DailyMed, MotherToBaby, guideline RAG | Partial — trimester logic in code | DailyMed + society guideline | Best evidence mix today | Not started |
| Lactation safety | Label scan + LactMed + RAG (`lactation.py`) | Templates + retrieved records | DailyMed, LactMed, RAG | Partial | DailyMed + LactMed | Source-backed, not StructuredCriterion | Not started |
| Guideline optimizer gap | `guideline_optimizer_rules.json` — condition routes, absent drug classes, calculator gates | **Curated JSON `recommendation` prose** | Generic society URLs in `evidence_defaults` | **Yes** — full rule in JSON | Guideline RAG (authoritative text) | Hardcoded trigger + rec text | Not started |
| Guideline adherence (legacy) | `guidelines.py` condition keywords | Engine text | Guideline references | **Yes** | Guideline RAG | Curated routing | Not started |
| Deprescribing (Beers-style) | `deprescribing_rules` catalog — age, drug lists | Curated `recommendation` in JSON | AGS Beers / STOPP URLs | **Yes** | Guideline / label criteria | Curated catalog | Not started |
| Geriatric safety | `geriatric_safety_rules` + label scan | Curated + label | Mixed | **Yes** | Guideline / label | Curated catalog | Not started |
| Duplicate therapy | RxNorm therapeutic class overlap (`duplicate_therapy.py`) | Derived clinical logic text | Minimal / derived | **Yes** — class logic in code | Label or guideline class rules | Hardcoded logic | Not started |
| Recommendation registry (REC-###) | `build_recommended_regimen()` care plan | `_MONITORING_FOLLOWUPS` static templates ("Repeat INR", etc.) | Partial from regimen plan | **Yes** — template list in Python | DailyMed monitoring sections | Hardcoded rec text | Not started |
| Therapeutic alternatives | `therapeutic_alternatives.json` catalog | Curated lists | Limited | **Yes** | Guideline / formulary | Hardcoded catalogs | Not started |
| Cost optimization | Cost Plus / pricing service (`cost.py`) | Service output | Pricing APIs | Partial — savings not in `summary.actions` | External pricing (traceable) | Separate pipeline | Parallel track |
| Patient education (MedlinePlus) | Retrieved for patient report | Patient-facing copy | MedlinePlus | N/A (education only) | MedlinePlus | Patient-education only | OK for patient channel |
| LLM plain-language explanations | Existing actions | LLM paraphrase | Attached to actions | Risk if exceeds source | Must not invent findings | Explanation layer | Gate in Phase 1B |

---

## Classification legend

| Classification | Meaning |
|----------------|---------|
| **Source-derived and fully traceable** | Trigger, threshold, and recommendation all resolve to a versioned source excerpt |
| **Source-backed but hardcoded recommendation text** | Evidence attached; wording authored in code/templates |
| **Hardcoded trigger + attached evidence** | Rule logic in Python/JSON; evidence linked post hoc |
| **Unsupported or orphaned** | Surfaces to clinician without adequate evidence |
| **Patient-education only** | MedlinePlus / patient channel; must not drive clinician stop/start alone |

---

## Constitution gap analysis

| Principle / invariant | Current state |
|----------------------|---------------|
| P1 Patient-first | ✅ Clinician opens patient → Mission Control (Phase 2–3) |
| P2 Deterministic before generative | ✅ Findings from pipeline; LLM explains only |
| P3 No independently maintained clinical knowledge | ❌ Catalogs, ingredient lists, monitoring templates, optimizer rules |
| P4 Evidence before recommendation | ⚠️ Evidence often present; triggers not source-governed |
| P5 Explainability by default | ⚠️ Audit metadata on `Finding`; not yet `ClinicalFinding` contract |
| P6 One patient, one workspace | ✅ Mission Control canonical post-analysis |
| P7 Frontend never computes findings | ✅ Maps `summary.actions`; metrics derived from same list |
| I7 Actions record `analysisId` | ❌ Accept/Modify/Dismiss local UI only |
| I8 Disable snapshot → zero findings | ❌ No knowledge snapshot governance |
| I9 Extracted criteria validated before production | ❌ No StructuredCriterion lifecycle |
| I10 Supersede creates new version | ❌ Catalog overwrites in place |

---

## Files containing independently maintained clinical knowledge

| Location | Content type |
|----------|--------------|
| `data/reference/guideline_routes/guideline_optimizer_rules.json` | Disease-treatment rules, recommendations, severity |
| `data/reference/contraindications/` (critical catalog) | Contraindication rules |
| `data/reference/deprescribing/` | Beers-style rules |
| `data/reference/curated_drug_interactions.json` | DDI catalog |
| `data/reference/geriatric_safety/` | Geriatric rules |
| `data/reference/therapeutic_alternatives.json` | Alternative drug lists |
| `data/reference/clinical_dose_overrides.json` | Dose override rules |
| `backend/services/safety/interactions.py` | `ACE_INGREDIENTS`, keyword lists |
| `backend/services/reports/recommendation_engine.py` | `_MONITORING_FOLLOWUPS` |
| `backend/services/reports/clinical_recommendation.py` | Per-drug recommendation rewrites |
| `backend/services/reports/evidence_provenance.py` | Drug-pair certainty tiers (`_DEFINITIVE_CRITICAL_PAIRS`, etc.) |
| `backend/services/evidence/condition_router.py` | Condition routing keywords |
| `backend/engine_defaults.py` | Heuristic clinical defaults |

**Acceptable generic infrastructure (keep):** expression-tree evaluator (Phase 1C), evidence retrieval, RxNorm normalization, **clinical-policy snapshot loaders** (severity/conflict policy content lives in `data/knowledge_snapshots/policy_snapshots/`, not Python), provenance validation, catalog merge/ranking execution.

---

## Proposed migration plan (Phases 1B–1F)

### 1B — Canonical contracts + evidence gate (report-only)
- Add `ClinicalFinding`, `ClinicalEvidence`, `ClinicalRecommendation`, `PatientFactReference`, `ClinicalCode`, `AnalysisVersion`
- Run evidence gate in **report-only** mode on every analysis; expose `evidence_gate` observability block
- Dual-write: legacy `summary.actions` unchanged; add `clinical_findings` + `analysis_version`

### 1C — Knowledge ingestion and validation
- `StructuredCriterion`, `CriterionExpression`, lifecycle states, snapshot promotion
- Ingestion pipeline: DailyMed → extracted criteria → validation queue

### 1D — Vertical slice: renal contraindications
```text
DailyMed label → extracted criterion → validation → generic evaluator → ClinicalFinding → Mission Control
```
- Production snapshot: `data/knowledge_snapshots/snapshots/snap_2026_07_renal_v1/` (`crit_metformin_egfr30` + DailyMed evidence)
- Parity tests vs current `dose_adjustment_report` / metformin eGFR path (`tests/test_phase1d_renal_parity.py`)
- Parallel mode attaches `renal_slice_parity` to pipeline payload when `OPENRX_GOVERNED_PARALLEL=1`
- Activate for validation: set `active_snapshot_id` to `snap_2026_07_renal_v1` in `data/knowledge_snapshots/active.json`
- Do not remove legacy path until parity confirmed

### 1E — Vertical slice: drug interactions (in progress)
```text
DailyMed label → extracted criterion → validation → generic evaluator → ClinicalFinding
```
- Production snapshot: `snap_2026_07_interactions_v1` (`crit_warfarin_nsaid_bleeding`)
- Parity tests: `tests/test_phase1e_interaction_parity.py`
- Parallel mode reports `governed_slice_parity.interaction_warfarin_nsaid`
- Legacy interaction engine unchanged until parity confirmed

### 1E — Vertical slice: contraindications (in progress)
```text
DailyMed label → extracted criterion → validation → generic evaluator → ClinicalFinding
```
- Production snapshot: `snap_2026_07_contraindications_v1` (`crit_ace_inhibitor_pregnancy`)
- Parity tests: `tests/test_phase1e_contraindication_parity.py`
- Parallel mode reports `governed_slice_parity.contraindication_ace_pregnancy`
- Legacy contraindication engine unchanged until parity confirmed

### 1E — Domain-by-domain
Interactions → contraindications → allergies → hepatic → pregnancy/lactation → guideline optimizer → deprescribing → geriatric → duplicate therapy → cost

### 1F — Retire legacy
- Remove curated catalogs only after parity + regression + safety review per domain
- Retire `clinical_recommendation.py` per-drug rewrites when `clinicianPrompt` comes from sourceAction + patientApplication

---

## Frontend clinician surface (Phase 2 gaps vs constitution)

| Requirement | Status |
|-------------|--------|
| Consume `ClinicalFinding[]` | ❌ Uses `summary.actions` via `clinicalMissionControl.js` |
| Render `recommendation.clinicianPrompt` verbatim | ❌ Uses `plain_language` / `action` |
| Record `analysisId` on mutations | ❌ Local state only |
| Source conflict UI | ❌ Not implemented |
| Patient status from documented source | ❌ Inferred "Stable" in adapter |
| Missing data ≠ zero risk | ⚠️ Partial |

**Patient-facing boundary:** No patient routes modified by clinician work (confirmed).

---

## Test coverage map (Phase 1 constitution tests)

| # | Test theme | Existing coverage | Gap |
|---|------------|-------------------|-----|
| 1 | Patient-specific trigger required | Partial (`validate_finding`) | Evidence gate (1B) |
| 2 | DailyMed/guideline evidence for clinician recs | `test_evidence_validation.py` | Gate enforcement |
| 3 | MedlinePlus education-only | Partial in allergies | Gate rule |
| 4 | Evidence provenance fields | `test_evidence_provenance.py` | `ClinicalEvidence` contract |
| 5 | clinicianPrompt within source support | None | Phase 1B wording builder |
| 6–22 | Remaining constitution tests | Sparse | Phases 1C–1F |

---

## Next merge gate

**Phase 1B** (in progress): canonical models, `AnalysisVersion`, evidence gate report-only, `clinical_findings` on API summary. Review gate report metrics before enabling enforce mode.
