# Legacy inventory — lactation medication guidance family

**Status:** CI producer active — legacy emission disabled in generator path  
**Designated producer:** `backend/services/intelligence/families/lactation_guidance.py`

**Migration state:**

- Production ownership migrated ✅
- Governed knowledge migration partial ⏳
- Legacy producer deletion pending ⏳

## Scope boundary (critical)

| Sub-family | Decision type | Owner today | Migration status |
|------------|---------------|-------------|------------------|
| **Medication prohibited for the patient** | Absolute contraindication regardless of breastfeeding context | Contraindications CI family | ✅ Retired (general CI) |
| **Lactation medication guidance** | Medication may be used, but breastfeeding must change or be monitored | CI lactation guidance family | ✅ Retired |

### Recommended ownership rule

| Clinical question | Owner |
|-------------------|-------|
| Should this patient take this medication at all? | Contraindications |
| Can the patient take it, but must breastfeeding stop, pause, or be monitored? | **Lactation guidance** |

Examples that belong in **lactation guidance** (not contraindications):

- Avoid breastfeeding while on drug X
- Temporarily interrupt breastfeeding during treatment
- Monitor the infant for sedation / bleeding / toxicity
- Monitor maternal milk supply
- Time doses relative to feeds
- Infant age or prematurity considerations
- Maternal dose reduction to limit infant exposure
- Relative infant dose (RID) when LactMed provides it

### Out of scope (contraindications family)

| Signal | Example | Notes |
|--------|---------|-------|
| General drug contraindication unrelated to lactation | Methotrexate in pregnancy | CI family |
| Curated `lactation_rules.json` | `codeine_lactation`, `methotrexate_lactation` | **Not used** for patient-facing findings today — LactMed/MotherToBaby/label path is authoritative |

### In scope (this migration)

- `check_lactation_safety()` full producer path
- Guideline RAG (`retrieve_reproductive_evidence`, topic=`breastfeeding`)
- FDA DailyMed lactation section scan (`label_lactation`)
- LactMed® monograph retrieval (`lactmed_record`)
- MotherToBaby breastfeeding section (`mothertobaby_record`)
- Therapeutic alternatives attachment for lactation findings
- Missing `breastfeeding` patient flag behavior
- Conflicting multi-source guidance (RAG vs LactMed vs label)
- Evidence provenance and frontend payload preservation

**Keep lactation separate from pregnancy dosing** — shared reproductive-health patient context (`sex`, `breastfeeding`, `pregnant`) but distinct evidence, recommendations, report keys, and CI producers.

---

## Lactation signal taxonomy

| Signal | Matcher | Source | In scope |
|--------|---------|--------|----------|
| Breastfeeding active | `patient.breastfeeding == true` | Patient intake gate | Required |
| Avoid breastfeeding | `LACTATION_RISK_MARKERS` | Label scan | ✅ |
| Temporarily interrupt breastfeeding | Label / LactMed narrative | Retrieved sources | ✅ |
| Monitor the infant | `monitor the infant`, LactMed | LactMed, label | ✅ |
| Monitor milk supply | Label / LactMed | Retrieved | ✅ if present |
| Timing relative to feeds | Label / LactMed | Retrieved | ✅ if present |
| Infant age / prematurity | Not structured today | Future | Context |
| Maternal dose considerations | LactMed alternate drugs | `therapeutic_alternatives` | ✅ |
| Relative infant dose (RID) | `relative_infant_dose_percent` in LactMed extra | LactMed | ✅ when available |
| Caution / limited data | `LACTATION_CAUTION_MARKERS` | Label scan | ✅ lower severity |
| Contraindicated during breastfeeding (label phrase) | Risk markers | Label | ✅ lactation guidance (breastfeeding management) |
| Missing breastfeeding status | `breastfeeding` absent/false | — | Note only, zero findings |
| Conflicting RAG vs LactMed vs label | Dedup key in `_append_finding` | Multiple sources | Preserve strongest; attach all evidence |
| Unstructured label-reference fallback | Single matching sentence | `_scan_label_lactation` | ✅ generic review recommendation |

---

## Current production path

```
generator._run_secondary_clinical_checks
  → check_lactation_safety (lactation.py)
    → per medication:
        1. retrieve_reproductive_evidence(topic="breastfeeding")  [RAG]
        2. _scan_label_lactation (DailyMed SPL sections)
        3. fetch_lactmed_record
        4. fetch_mothertobaby_record (breastfeeding_summary)
        5. attach_therapeutic_alternatives_to_lactation_findings
    → lactation_report

LegacyClinicalAdapter.collect_pipeline_findings
  → adapt_lactation_report(lactation_report)
```

