# Hardcoded clinical knowledge removal audit

Companion to [`phase-1a-clinical-audit.md`](./phase-1a-clinical-audit.md). Inventory of every independently maintained clinical artifact in production paths, with migration status per the constitution removal protocol:

1. Add to audit → 2. Identify authoritative source → 3. Map to `StructuredCriterion` → 4. Validate → 5. Parallel run → 6. Compare → 7. Remove legacy only after parity

**Safe to remove now?** — Always **No** until row's migration tests pass, unless marked *infrastructure* (generic policy, not clinical knowledge).

**Governed mode:** Set `OPENRX_REQUIRE_GOVERNED_KNOWLEDGE=1` to disable legacy clinical emitters. With no active snapshot (`data/knowledge_snapshots/active.json`), invariant 8 applies: zero findings/recommendations/metrics.

> **Status update (2026-08-15):** Guideline optimizer catalog rows are `catalog_retired` in production.
> Three AGS Beers deprescribing criteria are source-extracted and live in
> `snap_2026_08_guideline_taps_combined_v1` (see [content-expansion-bridge-to-source.md](./content-expansion-bridge-to-source.md)).
> The curated `deprescribing_rules.json` / `geriatric_safety_rules.json` catalogs may still exist as
> bridge/legacy artifacts — treat “Not started” rows in §5 as historical unless a row is explicitly
> updated below. Default active snapshot is no longer `snap_2026_07_clinical_v1`.

---

## 1. Drug interactions

| File | Symbol / line | Hardcoded clinical content | Domain | Production path | Authoritative source | StructuredCriterion type | Migration status | Tests | Safe to remove? |
|------|---------------|---------------------------|--------|-----------------|---------------------|--------------------------|------------------|-------|-----------------|
| `backend/services/safety/interactions.py` | `ACE_INGREDIENTS` L30 | ACE inhibitor ingredient set for RAAS stacking | Interaction | `check_interactions` → `generator._run_regimen_safety_checks` | DailyMed Drug Interactions | `drug_interaction` | Not started | — | No |
| `backend/services/safety/interactions.py` | `THIAZIDE_INGREDIENTS`, `ARB_INGREDIENTS` L35–39 | Class membership for combination rules | Interaction | Same | DailyMed | `drug_interaction` | Not started | — | No |
| `backend/services/safety/interactions.py` | `ANTICOAGULANT_INGREDIENTS`, `TMP_SMX_INGREDIENTS` L673+ | Ingredient-specific interaction heuristics | Interaction | Same | DailyMed | `drug_interaction` | Not started | — | No |
| `backend/services/safety/interactions.py` | `_apply_label_severity_overrides` | Keyword-based severity bumps | Interaction severity | Same | DailyMed label strength language | `drug_interaction` + severity policy | Not started | — | No |
| `backend/services/safety/interactions.py` | `INTERACTION_KEYWORDS` (throughout) | Mechanism keyword → action mapping | Interaction | Same | DailyMed | `drug_interaction` | Not started | `test_curated_interactions.py` (legacy) | No |
| `data/reference/interactions/curated_drug_interactions.json` | `pairs[]` | Manually maintained DDI pairs, severity, monitoring | Interaction | Loaded via `curated_interactions.py` / label overlay | DailyMed | `drug_interaction` | Not started | `test_curated_interactions.py` | No |
| `backend/services/safety/curated_interactions.py` | `_STATIN_INGREDIENTS`, CYP3a4 class logic | Statin + CYP3A4 inhibitor rules | Interaction | Label scan overlay | DailyMed | `drug_interaction` | Not started | — | No |
| `backend/services/reports/interaction_copy.py` | `_CCB_TOKENS`, `_PPI_TOKENS`, `_ANTICOAGULANTS` | Per-drug recommendation rewrites for pairs | Interaction rec text | `medication_optimization_plan` | DailyMed excerpts | `drug_interaction` | Not started | — | No |
| `backend/services/reports/interaction_registry.py` | `severity="high"` L245 | Hardcoded severity on registry rows | Interaction severity | `recommendation_registry` | Source strength policy | severity policy only | Not started | — | No |
| `backend/services/findings/source_strength_policy.py` | `map_source_strength_to_severity` | Policy loader — executes active clinical-policy snapshot | Severity execution | `clinical_findings` bundle | `policy_snapshots/*.json` | N/A (loader) | Implemented | `test_policy_snapshot.py` | **No — loader only** |
| `backend/services/findings/source_conflict_policy.py` | `classify_source_agreement` | Policy loader — executes conflict policy from snapshot | Conflict resolution | Finding builder | `policy_snapshots/*.json` | N/A (loader) | Implemented | `test_policy_snapshot.py` | **No — loader only** |
| `data/knowledge_snapshots/policy_snapshots/clinical_policy_v1.json` | `severity_mapping`, `source_hierarchy` | Governed severity + hierarchy + conflict policy | Clinical policy | Active via `active_policy_snapshot_id` | Governance process | policy snapshot | **Active artifact** | `test_policy_snapshot.py` | **No — this IS the policy** |
| `backend/services/reports/evidence_provenance.py` | `_DEFINITIVE_CRITICAL_PAIRS`, `_CCB_TOKENS`, etc. L167+ | **Legacy** drug-pair certainty / conflict logic in code | Interaction + conflict | Confidence scoring | → policy snapshot | `source_conflict` policy | **Migrate to policy snapshot** | `test_evidence_provenance.py` | No |

