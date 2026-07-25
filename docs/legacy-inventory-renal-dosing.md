# Legacy inventory — renal dose adjustment family

**Status:** Legacy production path retired — Clinical Intelligence sole producer  
**Designated producer:** `backend/services/intelligence/families/renal_dosing.py`  
**Shared utils:** `knowledge/renal_dosing_rules.py`, `knowledge/renal_dosing_catalog.py`, `clinical/renal_function.py`, `clinical/renal_dosing_detection.py`

## Scope boundary (critical)

Renal clinical logic splits into two families. **Do not collapse them.**

| Sub-family | Decision type | Owner today | Migration status |
|------------|---------------|-------------|------------------|
| **Renal contraindications** | Don't use (eGFR < 30, anuria, dialysis CI) | Contraindications CI family | ✅ Retired |
| **Renal dose adjustments** | Reduce dose, extend interval, max cap, dialysis dosing, monitor | Clinical Intelligence CI family | ✅ Retired |

### Out of scope (already migrated under contraindications)

| Trigger | Example | Source | Notes |
|---------|---------|--------|-------|
| `severe_renal_impairment` (eGFR < 30) | Metformin contraindicated | `critical_contraindication_rules.json` + label scan | `metformin_severe_renal` curated rule |
| Anuria | Thiazide contraindicated | Curated + label | `thiazide_anuria` |
| Pregnancy renal injury | ACE/ARB in pregnancy | Curated | Separate reproductive trigger |
| Governed slice `crit_metformin_egfr30` | eGFR < 30 metformin | Knowledge snapshot | `criterionType: renal_contraindication` — parity only, not dose-adjustment producer |

### In scope (this migration)

All **dosing recommendations** driven by renal function:

- eGFR / CrCl band → dose reduction
- eGFR / CrCl band → interval extension
- Maximum daily dose caps by renal band
- Dialysis-specific dosing (HD, PD) when label says adjust — not avoid
- Label-reference fallback when renal section exists but bands didn't parse
- Dose-vs-regimen comparison (documented dose exceeds label max)
- Missing-lab behavior (no finding vs monitoring note)
- Unknown renal function behavior (calculated eGFR/CrCl fallback)

**Not in scope for renal dose family** (separate future migrations):

- Hepatic dose adjustments → hepatic family
- TDM level adjustments (digoxin, lithium, vancomycin) → TDM family
- Pediatric mg/kg → pediatric family
- Geriatric / statin / INR / interaction overrides → override_engine families
- `assess_lab_gaps` monitoring prompts → monitoring/lab-gap utility (may stay shared)

---

## Architectural goal

```
Knowledge Layer (DailyMed SPL rules + governed criteria)
        ↓
Renal Dosing Stage (match bands, compare regimen, infer adjustment)
        ↓
Dose Recommendation (action + evidence + provenance)
        ↓
Policy Engine (severity, ranking, presentation)
        ↓
Renal Dosing Findings
```

**Do not embed dosing policy in the stage.** The stage determines the recommended adjustment; Policy Engine owns severity, ranking, and presentation.

---

## Current production path

```
generator._run_secondary_clinical_checks
  → build_dose_adjustment_report(medications, patient)
    → evaluate_label_dose_rules (label_engine.py)
      → dose_rules_for_ingredients (openrx_dose_rules.db)
      → EVALUATORS: renal_band | dialysis | label_reference | insulin_egfr
    → build_renal_dose_report
  → dose_adjustment_report["renal"]

LegacyClinicalAdapter.collect_pipeline_findings
  → adapt_renal_dose_report(dose_adjustment_report)
    → category: renal_dose, engine: renal_dosing
```

**Also consumed by:** `regimen_analyzer.py`, `medication_safety_report`, `slim_dose_adjustment_with_refs`, optimization scoring.

---

## Rule evaluators (label engine)

| Rule type | Evaluator | Trigger | Metric | Actions emitted |
|-----------|-----------|---------|--------|-----------------|
| `renal_band` | `_eval_renal_band` | Parsed eGFR/CrCl bands in SPL | eGFR (preferred) or CrCl; cross-fallback | `reduce_dose`, `extend_interval`, `contraindicated`, `avoid`, `no_adjustment`, `monitor` |
| `dialysis` | `_eval_dialysis` | `patient.on_dialysis == True` | `dialysis` (+ `dialysis_type`: hd/pd) | Per label: `reduce_dose`, `extend_interval`, `avoid`, etc. |
| `label_reference` | `_eval_label_reference` | Renal context in label but no parsed bands | eGFR/CrCl if available | `review_label`, `reduce_dose`, or `contraindicated` (eGFR < 30 + label CI language) |
| `insulin_egfr` | `_eval_insulin_egfr` | eGFR bands for insulin ingredients | eGFR | `reduce_dose` — **evaluator exists; no parser currently seeds this rule type** |

