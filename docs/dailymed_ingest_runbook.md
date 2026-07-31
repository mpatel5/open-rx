# DailyMed bulk ingest — Windows runbook

Companion to the "DailyMed PostgreSQL & RAG Implementation" spec.
Files: `database/dailymed_schema.sql`, `scripts/ingest_dailymed_bulk.py`.

Prereqs already done: PostgreSQL 18 installed (port 5432), pgvector built and
installed, all 6 `dm_spl_release_human_rx_part*.zip` extracted under
`data\dailymed\spl\` (inner label zips — the script reads XML from them
directly; no further extraction needed).

## 1. Create database + user (once)

Open **SQL Shell (psql)** from the Start Menu (Enter through defaults, then your
postgres password), and run:

```sql
CREATE USER openrx WITH PASSWORD 'openrx';
CREATE DATABASE openrx OWNER openrx;
GRANT ALL PRIVILEGES ON DATABASE openrx TO openrx;
```

Then connect to the new DB and enable extensions (must be superuser):

```
\c openrx
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
SELECT '[1,2,3]'::vector;   -- expect: [1,2,3]
```

(Equivalent in pgAdmin: Query Tool on the `openrx` DB as user `postgres`.)

## 2. Apply the schema

Still in SQL Shell connected to `openrx` (or pgAdmin Query Tool → open file):

```
\i 'C:/Users/pri83/OneDrive/Documents/Claude/Projects/Sparc 2026/openrx/database/dailymed_schema.sql'
```

Idempotent — safe to re-run.

## 3. Install the Python dependency

```powershell
pip install psycopg2-binary
```

## 4. Smoke test (500 files)

```powershell
cd "C:\Users\pri83\OneDrive\Documents\Claude\Projects\Sparc 2026\openrx"
python scripts\ingest_dailymed_bulk.py --input-dir data\dailymed\spl --database-url postgresql://openrx:openrx@localhost:5432/openrx --limit 500
```

Expect batch progress lines and `Done. processed=~500 skipped=0 errors=0-ish`.

## 5. Full run (~54,500 files)

Same command without `--limit`:

```powershell
python scripts\ingest_dailymed_bulk.py --input-dir data\dailymed\spl --database-url postgresql://openrx:openrx@localhost:5432/openrx
```

Notes:
- Expect roughly 30–90 min depending on disk/CPU. Progress prints every 250 files.
- Safe to interrupt (Ctrl+C) and re-run: already-parsed files are skipped,
  interrupted (`pending`) files are retried.
- OneDrive: make sure `data\dailymed\spl` is "Always keep on this device" so
  reads don't trigger per-file cloud downloads mid-run.

## 6. Verify

In SQL Shell / pgAdmin against `openrx`:

```sql
-- 1. Total labels                      → ~54,000+
SELECT count(*) FROM dailymed_labels;

-- 1b. Archive status                   → mostly parsed, few failed, zero pending
SELECT parse_status, count(*) FROM dailymed_source_files GROUP BY parse_status;

-- 1c. No label missing its raw source  → 0
SELECT count(*) FROM dailymed_labels l
JOIN dailymed_source_files sf ON sf.id = l.source_file_id
WHERE sf.raw_xml IS NULL OR length(sf.raw_xml) = 0;

-- 2. Products                          → ~30,000–50,000+
SELECT count(*) FROM dailymed_products;

-- 3. Metformin present with routes
SELECT product_name, route_label, dose_form_label, set_id FROM dailymed_products
WHERE product_name_norm ILIKE '%metformin%' LIMIT 5;

-- 4. Lisinopril contraindications
SELECT section_title, left(section_text, 200)
FROM dailymed_sections
WHERE set_id IN (SELECT set_id FROM dailymed_products WHERE product_name_norm = 'lisinopril')
  AND section_code = '34070-3';

-- 4b. Reassembled Warnings & Precautions (container section)
SELECT dailymed_full_section_text(id)
FROM dailymed_sections
WHERE section_code = '43685-7'
  AND label_id = (SELECT label_id FROM dailymed_products
                  WHERE product_name_norm ILIKE '%valacyclovir%' LIMIT 1);

-- 5. One current row per set_id        → <= label count
SELECT count(*) FROM dailymed_current_labels;

-- 6. pgvector installed
SELECT extname, extversion FROM pg_extension WHERE extname = 'vector';

-- 7. Chunks table exists, empty        → 0 (embeddings come later)
SELECT count(*) FROM dailymed_section_chunks;
```

## Deviations from the spec (intentional)

1. **Inner zips**: the full release unpacks to ~54k label *zips*, not loose XML.
   The script reads `.xml` members out of each zip in memory
   (`source_file = "partN/prescription/xxx.zip::yyy.xml"`). Corrupt zips /
   zips without XML are archived byte-for-byte with `parse_status='failed'`.
2. **Products unique index**: the spec's inline
   `UNIQUE (label_id, product_name_norm, COALESCE(...))` is not valid Postgres
   DDL (no expressions in table constraints) — implemented as the equivalent
   unique expression index `uq_dailymed_products_identity`, which is what the
   script's `ON CONFLICT` targets.
3. **Pre-R2 SPL support** (parser 1.1.0): early-2000s labels in part1 use
   `<manufacturedMedicine>` and `<activeIngredient>`/`<inactiveIngredient>`;
   the parser handles both generations. Verified against real 2006 and 2026
   files.
4. `--limit N` flag added for smoke tests.

## After ingest (out of scope here)

Chunk + embed `dailymed_sections` into `dailymed_section_chunks`
(all-MiniLM-L6-v2, 384 dims), then build the HNSW index:

```sql
CREATE INDEX idx_dailymed_chunks_embedding
    ON dailymed_section_chunks USING hnsw (embedding vector_cosine_ops);
```