---

## 2. Contraindications & allergies

| File | Symbol / line | Hardcoded clinical content | Domain | Production path | Authoritative source | StructuredCriterion type | Migration status | Tests | Safe to remove? |
|------|---------------|---------------------------|--------|-----------------|---------------------|--------------------------|------------------|-------|-----------------|
| `data/reference/contraindications/critical_contraindication_rules.json` | `rules[]` | Drug-condition CI mappings + recommendation prose | Contraindication | `contraindications._evaluate_curated_rules` | DailyMed Contraindications | `contraindication` | Not started | `test_evidence_validation.py` | No |
| `backend/services/safety/contraindications.py` | `_evaluate_curated_rules`, `_med_matches_curated_rule` | Curated catalog evaluation | Contraindication | `check_contraindications` | DailyMed | `contraindication` | Not started | — | No |
| `backend/services/safety/contraindications.py` | Label keyword scan | Condition keyword matching in SPL text | Contraindication | Same | DailyMed | `contraindication` | Not started | — | No |
| `backend/services/safety/allergies.py` | Sulfonamide crosswalk, class logic | Allergy cross-reactivity without snapshot | Allergy | `check_allergy_conflicts` | DailyMed + terminology | `allergy_conflict` | Not started | `test_allergy_conflicts.py` | No |
| `data/reference/contraindications/pregnancy_dose_rules.json` | `rules[]` | Pregnancy dose restrictions | Pregnancy | `pregnancy_dosing.py` | DailyMed + MotherToBaby | `pregnancy_contraindication` | Not started | `test_phase1_increments.py` | No |
| `data/reference/contraindications/lactation_rules.json` | `rules[]` | Lactation contraindications | Lactation | `lactation.py` (legacy path) | DailyMed + LactMed | `lactation_contraindication` | Not started | — | No |
| `backend/services/dosing/label_engine.py` | `load_contraindication_critical_catalog` L667 | Curated CI fallback in dose engine | Contraindication | Dose adjustment | DailyMed | `contraindication` | Not started | — | No |

---

## 3. Renal, hepatic, dosing & monitoring

