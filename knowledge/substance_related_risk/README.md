# Substance-related medication risk knowledge

Governed, versioned clinical knowledge for the `substance_related_risk` Clinical Intelligence family.

## Lifecycle

```text
source ingestion
→ extraction
→ terminology normalization
→ evidence
→ candidate criterion
→ knowledge review
→ approved
→ staging snapshot
→ parallel evaluation
→ production activation
```

Governed review objects live under each snapshot's `knowledge_reviews/` directory. Use the Knowledge Ops API for the review checklist:

```bash
GET /api/knowledge/ops/substance/{snapshot_id}
```

## Instrument governance state machine

Screening instruments use explicit, non-contradictory states instead of mixing license and content flags:

| Field | Example (production TAPS) |
|-------|------------------------------|
| `license_status` | `verified` |
| `clinical_validation_status` | `validated` (or domain equivalent) |
| `implementation_status` | `active` / instrument `active: true` |
| `content_status` | instrument content shipped in snapshot |

`public_domain_status` remains a separate attribution/provenance field when applicable.

**Production:** NIDA TAPS (`inst_nida_taps_v1`) is active in
`snap_2026_08_guideline_taps_combined_v1`. See
[docs/production-operations.md](../../docs/production-operations.md).

## Future: KnowledgeStatement

Recommendations will migrate to a unified `KnowledgeStatement` object (`risk`, `recommendation`, `monitoring`, `counseling`, etc.) shared across all Clinical Intelligence families. Schema: `knowledge/schemas/knowledge_statement.schema.json`.

## Layout

```text
knowledge/substance_related_risk/
  sources/                 # raw source documents and intake manifests
  evidence/                # working evidence records before snapshot promotion
  criteria/                # candidate criteria before snapshot promotion
  entity_groups/           # medication and substance group definitions
  recommendations/         # source-supported recommendations
  screening_instruments/   # NIDA / SAMHSA instrument definitions and scoring rules
  test_cases/              # generated regression cases
  snapshots/               # snapshot build manifests
  schemas/                 # JSON schema contracts
```

Runtime evaluation loads **only** promoted snapshot artifacts under `data/knowledge_snapshots/snapshots/`.

## Supported ingestion sources

- DailyMed SPL XML/API
- FDA guidance and safety documents
- CDC guideline documents
- NIDA screening instruments
- SAMHSA guidance
- RxNorm
- RxClass / MED-RT

## Finding kinds

| Kind | Description |
|------|-------------|
| `combination_safety` | Concurrent medication/substance exposure risk from governed criteria |
| `validated_screening_result` | Instrument score band only — never a diagnosis |
| `clinical_diagnosis` | **Not produced by this family** |

## Snapshots

- **Production (with TAPS):** `snap_2026_08_guideline_taps_combined_v1`
- **Domain staging (substance-only):** `snap_2026_08_substance_related_risk_v1` may remain
  inactive for isolated parallel eval:

```bash
export OPENRX_GOVERNED_PARALLEL=1
export OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT=snap_2026_08_substance_related_risk_v1
```

Phase 2 evidence staging snapshot: `snap_2026_08_substance_evidence_v1` (also inactive). See `docs/substance-related-risk-evidence-phase2.md`.