### Band-matching logic (`_pick_band`)

Bands have `min` / `max` thresholds. Patient metric value selects the matching band. Severity assignment in label engine:

| Action | Severity |
|--------|----------|
| `contraindicated`, `avoid`, `avoid_or_tdm` | high |
| Documented dose exceeds parsed max | high |
| `reduce_dose`, `extend_interval` | moderate |
| `no_adjustment`, `monitor` | low |

### Dose comparison (`_compare_dose`)

When patient has a parsed daily dose (from sig) and label band has `max_daily_dose` with mg value, emits `dose_check.status`: `within_limit` or `exceeds_limit`.

---

## Parsed action vocabulary

From `parser.py` `ACTION_KEYWORDS` and band inference:

| Action | Meaning |
|--------|---------|
| `contraindicated` | Do not use (overlap with contraindications at eGFR < 30) |
| `avoid` | Avoid use |
| `reduce_dose` | Lower dose |
| `extend_interval` | Longer dosing interval |
| `no_adjustment` | No change needed |
| `monitor` | Continue with monitoring |
| `review_label` | Fallback — review FDA label section |
| `standard` / `standard_or_reduced` | Within-range guidance |

---

## eGFR / CrCl threshold patterns

### Parser (`parse_renal_bands`)

Extracts bands from SPL text matching:

- eGFR/GFR/CrCl **between** X and Y
- eGFR/GFR/CrCl X **to** Y
- eGFR/GFR/CrCl **≥** threshold
- eGFR/GFR/CrCl **below / < / ≤** threshold
- **Do not use / contraindicated / avoid** + eGFR/CrCl below threshold (strict)

Metric preference: eGFR if more mentions than CrCl in text (`_infer_metric`).

### Calculated values (`enrich_patient_renal_labs`)

| Input | Output | Formula |
|-------|--------|---------|
| Creatinine + age + sex | eGFR | CKD-EPI 2021 (if not documented) |
| Creatinine + age + sex + weight | CrCl | Cockcroft-Gault |

`egfr_source`: `documented` or `ckd_epi_2021`.

### Label-reference heuristics (`_resolve_renal_label_reference`)

When bands don't parse but renal section exists:

| eGFR/CrCl | Label language | Action |
|-----------|----------------|--------|
| < 30 + severe renal CI phrases | contraindication language | `contraindicated` (high) — **overlap zone** |
| < 30, no CI language | — | `reduce_dose` (moderate) |
| 30–59 | — | `reduce_dose` (moderate) |
| ≥ 60 or unknown | — | `review_label` (moderate) |

---

## Dialysis adjustments

| Input | Behavior |
|-------|----------|
| `patient.on_dialysis` | Set by workflow from conditions (HD/ESRD → `on_dialysis=True`, PD → `dialysis_type=pd`) |
| `DIALYSIS_CONTEXT` in label | `parse_dialysis_rule` extracts action + guidance |
| CRRT | **Not explicitly modeled** — would require label text match only |

Dialysis eval fires only when `on_dialysis` is true; does not require eGFR/CrCl.

---

## Medications with renal dose rules (known)

### From test fixtures (`dose_rule_fixtures.py`)

| Ingredient | Rule types | Key thresholds | Adjustment type |
|------------|-----------|----------------|-----------------|
| **metformin** | `renal_band` | eGFR 30–45: max 1000 mg/day; eGFR < 30: contraindicated | reduce / contraindicated |
| **gabapentin** | `renal_band` | CrCl 30–60: max 700 mg/day; 15–30: 300 mg; < 15: 200 mg | reduce |
| **gentamicin** | `renal_band` | CrCl 30–59: q36–48h; < 30: q48–72h + levels | extend_interval + monitor |
| **sulfamethoxazole** | `label_reference` | eGFR < 30: CI language; moderate: review | contraindicated / reduce |

### From `RENAL_DOSE_INGREDIENTS` (lab-gap heuristics)

Triggers renal lab gap assessment when on regimen:

`metformin`, `digoxin`, `gabapentin`, `pregabalin`, `sulfamethoxazole`, `trimethoprim`, `apixaban`, `rivaroxaban`, `edoxaban`, `dabigatran`, `lithium`, `allopurinol`, `colchicine`, `acyclovir`, `famciclovir`

*(Presence on this list ≠ guaranteed parsed rule in dose_rule_db — indicates monitoring/lab-gap relevance.)*

### Governed knowledge (source-extracted, future Knowledge Layer)

| Criterion ID | Type | Threshold | Action |
|--------------|------|-----------|--------|
| `crit_src_dosage_and_administration_egfr_<_45_6809_fixture-` | `renal_dose_adjustment` | eGFR < 45 | `reduce_dose` (metformin max 1000 mg) |
| `crit_metformin_egfr30` | `renal_contraindication` | eGFR < 30 | avoid — **out of scope** |

