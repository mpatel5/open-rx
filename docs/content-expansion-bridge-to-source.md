# Content Expansion — Bridge to Source (Phase 3.5)

**Status:** Complete for the 15 guideline-optimizer registry rules; AGS Beers deprescribing also promoted  
**Module:** `backend/services/knowledge/bridge_to_source_promotion.py`

Converts `crit_guideline_*` / `crit_deprescribing_*` bridge criteria to production-eligible `crit_src_*` criteria using governed evidence spans already attached to bridge artifacts.

## Lifecycle

```text
Bridge criterion + evidence → promote_bridge_criterion_to_source_extracted()
    → source_extracted snapshot → registry update → governed runtime
```

No new architecture — uses `build_source_extracted_snapshot()` and `stamp_source_extracted_criterion()`.

## Domain snapshots

| Domain | Snapshot | Rules |
|--------|----------|-------|
| AF anticoagulation | `snap_2026_08_guideline_af_v1` | `af_anticoagulation_gap` (corpus extraction) |
| AF bleeding risk | `snap_2026_08_guideline_af_bleeding_v1` | `af_triple_antithrombotic`, `af_anticoagulant_nsaid`, `af_anticoagulant_antiplatelet_nsaid_triple` |
| Hyperkalemia | `snap_2026_08_guideline_hyperkalemia_v1` | `hyperkalemia_raas_triple` |
| Heart failure | `snap_2026_08_guideline_heart_failure_v1` | `hf_missing_sglt2i`, `hf_missing_beta_blocker`, `hf_missing_mra` |
| CKD + diabetes | `snap_2026_08_guideline_ckd_diabetes_v1` | `diabetes_ckd_sglt2i_gap` |
| Diabetes ASCVD | `snap_2026_08_guideline_diabetes_v1` | `diabetes_ascvd_glp1_or_sglt2_gap` |
| COPD | `snap_2026_08_guideline_copd_v1` | `copd_maintenance_inhaler_gap`, `copd_bronchodilator_monotherapy_gap` |
| Asthma | `snap_2026_08_guideline_asthma_v1` | `asthma_ics_controller_gap` |
| Hypertension | `snap_2026_08_guideline_hypertension_v1` | `hypertension_monotherapy_gap` |
| Lipids | `snap_2026_08_guideline_lipids_v1` | `lipid_ascvd_statin_gap` |
| AGS Beers deprescribing | `snap_2026_08_deprescribing_beers_v1` | `beers_zolpidem_elderly`, `beers_nsaids_elderly_chronic`, `beers_ppi_long_term` |

Promoted Beers criterion IDs: `crit_src_beers_zolpidem_elderly`, `crit_src_beers_nsaids_elderly_chronic`, `crit_src_beers_ppi_long_term`.

Evidence links resolve to the AGS Wiley abstract URL:

`https://agsjournals.onlinelibrary.wiley.com/doi/abs/10.1111/jgs.18372`

(`sourceId: ags_beers_2023`)

### Combined production snapshot

`snap_2026_08_guideline_combined_v1` and `snap_2026_08_guideline_taps_combined_v1` currently carry **18** source-extracted criteria (15 guideline-optimizer + 3 Beers). CI tests that still assert `15` need updating when touched.

**Rebuild caveat:** the TAPS combined builder requires TAPS inactive in *candidate* builds. After merging Beers into the production TAPS combined snapshot, re-set `inst_nida_taps_v1` / `taps_governance` to `active: true` (and restore `activation_status`) or eligibility fails with `instrument_inactive`.

Run bulk promotion:

```bash
python -c "from backend.services.knowledge.bridge_to_source_promotion import promote_configured_bridge_domains; promote_configured_bridge_domains()"
```

## Related docs

- [governed-guideline-migration-coverage.md](./governed-guideline-migration-coverage.md)
- [production-operations.md](./production-operations.md)
- [openrx-completion-charter.md](./openrx-completion-charter.md)
