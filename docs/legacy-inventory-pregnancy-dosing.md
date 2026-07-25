# Legacy inventory — pregnancy dose adjustment family

**Status:** Not started — legacy still sole producer  
**Designated producer (target):** `backend/services/intelligence/families/pregnancy_dosing.py` (to be created)

**Migration state (target):**

- Production ownership migrated ⏳
- Governed knowledge migration partial ⏳
- Legacy producer deletion pending ⏳

## Scope boundary (critical)

| Sub-family | Decision type | Owner today | Migration status |
|------------|---------------|-------------|------------------|
| **Pregnancy contraindications** | Do not use / teratogenic / discontinue when pregnancy detected | Contraindications CI family + `check_pregnancy_dosing` safety path | Partially retired (CI contraindications); safety path still legacy |
| **Pregnancy dose adjustments** | Dose change, frequency, monitoring, trimester titration, therapy switch with dosing guidance | Legacy override engine | ⏳ Next |

### Naming collision (must preserve during migration)

The codebase uses **two different “pregnancy dose” concepts**. Do not conflate them.

| Key / path | Actual content | Target family |
|------------|----------------|---------------|
| `pregnancy_dose_report` / `pregnancy_report` (generator, API) | Reproductive **safety** findings from `check_pregnancy_dosing()` — MotherToBaby, DailyMed, MedlinePlus | **Contraindications** (out of scope for this inventory) |
| `dose_adjustment_report["pregnancy_dose"]` | Curated **dose-adjustment** block from `build_pregnancy_dose_report()` / `override_engine._eval_pregnancy` | **Pregnancy dosing** (this inventory) |

Frontend and report contracts depend on both keys remaining present with their current shapes. Migration must stub/disable legacy emission per family without renaming or merging report keys.

### Out of scope (contraindications / reproductive safety family)

| Signal | Example | Source |
|--------|---------|--------|
| ACE/ARB contraindicated in pregnancy | Lisinopril | `critical_contraindication_rules.json` + CI contraindications |
| MotherToBaby teratogenicity finding | Warfarin birth defects | `check_pregnancy_dosing()` → `pregnancy_report` |
| DailyMed / MedlinePlus pregnancy warnings | TMP-SMX fetal risk | `pregnancy_dosing.py` label scan |
| Deprecated catalog `pregnancy_dose_rules.json` | `pregnancy_chronic_hypertension`, `pregnancy_warfarin_first_trimester` | Not used for patient-facing findings (deprecated) |

### In scope (this migration)

- Curated override rules in `clinical_dose_overrides.json` (`family: pregnancy_dose`)
- Trimester and gestational-age context on patient (`pregnant`, `pregnancy_trimester`)
- Dose or frequency adjustments (`increase_monitoring`, `intensify_monitoring`, `switch_therapy`)
- Therapeutic monitoring recommendations (TSH recheck, glucose monitoring)
- Maximum-dose / titration guidance where encoded in override `how_to_adjust`
- Postpartum transition notes (if present in future rules — none seeded today)
- Missing pregnancy status or trimester behavior
- Label-reference fallback via `_attach_label_reference` on override adjustments
- Overlap filtering: pure contraindication / avoid language → contraindications family

---

## Pregnancy dose signal taxonomy

| Signal | Matcher | Source | In scope |
|--------|---------|--------|----------|
| Patient pregnant | `patient.pregnant == true` | `patient_flag` trigger | Gate |
| First / second / third trimester | `patient.pregnancy_trimester` | Patient intake; future trimester triggers | Context (no trimester-specific override rules seeded yet) |
| Gestational age (weeks) | Not implemented | — | Future |
| Dose increase / titration | `action: increase_monitoring` | `levothyroxine_pregnancy_monitor` | ✅ |
| Intensify monitoring | `action: intensify_monitoring` | `insulin_pregnancy_titration` | ✅ |
| Switch therapy with dosing alternative | `action: switch_therapy` | `warfarin_pregnancy_switch` | ✅ (dose-management switch, not pure CI) |
| Contraindicated / avoid in pregnancy | label / MotherToBaby | `check_pregnancy_dosing` | ❌ contraindications |
| Monitoring-only | `increase_monitoring`, `intensify_monitoring` | overrides | ✅ |
| Label-reference fallback | unstructured pregnancy section | `_attach_label_reference` | ✅ `clinical_interpretation: review` when no structured dose |
| Missing pregnancy flag | `patient.pregnant` absent/false | — | Note only, no finding |
| Missing trimester | `pregnancy_trimester` absent | — | Rules still fire on `pregnant` alone today |
| Conflicting safety vs dose guidance | safety in `pregnancy_report` + dose in `pregnancy_dose` block | Both paths | Dedupe at family boundary; do not double-present same clinical issue |