| File | Symbol / line | Hardcoded clinical content | Domain | Production path | Authoritative source | StructuredCriterion type | Migration status | Tests | Safe to remove? |
|------|---------------|---------------------------|--------|-----------------|---------------------|--------------------------|------------------|-------|-----------------|
| `backend/services/reports/clinical_recommendation.py` | `_rewrite_renal_recommendation` L46+ | Per-drug rewrites (metformin, simvastatin, allopurinol, spironolactone) | Renal dose rec text | `extract_actions` / catalog | DailyMed Dosage | `renal_contraindication` / `renal_dose_adjustment` | Not started | — | No |
| `backend/services/reports/clinical_recommendation.py` | `_rewrite_contraindication`, `_rewrite_interaction` | Template clinical phrases | Rec text | Same | DailyMed | various | Not started | — | No |
| `data/reference/catalogs/clinical_dose_overrides.json` | `rules[]` | Hepatic/renal dose override thresholds | Dosing | `override_engine`, dose reports | DailyMed | `renal_dose_adjustment` / `hepatic_dose_adjustment` | Not started | — | No |
| `backend/services/dosing/patient_labs.py` | `RENAL_DOSE_INGREDIENTS`, `TDM_LAB_INGREDIENTS` L39+ | Which meds trigger renal/TDM lab gaps | Monitoring routing | `assess_lab_gaps` | DailyMed monitoring sections | `monitoring_requirement` | Not started | — | No |
| `backend/services/reports/monitoring_care_plan.py` | `MED_MONITORING` L5+ | Per-drug monitoring schedules (warfarin INR, metformin eGFR, etc.) | Monitoring | `build_monitoring_care_plan` → registry | DailyMed | `monitoring_requirement` | Not started | — | No |
| `backend/services/reports/monitoring_care_plan.py` | `_immediate_actions` L80+ | Hardcoded "Discontinue ibuprofen", "Initiate empagliflozin" | Treatment rec | Same | Guideline + DailyMed | `guideline_gap` | Not started | — | No |
| `backend/services/reports/recommendation_engine.py` | `_MONITORING_FOLLOWUPS` L100+ | "Repeat INR", "Repeat potassium", trigger_med rules | Monitoring rec | `build_recommendation_registry` | DailyMed monitoring | `monitoring_requirement` | Not started | — | No |
| `backend/services/reports/recommendation_engine.py` | `_GENERIC_PROFILES`, `_CONTINUE_THERAPY_PROFILES` L35+ | Per-drug expected benefit, risk, monitoring | Rec enrichment | Same | DailyMed | various | Not started | — | No |
| `backend/services/reports/recommendation_engine.py` | `_infer_priority` L194+ | `generic == "spironolactone"` priority rules | Severity/priority | Same | Source strength policy | severity policy | Not started | — | No |
| `backend/services/reports/shared_decision_making.py` | `_RECOMMENDATION_PROFILES` L18+ | Per-medication SDM profiles | Rec text | SDM report | DailyMed / guideline | various | Not started | — | No |
| `backend/engine_defaults.py` | `RXCLASS_KEYWORDS` | Drug-class keywords for regimen analysis | Class membership | Calculators, optimizer routing | RxNorm / terminology API | terminology lookup | Not started | — | No |
| `backend/services/normalization/matcher.py` | `_ORAL_ANTICOAGULANT_INGREDIENTS`, `_CLASS_KEYWORD_INGREDIENTS` | Anticoagulant/class ingredient sets | Class membership | Guideline optimizer, interactions | RxNorm | terminology lookup | Not started | — | No |
| `backend/services/optimization/substitutability.py` | `_NTI_INGREDIENTS`, `_EXCLUSION_RULES` | Narrow therapeutic index drug list | Formulary/safety | Alternatives pipeline | DailyMed / ISMP | `formulary_constraint` | Not started | — | No |

---

## 4. Pregnancy, lactation, reproductive

| File | Symbol / line | Hardcoded clinical content | Domain | Production path | Authoritative source | StructuredCriterion type | Migration status | Tests | Safe to remove? |
|------|---------------|---------------------------|--------|-----------------|---------------------|--------------------------|------------------|-------|-----------------|
| `backend/services/safety/pregnancy_dosing.py` | Trimester / keyword logic | Pregnancy restriction heuristics beyond label | Pregnancy | `_run_secondary_clinical_checks` | DailyMed + MotherToBaby | `pregnancy_contraindication` | Not started | `test_phase1_increments.py` | No |
| `backend/services/safety/lactation.py` | Label keyword scan + catalog fallback | Lactation recommendations | Lactation | Same | DailyMed + LactMed | `lactation_contraindication` | Not started | `test_phase1_increments.py` | No |
| `data/reference/mothertobaby/fact_sheets.json` | fact sheets | Curated reproductive fact summaries | Reproductive | RAG / pregnancy engine | MotherToBaby (retrieved) | `pregnancy_contraindication` | Not started | — | No |

