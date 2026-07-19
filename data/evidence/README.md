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

See `uploads/README.md`, `ACQUISITION_LOG.md`, and `data/reference/evidence_acquisition/tier4_official_pdfs.json`. PDFs under `data/evidence/` are gitignored; keep `meta.json` + `extracted.txt`.

## Cost and education

`cost/` and `patient_education/` may hold non-clinical or education artifacts for completeness. Clinical finding engines should still respect domain boundaries (`backend/models/evidence_domains.py`).

## Provenance

Indexed documents should carry organization, domain, title, version, `acquisition.method`, `license.status`, and parser — so findings can cite them via `evidence_domain` / `evidence_source`.
