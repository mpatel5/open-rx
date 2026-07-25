# Governed Guideline Migration Coverage

**Phase:** 3.1d (inventory checkpoint)  
**Last updated:** 2026-07-25

Phase 3.1d is a **coverage expansion program**, not a single catalog deletion event.
`guideline_optimizer_rules.json` is retired only after every active rule reaches
`catalog_retired` with a governed equivalent.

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
  "lastVerified": "2026-07-25",
  "testSuite": [
    "tests/test_guideline_gaps_parity.py",
    "tests/test_guideline_gaps_governed_runtime.py"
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

Validation: `validate_migration_coverage_registry()`  
Tests: `tests/test_guideline_migration_registry.py`

---

## Current coverage (15 catalog rules)

| Clinical domain | Rules | Runtime today |
|-----------------|------:|---------------|
| Atrial fibrillation (anticoagulation) | 1 | **Governed** (`OPENRX_GUIDELINE_GAPS_GOVERNED_AF`) |
| Atrial fibrillation (bleeding risk) | 3 | Catalog |
| Hyperkalemia | 1 | **Catalog retired** — governed via `OPENRX_GUIDELINE_GAPS_GOVERNED_HYPERKALEMIA` |
| Heart failure | 3 | **Catalog retired** |
| CKD + diabetes | 1 | **Catalog retired** |
| Diabetes | 1 | **Catalog retired** |
| Hypertension | 1 | **Catalog retired** |
| COPD / asthma | 3 | **Catalog retired** |
| Lipids | 1 | **Catalog retired** |

**All 15 catalog rules:** `catalog_retired` with passing parity metadata.

---

## Recommended domain order

1. **Hyperkalemia** — bridge criterion and parity helpers already exist
2. **Heart failure** — structured GDMT gap logic
3. **CKD / diabetes** — structured eligibility and treatment gaps
4. **Diabetes ASCVD** — overlaps with lipids domain
5. **Pregnancy** — when evidence packages are ready
6. **CAP and infectious disease** — higher contextual complexity (severity, microbiology, resistance)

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