---

## 5. Guideline optimization & deprescribing

| File | Symbol / line | Hardcoded clinical content | Domain | Production path | Authoritative source | StructuredCriterion type | Migration status | Tests | Safe to remove? |
|------|---------------|---------------------------|--------|-----------------|---------------------|--------------------------|------------------|-------|-----------------|
| `data/reference/guideline_routes/guideline_optimizer_rules.json` | `rules[]` (20+ rules) | AF anticoag gap, HF SGLT2i, statin gaps, recommendation prose | Guideline optimization | `guideline_optimizer_rules.py` | Society guideline RAG | `guideline_gap` | **catalog_retired** (governed `crit_src_*`) | `test_frontend_guideline_actions.py` | No (frozen reference) |
| `data/reference/guideline_routes/guideline_routes.json` | `routes[]` | Condition → guideline routing | Guideline routing | `condition_router.py` | Guideline index metadata | routing only (*infra*) | Not started | — | No |
| `data/reference/guideline_routes/guideline_recommendation_topics.json` | `topics[]` | Curated recommendation text per topic | Guideline | `guideline_recommendations.py` | Guideline RAG | `guideline_gap` | Not started | — | No |
| `data/reference/deprescribing/deprescribing_rules.json` | `rules[]` | Beers/STOPP-style deprescribing | Deprescribing | CI Family #11 + governed Beers | AGS Beers (Wiley abstract / governed snapshot) | `deprescribing` | **Partial** — 3 Beers `crit_src_beers_*` live; full catalog retirement TBD | `test_beers_bridge_promotion.py` | No |
| `data/reference/geriatric/geriatric_safety_rules.json` | `rules[]` | Geriatric burden, sedative rules | Geriatric | `geriatric_safety.py` | Beers + DailyMed | `geriatric_safety` | Not started | — | No |
| `backend/services/optimization/guideline_optimizer.py` | Rule evaluation loops | Executes curated JSON rules | Guideline optimization | `build_optimization_report` | Guideline RAG | `guideline_gap` | Not started | — | No |
| `backend/services/optimization/guidelines.py` | Condition keyword adherence | Legacy guideline checks | Guideline | `check_guideline_adherence` | Guideline RAG | `guideline_gap` | Not started | — | No |
| `data/reference/therapeutic_alternatives/therapeutic_alternatives.json` | swap rules | Preferred alternative drug lists | Therapeutic alternatives | `therapeutic_alternatives.py` | Guideline / formulary | `alternative_consideration` | Not started | `test_therapeutic_alternatives.py` | No |
| `data/reference/guideline_routes/assessment_gaps.json` | gaps | Assessment gap rules | Guideline | Assessment pipeline | Guideline | `guideline_gap` | Not started | — | No |

---

## 6. Duplicate therapy & regimen optimization

| File | Symbol / line | Hardcoded clinical content | Domain | Production path | Authoritative source | StructuredCriterion type | Migration status | Tests | Safe to remove? |
|------|---------------|---------------------------|--------|-----------------|---------------------|--------------------------|------------------|-------|-----------------|
| `backend/services/safety/duplicate_therapy.py` | RxClass overlap logic | Duplicate therapy detection thresholds | Duplicate therapy | `_run_regimen_safety_checks` | RxNorm class + label | `duplicate_therapy` | Not started | — | No |
| `backend/services/optimization/optimized_regimen.py` | Regimen change heuristics | Stop/replace/add logic | Regimen optimization | `build_recommended_regimen` | Guideline RAG | `guideline_gap` | Not started | `test_medication_plan.py` | No |
| `backend/services/reports/executive_summary.py` | `ANTICOAGULANT_INGREDIENTS` L212 | Ingredient set for summary metrics | Metrics | `build_executive_summary` | Terminology | terminology lookup | Not started | — | No |

---

## 7. Frontend clinical logic (clinician paths)