---

## Missing-lab and unknown renal function

| Scenario | Current behavior | Acceptance criterion |
|----------|------------------|---------------------|
| No eGFR, no CrCl, not on dialysis | No renal adjustments; `build_renal_dose_report` note: *"requires eGFR and/or creatinine with age, sex, and weight"* | Same — no false-positive findings |
| Creatinine + demographics only | `enrich_patient_renal_labs` calculates eGFR (CKD-EPI) and CrCl (Cockcroft-Gault) | Calculated values used for band matching |
| eGFR documented, CrCl rule | Cross-metric fallback in `_eval_renal_band` | CrCl rule can fire on calculated CrCl |
| CKD context in conditions, no labs | `assess_lab_gaps` prompts for creatinine/eGFR | Lab gap report only (not a finding) |
| Dialysis patient, no eGFR | Dialysis rules still evaluate | Dialysis path independent of eGFR |

---

## Duplicate suppression and reconciliation

| Mechanism | Purpose |
|-----------|---------|
| `_dedupe_renal_adjustments` | One row per medication/metric/value/action; prefer clearer guidance text |
| `_reconcile_renal_severe_impairment_actions` | When eGFR < 30, upgrade dose-engine `reduce_dose` → `contraindicated` if contraindication catalog + label CI scan agree — **bridges dose and contraindication families** |

**Migration note:** Reconciliation must remain correct after contraindications family owns CI-side contraindications. Dose family should not re-emit contraindications that contraindications family already produces.

---

## Source provenance

| Source | Storage | Used by | Provenance fields |
|--------|---------|---------|-------------------|
| DailyMed SPL dosing sections | `openrx_dose_rules.db` (`dose_rule_documents`, `dose_rules`) | `evaluate_label_dose_rules` | `source: dailymed_spl`, `reference_url`, `fda_dailymed_excerpt`, `rule_id` |
| SPL parser | `parser.parse_dosing_excerpt` | Rule seeding | `spl_renal_{ingredient}`, `spl_dialysis_{ingredient}` |
| Governed ingestion | Knowledge snapshots (`renal_dose_adjustment` criteria) | `evaluate_governed_criteria` (parallel parity) | Full `sourceProvenance` (12 fields) |
| Presentation rewrites | `clinical_recommendation._rewrite_renal_recommendation` | Report text only — **not a producer** | Hardcoded per-drug templates (metformin, simvastatin, allopurinol, spironolactone) |

---

## Finding shape (current)

| Field | Value |
|-------|-------|
| `category` | `renal_dose` |
| `engine` | `renal_dosing` |
| `match_type` | `renal_dose` or `label_renal` / `label_dialysis` |
| `legacy_finding_type` | `renal_dose_adjustment` or `renal_impairment` (when action is contraindicated/avoid) |
| `severity` | high / moderate / low (from label engine — **should move to Policy Engine**) |
| Evidence | FDA DailyMed excerpt + reference URL |

---

## Test coverage (acceptance baseline)

| Test file | What it covers |
|-----------|----------------|
| `tests/test_renal_dosing.py` | Metformin reduce (eGFR 40), contraindicated (eGFR 25), sulfamethoxazole CI/moderate, gabapentin CrCl bands, no-labs note |
| `tests/test_dose_adjustments.py` | Full report integration, sig parsing, metformin exceeds limit |
| `tests/test_dailymed_dose_parser.py` | Band parsing (metformin, gentamicin interval), seed stats |
| `tests/test_phase1d_renal_parity.py` | Metformin eGFR < 30 governed vs legacy — **contraindication overlap, not pure dose adjustment** |
| `tests/test_dailymed_ingestion_pipeline.py` | Source-extracted renal criteria promotion |
| `tests/validation/cases/dialysis/case.json` | ESRD scenario — metformin stop expectation |

### Parity suite to build (renal dose adjustments)

- [ ] eGFR band → reduce dose (metformin 30–45)
- [ ] CrCl band → reduce dose (gabapentin)
- [ ] CrCl band → extend interval (gentamicin)
- [ ] Dialysis adjustment (HD/PD flag)
- [ ] Label-reference fallback (unparsed renal section)
- [ ] Documented dose exceeds label max (`dose_check.exceeds_limit`)
- [ ] Missing labs → no finding + note
- [ ] Calculated eGFR from creatinine
- [ ] eGFR/CrCl cross-fallback
- [ ] Duplicate suppression (bidirectional label scan)
- [ ] eGFR < 30 does **not** duplicate contraindication family finding
- [ ] Evidence provenance (DailyMed URL + excerpt)
- [ ] Severity mapping deferred to Policy Engine
- [ ] Report ordering / multiple simultaneous adjustments
- [ ] Negative controls (no renal meds, adequate eGFR)
- [ ] `generator.py` does not call legacy producer directly
- [ ] Merge replaces legacy renal dose findings

