# Guidelines raw intake archive

Place authorized society guideline PDFs here before ingestion.

```text
Guidelines/
└── <clinical_domain>/
    └── <organization>/
        └── <document_slug>/
            ├── source.pdf
            └── ingest.sidecar.json   # optional metadata override
```

Ingest into governed evidence packages with:

```bash
python scripts/ingest_guideline.py Guidelines/<clinical_domain>/<organization>/<document_slug>/source.pdf
```

Processed packages are written to the matching path under `data/evidence/`. Reviewed executable criteria remain in `data/knowledge_snapshots/`.

Do not place DailyMed SPL files, API responses, generated criteria, knowledge snapshots, curated JSON catalogs, SQLite caches, or license agreements in this folder.
