-- ============================================================================
-- OpenRx — trimmed DailyMed schema for the cloud (Neon) runtime database.
-- Only the tables the app reads at runtime (autocomplete + write-back).
-- No FK to dailymed_source_files (raw XML archive stays local-only).
-- Idempotent: safe to re-run.
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE IF NOT EXISTS dailymed_labels (
    id             uuid PRIMARY KEY,
    source_file_id bigint,            -- provenance pointer only; archive stays local
    set_id         text NOT NULL,
    version        int NOT NULL,
    title          text NOT NULL,
    effective_date date,
    ingested_at    timestamptz NOT NULL DEFAULT now(),
    UNIQUE (set_id, version)
);

CREATE INDEX IF NOT EXISTS idx_dailymed_labels_set_id ON dailymed_labels (set_id);

CREATE TABLE IF NOT EXISTS dailymed_ingredients (
    id        bigserial PRIMARY KEY,
    label_id  uuid NOT NULL REFERENCES dailymed_labels(id) ON DELETE CASCADE,
    set_id    text NOT NULL,
    name      text NOT NULL,
    name_norm text NOT NULL,
    is_active boolean NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_dailymed_ingredients_name_norm
    ON dailymed_ingredients (name_norm);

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

CREATE INDEX IF NOT EXISTS idx_dailymed_products_name_trgm
    ON dailymed_products USING gin (product_name_norm gin_trgm_ops);

-- Write-back store for medications first seen via the live DailyMed API.
-- (The backend also auto-creates this; kept here for completeness.)
CREATE TABLE IF NOT EXISTS dailymed_api_discoveries (
    id         bigserial PRIMARY KEY,
    name       text NOT NULL,
    name_norm  text NOT NULL UNIQUE,
    payload    jsonb,
    hit_count  int NOT NULL DEFAULT 1,
    first_seen timestamptz NOT NULL DEFAULT now(),
    last_seen  timestamptz NOT NULL DEFAULT now()
);
