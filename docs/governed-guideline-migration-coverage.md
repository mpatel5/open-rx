# Governed Guideline Migration Coverage

**Phase:** 3.1d (inventory checkpoint — **complete**)  
**Last updated:** 2026-07-31

Phase 3.1d was a **coverage expansion program**, not a single catalog deletion event.
All 15 `guideline_optimizer_rules.json` entries are now `catalog_retired` with governed
equivalents. Transitional catalog-bridge parity test files were removed after the
zero-legacy cutover (`3bf0641`).

---

## Migration states

| State | Meaning |
|-------|---------|
| `catalog_only` | Catalog rule is the only runtime path |
| `candidate_available` | Source-derived candidate extracted, not yet reviewed |
| `reviewed` | Candidate clinically reviewed, not yet promoted |
| `promoted` | Governed criterion exists in an immutable snapshot |
| `shadow` | Governed path runs in parity/shadow against catalog |
| `governed_authoritative` | Governed path is authoritative; catalog rule skipped at runtime |
| `catalog_retired` | Catalog rule disabled; governed path only |

Lifecycle:

```
catalog_only
    ↓
candidate_available → reviewed → promoted
    ↓
shadow (parity validation)
    ↓
governed_authoritative
    ↓
catalog_retired
```

---

## Registry

**File:** `data/reference/guideline_migration/coverage_registry.json`  
**Loader:** `backend/services/knowledge/guideline_migration_registry.py`

Each rule entry tracks:

- `rule_id`, `clinical_domain`, `route_id`, `rule_type`
- `migration_status`
- `catalog_criterion_id` (bridge criterion in snapshot, if any)
- `governed_criterion_id` (source-extracted or promoted criterion)
- `source_guideline_id`
- `parity` — lightweight audit trail for governed-vs-catalog equivalence (not a lifecycle state)
- `catalog_runtime_skipped_when_authoritative`

### Parity metadata

Each rule carries a `parity` block:

```json
{
  "status": "passing",
  "passed": true,
  "lastVerified": "2026-07-31",
  "testSuite": [
    "tests/test_guideline_gaps_parity.py",
    "tests/test_guideline_gaps_governed_runtime.py",
    "tests/test_guideline_gaps_legacy_removal.py"
  ]
}
```

| `parity.status` | Meaning |
|-----------------|---------|
| `not_started` | No governed parity work yet |
| `helpers_available` | Parity helpers or fixtures exist; governed runtime not proven |
| `passing` | Governed path last verified equivalent to catalog |
| `failing` | Parity regression detected; governed path must not advance |

`parity.passed` and `parity.lastVerified` record the latest successful equivalence check.
`parity.testSuite` lists the tests that establish or guard parity for that rule.

### Post-cutover test hygiene (2026-07-31)

Removed after zero-legacy cutover — they only asserted legacy-vs-governed bridge parity and
were permanently skipped or redundant:

| Removed | Reason |
|---------|--------|
| `tests/test_guideline_governed_bridge_parity.py` | Entire file skipped; bridge parity retired |
| `tests/test_deprescribing_geriatric_parity.py` | Entire file skipped; bridge parity retired |
| Skipped tests in `tests/test_catalog_importer.py` | Catalog import paths return empty post-retirement |
| Legacy parity tests in `tests/test_phase1f_guideline_parity.py` | Governed-only hyperkalemia tests remain |

Active parity guardrails: `test_guideline_gaps_parity.py`, `test_guideline_gaps_governed_runtime.py`,
`test_guideline_gaps_legacy_removal.py`, `test_guideline_migration_registry.py`, and domain slices
such as `test_phase1f_guideline_parity.py` (governed runtime only).

Validation: `validate_migration_coverage_registry()`  
Tests: `tests/test_guideline_migration_registry.py`

---

## Current coverage (15 catalog rules)

| Clinical domain | Rules | Runtime today |
|-----------------|------:|---------------|
| Atrial fibrillation (anticoagulation) | 1 | **Governed** (`OPENRX_GUIDELINE_GAPS_GOVERNED_AF`) |
| Atrial fibrillation (bleeding risk) | 3 | **Governed** (`OPENRX_GUIDELINE_GAPS_GOVERNED_RUNTIME`) |
| Hyperkalemia | 1 | **Governed** (`OPENRX_GUIDELINE_GAPS_GOVERNED_HYPERKALEMIA`) |
| Heart failure | 3 | **Governed** |
| CKD + diabetes | 1 | **Governed** |
| Diabetes | 1 | **Governed** |
| Hypertension | 1 | **Governed** |
| COPD / asthma | 3 | **Governed** |
| Lipids | 1 | **Governed** |

**All 15 catalog rules:** `catalog_retired` with passing parity metadata.  
**Registry:** `data/reference/guideline_migration/coverage_registry.json` (`last_updated: 2026-07-31`).

**Additional production content (not in the 15-rule optimizer catalog):** three AGS Beers
deprescribing criteria (`crit_src_beers_*`) live in
`snap_2026_08_guideline_taps_combined_v1` / `snap_2026_08_guideline_combined_v1`
(18 source-extracted criteria total). See [content-expansion-bridge-to-source.md](./content-expansion-bridge-to-source.md).

---

## Recommended domain order

All domains in the registry are `catalog_retired`. Order below is retained for historical
reference during evidence expansion (Phase 3.2+), not active migration sequencing.

---

## Per-slice migration checklist

For each domain promoted to governed runtime:

1. Identify catalog rule(s) in registry
2. Map source guideline evidence (`sections.json` / evidence package)
3. Extract or author source-derived candidate
4. Review and promote to immutable snapshot
5. Run governed path in **shadow** with catalog fallback
6. Validate parity:
   - Eligibility and exclusions
   - Gap presence / absence
   - Severity
   - Recommended action
   - Therapeutic alternatives
   - Source provenance
   - Finding identity
   - Report structure
   - Missing snapshot behavior
   - Rollback behavior
7. Set `governed_authoritative` in registry
8. Skip catalog rule only when governed equivalent is active and authoritative
9. Eventually set `catalog_retired`

---

## Catalog retirement criteria

Retire `guideline_optimizer_rules.json` only when:

- Every active rule is `catalog_retired` in the registry
- Parity thresholds satisfied per slice
- Provenance complete for all governed criteria
- Snapshot activation and rollback tested
- Structural guards prevent silent catalog reintroduction

At that point, deleting the catalog file and loader is a **cleanup checkpoint**, not the migration itself.
