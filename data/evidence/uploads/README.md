# Tier 6 — Manual evidence uploads

Drop authorized PDFs or `.txt` files here when no Tier 1–5 channel exists
(or when a licensed PDF is already in hand). Operator must have redistribution
rights. This path is **not** a workaround for scraping blocked sites.

## Quick start

```bash
# 1) Drop a file using the naming convention (or add a sidecar — see below)
cp /path/to/guideline.pdf \
  data/evidence/uploads/cardiology__acc__hf_guideline__2022.pdf

# 2) Process pending uploads
python -m backend.services.evidence.acquisition.manual_upload

# Dry-run
python -m backend.services.evidence.acquisition.manual_upload --dry-run
```

Processed sources move to `uploads/processed/`. Packages land under
`data/evidence/{domain}/{org}/{doc_id}_{version}/` with `source.*`,
`extracted.txt`, and `meta.json`.

## Filename convention

```
{domain}__{org}__{doc_id}__{version}.pdf
```

Example: `geriatrics__beers__ags_beers_criteria__2023.pdf`

## Optional sidecar metadata

Same basename + `.meta.json` (or `file.pdf.meta.json`):

```json
{
  "organization": "American Geriatrics Society",
  "organization_id": "beers",
  "domain": "geriatrics",
  "title": "AGS Beers Criteria 2023",
  "version": "2023",
  "rag_partition": "geriatrics/beers",
  "license_status": "operator_attested",
  "license_notes": "Institutional license / permitted internal use",
  "source_url": null
}
```

Sidecar fields override filename inference. Free-form filenames require a sidecar
with at least `rag_partition` (or `domain` + `organization_id`).

## Text extraction

PDF text layer is extracted with PyMuPDF. Scanned PDFs with an empty text layer
are flagged `ocr_needed` in `meta.json` — OCR is not run automatically.

See: `docs/evidence_acquisition.md`
