# Partitioned evidence stores

Directories under `data/evidence/` are **retrieval scopes** for Hybrid RAG — not a dump of scraped HTML.

```
domain_or_specialty / organization /
```

Examples: `medication_safety/dailymed`, `cardiology/acc`, `pregnancy/lactmed`.

## How content arrives

Content is **acquired** via connectors documented in:

- [`docs/evidence_acquisition.md`](../../docs/evidence_acquisition.md)
- [`data/reference/evidence_acquisition/source_connectors.json`](../reference/evidence_acquisition/source_connectors.json)

Acquisition priority: official API → bulk download → PMC XML → official PDF → licensed API → manual upload (`uploads/`).

Society portal URLs live in `guideline_society_portals.json` as **discovery / connector config** for Tier 4 — not a mandate to scrape hubs.

## Empty placeholders

`.gitkeep` folders are intentional scaffolding. Do not treat empty partitions as indexed evidence. The Acquisition Engine (normalize → version → chunk → embed → index) populates them.

## Executable acquisition paths

| Tier | Command |
|------|---------|
| 6 Manual upload | `python -m backend.services.evidence.acquisition.manual_upload` |
| 4 Official PDF (curated allowlist) | `python -m backend.services.evidence.acquisition.official_pdf` |
| 6 Guideline / ISMP raw PDF intake | `python scripts/ingest_guideline.py Guidelines/<domain>/<org>/<slug>/source.pdf` |

### Raw vs processed vs executable knowledge

| Location | Role |
|----------|------|
| `Guidelines/` | Raw PDF intake and immutable source archive for society guidelines |
| `ISMP/` | Raw ISMP PDF intake archive |
| `data/evidence/` | Processed, governed evidence packages (`metadata.json`, `extracted.txt`, `sections.json`, …) |
| `data/knowledge_snapshots/` | Reviewed executable criteria and evidence records |
| `Licenses/` | License agreements referenced from package metadata; not moved into evidence packages |

Raw documents enter through `Guidelines/` or another source-specific raw folder. Processed source evidence lives in `data/evidence/`. Reviewed executable knowledge lives in `data/knowledge_snapshots/`.

### Governed guideline evidence package

After `scripts/ingest_guideline.py` processes a raw PDF, the matching package under `data/evidence/<domain>/<organization>/<document_slug>/` contains:

- `source.pdf` — exact copy of the archived raw PDF
- `extracted.txt` — text extraction output
- `metadata.json` — governed document metadata (`meta.json` retained as a compatibility alias)
- `sections.json` — detected section headings and keys
- `document_hash.txt` — SHA-256 of `source.pdf`
- `extraction_report.json` — extraction diagnostics and warnings

Ingestion does **not** generate or activate clinical criteria. Use the existing guideline snapshot pipeline separately after the evidence package is ready.

## Cost and education

`cost/` and `patient_education/` may hold non-clinical or education artifacts for completeness. Clinical finding engines should still respect domain boundaries (`backend/models/evidence_domains.py`).

## Provenance

Indexed documents should carry organization, domain, title, version, `acquisition.method`, `license.status`, and parser — so findings can cite them via `evidence_domain` / `evidence_source`.