**Key files:**

| File | Role |
|------|------|
| `backend/services/safety/lactation.py` | Sole producer: `check_lactation_safety`, label scan, source orchestration |
| `backend/services/evidence/lactmed.py` | LactMed NCBI Bookshelf fetch, RID, alternate drugs |
| `backend/services/evidence/mothertobaby.py` | MotherToBaby breastfeeding section |
| `backend/services/evidence/reproductive_rag.py` | Indexed guideline RAG for breastfeeding topic |
| `backend/services/evidence/dailymed.py` | DailyMed URL normalization |
| `backend/services/safety/allergies.py` | `_get_label_sections_for_med` (shared label section loader) |
| `backend/services/safety/contraindications.py` | `_split_sentences` (shared) |
| `backend/services/optimization/therapeutic_alternatives.py` | `attach_therapeutic_alternatives_to_lactation_findings` |
| `data/reference/contraindications/lactation_rules.json` | Curated rules — **not used** for patient-facing findings |
| `backend/services/knowledge/catalog_importer.py` | `lactation_rule_to_criterion` (governed snapshot import only) |

---

## Finding shape and match types

| match_type | engine | category | legacy_finding_type |
|------------|--------|----------|---------------------|
| `guideline_rag` | `lactation` | `lactation` | `lactation_safety` |
| `label_lactation` | `lactation` | `lactation` | `lactation_safety` |
| `lactmed_record` | `lactation` | `lactation` | `lactation_safety` |
| `mothertobaby_record` | `lactation` | `lactation` | `lactation_safety` |
| `lactation_rule` | — | — | Deprecated catalog path (not emitted) |

### Dedup logic

`_append_finding` deduplicates on `(medication, matched_condition, source, rule_id, match_type)`.

---

## Report payload contract (must not change)

### `lactation_report` (raw + public)

```json
{
  "lactation_finding_count": 0,
  "lactation_safety_count": 0,
  "overall_severity": "none",
  "findings": [],
  "patient_triggers_evaluated": ["breastfeeding"],
  "coverage_note": "Lactation safety evaluated via guideline RAG, LactMed®, MotherToBaby, and FDA DailyMed lactation sections — no curated lactation catalog."
}
```

Finding fields to preserve: `medication`, `raw_name`, `rxcui`, `matched_condition`, `severity`, `recommendation`, `source`, `rule_id`, `match_type`, `reference_url`, `label_excerpt`, `lactmed`, `mothertobaby`, `rag`, `therapeutic_alternatives`, `evidence_metadata`.

`public_lactation_report()` adds truncated excerpts via `_public_finding_entry` — do not change public field names.

### Generator / API top-level keys

- `lactation_report`
- `lactation_safety_count`

---

## Downstream consumers

| Consumer | Uses |
|----------|------|
| `backend/services/reports/generator.py` | `check_lactation_safety`, `public_lactation_report`, count |
| `backend/services/reports/public_view.py` | `public_lactation_report` |
| `backend/services/reports/formatter.py` | `_format_reproductive_safety_block` (combined pregnancy + lactation section) |
| `backend/services/reports/reproductive_safety.py` | `catalog_entries_from_lactation_report`, `lactation_safety_count` |
| `backend/services/reports/executive_summary.py` | Lactation count, immediate actions |
| `backend/services/reports/medication_plan.py` | `lactation` finding type in plan items |
| `backend/services/reports/patient_report.py` | Lactation keyword detection |
| `backend/services/findings/adapters.py` | `adapt_lactation_report` |
| `backend/services/findings/presentation.py` | `lactation` → `lactation_safety` group; combined `pregnancy_lactation` display |
| `backend/services/findings/ranking.py` | `lactation` rank 90 |
| `backend/services/knowledge/report_sanitizer.py` | `lactation_report`, `lactation_safety_count` |
| `backend/api.py` | Lactation evidence tiers |
| `frontend/src/lib/medicationQuestion.js` | Breastfeeding intake gate |
| `frontend/src/lib/patientAskCards.js` | Lactation ask-card topic matching |
| `frontend/src/lib/evidenceLinks.js` | LactMed / MotherToBaby source links |

---

## Curated catalog (reference only — not patient-facing)

`data/reference/contraindications/lactation_rules.json`:

