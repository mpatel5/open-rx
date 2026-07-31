# Phase 1 — Source-first governed knowledge migration plan

Companion to [constitution.md](./constitution.md) principle 3 and [phase-1a-clinical-audit.md](./phase-1a-clinical-audit.md).

**Status:** Active architecture direction (2026-07-24)  
**Supersedes:** Treating `catalog_importer.py` or legacy engine delegation as the final governed knowledge architecture.

---

## Problem statement

The current transitional work imports manually maintained JSON catalogs into `StructuredCriterion` records and evaluates many of them by delegating to legacy engines (`_rule_matches`, `_geriatric_rule_matches`, `evaluate_guideline_overrides`, `_med_matches_curated_rule`).

That path is **only a compatibility bridge**. It does **not** satisfy the OpenRx source-first requirement:

> Parsed and validated source-derived knowledge may be cached in versioned snapshots. Every cached criterion must remain traceable to the exact source document, source span, version, extraction process, and validation record.

Legacy parity alone is insufficient for promotion to production.

---

## Required final flow

```text
DailyMed | approved clinical guideline | MedlinePlus
        ↓
versioned source document
        ↓
parsed source sections
        ↓
normalized clinical concepts
        ↓
extracted candidate StructuredCriterion
        ↓
source-span validation
        ↓
lifecycle promotion
        ↓
active governed snapshot (production-eligible)
        ↓
generic deterministic evaluator
```

**Not acceptable as final architecture:**

```text
Reference catalog → catalog_importer → StructuredCriterion → legacy matching delegation
```

---

## Transitional bridge (current — explicitly temporary)

| Mechanism | Purpose | Production eligible? |
|-----------|---------|----------------------|
| `catalog_importer.py` | Bulk import from `data/reference/*.json` | **No** |
| `legacyRuleGates` | Delegate to deprescribing / geriatric / dose-override engines | **No** — remove from target architecture |
| `catalogMatchRule` | Delegate to `_med_matches_curated_rule` | **No** — parity testing only |
| Proof slice priority in `snapshot_builder` | Build-layer ID collision avoidance | **No** — replace with lifecycle/supersession policy |
| `snap_2026_07_clinical_v1` (82 criteria) | Transitional migration snapshot | **No** — not the final knowledge store |

Legacy engines remain available for **legacy parity comparison** until each domain has a source-derived replacement.

---

## Provenance classification (required on every criterion)

| Value | Meaning | May remain in production snapshot? |
|-------|---------|-----------------------------------|
| `source_extracted` | Extracted from authoritative source with full span validation | **Yes** |
| `legacy_migrated` | Imported from manually maintained JSON catalog | **No** |
| `manually_authored_test_only` | Hand-authored vertical slice / regression fixture | **No** |

Only `source_extracted` criteria may remain in the final production knowledge snapshot.

---

## Source-first acceptance criteria

A catalog-imported criterion **cannot** satisfy final acceptance solely because it matches legacy behavior.

Final promotion requires **all** of:

1. **Authoritative source document** — DailyMed SPL, approved guideline document, or MedlinePlus record (patient education only).
2. **Source version** — document version / retrieval timestamp / guideline edition.
3. **Source section** — e.g. Drug Interactions, Contraindications, Dosage and Administration.
4. **Exact supporting source span** — verbatim excerpt with character offsets or stable section anchor.
5. **Extraction method** — parser version, model version, or human extraction record.
6. **Validation record** — pharmacist/clinical review, automated span check, regression test ID.
7. **Knowledge snapshot membership** — explicit promotion into an active production snapshot.

Stored on criterion as `sourceProvenance` (see `backend/services/knowledge/provenance_policy.py`).

---

## Dual parity goals

| Goal | Question | Sufficient for production? |
|------|----------|---------------------------|
| **Legacy parity** | Does governed output reproduce current legacy behavior? | No |
| **Source fidelity** | Does the criterion accurately represent the authoritative source? | Required |