**Caution:** Narrative label pregnancy statements without extractable dosing instruction → review recommendation, not precise dose adjustment.

---

## Current production path

### Path A — pregnancy dose adjustments (IN SCOPE)

```
generator._run_secondary_clinical_checks
  → build_dose_adjustment_report
    → evaluate_guideline_overrides
      → override_engine._eval_pregnancy
    → build_pregnancy_dose_report
      → dose_adjustment_report["pregnancy_dose"]

(collect_pipeline_findings does NOT currently adapt pregnancy_dose block to findings)
```

### Path B — pregnancy reproductive safety (OUT OF SCOPE — contraindications migration)

```
generator._run_secondary_clinical_checks
  → check_pregnancy_dosing (pregnancy_dosing.py)
    → pregnancy_dose_report / pregnancy_report

LegacyClinicalAdapter.collect_pipeline_findings
  → adapt_pregnancy_report(pregnancy_report)
```

---

## Producers, helpers, and rule sources

| File | Role |
|------|------|
| `backend/services/dosing/override_engine.py` | `_eval_pregnancy`, `_triggers_match` (`patient_flag`, future trimester) |
| `backend/services/dosing/adjustments.py` | `build_pregnancy_dose_report`, wires into `build_dose_adjustment_report` |
| `data/reference/catalogs/clinical_dose_overrides.json` | Active curated pregnancy dose rules |
| `data/reference/contraindications/pregnancy_dose_rules.json` | **Deprecated** — fixtures/validation only |
| `backend/reference_db.py` | `load_pregnancy_dose_rules_catalog()` |
| `backend/services/safety/pregnancy_dosing.py` | **Safety producer** (Path B) — not dose adjustments |
| `backend/services/safety/pregnancy_copy_strength.py` | Display copy ranking for safety findings |
| `backend/services/evidence/mothertobaby.py` | MotherToBaby API (safety path) |
| `backend/services/evidence/medlineplus.py` | MedlinePlus pregnancy cues (safety path) |
| `backend/services/evidence/reproductive_rag.py` | Guideline RAG fallback (safety path) |
| `backend/services/optimization/therapeutic_alternatives.py` | `attach_therapeutic_alternatives_to_pregnancy_dose_findings` (safety findings) |

### Governed knowledge snapshots (partial)

| Criterion ID | Rule | Family |
|--------------|------|--------|
| `crit_dose_override_warfarin_pregnancy_switch` | warfarin_pregnancy_switch | pregnancy_dose |
| `crit_dose_override_levothyroxine_pregnancy_monitor` | levothyroxine_pregnancy_monitor | pregnancy_dose |
| `crit_dose_override_insulin_pregnancy_titration` | insulin_pregnancy_titration | pregnancy_dose |

---

## Curated override rules (active)

| Rule ID | Drug / class | Trigger | Action | Severity |
|---------|--------------|---------|--------|----------|
| `warfarin_pregnancy_switch` | warfarin | `pregnant: true` | `switch_therapy` | high |
| `levothyroxine_pregnancy_monitor` | levothyroxine | `pregnant: true` | `increase_monitoring` | moderate |
| `insulin_pregnancy_titration` | insulin (rxclass) | `pregnant: true` | `intensify_monitoring` | moderate |

No label-sourced pregnancy dose bands exist in `label_engine.py` today.

---

## Report payload contract (must not change)

### `dose_adjustment_report["pregnancy_dose"]` (CI target output)

```json
{
  "adjustment_count": 0,
  "overall_severity": "none",
  "adjustments": [],
  "pregnant": true,
  "pregnancy_trimester": 2,
  "note": "Pregnancy dose guidance applies when pregnancy is documented."
}
```

Adjustment object fields (preserve): `rule_id`, `family`, `medication`, `action`, `how_to_adjust`, `pregnant`, `pregnancy_trimester`, `sig`, `severity`, `guideline`, `reference_url`, `label_excerpt`, `source`.

### `pregnancy_report` / `pregnancy_dose_report` (separate — contraindications path)

Handled by `public_pregnancy_report()`. Keys: `pregnancy_safety_count`, `pregnancy_dose_finding_count`, `overall_severity`, `findings[]`, `patient_triggers_evaluated`, `pregnancy_trimester`.

**Do not merge these report objects during CI migration.**

---

## Downstream consumers

