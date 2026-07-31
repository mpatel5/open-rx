# Legacy inventory — hepatic dose adjustment family

**Status:** Legacy production path retired — Clinical Intelligence sole producer
**Designated producer:** `backend/services/intelligence/families/hepatic_dosing.py`
**Shared utils:** `knowledge/hepatic_dosing_rules.py`, `knowledge/hepatic_dosing_catalog.py`, `clinical/hepatic_context.py`, `clinical/hepatic_dosing_detection.py`

**Migration state:**

- Production ownership migrated ✅
- Governed knowledge migration partial ⏳
- Legacy producer deletion complete ✅

## Scope boundary (critical)

| Sub-family | Decision type | Owner today | Migration status |
|------------|---------------|-------------|------------------|
| **Hepatic contraindications** | Don't use (significant hepatic impairment, decompensated cirrhosis) | Contraindications CI family | ✅ Retired |
| **Hepatic dose adjustments** | Reduce dose, max dose, interval, monitoring, label review | Clinical Intelligence CI family | ✅ Retired |

### Out of scope (contraindications family)

| Trigger | Example | Source |
|---------|---------|--------|
| `hepatic_impairment` | Significant hepatic impairment | `critical_contraindication_rules.json` + label scan |
| Label `contraindicated` / `avoid` in hepatic context | Rifampin Child-Pugh C (`action: avoid`) | Curated override + label |

### In scope (this migration)

- Child-Pugh A / B / C dose adjustments (curated overrides)
- Mild / moderate / severe hepatic impairment bands (label SPL)
- Cirrhosis context via Child-Pugh calculation
- Dose reduction, maximum dose caps, frequency/interval adjustment
- Monitoring-only and `review_label` fallback (narrative without extractable dose)
- Missing hepatic labs or missing cirrhosis diagnosis behavior
- Conflicting structured vs narrative label guidance (prefer structured; narrative → review)

---

## Hepatic signal taxonomy

| Signal | Matcher | Source | In scope |
|--------|---------|--------|----------|
| Child-Pugh class A | `calculate_child_pugh` → class A | Calculator | Context only (rules rarely target A alone) |
| Child-Pugh class B | `child_pugh_class` trigger | `clinical_dose_overrides.json` | ✅ reduce_dose |
| Child-Pugh class C | `child_pugh_class` trigger | overrides + label | ✅ reduce / filter avoid to CI |
| Mild hepatic impairment | `_estimate_hepatic_severity` → mild | label_engine lab scoring | Skipped (no adjustment) |
| Moderate hepatic impairment | severity `moderate` | label SPL `parse_hepatic_bands` | ✅ |
| Severe hepatic impairment | severity `severe` | label SPL + overrides | ✅ dose; avoid → contraindications |
| Cirrhosis condition | patient `conditions` | Child-Pugh + contraindication triggers | Context |
| Active liver disease | label text / conditions | label_reference | review |
| Elevated bilirubin / INR / low albumin | labs + ascites/encephalopathy grades | Child-Pugh components | Calculator input |
| Dose reduction | `action: reduce_dose` | label + overrides | ✅ |
| Maximum dose | `max_daily_dose` in band | label parser | ✅ |
| Frequency adjustment | `extend_interval` (rare in hepatic) | label parser | ✅ if parsed |
| Avoid / contraindicated | `action: avoid` | overrides (rifampin C) | ❌ contraindications |
| Monitoring only | `action: monitor` | label | ✅ as review finding |
| Label-reference fallback | unstructured hepatic section | `_label_reference_rule` | ✅ `clinical_interpretation: review` |
| Missing hepatic labs | no bilirubin/albumin/INR | — | Note only, no finding |
| Missing Child-Pugh inputs | incomplete ascites/encephalopathy | — | Note on report |

---

## Current production path

```
generator._run_secondary_clinical_checks
  → build_dose_adjustment_report
    → evaluate_label_dose_rules → hepatic block (label_engine._eval_hepatic)
    → evaluate_guideline_overrides → hepatic_override block (override_engine._eval_hepatic)

LegacyClinicalAdapter.collect_pipeline_findings
  → adapt_hepatic_dose_report(dose_adjustment_report)  [always called]
    → merges hepatic + hepatic_override adjustments
```

**Key files:**

| File | Role |
|------|------|
| `label_engine.py` | `_eval_hepatic`, `_estimate_hepatic_severity`, label_reference hepatic |
| `override_engine.py` | Child-Pugh curated rules (`oxycodone`, `morphine`, `rifampin`) |
| `adjustments.py` | `build_hepatic_dose_report`, `build_hepatic_override_report` |
| `parser.py` | `parse_hepatic_bands`, `HEPATIC_CONTEXT` |
| `calculators.py` | `calculate_child_pugh`, `resolve_hepatic_severity` |
| `clinical_dose_overrides.json` | Curated Child-Pugh rules |
| `hepatic_dosing.py` (reports) | `_hepatic_adjustments`, `hepatic_dose_count` |

---

## Curated override rules (known)

| Rule ID | Drug | Child-Pugh | Action | Severity |
|---------|------|------------|--------|----------|
| `oxycodone_child_pugh_b` | oxycodone | B | reduce_dose | moderate |
| `oxycodone_child_pugh_c` | oxycodone | C | avoid_or_reduce | high |
| `morphine_child_pugh_b` | morphine | B, C | reduce_dose | high |
| `rifampin_child_pugh_c` | rifampin | C | **avoid** | high → contraindications |

---

## Architectural goal

```
Knowledge Layer (SPL + curated overrides)
        ↓
Hepatic Dosing Stage (Child-Pugh + severity match)
        ↓
Dose Recommendation + evidence
        ↓
Policy Engine (severity, ranking, presentation)
        ↓
Hepatic Dosing Findings
```

**Narrative label statements without extractable dosing → `review_label` with `clinical_interpretation: review`.**

---

## Parity test checklist

- [x] Child-Pugh B oxycodone reduce dose (demo case)
- [x] Child-Pugh C oxycodone avoid_or_reduce (kept as dose guidance)
- [x] Rifampin Child-Pugh C avoid filtered (contraindications owns pure avoid)
- [ ] Label hepatic band moderate/severe
- [ ] Label-reference fallback → review, not precise dose
- [x] Missing hepatic labs → note, no finding
- [x] Calculated Child-Pugh from labs
- [ ] Multiple simultaneous hepatic findings
- [x] Evidence provenance (reference_url, rule_id)
- [x] Merge replaces legacy hepatic findings
- [x] Generator stubs hepatic before legacy adapter
- [x] Report payload contract unchanged (`hepatic` + `hepatic_override` keys)

---

## Follow-up: governed knowledge alignment

Same as renal: production ownership can migrate before DailyMed hepatic rules become immutable `KnowledgeRecord` objects with complete `sourceProvenance`.

**Migration state:**

- Production ownership migrated ✅
- Governed knowledge migration partial ⏳
- Legacy producer deletion pending ⏳

---

## Retirement checklist

- [x] `evaluate_hepatic_dose_findings` in CI pipeline
- [x] Generator stubs legacy hepatic emission
- [x] `regimen_analyzer.py` uses CI module
- [x] Merge strips legacy hepatic findings
- [x] Contraindication-owned actions filtered
- [x] Parity tests pass
- [x] Full suite green
- [ ] Extract shared utils
- [ ] Delete legacy hepatic producer
