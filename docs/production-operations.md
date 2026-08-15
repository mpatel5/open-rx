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

(guidelines + AGS Beers deprescribing + NIDA TAPS). That bundle currently has **18**
source-extracted criteria (15 guideline-optimizer rules + 3 Beers). API startup
(`bootstrap_production_operations`) prefers this bundle when present.

The guideline-only rebuild base remains:

`snap_2026_08_guideline_combined_v1`

Built from domain source-extracted snapshots (AF, bleeding risk, HF, diabetes, COPD,
asthma, hypertension, lipids, hyperkalemia, **Beers deprescribing**).

Beers domain snapshot: `snap_2026_08_deprescribing_beers_v1`  
Criteria: `crit_src_beers_zolpidem_elderly`, `crit_src_beers_nsaids_elderly_chronic`,
`crit_src_beers_ppi_long_term`. Evidence URL:
`https://agsjournals.onlinelibrary.wiley.com/doi/abs/10.1111/jgs.18372`.

### Rebuild / CI notes

- Rebuilding the TAPS combined candidate can leave TAPS `active: false`. Production
  activation must re-enable `inst_nida_taps_v1` (and `taps_governance`) or reviews
  hit `instrument_inactive`.
- Domain Beers packages used in bootstrap must include a valid `manifest.json`.
- PDF med-list extraction may report method `columnar_table` (Mary-style Drug /
  Strength / Directions PDFs); tests still expecting `medication_section` are stale.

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
