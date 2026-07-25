# ISMP raw intake archive (legacy)

**Migrated:** All PDFs formerly in this folder now live under the governed layout:

```text
Guidelines/medication_safety/ismp/<document_slug>/source.pdf
```

Use that path for new ISMP intake and ingestion:

```bash
python scripts/ingest_guideline.py Guidelines/medication_safety/ismp/<document_slug>/source.pdf
```

Processed packages are written under `data/evidence/medication_safety/ismp/`.

The top-level `ISMP/` directory is retained only as a legacy placeholder; do not add new PDFs here.