| Consumer | Uses |
|----------|------|
| `backend/services/reports/generator.py` | Builds both paths; exposes `pregnancy_report`, `pregnancy_dose_report`, `pregnancy_safety_count` |
| `backend/services/reports/public_view.py` | `public_pregnancy_report`, `public_dose_adjustment_report` (renal/hepatic only today — pregnancy_dose block passed through in full report) |
| `backend/services/reports/formatter.py` | `_format_reproductive_safety_block` — pregnancy findings from `pregnancy_report` |
| `backend/services/reports/reproductive_safety.py` | Catalog entries, counts, immediate-action refs |
| `backend/services/reports/executive_summary.py` | `pregnancy_safety_count`, reproductive themes |
| `backend/services/findings/adapters.py` | `adapt_pregnancy_report` (safety only — no dose-block adapter yet) |
| `backend/services/findings/presentation.py` | `pregnancy` → `pregnancy_safety` display group |
| `backend/services/findings/ranking.py` | `pregnancy` rank 95 |
| `backend/pipeline/orchestrator.py` | Aliases `pregnancy_report` ↔ `pregnancy_dose_report` |
| `backend/api.py` | `pregnancy_dose_rule` match_type in evidence tiers |
| `frontend/src/lib/medicationQuestion.js` | Pregnancy intake gates |
| `frontend/src/screens/PatientHome.jsx` | Pregnancy section rendering |
| `frontend/src/lib/evidenceLinks.js` | Multi-source pregnancy evidence links |

---

## Architectural goal

```
Knowledge Layer (curated pregnancy_dose overrides + future SPL bands)
        ↓
Pregnancy Dosing Stage (trimester / pregnant flag match)
        ↓
Dose Recommendation + evidence
        ↓
Policy Engine (severity, ranking, presentation)
        ↓
Pregnancy Dosing Findings + dose_adjustment_report.pregnancy_dose block
```

Separate track (contraindications): `check_pregnancy_dosing` → reproductive safety findings.

---

## Parity test checklist

- [ ] Pregnant + warfarin → `warfarin_pregnancy_switch` adjustment in `pregnancy_dose` block
- [ ] Pregnant + levothyroxine → `increase_monitoring` adjustment
- [ ] Pregnant + insulin → `intensify_monitoring` adjustment
- [ ] Non-pregnant patient → zero adjustments + note
- [ ] Pregnant without trimester → rules still fire on `pregnant` flag
- [ ] Trimester-specific rule (when added) respects `pregnancy_trimester`
- [ ] Safety finding (lisinopril MotherToBaby) does not duplicate in dose block
- [ ] `adapt_pregnancy_dose_report` findings (new) match legacy adjustment signatures
- [ ] Merge replaces legacy pregnancy dose findings
- [ ] Generator stubs `dose_adjustment_report.pregnancy_dose` before legacy adapter
- [ ] `pregnancy_report` contract unchanged (safety path stubbed separately when contraindications absorbs it)
- [ ] Evidence provenance (`reference_url`, `rule_id`, `guideline`)
- [ ] Demo: `examples/demo_cases/pregnancy_lisinopril_demo.txt` (safety + dose paths)

### Existing tests (reference)

| Test file | Coverage |
|-----------|----------|
| `tests/test_clinical_engine_expansion.py` | Warfarin pregnant: safety report + `dose_adjustment_report.pregnancy_dose` |
| `tests/test_bactrim_pregnancy.py` | Extensive safety-path scenarios |
| `tests/test_mothertobaby.py` | MotherToBaby integration; asserts no `pregnancy_dose_rule` catalog |
| `tests/test_reproductive_report_ux.py` | Formatter / executive summary reproductive block |
| `tests/test_phase1_increments.py` | Safety path smoke tests |

---

## Follow-up: governed knowledge alignment

Curated override rules have `reference_url` and `guideline` but are not immutable `KnowledgeRecord` objects with complete 12-field `sourceProvenance`. DailyMed pregnancy dose bands are not yet parsed into the label engine.

**Tracked follow-up:**

> Convert pregnancy dose override rules (and future SPL pregnancy bands) into immutable KnowledgeRecords with complete sourceProvenance before declaring knowledge-layer migration complete.

---

## Deletion targets (legacy removal phase)

| Target | Condition |
|--------|-----------|
| `override_engine._eval_pregnancy` | CI producer is sole runtime emitter; import count zero |
| `build_pregnancy_dose_report` producer logic | Reduced to neutral report builder or deleted |
| `data/reference/contraindications/pregnancy_dose_rules.json` | Remove after fixture migration (already deprecated) |

**Not deleted in pregnancy-dosing migration:** `backend/services/safety/pregnancy_dosing.py` (safety/contraindications track).

---

## Retirement checklist

- [ ] `evaluate_pregnancy_dose_findings` in CI pipeline
- [ ] `adapt_pregnancy_dose_report` adapter (new) for dose-block findings
- [ ] Generator stubs legacy `pregnancy_dose` block before legacy adapter
- [ ] `regimen_analyzer.py` uses CI module for dose block
- [ ] Merge strips legacy pregnancy dose findings
- [ ] Contraindication-owned pure-avoid actions filtered (if any appear in dose block)
- [ ] Parity tests pass
- [ ] Full suite green
- [ ] Extract shared utils
- [ ] Delete legacy pregnancy dose producer in override engine
