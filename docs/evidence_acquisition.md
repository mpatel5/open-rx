# Evidence Acquisition Strategy

OpenRx is an **evidence acquisition platform**. For each source the first question is:

> What is the best **authorized** acquisition method?

Not “How do I bypass a 403?” Society portals, PDFs behind paywalls, and licensed APIs are connector targets — not scrape targets.

This document is the home for acquisition tiers, source metadata, partitioned RAG layout, and the relationship to finding provenance. Architecture overview: [architecture.md](./architecture.md).

---

## Four pillars

| Pillar | Role |
|--------|------|
| **1. Evidence Acquisition Engine** | Acquire authorized documents (APIs, bulk downloads, PMC, licensed sources, uploads). Normalize → version → chunk → embed → index into partitions. |
| **2. Evidence Retrieval Service (Hybrid RAG)** | Scoped retrieval: domain → organization → version → section → vector search. Not one undifferentiated corpus. |
| **3. Deterministic Clinical Engine** | Patient data + retrieved evidence → structured findings (rules, calculators, domain engines). |
| **4. LLM Communication Layer** | Explain engine findings for clinicians and patients. Does not invent evidence. |

Acquisition feeds versioned documents that findings cite via `evidence_domain`, `evidence_source`, and related provenance fields (`backend/models/finding.py`, `backend/models/evidence_domains.py`).

### Finding provenance (current + Phase 2+)

| Field | Status |
|-------|--------|
| `evidence_domain`, `evidence_source`, `evidence_document`, `evidence_version`, `evidence_url` | **Current** on `Finding` |
| `Evidence.section` | **Current** on evidence items when retrieved chunks carry section metadata |
| `organization` (publisher id / society) on `Finding` | **Phase 2+** — prefer documenting via `evidence_source` / document metadata until a cheap field lands |
| Top-level `Finding.section` | **Phase 2+** — optional when section is not already on an `Evidence` item |

Every finding should continue to declare domain + provenance; organization/section should ride along when available without blocking Phase 0/2 plumbing.

---

## Foundational services

Peer services under the clinical orchestrator:

| Service | Status | Notes |
|---------|--------|-------|
| Calculation Engine | Exists | eGFR, Child-Pugh, scores — not clinical evidence |
| Interview Engine | Exists / evolving | Intake and clarification |
| Evidence Retrieval | Partial | DailyMed, LactMed, MotherToBaby, guideline RAG |
| **Evidence Acquisition** | **Scaffolded** | Peer to retrieval; see `backend/services/evidence/acquisition/` |

Acquisition and retrieval are related but distinct: acquisition populates versioned stores; retrieval answers clinical queries against those stores.

---

## Connector priority tiers

Prefer the lowest tier (most authorized / structured) that yields usable clinical text.

| Tier | Method | Examples |
|------|--------|----------|
| **1** | Official API | DailyMed REST, CPIC API, CDC feeds, MedlinePlus Connect |
| **2** | Official bulk downloads | DailyMed full SPL XML release, WHO datasets |
| **3** | PubMed Central XML | PMID → PMCID → PMC full text XML → parse → chunk |
| **4** | Official PDF / portal document | Authorized download from society portal → extract → chunk → store |
| **5** | Licensed APIs | Sanford Guide, Guideline Central, future NCCN API |
| **6** | Manual upload | Operator places files under `data/evidence/uploads/` → OCR/extract → chunk → embed → version |

**Mindset:** Tier 4 uses `guideline_society_portals.json` as a **portal registry for discovery and connector configuration** — which society publishes where, and which RAG partition a future authorized download should land in. It is **not** a mandate to scrape every hub page.

### Non-goals (explicit)

- **No HTML scraping / crawl-as-acquisition** for society hubs
- **No 403 bypasses**, paywall circumvention, or credential stuffing
- **No single global “search everything” vector index** as the long-term retrieval model
- **No treating portal/connector JSON as clinical evidence text**

Ask: “What is the best **authorized** acquisition method for this source?”

---

## Portal registry metadata shape

Each society row in `guideline_society_portals.json` may declare acquisition hints:

| Field | Meaning |
|-------|---------|
| `acquisition_tier` | 1–6 when known; typically `4` for society PDFs |
| `acquisition_method` | `api` \| `bulk` \| `pmc` \| `pdf` \| `licensed` \| `manual_upload` \| `portal_registry` \| `tbd` |
| `acquisition_notes` | Optional human hint (e.g. “prefer CPIC API”) |

Defaults lean toward `portal_registry` / `manual_upload` / `tbd` so the registry never implies “scrape this URL.” Executable connectors live in `source_connectors.json`; portals remain discovery/routing metadata.

Module: `backend.services.evidence.acquisition` (`AcquisitionMethod`, `Connector` protocol stub, registry loaders).

---

## Source metadata (every acquired document)

Each source connector and each indexed document should carry:

| Field | Purpose |
|-------|---------|
| `organization` | Publisher (FDA/NLM, ACC, ADA, …) |
| `domain` / specialty | Clinical partition scope |
| `title` | Human-readable document or feed name |
| `version` | Label version, guideline year, release id |
| `acquisition.method` | Tier + concrete method (`api` / `bulk` / `pmc` / `pdf` / `licensed` / `manual_upload`; connector JSON may use aliases like `official_api`, `bulk_xml`) |
| `license.status` | Public domain, open access, licensed, restricted |
| `parser` | Module or pipeline that turns raw bytes into chunks |