| Rule ID | Drug / class | Severity | Recommendation theme |
|---------|--------------|----------|----------------------|
| `lithium_lactation` | lithium | high | Avoid breastfeeding / infant toxicity |
| `warfarin_lactation` | warfarin | moderate | Compatible with monitoring |
| `codeine_lactation` | codeine | high | Avoid — CYP2D6 infant morphine exposure |
| `methotrexate_lactation` | methotrexate | high | Contraindicated during breastfeeding |
| `ace_inhibitor_lactation` | ACE inhibitors | moderate | Limited data; consider alternative |
| `statin_lactation` | statins | moderate | Generally avoided |

Governed snapshots exist under `data/knowledge_snapshots/.../crit_lactation_*.json` for import tooling only.

---

## Architectural goal

```
Knowledge Layer (LactMed + MotherToBaby + DailyMed SPL + RAG index)
        ↓
Lactation Guidance Stage (breastfeeding gate + source merge)
        ↓
Breastfeeding-management recommendation + evidence
        ↓
Policy Engine (severity, ranking, presentation)
        ↓
Lactation Findings + lactation_report payload
```

**Do not blend with pregnancy dosing producer** — separate CI family, separate merge slot, separate inventory.

---

## Parity test checklist

- [x] Breastfeeding + lithium → LactMed finding (`lactmed_record`)
- [x] DailyMed-only finding (`label_lactation`)
- [x] MotherToBaby-only finding (`mothertobaby_record`)
- [x] RAG-only finding (`guideline_rag`)
- [x] Non-breastfeeding patient → zero findings + coverage note
- [x] Same signal from multiple sources consolidated
- [x] Conflicting / limited-data → `clinical_interpretation: review`
- [x] Temporary breastfeeding interruption theme
- [x] Infant monitoring theme
- [x] Milk-supply monitoring theme
- [x] Timing relative to feeds theme
- [x] Medication prohibited without breastfeeding context filtered
- [x] Avoid breastfeeding vs avoid medication distinguished
- [x] Unresolved medication skipped
- [x] Relative infant dose preserved in extra
- [x] Evidence provenance + primary_source attribution
- [x] Merge replaces legacy lactation findings
- [x] Generator stubs `lactation_report` before legacy adapter
- [x] Full suite green
- [ ] Demo: `examples/demo_cases/lactation_lithium_demo.txt`
- [ ] Demo: `examples/demo_cases/lactation_tmp_smx_demo.txt`

### Existing tests (reference)

| Test file | Coverage |
|-----------|----------|
| `tests/test_clinical_engine_expansion.py` | Lithium + LactMed mock |
| `tests/test_lactmed.py` | LactMed fetch / parsing |
| `tests/test_mothertobaby.py` | MotherToBaby integration |
| `tests/test_reproductive_report_ux.py` | Formatter reproductive block |
| `tests/test_phase1_increments.py` | Lactation smoke |
| `tests/test_bactrim_pregnancy.py` | Label lactation text in pregnancy context |
| `tests/test_canonical_findings.py` | `adapt_lactation_report` |

---

## Follow-up: governed knowledge alignment

Lactation findings are retrieved from live APIs and RAG — not immutable `KnowledgeRecord` objects with complete 12-field `sourceProvenance`. The deprecated `lactation_rules.json` catalog has governed snapshot criteria but is not the runtime producer.

**Tracked follow-up:**

> Index LactMed / MotherToBaby / DailyMed lactation excerpts as immutable KnowledgeRecords with complete sourceProvenance; keep live retrieval as refresh path.

---

## Deletion targets (legacy removal phase)

| Target | Condition |
|--------|-----------|
| `backend/services/safety/lactation.py` producer functions | CI `lactation_guidance` family is sole emitter; import count zero |
| `adapt_lactation_report` legacy path | Replaced by CI-enriched findings |
| `data/reference/contraindications/lactation_rules.json` | After governed KnowledgeRecord migration (optional) |

Shared utilities to **extract, not delete:** LactMed fetch, MotherToBaby fetch, label section loader, reproductive RAG.

---

## Retirement checklist

- [x] `evaluate_lactation_guidance_findings` in CI pipeline
- [x] Generator stubs legacy `lactation_report` before legacy adapter
- [x] Merge strips legacy lactation findings
- [x] Patient-gate: `breastfeeding` required
- [x] Multi-source consolidation + primary_source attribution
- [x] Parity tests pass
- [x] Full suite green
- [x] Extract shared evidence utils (`knowledge/lactation_*`, `clinical/lactation_detection.py`)
- [x] Delete legacy lactation producer (`safety/lactation.py`)
