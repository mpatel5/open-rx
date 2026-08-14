# Production Operations (Phase 3.6)

**Status:** Active  
**Module:** `backend/services/knowledge/production_ops.py`

Operational configuration for running OpenRx with governed guideline knowledge as the
authoritative production path.

## Production defaults

On API startup, `apply_production_defaults()` enables governed guideline runtime flags
unless `OPENRX_DISABLE_PRODUCTION_DEFAULTS=1`:

| Flag | Default | Purpose |
|------|---------|---------|
| `OPENRX_GUIDELINE_GAPS_GOVERNED_RUNTIME` | `1` | Master switch — suppress frozen catalog runtime |
| `OPENRX_GUIDELINE_GAPS_GOVERNED_AF` | `1` | AF anticoagulation governed authority |
| `OPENRX_GUIDELINE_GAPS_GOVERNED_HYPERKALEMIA` | `1` | Hyperkalemia governed authority |

With the master flag on, `guideline_gaps_production` does **not** call
`evaluate_guideline_optimizer_rules()`. Findings originate only from governed criteria
in the active snapshot. There is **no catalog fallback** when governed runtime is enabled
but the active snapshot is missing — affected rules produce zero findings.

## Default active snapshot

Production runtime activates:

`snap_2026_08_guideline_taps_combined_v1`

(guidelines + NIDA TAPS). API startup (`bootstrap_production_operations`) prefers this
bundle when present. The guideline-only rebuild base remains:

`snap_2026_08_guideline_combined_v1`

Built from all domain source-extracted snapshots (AF, bleeding risk, HF, diabetes, COPD,
asthma, hypertension, lipids, hyperkalemia).

Bootstrap (build + activate):

```bash
python -c "from backend.services.knowledge.production_ops import bootstrap_production_operations; print(bootstrap_production_operations())"
```

Or via Knowledge Management API: `POST /api/knowledge/production/bootstrap`

Active pointer: `data/knowledge_snapshots/active.json`

Staging override: `OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT=<snapshot_id>`

## Rollback

1. **Deactivate snapshot** — `POST /api/knowledge/snapshots/rollback`  
   Clears `active.json`. Governed rules produce zero findings (no catalog fallback when
   master flag is on).

2. **Disable governed runtime** — set `OPENRX_DISABLE_PRODUCTION_DEFAULTS=1` and unset
   `OPENRX_GUIDELINE_GAPS_GOVERNED_RUNTIME`. Not recommended in production; catalog is
   frozen reference only.

3. **Prior snapshot** — re-activate a previous snapshot id via KM UI or
   `POST /api/knowledge/snapshots/activate`.

## Monitoring

Health report: `GET /api/knowledge/health` (also on KM dashboard as `production_health`)

Checks:

- `validate_migration_coverage_registry()` — registry integrity
- Active snapshot loaded with all governed criteria available
- Parity status per rule
- `missing_governed_criteria` — rules enabled but criterion absent from active snapshot
- `catalog_skip_rule_ids` — rules suppressed from frozen catalog

`healthy: true` requires valid registry, active snapshot, no missing criteria, no parity issues.

## Snapshot lifecycle

```text
Domain promotion → combined snapshot build → explicit activation → runtime
    ↓ failure
Rollback (deactivate pointer, retain snapshot bundles on disk)
```

Promotion history: `GET /api/knowledge/promotions`  
Snapshot history: `GET /api/knowledge/snapshots`

## Related docs

- [openrx-completion-charter.md](./openrx-completion-charter.md)
- [governed-guideline-migration-coverage.md](./governed-guideline-migration-coverage.md)
- [knowledge-management-ui.md](./knowledge-management-ui.md)
