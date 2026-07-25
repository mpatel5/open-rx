# Content Expansion — Bridge to Source (Phase 3.5)

**Status:** Active (asthma domain complete)  
**Module:** `backend/services/knowledge/bridge_to_source_promotion.py`

Converts `crit_guideline_*` bridge criteria to production-eligible `crit_src_*` criteria using governed evidence spans already attached to bridge artifacts.

## Lifecycle

```text
Bridge criterion + evidence → promote_bridge_criterion_to_source_extracted()
    → source_extracted snapshot → registry update → governed runtime
```

No new architecture — uses `build_source_extracted_snapshot()` and `stamp_source_extracted_criterion()`.

## Completed domains

| Domain | Rule | Source snapshot | Governed criterion |
|--------|------|-----------------|-------------------|
| Asthma (COPD/asthma) | `asthma_ics_controller_gap` | `snap_2026_08_guideline_asthma_v1` | `crit_src_asthma_ics_controller_gap` |

## Remaining domains

Follow `recommended_domain_order` in `coverage_registry.json`. Domains with existing `crit_src_*` snapshots (e.g. AF anticoagulation) are already source-extracted; remaining bridge-only rules use this promotion path or full corpus extraction when available.

## Related docs

- [governed-guideline-migration-coverage.md](./governed-guideline-migration-coverage.md)
- [openrx-completion-charter.md](./openrx-completion-charter.md)