| File | Symbol / line | Hardcoded clinical content | Domain | Production path | Authoritative source | StructuredCriterion type | Migration status | Tests | Safe to remove? |
|------|---------------|---------------------------|--------|-----------------|---------------------|--------------------------|------------------|-------|-----------------|
| `frontend/src/lib/clinicalMissionControl.js` | `priorityToSeverity` L29 | Frontend severity derivation from priority | Severity | Mission Control metrics | Backend `ClinicalFinding.severity` | N/A — consume backend | Not started | `clinicalMissionControl.test.js` | No |
| `frontend/src/lib/clinicalMissionControl.js` | `isOptimizationAction`, `hasPreventableRisk` | Frontend metric classification | Metrics | Metric strip | Backend findings | N/A — consume backend | Not started | Same | No |
| `frontend/src/lib/clinicalMissionControl.js` | `deriveClinicalStatus` | Inferred "Stable" patient status | Patient status | Mission Control header | Workflow state API | N/A | Not started | — | No |
| `frontend/src/lib/clinicalMissionControl.js` | `buildFindingsFromReport` | Maps `summary.actions` not `clinical_findings` | Finding shape | Mission Control | Backend contract | N/A — wire Phase 1B | In progress | Same | No |
| `frontend/src/lib/patientAskCards.js` | Category regex heuristics L53+ | Clinical topic classification | Patient Q&A cards | Patient paths — **out of scope** | — | — | Do not modify patient-facing | — | — |

*Patient-facing files excluded per task boundary.*

---

## 8. LLM prompts

| File | Symbol / line | Hardcoded clinical content | Domain | Production path | Authoritative source | StructuredCriterion type | Migration status | Tests | Safe to remove? |
|------|---------------|---------------------------|--------|-----------------|---------------------|--------------------------|------------------|-------|-----------------|
| `backend/services/llm/clinical_llm.py` | `_ACTION_EXPLAIN_SYSTEM` L53+ | Instructions to explain engine actions only | LLM explain | `generate_action_explanations` | Supplied findings | N/A (*infra*) | OK — no hidden rules | `test_finding_explainability.py` | N/A |
| `backend/services/llm/clinical_llm.py` | `_ASSISTANT_SYSTEM` L97+ | "Never invent missed-dose instructions…" | LLM guardrails | Q&A | Supplied context | N/A (*infra*) | OK | — | N/A |
| `backend/services/llm/brand_map.py` | brand → generic map | Brand name normalization | Normalization (*infra*) | Med parsing | RxNorm | terminology | Keep | — | N/A |

---

## 9. Production fallbacks to curated catalogs

| File | Symbol / line | Hardcoded clinical content | Domain | Production path | Authoritative source | StructuredCriterion type | Migration status | Tests | Safe to remove? |
|------|---------------|---------------------------|--------|-----------------|---------------------|--------------------------|------------------|-------|-----------------|
| `backend/reference_db.py` | `load_*_catalog` loaders | Serves curated JSON when retrieval unavailable | All domains | All safety/optimization engines | Governed snapshot | snapshot loader | Infrastructure added | `test_reference_db.py` | No — gate with `OPENRX_REQUIRE_GOVERNED_KNOWLEDGE` |
| `backend/services/evidence/condition_router.py` | CURATED route fallback | Guideline route without RAG hit | Guideline | Optimizer | Guideline RAG | `guideline_gap` | Not started | — | No |
| `backend/services/evidence/guideline_recommendations.py` | `curated_recommendation` field | Fallback recommendation prose | Guideline | Guideline report | Guideline RAG | `guideline_gap` | Not started | — | No |

---

## 10. Generic infrastructure (preserve)

