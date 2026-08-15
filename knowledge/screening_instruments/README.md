# Governed screening instruments

Instrument definitions, branching, scoring, and interpretation rules live here as versioned data.
Runtime evaluation uses the generic `ScreeningEngine` in `backend/services/knowledge/sources/screening/`.

No instrument wording, thresholds, or interpretation labels may be hardcoded in application logic.

## Production note (NIDA TAPS)

`inst_nida_taps_v1` is **active** in the production combined snapshot
`snap_2026_08_guideline_taps_combined_v1`. Candidate rebuilds of that combined bundle may leave
TAPS inactive by design — re-enable `active: true` on the instrument (and `taps_governance`) before
shipping. See [docs/production-operations.md](../../docs/production-operations.md).