Both must pass for domain cutover. Legacy parity without source fidelity is bridge-only.

---

## Criterion activation (target — replaces build-layer priority)

Activation must be governed by:

- source version
- `lifecycleStatus` (`extracted` → `validation_pending` → `validated` → `active`)
- snapshot membership and `production_eligible` flag on manifest
- supersession state (`superseded`, `retired`)
- validation and promotion policy (`clinical_policy_v1` + governance checklist)

**Do not** rely on proof slices winning by `snapshot_builder` import order.

---

## Source-specific ingestion pipelines (replace catalog_importer as primary)

| Pipeline | Authoritative source | Replaces |
|----------|---------------------|----------|
| **DailyMed label ingestion** | FDA SPL | DDI pair catalog, CI rules, dose sections, contraindications |
| **Guideline document ingestion** | Society guideline PDFs / RAG corpus | `guideline_optimizer_rules.json`, deprescribing JSON |
| **MedlinePlus ingestion** | NLM MedlinePlus | Patient education spans only |

`catalog_importer.py` remains for transitional parity only until each domain is re-sourced.

---

## Drug–drug interactions (source-first — no DDI pair catalog seeding)

Production governed DDI must **not** be seeded from `curated_drug_interactions.json`.

Required flow per interaction evaluation:

1. Resolve both medications and ingredients (RxNorm).
2. Retrieve governed DailyMed labels for both drugs.
3. Parse relevant sections from both labels (Drug Interactions, Contraindications, etc.).
4. Extract interaction criteria from source spans.
5. Validate criteria against source spans.
6. Evaluate generically via expression trees + normalized codes.

Transitional DDI criteria in `snap_2026_07_clinical_v1` are `legacy_migrated` and must be replaced.

---

## Domain cutover checklist (per domain)

Before retiring legacy behavior for a domain:

- [ ] Source-span validation
- [ ] Normalized-code matching (RxNorm / SNOMED / LOINC as applicable)
- [ ] Clinical review record
- [ ] Regression testing
- [ ] Legacy comparison (parity report)
- [ ] Insufficient-evidence testing (criterion must not fire without span)
- [ ] Snapshot deactivation testing (invariant 8)

Do not delete safety-critical legacy engines until the replacement passes all gates.

---

## Final cutover test

> Rebuild the active clinical knowledge snapshot using only DailyMed, approved clinical guideline, and MedlinePlus source documents. Do not read any legacy clinical JSON catalog. The resulting system must still generate its supported findings entirely from source-derived criteria.

Implemented as `tests/test_source_first_cutover.py` (expected to fail until pipelines land).

Set `OPENRX_GOVERNED_SOURCE_EXTRACTED_ONLY=1` to restrict evaluation to `provenanceClassification=source_extracted` criteria during staging of the production snapshot.

---

## Migration phases (revised)

| Phase | Deliverable |
|-------|-------------|
| **1B–1E (done)** | Transitional snapshot, generic evaluator, legacy parity harness |
| **1C** | DailyMed ingestion → `source_extracted` renal / interaction / CI criteria |
| **1D** | Guideline ingestion → `source_extracted` optimizer / deprescribing criteria |
| **1E** | MedlinePlus patient-education spans (non-decision) |
| **1F** | Production snapshot promotion policy; retire `legacyRuleGates` / `catalogMatchRule` |
| **Cutover** | `test_source_first_cutover` green; `active.json` points to production snapshot |

---

## Current snapshot inventory (`snap_2026_07_clinical_v1`)

| Provenance | Count (approx.) | Production eligible |
|------------|-----------------|---------------------|
| `manually_authored_test_only` | 5 proof slices | No |
| `legacy_migrated` | 77 bulk imports | No |
| `source_extracted` | 0 | — |

Treat this snapshot as a **transitional migration artifact** for parallel mode and regression testing only.