| File | Symbol | Purpose | Safe to remove? |
|------|--------|---------|-----------------|
| `backend/services/knowledge/expression_evaluator.py` | `evaluate_expression` | Generic criterion tree walk | **No — keep** |
| `backend/services/knowledge/governed_evaluator.py` | `evaluate_governed_criteria` | Snapshot-backed evaluation | **No — keep** |
| `backend/services/knowledge/policy_loader.py` | `active_clinical_policy_snapshot` | Loads governed policy artifacts | **No — keep** |
| `backend/services/findings/source_strength_policy.py` | `map_source_strength_to_severity` | Executes policy snapshot (no embedded rules) | **No — keep** |
| `backend/services/findings/source_conflict_policy.py` | `classify_source_agreement` | Executes conflict policy from snapshot | **No — keep** |
| `backend/services/findings/evidence_gate.py` | `validate_clinical_finding` | Provenance gate | **No — keep** |
| `backend/models/structured_criterion.py` | `StructuredCriterion` | Knowledge store contract | **No — keep** |
| `backend/engine_defaults.py` | `CALCULATORS` CKD-EPI, ASCVD | Calculation engine (not clinical rules) | **No — keep** |
| `data/knowledge_snapshots/policy_snapshots/clinical_policy_v1.json` | policy versions | Clinical policy snapshot | **No — keep** |

---

## Migration sequence

| Priority | Domain | Status |
|----------|--------|--------|
| 1 | Renal contraindication | `crit_metformin_egfr30` — proof slice |
| 2 | Drug interaction | `crit_warfarin_nsaid_bleeding` — proof slice; **19 more DDI** in `snap_2026_07_clinical_v1` |
| 3 | Contraindication | ACE/pregnancy + thiazide/anuria — proof slices; **ARB/pregnancy** in merged snapshot |
| — | **Merged snapshot** | `snap_2026_07_clinical_v1` — 24 criteria (proof + bulk import) |
| 4 | Guideline optimizer | `guideline_optimizer_rules.json` — **catalog_retired**; governed in taps/guideline combined snapshots |
| 5 | Deprescribing / geriatric | Beers — **partial** (`crit_src_beers_*` in production); full geriatric catalog TBD |
| 6 | Monitoring / registry | `_MONITORING_FOLLOWUPS`, `MED_MONITORING` — not started |

---

## Enabling governed-only mode

```bash
export OPENRX_REQUIRE_GOVERNED_KNOWLEDGE=1
# With no active snapshot: zero clinical findings (invariant 8)
# Activate the production combined snapshot (guidelines + Beers + TAPS):
#   data/knowledge_snapshots/active.json → {"active_snapshot_id": "snap_2026_08_guideline_taps_combined_v1"}
# Or staging override (no file edit):
#   export OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT=snap_2026_08_guideline_taps_combined_v1
```

Parallel comparison during migration:

```bash
export OPENRX_GOVERNED_PARALLEL=1
```

---

## Tests covering migration

| Test file | Covers |
|-----------|--------|
| `tests/test_catalog_importer.py` | Catalog-retired import paths return empty; merged snapshot build |
| `tests/test_clinical_contract.py` | Canonical contracts, severity policy, clinicianPrompt |
| `tests/test_evidence_gate.py` | Evidence gate report-only / enforce |
| `tests/test_guideline_gaps_parity.py` | Governed guideline gap parity |
| `tests/test_guideline_gaps_governed_runtime.py` | Governed runtime authority flags |
| `tests/test_guideline_gaps_legacy_removal.py` | Structural guards against catalog reintroduction |
| `tests/test_guideline_migration_registry.py` | Coverage registry completeness |
| `tests/test_phase1f_guideline_parity.py` | Hyperkalemia governed runtime (governed-only) |
| Per-domain CI parity tests | `test_*_ci_parity.py` families — see `test_clinical_intelligence_registry.py` |

**Removed 2026-07-31:** transitional bridge parity files (`test_guideline_governed_bridge_parity.py`,
`test_deprescribing_geriatric_parity.py`) and permanently skipped catalog-import tests.

---

## Current state vs target

| State | Legacy catalogs active | Governed snapshot active | Findings emitted |
|-------|------------------------|--------------------------|------------------|
| **Today (default)** | No (zero-legacy cutover) | Optional / env-driven | Governed evaluator when snapshot active |
| **Governed enforced, no snapshot** | Skipped | No | **Zero** (invariant 8) |
| **Target** | No | Yes (validated criteria) | Governed evaluator only |

**Guideline optimizer catalog:** all 15 rules `catalog_retired` — see
[`governed-guideline-migration-coverage.md`](./governed-guideline-migration-coverage.md).
Remaining audit rows still track other legacy catalogs (interactions, monitoring, etc.) not yet
fully migrated.