---

## Files to touch (migration map)

| File | Role today | Migration action |
|------|-----------|------------------|
| `backend/services/dosing/label_engine.py` | Core evaluator | Implementation detail — extract utils, retire as producer |
| `backend/services/dosing/adjustments.py` | `build_renal_dose_report` | Wrap in CI family |
| `backend/services/dosing/parser.py` | SPL → rules | Knowledge layer (keep) |
| `backend/dose_rule_db.py` | Rule persistence | Knowledge layer (keep) |
| `backend/services/findings/emitter.py` | `emit_renal_adjustment` | Adapter/enrichment |
| `backend/services/findings/adapters.py` | `adapt_renal_dose_report` | CI family wraps this |
| `backend/services/reports/generator.py` | Calls `build_dose_adjustment_report` | Disable legacy renal emission |
| `backend/services/optimization/regimen_analyzer.py` | Uses dose report | Switch to CI evaluate |
| `backend/services/intelligence/legacy_adapter.py` | `adapt_renal_dose_report` + parity | Strip renal from legacy bundle |
| `backend/services/intelligence/pipeline.py` | — | Add `run_renal_dosing_stage` |
| `backend/services/intelligence/stages/merge.py` | — | `is_renal_dose_family_finding` dedupe |
| `backend/services/dosing/patient_labs.py` | Lab gaps, enrichment | Shared utility (keep) |
| `backend/services/reports/clinical_recommendation.py` | Presentation rewrites | Review after Policy Engine owns presentation |
| `backend/services/knowledge/renal_parity.py` | Metformin CI parity | Split: dose-adjustment parity vs contraindication parity |

---

## Overlap risks (must resolve during migration)

1. **Metformin eGFR < 30** — contraindications family produces `crit_ace_inhibitor_pregnancy`-style finding via curated rule; dose engine also emits `contraindicated` action. Reconciliation in `_reconcile_renal_severe_impairment_actions` must not create duplicates in CI merge.

2. **Sulfamethoxazole eGFR < 30** — label-reference path emits contraindicated from dose engine; may overlap with contraindication label scan for severe renal.

3. **Severity in label engine** — `_eval_renal_band` and `_resolve_renal_label_reference` assign severity inline. Per architecture, stage should emit adjustment + evidence; Policy Engine assigns severity.

4. **Governed `renal_dose_adjustment` criteria** — exist in snapshots but are not yet the production producer. CI family should eventually resolve Knowledge → Match → Compare, not just wrap legacy.

5. **`clinical_recommendation._rewrite_renal_recommendation`** — hardcoded per-drug text. Should be retired or moved to Policy Engine presentation layer after migration.

---

## Cleanup phase reminder

After renal + hepatic dosing migrate, schedule a dedicated cleanup pass:

- Extract shared utilities from `allergies.py`, `duplicate_therapy.py`, `contraindications.py`, `interactions.py`, `label_engine.py`
- Delete producer functions when import count reaches zero
- Remove obsolete curated-rule loaders and compatibility adapters
- Retire `LegacyClinicalAdapter` when all families migrated

Do not let the ⏳ Legacy Removed list grow indefinitely without periodic cleanup.

---

## Retirement checklist

- [x] `evaluate_renal_dose_findings` in Clinical Intelligence pipeline
- [x] Generator stops emitting legacy renal dose adjustments in medication safety path
- [x] `regimen_analyzer.py` uses CI module
- [x] Merge strips legacy/governed renal dose duplicates
- [x] No duplicate contraindication findings at eGFR < 30 (contraindication-owned actions filtered)
- [x] `_reconcile_renal_severe_impairment_actions` skipped in CI production path
- [x] Parity tests per rule type (see suite above)
- [x] Full suite green
- [x] Extract shared utils from `label_engine.py`
- [x] Delete legacy renal dose producer (`adjustments.build_renal_dose_report`)
- [x] Remove `_reconcile_renal_severe_impairment_actions` (contraindication family owns severe renal)

## Follow-up: governed knowledge alignment

**Production ownership migrated ✅ · Governed knowledge migration partial ⏳ · Legacy producer deletion complete ✅**

Renal dose rules still originate from `openrx_dose_rules.db` (DailyMed SPL parser output) with partial provenance (`reference_url`, `rule_id`, `fda_dailymed_excerpt`). They are not yet immutable `KnowledgeRecord` objects with complete 12-field `sourceProvenance`.

**Tracked follow-up:**

> Convert DailyMed renal dose rules into immutable KnowledgeRecords with complete sourceProvenance before declaring knowledge-layer migration complete.

Until that follow-up lands, describe renal dosing as: **production ownership migrated**, not **knowledge-layer migration complete**.
