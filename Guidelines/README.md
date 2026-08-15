# Guidelines raw intake archive

Place authorized society guideline PDFs here before ingestion. This tree is the governed **raw** intake layout; processed evidence packages live under `data/evidence/`, and reviewed executable criteria live under `data/knowledge_snapshots/`.

## Path contract

Every raw guideline PDF must follow:

```text
Guidelines/<clinical_domain>/<organization>/<document_slug>/source.pdf
```

The relative path beneath `Guidelines/` must mirror the processed evidence package one-to-one:

```text
data/evidence/<clinical_domain>/<organization>/<document_slug>/
```

### Naming rules

- Use **lowercase snake_case** for `clinical_domain`, `organization`, and `document_slug`.
- The PDF filename is always **`source.pdf`** (not the original publisher filename).
- Preserve annual versions as separate slugs (for example `soc_2026_dc26s001_2026` and `soc_2027_dc27s001_2027`); do not overwrite prior-year intake folders.
- Do not place two different PDFs in the same `document_slug` folder. Duplicate destinations are rejected during migration and ingestion.

### Clinical domains

Use these domain folder names (create only when you have source PDFs):

| Domain | Folder |
|--------|--------|
| Cardiology | `cardiology/` |
| Diabetes | `diabetes/` |
| Nephrology | `nephrology/` |
| Infectious disease | `infectious/` (not `infectious_disease/`) |
| Preventive | `preventive/` |
| Medication safety | `medication_safety/` |

Under `medication_safety/`, common organizations include `ags/`, `ismp/`, `fda_safety_communications/`, and `cdc_medication_safety/`.

## Examples

### ADA Standards of Care (multi-section)

ADA publishes separate section PDFs; each maps to its own evidence package slug:

```text
Guidelines/diabetes/ada/soc_2026_dc26s001_2026/source.pdf
  -> data/evidence/diabetes/ada/soc_2026_dc26s001_2026/

Guidelines/diabetes/ada/soc_2026_dca_soc_2026_suppl_2026/source.pdf
  -> data/evidence/diabetes/ada/soc_2026_dca_soc_2026_suppl_2026/
```

### AGS Beers Criteria

```text
Guidelines/medication_safety/ags/beers_criteria_2023/source.pdf
  -> data/evidence/medication_safety/ags/beers_criteria_2023/
```

Use `beers_criteria_2023`, not `beer_criteria_2023`.

Production evidence links for Beers findings use the Wiley abstract URL
(`https://agsjournals.onlinelibrary.wiley.com/doi/abs/10.1111/jgs.18372`,
`sourceId: ags_beers_2023`). The local `source.pdf` under `Guidelines/` is gitignored
raw intake and is **not** shipped in the Render Docker image.

### ACC/AHA cardiology guideline

```text
Guidelines/cardiology/acc_aha/af_2023_acc_aha_accp_hrs/source.pdf
  -> data/evidence/cardiology/acc_aha/af_2023_acc_aha_accp_hrs/
```

### ISMP (new intake)

New ISMP safety sheets use the governed layout:

```text
Guidelines/medication_safety/ismp/<document_slug>/source.pdf
  -> data/evidence/medication_safety/ismp/<document_slug>/
```

## Legacy ISMP/ directory

The top-level `ISMP/` directory remains a **legacy** raw intake location for existing safety-sheet PDFs. Do not add new ISMP content there; use `Guidelines/medication_safety/ismp/` instead. See `ISMP/README.md`.

## Ingestion

Ingest a raw PDF into its matching governed evidence package:

```bash
python scripts/ingest_guideline.py Guidelines/<clinical_domain>/<organization>/<document_slug>/source.pdf
```

Ingestion writes `source.pdf`, `extracted.txt`, `metadata.json`, `sections.json`, `document_hash.txt`, and `extraction_report.json` under the mirrored `data/evidence/` path. It does **not** create or activate knowledge snapshots.

## Migration

To migrate legacy flat PDF layouts into this contract:

```bash
python scripts/migrate_guidelines_intake.py          # dry-run
python scripts/migrate_guidelines_intake.py --execute
```

The migration manifest is written to `data/mappings/guidelines_raw_migration_manifest.json`.

## Do not store here

Do not place DailyMed SPL files, API responses, generated criteria, knowledge snapshots, curated JSON catalogs, SQLite caches, or license agreements in this folder.
