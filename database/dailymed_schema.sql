-- ============================================================================
-- OpenRx — DailyMed bulk SPL store (per "DailyMed PostgreSQL & RAG
-- Implementation" spec). Idempotent: safe to re-run.
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

DO $$ BEGIN
    CREATE TYPE dailymed_parse_status AS ENUM ('pending', 'parsed', 'failed');
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

-- Every downloaded file gets archived here first, regardless of whether it parses.
-- This is the "never lose a byte" guarantee — raw_xml is stored even on parse failure.
CREATE TABLE IF NOT EXISTS dailymed_source_files (
    id                 bigserial PRIMARY KEY,
    source_file        text NOT NULL,          -- relative path, e.g. "part1/prescription/20060131_xxx.zip::xxx.xml"
    label_hash         text NOT NULL UNIQUE,   -- sha256 of raw bytes; natural dedupe + retry key
    raw_xml            bytea NOT NULL,         -- complete original file, byte-for-byte
    -- NOTE: parse_status = 'parsed' means this file parsed successfully — it does NOT
    -- guarantee a dailymed_labels row references it. A parsed source file may have no
    -- row in dailymed_labels if the same (set_id, version) was already archived from a
    -- different source file; it's still retained here as provenance, just treated as a
    -- duplicate revision.
    parse_status       dailymed_parse_status NOT NULL DEFAULT 'pending',
    parse_error        text,
    parser_version     text,                   -- bump when extraction logic changes
    xml_namespace      text,                   -- e.g. "urn:hl7-org:v3"
    parse_started_at   timestamptz,
    parse_completed_at timestamptz,
    parse_duration_ms  integer,
    ingested_at        timestamptz NOT NULL DEFAULT now(),
    CHECK (
        (parse_status = 'failed' AND parse_error IS NOT NULL)
        OR (parse_status IN ('pending', 'parsed') AND parse_error IS NULL)
    )
);

-- Only successfully-parsed labels get a row here, so NOT NULL constraints stay meaningful.
CREATE TABLE IF NOT EXISTS dailymed_labels (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source_file_id bigint NOT NULL UNIQUE REFERENCES dailymed_source_files(id),
    set_id         text NOT NULL,
    version        int NOT NULL,
    title          text NOT NULL,
    effective_date date,
    ingested_at    timestamptz NOT NULL DEFAULT now(),
    UNIQUE (set_id, version)
);

CREATE INDEX IF NOT EXISTS idx_dailymed_labels_set_id ON dailymed_labels (set_id);
CREATE INDEX IF NOT EXISTS idx_dailymed_labels_title_trgm ON dailymed_labels USING gin (title gin_trgm_ops);

CREATE OR REPLACE VIEW dailymed_current_labels AS
    SELECT DISTINCT ON (set_id) *
    FROM dailymed_labels ORDER BY set_id, version DESC;

CREATE TABLE IF NOT EXISTS dailymed_ingredients (
    id        bigserial PRIMARY KEY,
    label_id  uuid NOT NULL REFERENCES dailymed_labels(id) ON DELETE CASCADE,
    set_id    text NOT NULL,
    name      text NOT NULL,
    name_norm text NOT NULL,
    is_active boolean NOT NULL,
    UNIQUE (label_id, name_norm, is_active)
);

CREATE INDEX IF NOT EXISTS idx_dailymed_ingredients_set_id ON dailymed_ingredients (set_id);
CREATE INDEX IF NOT EXISTS idx_dailymed_ingredients_name_norm ON dailymed_ingredients (name_norm);

-- Extracted from <manufacturedProduct> structure, not the label title — the title-regex
-- approach was fragile (truncated combo products, confused brand/generic names).
CREATE TABLE IF NOT EXISTS dailymed_products (
    id                  bigserial PRIMARY KEY,
    label_id            uuid NOT NULL REFERENCES dailymed_labels(id) ON DELETE CASCADE,
    set_id              text NOT NULL,
    product_name        text NOT NULL,
    product_name_norm   text NOT NULL,
    generic_name        text,
    product_code        text,
    product_code_system text,
    dose_form_code      text,
    dose_form_label     text,
    route_code          text,
    route_label         text
);

-- The spec writes this as an inline UNIQUE constraint, but Postgres does not allow
-- expressions (COALESCE) in a table constraint — it must be a unique expression
-- index. This is what the ingest script's ON CONFLICT clause targets.
CREATE UNIQUE INDEX IF NOT EXISTS uq_dailymed_products_identity
    ON dailymed_products (label_id, product_name_norm, COALESCE(product_code, ''), COALESCE(route_code, ''));

CREATE INDEX IF NOT EXISTS idx_dailymed_products_name_trgm
    ON dailymed_products USING gin (product_name_norm gin_trgm_ops);

CREATE TABLE IF NOT EXISTS dailymed_sections (
    id                    bigserial PRIMARY KEY,
    label_id              uuid NOT NULL REFERENCES dailymed_labels(id) ON DELETE CASCADE,
    set_id                text NOT NULL,
    version               int NOT NULL,
    spl_section_id        text NOT NULL,
    parent_spl_section_id text,   -- XML-level parent <section> id, NULL for top-level
    parent_section_id     bigint REFERENCES dailymed_sections(id), -- resolved FK, filled in after bulk insert
    section_code          text,
    section_key           text,
    section_display_name  text,   -- LOINC <code displayName="...">, stored as-is
    section_title         text NOT NULL,
    section_text          text NOT NULL,
    UNIQUE (label_id, spl_section_id)  -- one row per <section>; NOT per section_code
);

CREATE INDEX IF NOT EXISTS idx_dailymed_sections_set_id_code
    ON dailymed_sections (set_id, section_code);
CREATE INDEX IF NOT EXISTS idx_dailymed_sections_parent ON dailymed_sections (parent_section_id);

-- Reconstructs a section exactly the way the DailyMed page/API renders it:
-- the section's own text plus every nested subsection's text, in document order.
CREATE OR REPLACE FUNCTION dailymed_full_section_text(root_section_id bigint)
RETURNS text AS $$
    WITH RECURSIVE tree AS (
        SELECT id, parent_section_id, section_title, section_text, ARRAY[id] AS path
        FROM dailymed_sections WHERE id = root_section_id
        UNION ALL
        SELECT s.id, s.parent_section_id, s.section_title, s.section_text, t.path || s.id
        FROM dailymed_sections s
        JOIN tree t ON s.parent_section_id = t.id
    )
    SELECT string_agg(
        CASE WHEN section_text <> '' THEN section_title || E'\n' || section_text ELSE section_title END,
        E'\n\n' ORDER BY path
    )
    FROM tree;
$$ LANGUAGE sql STABLE;

-- Vector search table (leave empty for now — filled later with embeddings)
CREATE TABLE IF NOT EXISTS dailymed_section_chunks (
    id              bigserial PRIMARY KEY,
    section_id      bigint NOT NULL REFERENCES dailymed_sections(id) ON DELETE CASCADE,
    label_id        uuid NOT NULL REFERENCES dailymed_labels(id) ON DELETE CASCADE,
    set_id          text NOT NULL,
    version         int NOT NULL,
    section_code    text NOT NULL,
    section_key     text,
    chunk_index     int NOT NULL,
    chunk_text      text NOT NULL,
    embedding       vector(384),
    embedding_model text NOT NULL DEFAULT 'all-MiniLM-L6-v2',
    UNIQUE (section_id, chunk_index)
);

CREATE INDEX IF NOT EXISTS idx_dailymed_chunks_set_id ON dailymed_section_chunks (set_id);

-- HNSW index: create AFTER embeddings have been populated (much cheaper to build
-- once after the bulk load than to maintain incrementally):
--   CREATE INDEX idx_dailymed_chunks_embedding
--       ON dailymed_section_chunks USING hnsw (embedding vector_cosine_ops);