Registry of planned/active connectors: [`data/reference/evidence_acquisition/source_connectors.json`](../data/reference/evidence_acquisition/source_connectors.json).

---

## Raw intake vs processed evidence vs executable knowledge

| Location | Role |
|----------|------|
| `Guidelines/` | Raw PDF intake and immutable source archive for society guidelines |
| `ISMP/` | Raw ISMP PDF intake archive |
| `data/evidence/` | Processed, governed evidence packages |
| `data/knowledge_snapshots/` | Reviewed executable criteria |
| `Licenses/` | License agreements referenced from metadata; not moved into evidence packages — see [licenses.md](./licenses.md) |

> Raw documents enter through `Guidelines/` or another source-specific raw folder. Processed source evidence lives in `data/evidence/`. Reviewed executable knowledge lives in `data/knowledge_snapshots/`.

Guideline / ISMP intake command:

```bash
python scripts/ingest_guideline.py Guidelines/cardiology/acc_aha/af_2023_acc_aha_accp_hrs/source.pdf
```

ISMP example:

```bash
python scripts/ingest_guideline.py "ISMP/Safety Sheet/warfarin.pdf"
```

Processed packages preserve the specialty-first layout:

```text
data/evidence/<clinical_domain>/<organization>/<document_slug>/
  source.pdf
  extracted.txt
  metadata.json
  sections.json
  document_hash.txt
  extraction_report.json
```

Ingestion never overwrites an existing package silently. Identical PDF hashes are reported as unchanged. Different content requires a new versioned document slug (for example `soc_2027/` beside `soc_2026/`). Raw PDF ingestion does **not** generate or activate clinical criteria.

---

## Partitioned RAG

Hybrid retrieval scopes search to a partition tree under `data/evidence/` (not a single global vector DB).

```
data/evidence/
  medication_safety/dailymed|fda/
  cardiology/acc|aha|esc|…
  diabetes/ada|…
  infectious/idsa/
  oncology/nccn|…
  nephrology/kdigo|…
  pregnancy/mothertobaby|lactmed|teris/
  geriatrics/beers|stopp/
  pharmacogenomics/cpic|…
  uploads/                    # Tier 6 intake
  …
```

Partitions are **retrieval scopes**. Content arrives only via connectors (or manual upload). Empty directories with `.gitkeep` are intentional scaffolding — see [`data/evidence/README.md`](../data/evidence/README.md).

Cost sources (Cost Plus, CMS) may live outside clinical RAG partitions; they still appear in the connector registry with a cost-oriented partition or `null` clinical partition.

---

## Link to existing work

| Existing asset | Role in acquisition |
|----------------|---------------------|
| `guideline_society_portals.json` | Tier 4 portal registry / connector config — discovery, not “scrape everything” |
| DailyMed REST + bulk SPL (`dailymed.py`, `spl_bulk_db.py`) | Tier 1 API + Tier 2 bulk — **active** |
| CPIC API sync (`scripts/sync_cpic.py`) | Tier 1 — catalog sync; PGx RAG partition still planned |
| USPSTF Prevention TaskForce API (`scripts/sync_uspstf.py`) | Tier 1 — local JSON cache + client-side filtering; key via `OPENRX_USPSTF_API_KEY` |
| MotherToBaby / LactMed services | Pregnancy partition; acquisition methods evolve toward authorized feeds/uploads |
| MedlinePlus Connect | **Patient Education** link/API — not scraping ASHP or other third-party body text |
| Finding provenance fields | Cite versioned docs that Acquisition produces |

### JSON is not clinical evidence

Curated JSON (DDI catalogs, portal registries, connector registries, retired guideline-optimizer
bridges) is **control-plane** data: route, score, test, configure connectors. Authoritative clinical
text comes from acquired labeled documents and society publications. AGS Beers deprescribing is now
also carried as source-extracted criteria in the production snapshot (not only curated JSON) — see
[content-expansion-bridge-to-source.md](./content-expansion-bridge-to-source.md).

---

## Suggested implementation order

1. **DailyMed connector as Tier 1/2 reference** — already active (`dailymed_api`, `dailymed_bulk_spl`); use as the pattern for normalize → version → partition (`medication_safety/dailymed`).
2. **Manual upload path (Tier 6)** — **ready**: drop files under `data/evidence/uploads/`, run `python -m backend.services.evidence.acquisition.manual_upload` → partitioned package with `meta.json` + `extracted.txt`.
3. **PMC XML (Tier 3)** — open full text for guidelines and reviews with clear PMC licenses.
4. **Society official PDF connectors (Tier 4)** — **partial**: curated allowlist in `tier4_official_pdfs.json` via `python -m backend.services.evidence.acquisition.official_pdf` (direct PDF URLs only; 403/HTML → log and skip). Not a mass society-library download.
5. **Licensed APIs (Tier 5)** — when contracts exist (Sanford, Guideline Central, NCCN).
