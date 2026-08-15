# Opioid / substance next steps

## Blocked automated downloads (HTTP 403)

These official sources cannot be fetched by the sync client and must be imported manually:

| Source | Suggested URL | `--source-type` |
|--------|---------------|-----------------|
| CDC Clinical Practice Guideline for Prescribing Opioids for Pain (2022) | `https://www.cdc.gov/opioids/providers/prescribing/guideline.html` (download PDF in browser) | `cdc_guideline` |
| CDC overdose prevention clinical guidance | CDC overdose-prevention clinical guidance pages | `cdc_overdose_prevention` |
| SAMHSA TIP 63 — Medications for Opioid Use Disorder | SAMHSA store TIP 63 product page | `samhsa_tip` |

### Manual import (CLI)

```bash
PYTHONPATH=. python scripts/import_substance_source.py \
  --file /path/to/cdc_opioid_guideline.pdf \
  --source-url "https://www.cdc.gov/opioids/providers/prescribing/guideline.html" \
  --publisher CDC \
  --source-type cdc_guideline \
  --publication-date 2022-11-04

PYTHONPATH=. python scripts/import_substance_source.py \
  --file /path/to/samhsa_tip63.pdf \
  --source-url "https://store.samhsa.gov/product/tip-63-medications-opioid-use-disorder/PEP21-02-01-002" \
  --publisher SAMHSA \
  --source-type samhsa_tip
```

Or use Knowledge Management → **Substance Intake**.

## Candidate criteria already staged (inactive)

| Criterion | Status | Needs before activation |
|-----------|--------|-------------------------|
| `crit_production_concurrent_cns_depressant_v3` | candidate | clinical review |
| `crit_production_opioid_naloxone_consider_v3` | candidate | clinical review + full CDC PDF confirmation + overdose-risk factor binding |

## MME / dependency-risk engine

Not authored yet. Placeholder:

`data/knowledge_snapshots/snapshots/snap_2026_08_substance_evidence_v3/supporting/mme_conversion_factors_pending.json`

Rules:

1. Do **not** invent MME conversion factors or hard dose cutoffs in code.
2. After CDC PDF manual intake, extract exact passages into governed evidence objects.
3. Only then populate conversion factors / any dose-threshold criteria and send for clinical review.

## Opioid Safety Trajectory (deterministic v1)

See [`docs/opioid-safety-trajectory.md`](./opioid-safety-trajectory.md).

Implemented as an extension of `substance_related_risk` (not a new CI family). Trajectory classification uses transparent rules; observational factors without governed thresholds are detected but do not escalate state alone. Predictive models remain disabled. MME remains unavailable until the placeholder above is governed.

## Other activation blockers

- `snap_2026_08_substance_evidence_v3` remains inactive (`production_eligible: false`)
- NIDA TAPS (`inst_nida_taps_v1`) is **active** in production via
  `snap_2026_08_guideline_taps_combined_v1` (re-enable after combined rebuilds —
  candidate builds may leave TAPS inactive)
- SAMHSA SBIRT pathway remains `pending_license_review`
